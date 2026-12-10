"""Face Photo Encryption at Rest (AES-256-GCM) ([E2] Issue #54, [H1] Issue #75).

Stored facial images are encrypted with AES-256-GCM. The same keyring also seals
face embeddings (#145) and backup archives (#205) under purpose-bound subkeys
(``seal``/``unseal``), so one rotation covers every store. The photo key is
independent of the Flask session secret (``SECRET_KEY``) and survives restarts:

1. ``ENCRYPTION_KEY`` environment variable (any string), else
2. in production (``APP_ENV=production``) startup fails, else
3. a random key persisted once in ``DATA_DIR/.encryption_key``.

The AES key and an 8-byte key id are derived from that secret with HKDF-SHA256.

File formats:

* v3 ``AERGCM3\\0`` | key id (8) | nonce (12) | ciphertext + tag. Written by this
  version. The AAD is the header plus a context string (``file=<stored name>`` for
  photos, ``log=<id>`` for history thumbnails), so a ciphertext copied onto another
  file or row no longer decrypts ([I6] #211).
* v2 ``AERGCM2\\0`` | key id (8) | nonce (12) | ciphertext + tag. AAD is the header
  only. Still readable; ``flask --app run photos reencrypt`` upgrades it to v3.
* v1 ``AERGCM1\\0`` | nonce (12) | ciphertext + tag. Legacy format whose key was
  ``SHA-256(prefix + ENCRYPTION_KEY or SECRET_KEY)``. Still readable when the old
  secret is available; ``flask --app run photos reencrypt`` upgrades it to v2.
"""
import base64
import binascii
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import Flask, current_app, has_app_context

logger = logging.getLogger(__name__)

MAGIC_HEADER_V1 = b"AERGCM1\0"
MAGIC_HEADER_V2 = b"AERGCM2\0"
MAGIC_HEADER_V3 = b"AERGCM3\0"
# Header written by the current format.
MAGIC_HEADER = MAGIC_HEADER_V3
_KEYED_FORMATS = {"v2": MAGIC_HEADER_V2, "v3": MAGIC_HEADER_V3}
KEY_ID_LENGTH = 8
NONCE_LENGTH = 12
TAG_LENGTH = 16
KEY_LENGTH = 32

KEY_FILE_NAME = ".encryption_key"
PREVIOUS_KEY_FILE_NAME = ".encryption_key.previous"
KEYRING_EXTENSION = "photo_keyring"

# Pre-AARVI project name. Part of the key derivation and v1 format: changing it makes
# every stored photo undecryptable, so it must not follow product or repo renames.
_HKDF_SALT = b"ai-person-recognition"
_HKDF_INFO_AES = b"photo-at-rest:v2:aes"
_HKDF_INFO_KEY_ID = b"photo-at-rest:v2:kid"
_LEGACY_V1_PREFIX = b"ai-person-recognition:photo-at-rest:"

_FIX_HINT = (
    "Restore the original ENCRYPTION_KEY or DATA_DIR/.encryption_key file, or set "
    "ENCRYPTION_KEY_PREVIOUS to the key that encrypted these photos."
)


class EncryptionKeyError(RuntimeError):
    """The photo encryption key is missing, invalid, or unsafe to use."""


class UnknownKeyError(ValueError):
    """Sealed data names a key id that is not in the keyring."""

    def __init__(self, key_id: bytes):
        self.key_id = key_id
        super().__init__(f"Data was encrypted with an unknown key (id {key_id.hex()}).")


# --------------------------------------------------------------------------- #
# Key derivation
# --------------------------------------------------------------------------- #
def _hkdf(secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=_HKDF_SALT, info=info).derive(secret)


def derive_subkey(photo_key: "PhotoKey", label: bytes) -> bytes:
    """A key for one purpose (embeddings, backups, MACs), derived from but never equal to ``photo_key``."""
    return hmac.new(photo_key.key, label, hashlib.sha256).digest()


def derive_legacy_v1_key(seed: str) -> bytes:
    """Reproduce the pre-#75 derivation so existing v1 files stay readable."""
    return hashlib.sha256(_LEGACY_V1_PREFIX + str(seed).encode("utf-8")).digest()


@dataclass(frozen=True)
class PhotoKey:
    """An AES-256 data key plus the id stored in every v2 file it encrypts."""

    key_id: bytes
    key: bytes = field(repr=False)

    @classmethod
    def from_secret(cls, secret: bytes) -> "PhotoKey":
        if not secret:
            raise EncryptionKeyError("Photo encryption secret must not be empty.")
        return cls(
            key_id=_hkdf(secret, _HKDF_INFO_KEY_ID, KEY_ID_LENGTH),
            key=_hkdf(secret, _HKDF_INFO_AES, KEY_LENGTH),
        )

    @property
    def key_id_hex(self) -> str:
        return self.key_id.hex()


