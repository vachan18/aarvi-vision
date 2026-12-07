"""Backup and restore service for database and enrolled facial images ([C4] Issue #29).

Integrity ([N1] #116): the manifest lists the SHA-256 of every file in the archive
and carries an HMAC-SHA256 over itself, keyed from the photo encryption key. Only
someone holding that key can produce a backup that imports without
``allow_unsigned``, so an edited database (added people, rolled-back session
epochs) is rejected. The archive is still not encrypted: see #145.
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
from typing import Any, Dict, Optional, Tuple

from flask import current_app

from app.db import SCHEMA_SQL, get_db, close_db
from app.services import identity_gallery
from app.services.image_encryption_service import ImageEncryptionService, PhotoKey
from app.services.migration_service import MigrationService
from app.services.recognition_log_service import run_thumbnail_migration
from app.validators import ValidationError

MANIFEST_FORMAT_VERSION = 2
MAC_ALGORITHM = "HMAC-SHA256"
_MAC_KEY_LABEL = b"aarvi-backup-manifest-mac:v1"


def _mac_key(photo_key: PhotoKey) -> bytes:
    """A key used only for backup MACs, derived from (never equal to) the photo key."""
    return hmac.new(photo_key.key, _MAC_KEY_LABEL, hashlib.sha256).digest()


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


class BackupService:
    """Manages exporting and safely importing database backups and facial assets."""

    @classmethod
    def export_backup(cls) -> Tuple[io.BytesIO, str]:
        """Generate a secure ZIP archive containing the SQLite database and enrolled images."""
        db_path = current_app.config["DATABASE_PATH"]
        upload_dir = current_app.config["UPLOAD_DIR"]

        if not os.path.exists(db_path):
            raise ValidationError("Database file does not exist to export.")

        zip_buffer = io.BytesIO()
        now_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        archive_name = f"aarvi_backup_{now_str}.zip"

        with zipfile.ZipFile(
            zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED
        ) as zf:
            # 1. Safely copy SQLite DB using SQLite backup API to ensure transaction consistency
            src_conn = sqlite3.connect(db_path)
            dest_conn = sqlite3.connect(":memory:")
            src_conn.backup(dest_conn)
            src_conn.close()

            db_data = dest_conn.serialize() if hasattr(dest_conn, "serialize") else None
            if db_data is None:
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
            else:
                dest_conn.close()

            sha256_hash = hashlib.sha256(db_data).hexdigest()
            zf.writestr("people.db", db_data)

            # 2. Add enrolled facial image files
            image_count = 0
            file_hashes: Dict[str, str] = {}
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
                        zf.writestr(arcname, file_bytes)
                        file_hashes[arcname] = hashlib.sha256(file_bytes).hexdigest()
                        image_count += 1

            # 3. Add manifest with metadata and checksum
            with get_db() as db:
                person_count = db.execute(
                    "SELECT COUNT(*) as cnt FROM persons"
                ).fetchone()["cnt"]

            keyring = ImageEncryptionService.get_keyring()
            manifest = {
                "format_version": MANIFEST_FORMAT_VERSION,
                # Stable backup-format identifier; kept across the AARVI rename.
                "app": "ai-person-recognition",
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "db_sha256": sha256_hash,
                "people_db_sha256": sha256_hash,
                "person_count": person_count,
                "persons_count": person_count,
                "image_count": image_count,
                # Identifies (never reveals) the photo key; the key itself is not exported ([H1] #75).
                "photo_key_id": keyring.primary.key_id_hex,
                "files": file_hashes,
            }
            manifest = sign_manifest(manifest, keyring.primary)
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))

        zip_buffer.seek(0)
        return zip_buffer, archive_name

    @classmethod
    def import_backup(
        cls, zip_file_bytes: bytes, mode: str = "restore", allow_unsigned: bool = False
    ) -> Dict[str, Any]:
        """Replace the database and photos with a backup ZIP archive.

        A signed backup must verify (manifest MAC plus every file hash). An
        unsigned backup from before #116 is accepted only with ``allow_unsigned``.
        ``mode`` is accepted for API compatibility; the only mode is a full restore.
        """
        if not zip_file_bytes:
            raise ValidationError("Backup archive is empty.")

        try:
            zf = zipfile.ZipFile(io.BytesIO(zip_file_bytes))
        except zipfile.BadZipFile:
            raise ValidationError(
                "Invalid ZIP archive. Please upload a valid backup file."
            )

        with zf:
            _check_archive_size(zf)
            namelist = zf.namelist()
            if "manifest.json" not in namelist:
                raise ValidationError(
                    "Corrupt backup: missing 'manifest.json' metadata."
                )
            if "people.db" not in namelist:
                raise ValidationError("Corrupt backup: missing 'people.db' database.")

            # Validate manifest and checksum
            try:
                manifest_data = json.loads(zf.read("manifest.json").decode("utf-8"))
            except Exception:
                raise ValidationError("Failed to parse backup manifest metadata.")
            if not isinstance(manifest_data, dict):
                raise ValidationError("Failed to parse backup manifest metadata.")

            signed = "mac" in manifest_data
            if signed:
                verify_manifest(manifest_data)
            elif not allow_unsigned:
                raise ValidationError(
                    "This backup is not signed (made before backup signing was added). "
                    "Export a new backup, or import it with allow_unsigned=true if you trust the file."
                )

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

                # Replace database atomically
                os.makedirs(os.path.dirname(live_db_path), exist_ok=True)
                shutil.copy2(temp_db_path, live_db_path)

                # A backup from an older version may lack newer columns or still hold
                # plaintext history thumbnails: upgrade and encrypt it now ([H7] #81).
                with sqlite3.connect(live_db_path) as live_conn:
                    live_conn.executescript(SCHEMA_SQL)
                    MigrationService.run_migrations(live_conn)
                    _keep_newest_auth_epochs(live_conn, live_epochs)
                live_conn.close()
                run_thumbnail_migration(current_app._get_current_object(), live_db_path)
                # The restored DB carries its own gallery token; drop the snapshot anyway ([I2] #85).
                identity_gallery.invalidate()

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

                result = {
                    "status": "ok",
                    "message": "Database and reference photos restored successfully.",
                    "persons_restored": restored_person_count,
                    "images_restored": extracted_images,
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
