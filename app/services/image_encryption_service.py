"""Face Photo Encryption at Rest (AES-256-GCM) ([E2] Issue #54, [H1] Issue #75).

Stored facial images are encrypted with AES-256-GCM. The photo key is
independent of the Flask session secret (``SECRET_KEY``) and survives restarts:

1. ``ENCRYPTION_KEY`` environment variable (any string), else
2. in production (``APP_ENV=production``) startup fails, else
3. a random key persisted once in ``DATA_DIR/.encryption_key``.

The AES key and an 8-byte key id are derived from that secret with HKDF-SHA256.

File formats:

* v2 ``AERGCM2\\0`` | key id (8) | nonce (12) | ciphertext + tag. Written by this version.
* v1 ``AERGCM1\\0`` | nonce (12) | ciphertext + tag. Legacy format whose key was
  ``SHA-256(prefix + ENCRYPTION_KEY or SECRET_KEY)``. Still readable when the old
  secret is available; ``flask --app run photos reencrypt`` upgrades it to v2.
"""
import base64
import binascii
import hashlib
import logging
import os
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import Flask, current_app

logger = logging.getLogger(__name__)

MAGIC_HEADER_V1 = b"AERGCM1\0"
MAGIC_HEADER_V2 = b"AERGCM2\0"
# Header written by the current format.
MAGIC_HEADER = MAGIC_HEADER_V2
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


# --------------------------------------------------------------------------- #
# Key derivation
# --------------------------------------------------------------------------- #
def _hkdf(secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=_HKDF_SALT, info=info).derive(secret)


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