@dataclass
class PhotoKeyring:
    """Primary key for writing plus decrypt-only keys for older files."""

    primary: PhotoKey
    source: str  # "env" or "file"
    key_file: Optional[str] = None
    previous: Dict[bytes, PhotoKey] = field(default_factory=dict)
    legacy_v1_keys: List[bytes] = field(default_factory=list, repr=False)

    def find(self, key_id: bytes) -> Optional[PhotoKey]:
        if key_id == self.primary.key_id:
            return self.primary
        return self.previous.get(key_id)

    def with_legacy_seeds(self, seeds: Iterable[str]) -> "PhotoKeyring":
        """Return a copy that also tries the given legacy v1 secrets."""
        extra = [derive_legacy_v1_key(s) for s in seeds if s]
        legacy = list(self.legacy_v1_keys)
        legacy.extend(k for k in extra if k not in legacy)
        return PhotoKeyring(
            primary=self.primary,
            source=self.source,
            key_file=self.key_file,
            previous=dict(self.previous),
            legacy_v1_keys=legacy,
        )


# --------------------------------------------------------------------------- #
# Purpose-bound sealed data (embeddings #145, backup archives #205)
# --------------------------------------------------------------------------- #
# Layout: magic (8) | key id (8) | nonce (12) | AES-256-GCM ciphertext + tag.
# Each purpose has its own magic and its own subkey of the photo key, so a blob
# made for one purpose can never be opened as another. The AAD is the header
# plus ``aad_extra``, which binds the blob to its context (a database row, a
# backup manifest). Lookup by key id uses the whole keyring, so data written
# under a previous key stays readable during a rotation.
SEAL_HEADER_LENGTH = 8 + KEY_ID_LENGTH + NONCE_LENGTH


def thumbnail_context(log_id: int) -> str:
    """AAD context of a history thumbnail: the recognition-log row it belongs to."""
    return f"log={int(log_id)}"


def _live_keyring(keyring: Optional[PhotoKeyring]) -> PhotoKeyring:
    if keyring is not None:
        return keyring
    live = current_app.extensions.get(KEYRING_EXTENSION)
    if live is None:
        raise EncryptionKeyError("Photo encryption is not initialised for this app.")
    return live


def is_sealed(data: bytes, magic: bytes) -> bool:
    return bool(data) and data.startswith(magic) and len(data) >= SEAL_HEADER_LENGTH + TAG_LENGTH


def sealed_key_id(data: bytes, magic: bytes) -> Optional[bytes]:
    """Key id of a sealed blob, else None."""
    if not is_sealed(data, magic):
        return None
    return data[len(magic) : len(magic) + KEY_ID_LENGTH]


def seal(
    plaintext: bytes,
    magic: bytes,
    label: bytes,
    aad_extra: bytes = b"",
    key: Optional[PhotoKey] = None,
    keyring: Optional[PhotoKeyring] = None,
) -> bytes:
    """Encrypt ``plaintext`` for one purpose under ``key`` (default: the primary key)."""
    photo_key = key or _live_keyring(keyring).primary
    header = magic + photo_key.key_id
    nonce = os.urandom(NONCE_LENGTH)
    return header + nonce + AESGCM(derive_subkey(photo_key, label)).encrypt(nonce, plaintext, header + aad_extra)


def unseal(
    data: bytes,
    magic: bytes,
    label: bytes,
    aad_extra: bytes = b"",
    keyring: Optional[PhotoKeyring] = None,
) -> bytes:
    """Decrypt a sealed blob. Raises UnknownKeyError, or ValueError if it is not authentic."""
    key_id = sealed_key_id(data, magic)
    if key_id is None:
        raise ValueError("Data is not in the expected encrypted format.")
    photo_key = _live_keyring(keyring).find(key_id)
    if photo_key is None:
        raise UnknownKeyError(key_id)
    header = data[: len(magic) + KEY_ID_LENGTH]
    nonce = data[len(header) : SEAL_HEADER_LENGTH]
    try:
        return AESGCM(derive_subkey(photo_key, label)).decrypt(nonce, data[SEAL_HEADER_LENGTH:], header + aad_extra)
    except Exception as exc:
        raise ValueError("Decryption failed: authentication tag mismatch, wrong context or invalid key.") from exc


# --------------------------------------------------------------------------- #
# Key file handling
# --------------------------------------------------------------------------- #
def _encode_key(raw: bytes) -> bytes:
    return base64.urlsafe_b64encode(raw) + b"\n"


