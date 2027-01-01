"""Backup and restore service for database and enrolled facial images ([C4] Issue #29).

Integrity ([N1] #116): the manifest lists the SHA-256 of every file in the archive
and carries an HMAC-SHA256 over itself, keyed from the photo encryption key. Only
someone holding that key can produce a backup that imports without
``allow_unsigned``, so an edited database (added people, rolled-back session
epochs) is rejected.

Confidentiality ([H13] #205): since format 3 the database and photos travel as
``payload.enc``, an AES-256-GCM encryption of the inner ZIP under a subkey of
the same photo key, bound to the signed manifest. The manifest holds no
personal data. Formats 1 and 2 (plaintext database) still import.

Erasure ([H15] #207): a restore re-erases everyone in the live erasure ledger,
so an older backup cannot bring back a person who was deleted or withdrew consent.
An instance with no ledger of its own (a fresh one after a disaster) can be given
a signed ledger export from the old one ([I6] #211).

Restore is staged ([I6] #211): the backup is verified, upgraded, re-encrypted
and re-erased in a private directory under DATA_DIR first. Only then are the
photos swapped in (directory rename) and the database copied over with SQLite's
online backup API, so a failure at any earlier step leaves the live data as it
was, and live photos the backup does not have are removed with the old directory.
"""

import hashlib
import hmac
import io
import json
import os
import shutil
import sqlite3
import threading
import uuid
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from flask import current_app

from app.db import SCHEMA_SQL, close_db, connect, get_db
from app.secure_files import secure_remove
from app.services import identity_gallery
from app.services.embedding_crypto import run_embedding_migration
from app.services.image_encryption_service import (
    ImageEncryptionService,
    PhotoKey,
    UnknownKeyError,
    derive_subkey,
    seal,
    unseal,
)
from app.services.migration_service import MigrationService
from app.services.recognition_log_service import run_thumbnail_migration
from app.validators import ValidationError

MANIFEST_FORMAT_VERSION = 3
MAC_ALGORITHM = "HMAC-SHA256"
_MAC_KEY_LABEL = b"aarvi-backup-manifest-mac:v1"
PAYLOAD_NAME = "payload.enc"
BACKUP_MAGIC = b"AERBAK1\0"
_ARCHIVE_LABEL = b"aarvi-backup-archive:v1"
LEDGER_KIND = "aarvi-erasure-ledger"
LEDGER_FORMAT_VERSION = 1
# One restore at a time per process: two would race on the staged swap.
_RESTORE_LOCK = threading.Lock()

LedgerEntry = Tuple[str, str, str]


def _mac_key(photo_key: PhotoKey) -> bytes:
    """A key used only for backup MACs, derived from (never equal to) the photo key."""
    return derive_subkey(photo_key, _MAC_KEY_LABEL)


