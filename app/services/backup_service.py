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
"""

import hashlib
import hmac
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from flask import current_app

from app.db import SCHEMA_SQL, get_db, close_db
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


def _mac_key(photo_key: PhotoKey) -> bytes:
    """A key used only for backup MACs, derived from (never equal to) the photo key."""
    return derive_subkey(photo_key, _MAC_KEY_LABEL)


def _canonical_manifest(manifest: Dict[str, Any]) -> bytes:
    unsigned = {k: v for k, v in manifest.items() if k != "mac"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_manifest(manifest: Dict[str, Any], photo_key: PhotoKey) -> Dict[str, Any]:
    value = hmac.new(_mac_key(photo_key), _canonical_manifest(manifest), hashlib.sha256).hexdigest()
    return {**manifest, "mac": {"alg": MAC_ALGORITHM, "key_id": photo_key.key_id_hex, "value": value}}


def verify_manifest(manifest: Dict[str, Any]) -> None:
    """Raise ValidationError unless the manifest MAC verifies with a configured key."""
    mac = manifest.get("mac")
    if not isinstance(mac, dict) or mac.get("alg") != MAC_ALGORITHM:
        raise ValidationError("Backup signature is missing or uses an unknown algorithm.")
    try:
        key_id = bytes.fromhex(str(mac.get("key_id", "")))
    except ValueError:
        key_id = b""
    photo_key = ImageEncryptionService.get_keyring().find(key_id)
    if photo_key is None:
        raise ValidationError(
            f"This backup was signed with a different encryption key (id {mac.get('key_id') or 'unknown'}). "
            "Set ENCRYPTION_KEY_PREVIOUS to that instance's key, restart, and import again."
        )
    expected = hmac.new(_mac_key(photo_key), _canonical_manifest(manifest), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(mac.get("value", ""))):
        raise ValidationError("Backup signature is invalid. The file may be corrupt or tampered with.")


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
    conn = sqlite3.connect(db_path)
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


def _read_erasure_ledger(db_path: str) -> List[Tuple[str, str, str]]:
    """Erasure tombstones of the live database, carried into the restored one."""
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(db_path)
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


def _reapply_erasures(db_path: str, ledger: List[Tuple[str, str, str]]) -> int:
    """Merge the live ledger into the restored database and erase anyone it names.

    Returns how many restored people were erased again. Their history rows,
    photos and embeddings go with them, and their restored photo files are removed.
    """
    from app.services.person_service import _resolve_safe_file_path, _safe_remove_file, erasure_fingerprint

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA secure_delete = ON;")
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
                path = _resolve_safe_file_path(file_path)
                if path:
                    files.append(path)
            conn.execute("DELETE FROM recognition_logs WHERE person_id = ?", (pid,))
            conn.execute("DELETE FROM persons WHERE id = ?", (pid,))
        conn.commit()
    finally:
        conn.close()
    for path in files:
        _safe_remove_file(path)
    return len(targets)


def _snapshot_database(db_path: str) -> bytes:
    """A transaction-consistent copy of the SQLite database, as bytes."""
    src_conn = sqlite3.connect(db_path)
    dest_conn = sqlite3.connect(":memory:")
    src_conn.backup(dest_conn)
    src_conn.close()

    db_data = dest_conn.serialize() if hasattr(dest_conn, "serialize") else None
    if db_data is not None:
        dest_conn.close()
        return db_data
    # Fallback for Python versions without serialize()
    with tempfile.NamedTemporaryFile(delete=False) as tf:
        temp_tf_name = tf.name
    temp_dest = sqlite3.connect(temp_tf_name)
    dest_conn.backup(temp_dest)
    temp_dest.close()
    dest_conn.close()
    with open(temp_tf_name, "rb") as f:
        db_data = f.read()
    try:
        os.remove(temp_tf_name)
    except OSError:
        pass
    return db_data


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
            if os.path.exists(upload_dir):
                for root, _, files in os.walk(upload_dir):
                    for file in files:
                        full_path = os.path.join(root, file)
                        rel_path = os.path.relpath(full_path, upload_dir)
                        # Avoid path traversal characters
                        clean_rel_path = rel_path.replace("\\", "/").lstrip("/")
                        with open(full_path, "rb") as f:
                            file_bytes = f.read()
                        arcname = f"faces/{clean_rel_path}"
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
        cls, zip_file_bytes: bytes, mode: str = "restore", allow_unsigned: bool = False
    ) -> Dict[str, Any]:
        """Replace the database and photos with a backup ZIP archive.

        A signed backup must verify (manifest MAC plus every file hash); an
        encrypted one must also decrypt. An unsigned backup from before #116 is
        accepted only with ``allow_unsigned``. ``mode`` is accepted for API
        compatibility; the only mode is a full restore.
        """
        if not zip_file_bytes:
            raise ValidationError("Backup archive is empty.")

        try:
            outer = zipfile.ZipFile(io.BytesIO(zip_file_bytes))
        except zipfile.BadZipFile:
            raise ValidationError(
                "Invalid ZIP archive. Please upload a valid backup file."
            )

        with outer:
            zf, manifest_data, signed = cls._open_archive(outer, allow_unsigned)
            with zf:
                return cls._restore(zf, manifest_data, signed)

    @classmethod
    def _restore(cls, zf: zipfile.ZipFile, manifest_data: Dict[str, Any], signed: bool) -> Dict[str, Any]:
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
        file_hashes: Optional[Dict[str, str]] = manifest_data.get("files") if signed else None
        if signed:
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

        # Validate SQLite integrity before applying
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            temp_db_path = tf.name
            tf.write(db_bytes)

        try:
            test_conn = sqlite3.connect(temp_db_path)
            integrity_check = test_conn.execute("PRAGMA integrity_check").fetchone()
            if not integrity_check or integrity_check[0].lower() != "ok":
                test_conn.close()
                raise ValidationError(
                    "Database integrity check failed. SQLite file is corrupt."
                )

            # Ensure expected tables exist
            tables = {
                row[0]
                for row in test_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            required_tables = {"persons", "facial_images", "face_embeddings"}
            if not required_tables.issubset(tables):
                test_conn.close()
                raise ValidationError(
                    f"Backup is missing core tables: {required_tables - tables}"
                )

            restored_person_count = test_conn.execute(
                "SELECT COUNT(*) as cnt FROM persons"
            ).fetchone()[0]
            test_conn.close()

            # Safely extract and replace
            live_db_path = current_app.config["DATABASE_PATH"]
            live_upload_dir = current_app.config["UPLOAD_DIR"]

            # Close active DB connection if any
            close_db()

            # Revoked sessions stay revoked: keep the newer epoch of live and backup.
            live_epochs = _read_auth_epochs(live_db_path)
            # Erased people stay erased ([H15] #207).
            live_ledger = _read_erasure_ledger(live_db_path)

            # Replace database atomically
            os.makedirs(os.path.dirname(live_db_path), exist_ok=True)
            shutil.copy2(temp_db_path, live_db_path)

            # A backup from an older version may lack newer columns or still hold
            # plaintext history thumbnails or embeddings: upgrade and encrypt it now
            # ([H7] #81, [H9] #145).
            with sqlite3.connect(live_db_path) as live_conn:
                live_conn.executescript(SCHEMA_SQL)
                MigrationService.run_migrations(live_conn)
                _keep_newest_auth_epochs(live_conn, live_epochs)
            live_conn.close()
            app = current_app._get_current_object()
            run_thumbnail_migration(app, live_db_path)
            run_embedding_migration(app, live_db_path)

            # Extract faces cleanly
            os.makedirs(live_upload_dir, exist_ok=True)
            real_live_upload_dir = os.path.realpath(live_upload_dir)
            extracted_images = 0
            for member in namelist:
                if member.startswith("faces/") and not member.endswith("/"):
                    # Security check against zip slips
                    clean_name = os.path.normpath(member)
                    if (
                        ".." in clean_name
                        or clean_name.startswith("/")
                        or clean_name.startswith("\\")
                    ):
                        continue
                    rel_face_name = clean_name.replace("faces/", "").replace(
                        "faces\\", ""
                    )
                    dest_file_path = os.path.abspath(os.path.join(live_upload_dir, rel_face_name))
                    # Strictly verify dest_file_path stays within real_live_upload_dir
                    if not os.path.realpath(dest_file_path).startswith(real_live_upload_dir + os.sep) and os.path.realpath(dest_file_path) != real_live_upload_dir:
                        continue

                    os.makedirs(os.path.dirname(dest_file_path), exist_ok=True)
                    with open(dest_file_path, "wb") as out_f:
                        out_f.write(zf.read(member))
                    extracted_images += 1

            # After the photos are on disk, so a re-erased person's files go too.
            re_erased = _reapply_erasures(live_db_path, live_ledger)
            # The restored DB carries its own gallery token; drop the snapshot anyway ([I2] #85).
            identity_gallery.invalidate()

            result = {
                "status": "ok",
                "message": "Database and reference photos restored successfully.",
                "persons_restored": restored_person_count - re_erased,
                "images_restored": extracted_images,
                "re_erased": re_erased,
                "exported_at": manifest_data.get("exported_at"),
            }
            unreadable = ImageEncryptionService.scan()["unknown_key"]
            if unreadable:
                result["warning"] = (
                    f"{len(unreadable)} restored photo(s) were encrypted with a different key "
                    f"(id {manifest_data.get('photo_key_id') or 'unknown'}). Configure the source "
                    "instance's ENCRYPTION_KEY (or ENCRYPTION_KEY_PREVIOUS) to read them."
                )
            return result
        finally:
            if os.path.exists(temp_db_path):
                try:
                    os.remove(temp_db_path)
                except OSError:
                    pass