def _read_key_file(path: str) -> bytes:
    """Read a key file; an empty file is retried briefly (a concurrent creator may be writing)."""
    content = b""
    for _ in range(5):
        with open(path, "rb") as f:
            content = f.read().strip()
        if content:
            break
        time.sleep(0.05)
    try:
        raw = base64.urlsafe_b64decode(content) if content else b""
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) != KEY_LENGTH:
        raise EncryptionKeyError(
            f"Photo encryption key file {path} is empty or corrupt. Restore it from backup; "
            "do not delete it, or every stored face photo becomes unreadable."
        )
    return raw


def _restrict_permissions(path: str) -> None:
    try:
        os.chmod(path, 0o600)  # On Windows this only clears the write bit for others.
    except OSError:
        logger.warning("Could not restrict permissions on %s", path)


def _write_key_file_atomic(path: str, raw: bytes, exclusive: bool) -> bool:
    """Write ``raw`` to ``path`` atomically.

    With ``exclusive`` the file is only created if absent (returns False if another
    process created it first). Otherwise an existing file is replaced.
    """
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(_encode_key(raw))
            f.flush()
            os.fsync(f.fileno())
        _restrict_permissions(tmp)
        if not exclusive:
            os.replace(tmp, path)
            return True
        try:
            os.link(tmp, path)  # Atomic and fails if the key file already exists.
            return True
        except FileExistsError:
            return False
        except OSError:
            # Filesystem without hard links: fall back to an exclusive create.
            try:
                fd2 = os.open(path, flags, 0o600)
            except FileExistsError:
                return False
            with os.fdopen(fd2, "wb") as f:
                f.write(_encode_key(raw))
                f.flush()
                os.fsync(f.fileno())
            return True
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _encrypted_data_exists(config: Mapping[str, Any]) -> bool:
    """True when photos, embeddings or thumbnails already exist that some key must open."""
    upload_dir = config.get("UPLOAD_DIR")
    if upload_dir and ImageEncryptionService._stored_files(upload_dir):
        return True
    db_path = config.get("DATABASE_PATH")
    if not db_path or not os.path.exists(db_path):
        return False
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except sqlite3.Error:
        return False
    try:
        for sql in (
            "SELECT 1 FROM face_embeddings LIMIT 1",
            "SELECT 1 FROM recognition_logs WHERE thumbnail_enc IS NOT NULL LIMIT 1",
        ):
            try:
                if conn.execute(sql).fetchone():
                    return True
            except sqlite3.Error:  # Table or column not created yet.
                continue
        return False
    finally:
        conn.close()


def _load_or_create_key_file(path: str, config: Optional[Mapping[str, Any]] = None) -> bytes:
    if not os.path.exists(path):
        # A missing key file next to existing encrypted data, with no previous key to
        # read it, means the key was lost or moved. Quietly making a new one would leave
        # everything unreadable ([I6] #211). With a previous key (an interrupted
        # rotation), a new primary is fine: `photos reencrypt` finishes the move.
        previous_configured = os.path.exists(
            os.path.join(os.path.dirname(path), PREVIOUS_KEY_FILE_NAME)
        ) or bool((config or {}).get("ENCRYPTION_KEY_PREVIOUS"))
        if config is not None and not previous_configured and _encrypted_data_exists(config):
            raise EncryptionKeyError(
                f"The photo encryption key file {path} is missing, but encrypted photos or face data "
                "already exist. Restore the key file from your backup (or set ENCRYPTION_KEY / "
                "ENCRYPTION_KEY_PREVIOUS to it). To start over with no data, delete the data "
                "directory first."
            )
        if _write_key_file_atomic(path, secrets.token_bytes(KEY_LENGTH), exclusive=True):
            logger.warning(
                "Generated a new photo encryption key at %s. Back this file up: without it "
                "stored face photos cannot be decrypted.",
                path,
            )
    _restrict_permissions(path)
    return _read_key_file(path)


def _is_within(path: str, directory: str) -> bool:
    path = os.path.realpath(path)
    directory = os.path.realpath(directory)
    try:
        return os.path.commonpath([path, directory]) == directory
    except ValueError:  # Different drives on Windows.
        return False


def keys_from_secret_text(text: str) -> List[PhotoKey]:
    """Every key a pasted secret can stand for ([H14] #206).

    An ``ENCRYPTION_KEY`` value, or the contents of a ``.encryption_key`` file
    (base64 of 32 raw bytes), so an operator recovering a file-based key can
    paste it into ``ENCRYPTION_KEY_PREVIOUS``. Keys are found by id, so an extra
    candidate that matches nothing is harmless.
    """
    text = (text or "").strip()
    if not text:
        return []
    keys = [PhotoKey.from_secret(text.encode("utf-8"))]
    try:
        raw = base64.urlsafe_b64decode(text)
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) == KEY_LENGTH:
        keys.append(PhotoKey.from_secret(raw))
    return keys