def _canonical_manifest(manifest: Dict[str, Any]) -> bytes:
    unsigned = {k: v for k, v in manifest.items() if k != "mac"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_manifest(manifest: Dict[str, Any], photo_key: PhotoKey) -> Dict[str, Any]:
    value = hmac.new(_mac_key(photo_key), _canonical_manifest(manifest), hashlib.sha256).hexdigest()
    return {**manifest, "mac": {"alg": MAC_ALGORITHM, "key_id": photo_key.key_id_hex, "value": value}}


def verify_manifest(manifest: Dict[str, Any], what: str = "backup") -> None:
    """Raise ValidationError unless the manifest MAC verifies with a configured key.

    ``what`` names the signed file in the error ("backup" or "erasure ledger").
    """
    mac = manifest.get("mac")
    if not isinstance(mac, dict) or mac.get("alg") != MAC_ALGORITHM:
        raise ValidationError(f"{what.capitalize()} signature is missing or uses an unknown algorithm.")
    try:
        key_id = bytes.fromhex(str(mac.get("key_id", "")))
    except ValueError:
        key_id = b""
    photo_key = ImageEncryptionService.get_keyring().find(key_id)
    if photo_key is None:
        raise ValidationError(
            f"This {what} was signed with a different encryption key (id {mac.get('key_id') or 'unknown'}). "
            "Set ENCRYPTION_KEY_PREVIOUS to that instance's key, restart, and import again."
        )
    expected = hmac.new(_mac_key(photo_key), _canonical_manifest(manifest), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(mac.get("value", ""))):
        raise ValidationError(f"{what.capitalize()} signature is invalid. The file may be corrupt or tampered with.")


def _decrypt_payload(ciphertext: bytes, manifest: Dict[str, Any]) -> bytes:
    """The inner ZIP of a format-3 backup; the manifest is the AAD, so neither can be swapped."""
    try:
        return unseal(ciphertext, BACKUP_MAGIC, _ARCHIVE_LABEL, _canonical_manifest(manifest))
    except UnknownKeyError as exc:
        raise ValidationError(
            f"This backup was encrypted with a different encryption key (id {exc.key_id.hex()}). "
            "Set ENCRYPTION_KEY_PREVIOUS to that instance's key, restart, and import again."
        ) from exc
    except ValueError as exc:
        raise ValidationError(
            "Backup could not be decrypted. The file may be corrupt or tampered with."
        ) from exc


def _check_archive_size(zf: zipfile.ZipFile) -> None:
    """Reject archives that would expand past the configured limits (zip bombs)."""
    infos = zf.infolist()
    max_entries = int(current_app.config.get("BACKUP_MAX_ENTRIES", 20000))
    max_bytes = int(current_app.config.get("BACKUP_MAX_UNCOMPRESSED_BYTES", 512 * 1024 * 1024))
    if len(infos) > max_entries:
        raise ValidationError(f"Backup archive has too many files (limit {max_entries}).")
    if sum(info.file_size for info in infos) > max_bytes:
        raise ValidationError(
            f"Backup archive expands to more than {max_bytes // (1024 * 1024)} MB (BACKUP_MAX_UNCOMPRESSED_BYTES)."
        )


def _read_auth_epochs(db_path: str) -> Dict[str, int]:
    """Session epochs of the live database, so a restore cannot roll back a revocation."""
    if not os.path.exists(db_path):
        return {}
    conn = connect(db_path)
    try:
        rows = conn.execute("SELECT scope, epoch FROM auth_state").fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {str(scope): int(epoch) for scope, epoch in rows}


def _keep_newest_auth_epochs(conn: sqlite3.Connection, epochs: Dict[str, int]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    for scope, epoch in epochs.items():
        conn.execute(
            """
            INSERT INTO auth_state (scope, epoch, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(scope) DO UPDATE SET epoch = MAX(epoch, excluded.epoch), updated_at = excluded.updated_at
            """,
            (scope, epoch, now),
        )
    conn.commit()


def _read_erasure_ledger(db_path: str) -> List[LedgerEntry]:
    """Erasure tombstones of the live database, carried into the restored one."""
    if not os.path.exists(db_path):
        return []
    conn = connect(db_path)
    try:
        return [
            (str(fp), str(at), str(reason))
            for fp, at, reason in conn.execute(
                "SELECT person_fingerprint, erased_at, reason FROM erasure_ledger"
            ).fetchall()
        ]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def count_persons(db_path: str) -> int:
    if not os.path.exists(db_path):
        return 0
    conn = connect(db_path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0])
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def _reapply_erasures(db_path: str, ledger: List[LedgerEntry], faces_dir: str) -> int:
    """Merge ``ledger`` into the (staged) database and erase anyone it names.

    Returns how many restored people were erased again. Their history rows,
    photos and embeddings go with them, and their photo files in ``faces_dir``
    are overwritten and removed.
    """
    from app.services.person_service import erasure_fingerprint

    conn = connect(db_path)
    try:
        conn.executemany(
            "INSERT OR IGNORE INTO erasure_ledger (person_fingerprint, erased_at, reason) VALUES (?, ?, ?)",
            ledger,
        )
        erased = {row[0] for row in conn.execute("SELECT person_fingerprint FROM erasure_ledger")}
        targets = [
            pid
            for pid, created_at, consent_at in conn.execute(
                "SELECT id, created_at, consent_given_at FROM persons"
            ).fetchall()
            if erasure_fingerprint(pid, created_at, consent_at) in erased
        ]
        files: List[str] = []
        for pid in targets:
            for (file_path,) in conn.execute("SELECT file_path FROM facial_images WHERE person_id = ?", (pid,)):
                name = os.path.basename(str(file_path or ""))
                if name and not name.startswith("."):
                    files.append(os.path.join(faces_dir, name))
            conn.execute("DELETE FROM recognition_logs WHERE person_id = ?", (pid,))
            conn.execute("DELETE FROM persons WHERE id = ?", (pid,))
        conn.commit()
    finally:
        conn.close()
    for path in files:
        secure_remove(path)
    return len(targets)


def _snapshot_database(db_path: str) -> bytes:
    """A transaction-consistent copy of the SQLite database, as bytes."""
    src_conn = connect(db_path)
    dest_conn = sqlite3.connect(":memory:")
    src_conn.backup(dest_conn)
    src_conn.close()

    db_data = dest_conn.serialize() if hasattr(dest_conn, "serialize") else None
    if db_data is not None:
        dest_conn.close()
        return db_data
    # Fallback for Python versions without serialize(): a private file under DATA_DIR,
    # never the shared system temp directory ([I6] #211).
    stage = _private_dir(_data_dir())
    try:
        temp_tf_name = os.path.join(stage, "snapshot.db")
        temp_dest = sqlite3.connect(temp_tf_name)
        dest_conn.backup(temp_dest)
        temp_dest.close()
        dest_conn.close()
        with open(temp_tf_name, "rb") as f:
            return f.read()
    finally:
        _remove_private_dir(stage)


def _data_dir() -> str:
    return current_app.config.get("DATA_DIR") or os.path.dirname(os.path.abspath(current_app.config["DATABASE_PATH"]))


def _private_dir(parent: str, prefix: str = ".restore-") -> str:
    """A directory only this process's user can read, for decrypted restore data."""
    os.makedirs(parent, exist_ok=True)
    path = os.path.join(parent, f"{prefix}{uuid.uuid4().hex}")
    os.mkdir(path, 0o700)
    return path


def _remove_private_dir(path: str) -> None:
    """Overwrite every file (a decrypted database, photos) and remove the directory."""
    if not path or not os.path.isdir(path):
        return
    for root, _dirs, files in os.walk(path):
        for name in files:
            secure_remove(os.path.join(root, name))
    shutil.rmtree(path, ignore_errors=True)


@contextmanager
def private_stage():
    """A private directory under DATA_DIR, overwritten and removed afterwards."""
    stage = _private_dir(_data_dir())
    try:
        yield stage
    finally:
        _remove_private_dir(stage)


# ---- Erasure ledger export ([I6] #211) ------------------------------------------


def export_ledger() -> bytes:
    """The live erasure ledger as signed JSON (fingerprints only, no personal data)."""
    keyring = ImageEncryptionService.get_keyring()
    entries = _read_erasure_ledger(current_app.config["DATABASE_PATH"])
    document = {
        "kind": LEDGER_KIND,
        "format_version": LEDGER_FORMAT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "entries": [list(entry) for entry in entries],
    }
    return json.dumps(sign_manifest(document, keyring.primary), indent=2).encode("utf-8")


def parse_ledger(raw: bytes) -> List[LedgerEntry]:
    """Verify a ledger export and return its entries. Raises ValidationError."""
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValidationError("The erasure ledger file is not valid JSON.")
    if not isinstance(document, dict) or document.get("kind") != LEDGER_KIND:
        raise ValidationError("This file is not an AARVI erasure ledger export.")
    verify_manifest(document, what="erasure ledger")
    entries = document.get("entries")
    if not isinstance(entries, list):
        raise ValidationError("The erasure ledger has no entries list.")
    result: List[LedgerEntry] = []
    for entry in entries:
        if not (isinstance(entry, list) and len(entry) == 3 and all(isinstance(x, str) for x in entry)):
            raise ValidationError("The erasure ledger has a malformed entry.")
        result.append((entry[0], entry[1], entry[2]))
    return result


def import_ledger(raw: bytes) -> Dict[str, int]:
    """Merge a verified ledger export into the live ledger and erase anyone it names."""
    from app.services.person_service import PersonService, erasure_fingerprint

    entries = parse_ledger(raw)
    db = get_db()
    before = db.execute("SELECT COUNT(*) FROM erasure_ledger").fetchone()[0]
    db.executemany(
        "INSERT OR IGNORE INTO erasure_ledger (person_fingerprint, erased_at, reason) VALUES (?, ?, ?)",
        entries,
    )
    db.commit()
    erased = {row[0] for row in db.execute("SELECT person_fingerprint FROM erasure_ledger")}
    targets = [
        row["id"]
        for row in db.execute("SELECT id, created_at, consent_given_at FROM persons").fetchall()
        if erasure_fingerprint(row["id"], row["created_at"], row["consent_given_at"]) in erased
    ]
    for pid in targets:
        PersonService.erase_person(pid)
    identity_gallery.invalidate()
    after = db.execute("SELECT COUNT(*) FROM erasure_ledger").fetchone()[0]
    return {"entries_added": after - before, "re_erased": len(targets)}


class BackupService:
    """Manages exporting and safely importing database backups and facial assets."""

    @classmethod
    def export_backup(cls) -> Tuple[io.BytesIO, str]:
        """Generate an encrypted, signed ZIP archive of the SQLite database and enrolled images."""
        db_path = current_app.config["DATABASE_PATH"]
        upload_dir = current_app.config["UPLOAD_DIR"]

        if not os.path.exists(db_path):
            raise ValidationError("Database file does not exist to export.")

        now_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        archive_name = f"aarvi_backup_{now_str}.zip"

        # 1. Inner archive: the database and the (already encrypted) photo files.
        db_data = _snapshot_database(db_path)
        sha256_hash = hashlib.sha256(db_data).hexdigest()
        inner_buffer = io.BytesIO()
        image_count = 0
        file_hashes: Dict[str, str] = {}
        with zipfile.ZipFile(inner_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as inner:
            inner.writestr("people.db", db_data)
            # Stored photos only: never half-written ".tmp" files or stray dotfiles ([I6] #211).
            for full_path in ImageEncryptionService._stored_files(upload_dir):
                with open(full_path, "rb") as f:
                    file_bytes = f.read()
                arcname = f"faces/{os.path.basename(full_path)}"
                inner.writestr(arcname, file_bytes)
                file_hashes[arcname] = hashlib.sha256(file_bytes).hexdigest()
                image_count += 1

        with get_db() as db:
            person_count = db.execute("SELECT COUNT(*) as cnt FROM persons").fetchone()["cnt"]

        # 2. Signed manifest (no personal data) and the encrypted payload bound to it.
        keyring = ImageEncryptionService.get_keyring()
        manifest = {
            "format_version": MANIFEST_FORMAT_VERSION,
            # Stable backup-format identifier; kept across the AARVI rename.
            "app": "ai-person-recognition",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "encrypted": True,
            "payload": PAYLOAD_NAME,
            "db_sha256": sha256_hash,
            "people_db_sha256": sha256_hash,
            "person_count": person_count,
            "persons_count": person_count,
            "image_count": image_count,
            # Identifies (never reveals) the photo key; the key itself is not exported ([H1] #75).
            "photo_key_id": keyring.primary.key_id_hex,
            "files": file_hashes,
        }
        payload = seal(
            inner_buffer.getvalue(), BACKUP_MAGIC, _ARCHIVE_LABEL, _canonical_manifest(manifest),
            key=keyring.primary,
        )
        manifest = sign_manifest(manifest, keyring.primary)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            zf.writestr(PAYLOAD_NAME, payload)

        zip_buffer.seek(0)
        return zip_buffer, archive_name

    @classmethod
    def _open_archive(
        cls, outer: zipfile.ZipFile, allow_unsigned: bool
    ) -> Tuple[zipfile.ZipFile, Dict[str, Any], bool]:
        """Verify the manifest and return (archive holding people.db and faces/, manifest, signed)."""
        _check_archive_size(outer)
        namelist = outer.namelist()
        if "manifest.json" not in namelist:
            raise ValidationError("Corrupt backup: missing 'manifest.json' metadata.")
        try:
            manifest_data = json.loads(outer.read("manifest.json").decode("utf-8"))
        except Exception:
            raise ValidationError("Failed to parse backup manifest metadata.")
        if not isinstance(manifest_data, dict):
            raise ValidationError("Failed to parse backup manifest metadata.")

        signed = "mac" in manifest_data
        encrypted = PAYLOAD_NAME in namelist or bool(manifest_data.get("encrypted"))
        if signed:
            verify_manifest(manifest_data)
        elif encrypted:
            raise ValidationError("Backup signature is missing. The file may be corrupt or tampered with.")
        elif not allow_unsigned:
            raise ValidationError(
                "This backup is not signed (made before backup signing was added). "
                "Export a new backup, or import it with allow_unsigned=true if you trust the file."
            )

        if not encrypted:
            return outer, manifest_data, signed
        if PAYLOAD_NAME not in namelist:
            raise ValidationError(f"Corrupt backup: missing '{PAYLOAD_NAME}'.")
        inner_bytes = _decrypt_payload(outer.read(PAYLOAD_NAME), manifest_data)
        try:
            inner = zipfile.ZipFile(io.BytesIO(inner_bytes))
        except zipfile.BadZipFile:
            raise ValidationError("Backup payload is not a valid archive.")
        _check_archive_size(inner)
        return inner, manifest_data, signed

    @classmethod
    def import_backup(
        cls,
        zip_file_bytes: bytes,
        mode: str = "restore",
        allow_unsigned: bool = False,
        ledger_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        """Replace the database and photos with a backup ZIP archive.

        A signed backup must verify (manifest MAC plus every file hash); an
        encrypted one must also decrypt. An unsigned backup from before #116 is
        accepted only with ``allow_unsigned``, and never in production ([I6] #211).
        ``ledger_bytes`` is an optional signed erasure-ledger export from the
        instance the backup came from. ``mode`` is accepted for API compatibility;
        the only mode is a full restore.
        """
        if not zip_file_bytes:
            raise ValidationError("Backup archive is empty.")
        if allow_unsigned and _is_production():
            raise ValidationError(
                "Unsigned backups cannot be imported in production: their contents cannot be verified."
            )
        extra_ledger = parse_ledger(ledger_bytes) if ledger_bytes else []

        try:
            outer = zipfile.ZipFile(io.BytesIO(zip_file_bytes))
        except zipfile.BadZipFile:
            raise ValidationError(
                "Invalid ZIP archive. Please upload a valid backup file."
            )

        if not _RESTORE_LOCK.acquire(blocking=False):
            raise ValidationError("Another restore is already running. Try again when it has finished.")
        try:
            with outer:
                zf, manifest_data, signed = cls._open_archive(outer, allow_unsigned)
                with zf:
                    return cls._restore(zf, manifest_data, signed, extra_ledger)
        finally:
            _RESTORE_LOCK.release()

    @classmethod
    def restore_verified(cls, archive_path: str, manifest: Dict[str, Any]) -> Dict[str, Any]:
        """Restore an archive of ``people.db`` and ``faces/`` whose manifest signature was verified."""
        with _RESTORE_LOCK, zipfile.ZipFile(archive_path) as zf:
            return cls._restore(zf, manifest, True, [])

    @staticmethod
    def _verify_members(zf: zipfile.ZipFile, manifest_data: Dict[str, Any], signed: bool) -> bytes:
        """Check the database and every photo against the manifest; return the database bytes."""
        namelist = zf.namelist()
        if "people.db" not in namelist:
            raise ValidationError("Corrupt backup: missing 'people.db' database.")

        expected_hash = manifest_data.get("db_sha256")
        db_bytes = zf.read("people.db")
        actual_hash = hashlib.sha256(db_bytes).hexdigest()
        if (signed and not expected_hash) or (expected_hash and actual_hash != expected_hash):
            raise ValidationError(
                "Database integrity checksum mismatch. The backup file may be corrupt or tampered with."
            )
        if signed:
            file_hashes = manifest_data.get("files")
            if not isinstance(file_hashes, dict):
                raise ValidationError("Backup manifest does not list its files.")
            face_members = {m for m in namelist if m.startswith("faces/") and not m.endswith("/")}
            if face_members != set(file_hashes):
                raise ValidationError("Backup photos do not match the signed manifest.")
            for member in sorted(face_members):
                if hashlib.sha256(zf.read(member)).hexdigest() != file_hashes[member]:
                    raise ValidationError(
                        "Backup photo checksum mismatch. The backup file may be corrupt or tampered with."
                    )
        return db_bytes

    @staticmethod
    def _check_database(db_path: str) -> int:
        """SQLite integrity and core tables of the staged database; returns its person count."""
        conn = connect(db_path)
        try:
            integrity_check = conn.execute("PRAGMA integrity_check").fetchone()
            if not integrity_check or integrity_check[0].lower() != "ok":
                raise ValidationError("Database integrity check failed. SQLite file is corrupt.")
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            required_tables = {"persons", "facial_images", "face_embeddings"}
            if not required_tables.issubset(tables):
                raise ValidationError(f"Backup is missing core tables: {required_tables - tables}")
            return int(conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0])
        except sqlite3.DatabaseError as exc:
            raise ValidationError("Database integrity check failed. SQLite file is corrupt.") from exc
        finally:
            conn.close()

    @staticmethod
    def _extract_faces(zf: zipfile.ZipFile, faces_dir: str) -> int:
        """Write the backup's photos into ``faces_dir`` (flat names only: no zip slip)."""
        count = 0
        for member in zf.namelist():
            if not member.startswith("faces/") or member.endswith("/"):
                continue
            name = member[len("faces/"):]
            if not name or "/" in name or "\\" in name or name in (".", "..") or name.startswith("."):
                continue
            with open(os.path.join(faces_dir, name), "wb") as out_f:
                out_f.write(zf.read(member))
            count += 1
        return count

    @staticmethod
    def _encrypt_plaintext_photos(faces_dir: str) -> int:
        """Photos from very old backups were stored unencrypted: encrypt them before going live."""
        count = 0
        for path in ImageEncryptionService._stored_files(faces_dir):
            with open(path, "rb") as f:
                data = f.read()
            if data and ImageEncryptionService.format_of(data) == "plaintext":
                ImageEncryptionService.write_encrypted_image(path, data)
                count += 1
        return count

    @classmethod
    def _restore(
        cls,
        zf: zipfile.ZipFile,
        manifest_data: Dict[str, Any],
        signed: bool,
        extra_ledger: List[LedgerEntry],
    ) -> Dict[str, Any]:
        db_bytes = cls._verify_members(zf, manifest_data, signed)

        live_db_path = current_app.config["DATABASE_PATH"]
        live_upload_dir = os.path.abspath(current_app.config["UPLOAD_DIR"])
        upload_parent = os.path.dirname(live_upload_dir)
        app = current_app._get_current_object()

        # Everything decrypted lives in private staging directories until the swap.
        # The photo stage sits next to UPLOAD_DIR so the swap is a same-filesystem rename.
        stage = _private_dir(_data_dir())
        staged_faces = _private_dir(upload_parent, prefix=".faces-restore-")
        retired_faces = None
        try:
            staged_db = os.path.join(stage, "people.db")
            with open(staged_db, "wb") as f:
                f.write(db_bytes)
            restored_person_count = cls._check_database(staged_db)
            extracted_images = cls._extract_faces(zf, staged_faces)

            # Revoked sessions stay revoked: keep the newer epoch of live and backup.
            live_epochs = _read_auth_epochs(live_db_path)
            # Erased people stay erased ([H15] #207), including erasures recorded in a
            # ledger export from the instance the backup came from ([I6] #211).
            live_ledger = _read_erasure_ledger(live_db_path)
            fresh_instance = not live_ledger and count_persons(live_db_path) == 0

            # A backup from an older version may lack newer columns or still hold
            # plaintext history thumbnails, embeddings or photos: upgrade and encrypt
            # it in the stage ([H7] #81, [H9] #145, [I6] #211).
            conn = connect(staged_db)
            try:
                conn.executescript(SCHEMA_SQL)
                MigrationService.run_migrations(conn)
                _keep_newest_auth_epochs(conn, live_epochs)
            finally:
                conn.close()
            run_thumbnail_migration(app, staged_db)
            run_embedding_migration(app, staged_db)
            cls._encrypt_plaintext_photos(staged_faces)
            re_erased = _reapply_erasures(staged_db, live_ledger + extra_ledger, staged_faces)

            # Swap. Photos first (a reversible rename), then the database through
            # SQLite's online backup, which is one transaction for every reader.
            close_db()
            if os.path.isdir(live_upload_dir):
                retired_faces = os.path.join(upload_parent, f".faces-retired-{uuid.uuid4().hex}")
                os.rename(live_upload_dir, retired_faces)
            os.rename(staged_faces, live_upload_dir)
            staged_faces = None
            try:
                os.makedirs(os.path.dirname(os.path.abspath(live_db_path)), exist_ok=True)
                source = connect(staged_db)
                try:
                    target = connect(live_db_path)
                    try:
                        source.backup(target)
                    finally:
                        target.close()
                finally:
                    source.close()
            except Exception:
                # Put the old photos back so they still match the untouched database.
                failed_faces = os.path.join(upload_parent, f".faces-failed-{uuid.uuid4().hex}")
                os.rename(live_upload_dir, failed_faces)
                if retired_faces:
                    os.rename(retired_faces, live_upload_dir)
                    retired_faces = None
                _remove_private_dir(failed_faces)
                raise
            # The restored DB carries its own gallery token; drop the snapshot anyway ([I2] #85).
            identity_gallery.invalidate()
        finally:
            _remove_private_dir(stage)
            if staged_faces:
                _remove_private_dir(staged_faces)
        # Live photos the backup does not have (people enrolled after it) go with the
        # old directory, overwritten first.
        if retired_faces:
            _remove_private_dir(retired_faces)

        result = {
            "status": "ok",
            "message": "Database and reference photos restored successfully.",
            "persons_restored": restored_person_count - re_erased,
            "images_restored": extracted_images,
            "re_erased": re_erased,
            "exported_at": manifest_data.get("exported_at"),
        }
        warnings = []
        if fresh_instance and not extra_ledger:
            warnings.append(
                "This instance had no erasure record of its own, so only erasures recorded in the "
                "backup itself were applied. If people were erased after this backup was made, "
                "import the old instance's erasure ledger (`flask --app run ledger import`)."
            )
        status = ImageEncryptionService.status()
        if status["unreadable"]:
            warnings.append(
                f"{status['unreadable']} restored item(s) (photos, history thumbnails or face data) "
                f"were encrypted with a different key (backup key id "
                f"{manifest_data.get('photo_key_id') or 'unknown'}). Configure the source instance's "
                "ENCRYPTION_KEY (or ENCRYPTION_KEY_PREVIOUS) to read them."
            )
        if warnings:
            result["warning"] = " ".join(warnings)
        return result


def _is_production() -> bool:
    return str(current_app.config.get("APP_ENV", "development")).strip().lower() == "production"