def _load_or_create_key_file(path: str) -> bytes:
    if not os.path.exists(path):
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
        primary = PhotoKey.from_secret(_load_or_create_key_file(key_file))
        source = "file"
        active_key_file = key_file

    if os.path.exists(previous_file):
        old = PhotoKey.from_secret(_read_key_file(previous_file))
        previous[old.key_id] = old
    prev_env = (config.get("ENCRYPTION_KEY_PREVIOUS") or "").strip()
    if prev_env:
        old = PhotoKey.from_secret(prev_env.encode("utf-8"))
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
        """Return ``"v2"``, ``"v1"`` or ``"plaintext"`` for stored bytes."""
        if (
            data.startswith(MAGIC_HEADER_V2)
            and len(data) >= len(MAGIC_HEADER_V2) + KEY_ID_LENGTH + NONCE_LENGTH + TAG_LENGTH
        ):
            return "v2"
        if data.startswith(MAGIC_HEADER_V1) and len(data) >= len(MAGIC_HEADER_V1) + NONCE_LENGTH + TAG_LENGTH:
            return "v1"
        return "plaintext"

    @classmethod
    def is_encrypted(cls, data: bytes) -> bool:
        """Check if binary data carries a (v1 or v2) encryption header."""
        return cls.format_of(data) != "plaintext"

    @staticmethod
    def key_id_of(data: bytes) -> Optional[bytes]:
        """Key id of a v2 blob, else None."""
        if ImageEncryptionService.format_of(data) != "v2":
            return None
        start = len(MAGIC_HEADER_V2)
        return data[start : start + KEY_ID_LENGTH]

    @classmethod
    def encrypt_bytes(cls, plaintext: bytes, key: Optional[PhotoKey] = None) -> bytes:
        """Encrypt raw image bytes as v2 under ``key`` (default: the primary key)."""
        if not plaintext or cls.is_encrypted(plaintext):
            return plaintext
        photo_key = key or cls.get_keyring().primary
        aad = MAGIC_HEADER_V2 + photo_key.key_id
        nonce = os.urandom(NONCE_LENGTH)
        return aad + nonce + AESGCM(photo_key.key).encrypt(nonce, plaintext, aad)

    @classmethod
    def decrypt_bytes(
        cls,
        data: bytes,
        key: Optional[PhotoKey] = None,
        keyring: Optional[PhotoKeyring] = None,
    ) -> bytes:
        """Decrypt v1/v2 data, or return unencrypted bytes unchanged (backward-compatible)."""
        fmt = cls.format_of(data) if data else "plaintext"
        if fmt == "plaintext":
            return data

        if fmt == "v2":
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
            aad = data[: len(MAGIC_HEADER_V2) + KEY_ID_LENGTH]
            nonce = data[len(aad) : len(aad) + NONCE_LENGTH]
            try:
                return AESGCM(photo_key.key).decrypt(nonce, data[len(aad) + NONCE_LENGTH :], aad)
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

    @classmethod
    def read_image_file(cls, file_path: str) -> bytes:
        """Read an image file from disk and transparently decrypt it if encrypted."""
        with open(file_path, "rb") as f:
            raw = f.read()
        return cls.decrypt_bytes(raw)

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
        """Encrypt plaintext image bytes and write safely to file path."""
        cls._atomic_write(file_path, cls.encrypt_bytes(plaintext))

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
            "current": [], "previous": [], "unknown_key": [], "v1": [], "plaintext": [],
        }
        header_len = len(MAGIC_HEADER_V2) + KEY_ID_LENGTH + NONCE_LENGTH + TAG_LENGTH
        for path in cls._stored_files(upload_dir):
            with open(path, "rb") as f:
                head = f.read(header_len)
            fmt = cls.format_of(head)
            if fmt == "v2":
                kid = cls.key_id_of(head)
                if kid == keyring.primary.key_id:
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
        outdated = len(stats["v1"]) + len(stats["previous"]) + len(stats["plaintext"])
        if outdated:
            logger.warning(
                "%d stored photo(s) are not encrypted with the current key (v1: %d, previous key: %d, "
                "unencrypted: %d). Run `flask --app run photos reencrypt` to upgrade them.",
                outdated, len(stats["v1"]), len(stats["previous"]), len(stats["plaintext"]),
            )
        return {
            "ok": not unreadable,
            "unreadable": [os.path.basename(p) for p in unreadable],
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
        """Re-encrypt every stored photo that is not v2 under the primary key."""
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
                if cls.key_id_of(content) == keyring.primary.key_id:
                    already_current += 1
                    continue
                plaintext = cls.decrypt_bytes(content, keyring=keyring)
                cls._atomic_write(path, cls.encrypt_bytes(plaintext, key=keyring.primary))
                reencrypted += 1
            except (OSError, ValueError) as exc:
                logger.warning("Could not re-encrypt %s: %s", name, exc)
                failed.append(name)

        thumbs_reencrypted, thumbs_failed = cls._reencrypt_history_thumbnails(keyring)
        failed.extend(thumbs_failed)

        # A finished rotation no longer needs the previous key file.
        if not failed and keyring.source == "file" and keyring.key_file:
            previous_file = os.path.join(os.path.dirname(keyring.key_file), PREVIOUS_KEY_FILE_NAME)
            if os.path.exists(previous_file):
                os.remove(previous_file)
                live = current_app.extensions.get(KEYRING_EXTENSION)
                if live is not None:
                    live.previous.clear()

        return {
            "reencrypted": reencrypted,
            "already_current": already_current,
            "thumbnails_reencrypted": thumbs_reencrypted,
            "failed": failed,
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
                if cls.key_id_of(blob) == keyring.primary.key_id:
                    continue
                try:
                    plaintext = cls.decrypt_bytes(blob, keyring=keyring)
                except ValueError as exc:
                    logger.warning("Could not re-encrypt history thumbnail %s: %s", log_id, exc)
                    failed.append(f"history thumbnail {log_id}")
                    continue
                db.execute(
                    "UPDATE recognition_logs SET thumbnail_enc = ? WHERE id = ?",
                    (cls.encrypt_bytes(plaintext, key=keyring.primary), log_id),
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

        old_raw = _read_key_file(keyring.key_file)
        _write_key_file_atomic(previous_file, old_raw, exclusive=False)
        _write_key_file_atomic(keyring.key_file, secrets.token_bytes(KEY_LENGTH), exclusive=False)

        new_keyring = build_keyring(current_app.config, current_app.static_folder)
        current_app.extensions[KEYRING_EXTENSION] = new_keyring
        result = cls.reencrypt_all(new_keyring)
        result["key_id"] = new_keyring.primary.key_id_hex
        return result