def previous_keys_from_env(text: str) -> List[PhotoKey]:
    """Keys named by ``ENCRYPTION_KEY_PREVIOUS``: one value, or several separated by commas.

    The whole value is also tried as one key, so an old secret that happens to
    contain a comma keeps working ([I6] #211).
    """
    text = (text or "").strip()
    candidates = [text] + [part.strip() for part in text.split(",")] if "," in text else [text]
    keys: Dict[bytes, PhotoKey] = {}
    for candidate in candidates:
        for key in keys_from_secret_text(candidate):
            keys.setdefault(key.key_id, key)
    return list(keys.values())


def build_keyring(config: Mapping[str, Any], static_folder: Optional[str] = None) -> PhotoKeyring:
    """Resolve the photo keyring from configuration (see module docstring for order)."""
    data_dir = config.get("DATA_DIR") or os.path.dirname(config["UPLOAD_DIR"])
    key_file = os.path.join(data_dir, KEY_FILE_NAME)
    previous_file = os.path.join(data_dir, PREVIOUS_KEY_FILE_NAME)
    env_key = (config.get("ENCRYPTION_KEY") or "").strip()

    if static_folder and _is_within(key_file, static_folder):
        raise EncryptionKeyError(
            f"Refusing to store the photo encryption key inside the public static folder ({key_file}). "
            "Point DATA_DIR outside app/static or set ENCRYPTION_KEY."
        )

    previous: Dict[bytes, PhotoKey] = {}
    if env_key:
        primary = PhotoKey.from_secret(env_key.encode("utf-8"))
        source = "env"
        # Photos written before ENCRYPTION_KEY was set stay readable via the old key file.
        if os.path.exists(key_file):
            old = PhotoKey.from_secret(_read_key_file(key_file))
            previous[old.key_id] = old
        active_key_file = None
    else:
        if str(config.get("APP_ENV", "development")).strip().lower() == "production":
            raise EncryptionKeyError(
                "ENCRYPTION_KEY is required when APP_ENV=production. Generate one with "
                "python -c \"import secrets; print(secrets.token_urlsafe(32))\", store it in "
                "your secret manager, and keep a backup: losing it makes stored face photos unreadable."
            )
        primary = PhotoKey.from_secret(_load_or_create_key_file(key_file, config))
        source = "file"
        active_key_file = key_file

    if os.path.exists(previous_file):
        old = PhotoKey.from_secret(_read_key_file(previous_file))
        previous[old.key_id] = old
    prev_env = (config.get("ENCRYPTION_KEY_PREVIOUS") or "").strip()
    for old in previous_keys_from_env(prev_env):
        previous[old.key_id] = old
    previous.pop(primary.key_id, None)

    legacy_seeds = [env_key, prev_env, config.get("SECRET_KEY") or ""]
    legacy_keys: List[bytes] = []
    for seed in legacy_seeds:
        if seed:
            k = derive_legacy_v1_key(seed)
            if k not in legacy_keys:
                legacy_keys.append(k)

    return PhotoKeyring(
        primary=primary,
        source=source,
        key_file=active_key_file,
        previous=previous,
        legacy_v1_keys=legacy_keys,
    )


def init_photo_encryption(app: Flask) -> PhotoKeyring:
    """Build the keyring for ``app`` (fails fast on misconfiguration) and run the self-check."""
    keyring = build_keyring(app.config, app.static_folder)
    app.extensions[KEYRING_EXTENSION] = keyring
    logger.info(
        "Photo encryption key loaded from %s (key id %s)",
        "ENCRYPTION_KEY" if keyring.source == "env" else keyring.key_file,
        keyring.primary.key_id_hex,
    )
    with app.app_context():
        try:
            ImageEncryptionService.self_check()
        except Exception:  # The self-check must never block startup.
            logger.exception("Photo encryption self-check could not run")
    return keyring


# --------------------------------------------------------------------------- #
# Service
# --------------------------------------------------------------------------- #
class ImageEncryptionService:
    @staticmethod
    def get_keyring() -> PhotoKeyring:
        keyring = current_app.extensions.get(KEYRING_EXTENSION)
        if keyring is None:
            raise EncryptionKeyError("Photo encryption is not initialised for this app.")
        return keyring

    @staticmethod
    def format_of(data: bytes) -> str:
        """Return ``"v3"``, ``"v2"``, ``"v1"`` or ``"plaintext"`` for stored bytes."""
        for fmt, magic in _KEYED_FORMATS.items():
            if data.startswith(magic) and len(data) >= len(magic) + KEY_ID_LENGTH + NONCE_LENGTH + TAG_LENGTH:
                return fmt
        if data.startswith(MAGIC_HEADER_V1) and len(data) >= len(MAGIC_HEADER_V1) + NONCE_LENGTH + TAG_LENGTH:
            return "v1"
        return "plaintext"

    @classmethod
    def is_encrypted(cls, data: bytes) -> bool:
        """Check if binary data carries a (v1, v2 or v3) encryption header."""
        return cls.format_of(data) != "plaintext"

    @staticmethod
    def key_id_of(data: bytes) -> Optional[bytes]:
        """Key id of a v2 or v3 blob, else None."""
        fmt = ImageEncryptionService.format_of(data)
        if fmt not in _KEYED_FORMATS:
            return None
        start = len(_KEYED_FORMATS[fmt])
        return data[start : start + KEY_ID_LENGTH]

    @classmethod
    def is_current(cls, data: bytes, keyring: PhotoKeyring) -> bool:
        """True when ``data`` is v3 under the primary key: nothing left to upgrade."""
        return cls.format_of(data) == "v3" and cls.key_id_of(data) == keyring.primary.key_id

    @staticmethod
    def _context_aad(context: Optional[str]) -> bytes:
        if not context:
            raise ValueError("Encrypted data in the v3 format needs its context (file name or log id).")
        return b"ctx=" + context.encode("utf-8")

    @classmethod
    def encrypt_bytes(
        cls, plaintext: bytes, key: Optional[PhotoKey] = None, context: Optional[str] = None
    ) -> bytes:
        """Encrypt raw image bytes under ``key`` (default: the primary key).

        With ``context`` (``file=<name>`` or ``log=<id>``) the result is v3 and only
        decrypts with the same context. Without it, v2 (kept for callers that have
        no context, such as tests of the legacy format).
        """
        if not plaintext or cls.is_encrypted(plaintext):
            return plaintext
        photo_key = key or cls.get_keyring().primary
        magic = MAGIC_HEADER_V3 if context else MAGIC_HEADER_V2
        header = magic + photo_key.key_id
        aad = header + (cls._context_aad(context) if context else b"")
        nonce = os.urandom(NONCE_LENGTH)
        return header + nonce + AESGCM(photo_key.key).encrypt(nonce, plaintext, aad)

    @staticmethod
    def _plaintext_allowed() -> bool:
        """Unencrypted stored data is refused in production unless a caller migrates it."""
        if not has_app_context():
            return True
        return str(current_app.config.get("APP_ENV", "development")).strip().lower() != "production"

    @classmethod
    def decrypt_bytes(
        cls,
        data: bytes,
        key: Optional[PhotoKey] = None,
        keyring: Optional[PhotoKeyring] = None,
        context: Optional[str] = None,
        allow_plaintext: Optional[bool] = None,
    ) -> bytes:
        """Decrypt v1/v2/v3 data.

        v3 needs the ``context`` it was written with. Unencrypted bytes are returned
        unchanged only outside production, or when ``allow_plaintext`` is True (the
        migration paths that encrypt them next).
        """
        fmt = cls.format_of(data) if data else "plaintext"
        if fmt == "plaintext":
            allowed = cls._plaintext_allowed() if allow_plaintext is None else allow_plaintext
            if data and not allowed:
                raise ValueError(
                    "Refusing unencrypted stored image data in production. "
                    "Run `flask --app run photos reencrypt` to encrypt it."
                )
            return data

        if fmt in _KEYED_FORMATS:
            key_id = cls.key_id_of(data)
            if key is not None:
                photo_key = key if key.key_id == key_id else None
            else:
                photo_key = (keyring or cls.get_keyring()).find(key_id)
            if photo_key is None:
                logger.error("No photo key with id %s is configured. %s", key_id.hex(), _FIX_HINT)
                raise ValueError(
                    f"Failed to decrypt image: it was encrypted with an unknown key (id {key_id.hex()})."
                )
            header = data[: len(_KEYED_FORMATS[fmt]) + KEY_ID_LENGTH]
            aad = header + (cls._context_aad(context) if fmt == "v3" else b"")
            nonce = data[len(header) : len(header) + NONCE_LENGTH]
            try:
                return AESGCM(photo_key.key).decrypt(nonce, data[len(header) + NONCE_LENGTH :], aad)
            except Exception as exc:
                logger.error("Failed to decrypt facial image: %s", type(exc).__name__)
                raise ValueError("Failed to decrypt image: authentication tag mismatch or invalid key.") from exc

        # Legacy v1: try every known legacy secret; GCM rejects the wrong ones.
        candidates = [key.key] if key is not None else (keyring or cls.get_keyring()).legacy_v1_keys
        nonce = data[len(MAGIC_HEADER_V1) : len(MAGIC_HEADER_V1) + NONCE_LENGTH]
        body = data[len(MAGIC_HEADER_V1) + NONCE_LENGTH :]
        for aes_key in candidates:
            try:
                return AESGCM(aes_key).decrypt(nonce, body, MAGIC_HEADER_V1)
            except Exception:
                continue
        logger.error(
            "Failed to decrypt legacy (v1) facial image: none of the configured secrets match. "
            "v1 photos were keyed from ENCRYPTION_KEY or SECRET_KEY; set the original value, "
            "or pass it to `flask --app run photos reencrypt --legacy-secret`."
        )
        raise ValueError("Failed to decrypt image: authentication tag mismatch or invalid key.")

    @staticmethod
    def file_context(file_path: str) -> str:
        """AAD context of a stored photo: its file name, which the database row records."""
        return "file=" + os.path.basename(file_path)

    @classmethod
    def read_image_file(
        cls, file_path: str, keyring: Optional[PhotoKeyring] = None, allow_plaintext: Optional[bool] = None
    ) -> bytes:
        """Read an image file from disk and decrypt it, bound to its file name."""
        with open(file_path, "rb") as f:
            raw = f.read()
        return cls.decrypt_bytes(
            raw, keyring=keyring, context=cls.file_context(file_path), allow_plaintext=allow_plaintext
        )

    @staticmethod
    def _atomic_write(file_path: str, data: bytes) -> None:
        temp_path = f"{file_path}.tmp_{os.getpid()}_{secrets.token_hex(4)}"
        try:
            with open(temp_path, "wb") as f:
                f.write(data)
            os.replace(temp_path, file_path)
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    @classmethod
    def write_encrypted_image(cls, file_path: str, plaintext: bytes) -> None:
        """Encrypt plaintext image bytes (v3, bound to the file name) and write them atomically."""
        cls._atomic_write(file_path, cls.encrypt_bytes(plaintext, context=cls.file_context(file_path)))

    @staticmethod
    def _stored_files(upload_dir: str) -> List[str]:
        if not os.path.isdir(upload_dir):
            return []
        names = []
        for name in sorted(os.listdir(upload_dir)):
            path = os.path.join(upload_dir, name)
            if name.startswith(".") or ".tmp" in name or not os.path.isfile(path):
                continue
            names.append(path)
        return names

    @classmethod
    def scan(cls, keyring: Optional[PhotoKeyring] = None, upload_dir: Optional[str] = None) -> Dict[str, Any]:
        """Classify stored files by format and key (reads headers only)."""
        keyring = keyring or cls.get_keyring()
        upload_dir = upload_dir or current_app.config["UPLOAD_DIR"]
        stats: Dict[str, Any] = {
            "current": [], "previous": [], "unbound": [], "unknown_key": [], "v1": [], "plaintext": [],
        }
        header_len = len(MAGIC_HEADER_V3) + KEY_ID_LENGTH + NONCE_LENGTH + TAG_LENGTH
        for path in cls._stored_files(upload_dir):
            with open(path, "rb") as f:
                head = f.read(header_len)
            fmt = cls.format_of(head)
            if fmt in _KEYED_FORMATS:
                kid = cls.key_id_of(head)
                if keyring.find(kid) is not None and fmt == "v2":
                    stats["unbound"].append(path)
                elif kid == keyring.primary.key_id:
                    stats["current"].append(path)
                elif kid in keyring.previous:
                    stats["previous"].append(path)
                else:
                    stats["unknown_key"].append(path)
            elif fmt == "v1":
                stats["v1"].append(path)
            elif head:
                stats["plaintext"].append(path)
        return stats

    @classmethod
    def self_check(cls) -> Dict[str, Any]:
        """Verify stored photos are readable with the configured keys and log a fix hint if not."""
        keyring = cls.get_keyring()
        stats = cls.scan(keyring)
        unreadable: List[str] = list(stats["unknown_key"])
        for bucket in ("current", "v1"):
            if stats[bucket]:
                sample = stats[bucket][0]
                try:
                    cls.read_image_file(sample)
                except ValueError:
                    unreadable.append(sample)

        if unreadable:
            logger.error(
                "Photo encryption self-check failed: %d stored photo(s) cannot be decrypted with the "
                "configured key (e.g. %s). %s",
                len(unreadable),
                os.path.basename(unreadable[0]),
                _FIX_HINT,
            )
        embeddings = cls._scan_embeddings(keyring)
        bad_embeddings = len(embeddings["unknown_key"]) + len(embeddings["unreadable"])
        if bad_embeddings:
            logger.error(
                "Encryption self-check failed: %d face embedding(s) cannot be decrypted with the "
                "configured key. %s",
                bad_embeddings,
                _FIX_HINT,
            )
        # Plaintext embeddings are not counted: the startup migration encrypts them next.
        outdated = (
            len(stats["v1"]) + len(stats["previous"]) + len(stats["unbound"]) + len(stats["plaintext"])
            + len(embeddings["previous"])
        )
        if outdated:
            logger.warning(
                "%d stored photo(s) are not in the current format and key (v1: %d, previous key: %d, "
                "not bound to their file (v2): %d, unencrypted: %d). "
                "Run `flask --app run photos reencrypt` to upgrade them.",
                outdated, len(stats["v1"]), len(stats["previous"]), len(stats["unbound"]), len(stats["plaintext"]),
            )
        return {
            "ok": not unreadable and not bad_embeddings,
            "unreadable": [os.path.basename(p) for p in unreadable],
            "unreadable_embeddings": bad_embeddings,
            "outdated": outdated,
            "key_id": keyring.primary.key_id_hex,
            "source": keyring.source,
        }

    @classmethod
    def reencrypt_all(
        cls,
        keyring: Optional[PhotoKeyring] = None,
        legacy_seeds: Iterable[str] = (),
    ) -> Dict[str, Any]:
        """Re-encrypt every stored photo that is not v3 under the primary key."""
        keyring = (keyring or cls.get_keyring()).with_legacy_seeds(legacy_seeds)
        upload_dir = current_app.config["UPLOAD_DIR"]
        reencrypted = 0
        already_current = 0
        failed: List[str] = []

        for path in cls._stored_files(upload_dir):
            name = os.path.basename(path)
            try:
                with open(path, "rb") as f:
                    content = f.read()
                if not content:
                    continue
                if cls.is_current(content, keyring):
                    already_current += 1
                    continue
                context = cls.file_context(path)
                plaintext = cls.decrypt_bytes(content, keyring=keyring, context=context, allow_plaintext=True)
                cls._atomic_write(path, cls.encrypt_bytes(plaintext, key=keyring.primary, context=context))
                reencrypted += 1
            except (OSError, ValueError) as exc:
                logger.warning("Could not re-encrypt %s: %s", name, exc)
                failed.append(name)

        thumbs_reencrypted, thumbs_failed = cls._reencrypt_history_thumbnails(keyring)
        failed.extend(thumbs_failed)

        from app.db import get_db
        from app.services.embedding_crypto import reencrypt_embeddings

        embeddings_reencrypted, embeddings_failed = reencrypt_embeddings(get_db(), keyring)
        failed.extend(embeddings_failed)

        # A finished rotation no longer needs the previous key file.
        if not failed and keyring.source == "file" and keyring.key_file:
            previous_file = os.path.join(os.path.dirname(keyring.key_file), PREVIOUS_KEY_FILE_NAME)
            if os.path.exists(previous_file):
                from app.secure_files import secure_remove

                secure_remove(previous_file)
                live = current_app.extensions.get(KEYRING_EXTENSION)
                if live is not None:
                    live.previous.clear()

        return {
            "reencrypted": reencrypted,
            "already_current": already_current,
            "thumbnails_reencrypted": thumbs_reencrypted,
            "embeddings_reencrypted": embeddings_reencrypted,
            "failed": failed,
        }

    @staticmethod
    def _scan_embeddings(keyring: PhotoKeyring) -> Dict[str, List[int]]:
        from app.db import get_db
        from app.services.embedding_crypto import scan_embeddings

        try:
            return scan_embeddings(get_db(), keyring)
        except sqlite3.OperationalError:  # No database yet.
            return {"current": [], "previous": [], "unknown_key": [], "plaintext": [], "unreadable": []}

    @classmethod
    def _scan_thumbnails(cls, keyring: PhotoKeyring) -> Dict[str, List[int]]:
        from app.db import get_db

        stats: Dict[str, List[int]] = {
            "current": [], "previous": [], "unbound": [], "unknown_key": [], "v1": [], "plaintext": [],
            "unreadable": [],
        }
        rows = get_db().execute(
            "SELECT id, thumbnail_enc FROM recognition_logs WHERE thumbnail_enc IS NOT NULL ORDER BY id"
        ).fetchall()
        for log_id, blob in rows:
            blob = bytes(blob)
            fmt = cls.format_of(blob)
            if fmt == "plaintext":
                stats["plaintext"].append(log_id)
                continue
            if fmt in _KEYED_FORMATS and keyring.find(cls.key_id_of(blob)) is None:
                stats["unknown_key"].append(log_id)
                continue
            try:
                cls.decrypt_bytes(blob, keyring=keyring, context=thumbnail_context(log_id))
            except ValueError:
                stats["unreadable"].append(log_id)
                continue
            if fmt == "v1":
                stats["v1"].append(log_id)
            elif fmt == "v2":
                stats["unbound"].append(log_id)
            else:
                stats["current" if cls.key_id_of(blob) == keyring.primary.key_id else "previous"].append(log_id)
        return stats

    @classmethod
    def status(cls, keyring: Optional[PhotoKeyring] = None) -> Dict[str, Any]:
        """Every encrypted store, by key, with each item decrypted to prove it is readable ([H14] #206).

        ``unreadable`` counts items no configured key opens; ``outdated`` counts
        items a ``photos reencrypt`` would move to the current key.
        """
        keyring = keyring or cls.get_keyring()
        photo_stats = cls.scan(keyring)
        photo_unreadable: List[str] = []
        for bucket in ("current", "previous", "unbound", "v1"):
            for path in list(photo_stats[bucket]):
                try:
                    cls.read_image_file(path)
                except (OSError, ValueError):
                    photo_stats[bucket].remove(path)
                    photo_unreadable.append(path)
        photo_stats["unreadable"] = photo_unreadable
        stores = {
            "photos": {k: len(v) for k, v in photo_stats.items()},
            "thumbnails": {k: len(v) for k, v in cls._scan_thumbnails(keyring).items()},
            "embeddings": {k: len(v) for k, v in cls._scan_embeddings(keyring).items()},
        }
        unreadable = sum(s.get("unknown_key", 0) + s.get("unreadable", 0) for s in stores.values())
        outdated = sum(
            s.get("previous", 0) + s.get("unbound", 0) + s.get("v1", 0) + s.get("plaintext", 0)
            for s in stores.values()
        )
        return {
            "key_id": keyring.primary.key_id_hex,
            "source": keyring.source,
            "previous_key_ids": sorted(k.hex() for k in keyring.previous),
            "stores": stores,
            "unreadable": unreadable,
            "outdated": outdated,
        }

    @classmethod
    def _reencrypt_history_thumbnails(cls, keyring: PhotoKeyring, batch_size: int = 500):
        """Re-encrypt recognition-log thumbnails not under the primary key ([H7] #81).

        Returns (re-encrypted count, labels of rows that could not be decrypted).
        """
        from app.db import get_db

        db = get_db()
        reencrypted = 0
        failed: List[str] = []
        last_id = 0
        while True:
            rows = db.execute(
                "SELECT id, thumbnail_enc FROM recognition_logs "
                "WHERE id > ? AND thumbnail_enc IS NOT NULL ORDER BY id LIMIT ?",
                (last_id, batch_size),
            ).fetchall()
            if not rows:
                break
            for log_id, blob in rows:
                last_id = log_id
                blob = bytes(blob)
                if cls.is_current(blob, keyring):
                    continue
                context = thumbnail_context(log_id)
                try:
                    plaintext = cls.decrypt_bytes(blob, keyring=keyring, context=context, allow_plaintext=True)
                except ValueError as exc:
                    logger.warning("Could not re-encrypt history thumbnail %s: %s", log_id, exc)
                    failed.append(f"history thumbnail {log_id}")
                    continue
                db.execute(
                    "UPDATE recognition_logs SET thumbnail_enc = ? WHERE id = ?",
                    (cls.encrypt_bytes(plaintext, key=keyring.primary, context=context), log_id),
                )
                reencrypted += 1
            db.commit()
        return reencrypted, failed

    @classmethod
    def rotate_key(cls) -> Dict[str, Any]:
        """Generate a new file-based key and re-encrypt every photo with it.

        Stop the running app first: a server still holding the old key would keep
        writing photos with it.
        """
        keyring = cls.get_keyring()
        if keyring.source != "file" or not keyring.key_file:
            raise EncryptionKeyError(
                "The photo key comes from ENCRYPTION_KEY, so it cannot be rotated in place. "
                "Set ENCRYPTION_KEY_PREVIOUS to the current value and ENCRYPTION_KEY to a new one, "
                "restart, run `flask --app run photos reencrypt`, then remove ENCRYPTION_KEY_PREVIOUS."
            )
        key_dir = os.path.dirname(keyring.key_file)
        previous_file = os.path.join(key_dir, PREVIOUS_KEY_FILE_NAME)
        if os.path.exists(previous_file):
            raise EncryptionKeyError(
                f"An earlier rotation did not finish ({previous_file} exists). "
                "Run `flask --app run photos reencrypt` until it reports no failures, then rotate again."
            )

        # Rotating while something is already unreadable would bury the only key that
        # might still open it under a second generation ([H14] #206).
        preflight = cls.status(keyring)
        if preflight["unreadable"]:
            raise EncryptionKeyError(
                f"{preflight['unreadable']} encrypted item(s) cannot be decrypted with the configured keys, "
                "so the key was not rotated. Run `flask --app run keys status` and restore the missing key "
                "(ENCRYPTION_KEY_PREVIOUS) first."
            )

        old_raw = _read_key_file(keyring.key_file)
        _write_key_file_atomic(previous_file, old_raw, exclusive=False)
        _write_key_file_atomic(keyring.key_file, secrets.token_bytes(KEY_LENGTH), exclusive=False)

        new_keyring = build_keyring(current_app.config, current_app.static_folder)
        current_app.extensions[KEYRING_EXTENSION] = new_keyring
        result = cls.reencrypt_all(new_keyring)
        result["key_id"] = new_keyring.primary.key_id_hex
        return result
