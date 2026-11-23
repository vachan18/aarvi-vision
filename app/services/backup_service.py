"""Backup and restore service for database and enrolled facial images ([C4] Issue #29)."""

import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, Tuple

from flask import current_app

from app.db import SCHEMA_SQL, get_db, close_db
from app.services.image_encryption_service import ImageEncryptionService
from app.services.migration_service import MigrationService
from app.services.recognition_log_service import run_thumbnail_migration
from app.validators import ValidationError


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
            if os.path.exists(upload_dir):
                for root, _, files in os.walk(upload_dir):
                    for file in files:
                        full_path = os.path.join(root, file)
                        rel_path = os.path.relpath(full_path, upload_dir)
                        # Avoid path traversal characters
                        clean_rel_path = rel_path.replace("\\", "/").lstrip("/")
                        zf.write(full_path, arcname=f"faces/{clean_rel_path}")
                        image_count += 1

            # 3. Add manifest with metadata and checksum
            with get_db() as db:
                person_count = db.execute(
                    "SELECT COUNT(*) as cnt FROM persons"
                ).fetchone()["cnt"]

            manifest = {
                "format_version": 1,
                # Stable backup-format identifier; kept across the AARVI rename.
                "app": "ai-person-recognition",
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "db_sha256": sha256_hash,
                "people_db_sha256": sha256_hash,
                "person_count": person_count,
                "persons_count": person_count,
                "image_count": image_count,
                # Identifies (never reveals) the photo key; the key itself is not exported ([H1] #75).
                "photo_key_id": ImageEncryptionService.get_keyring().primary.key_id_hex,
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))

        zip_buffer.seek(0)
        return zip_buffer, archive_name

    @classmethod
    def import_backup(
        cls, zip_file_bytes: bytes, mode: str = "restore"
    ) -> Dict[str, Any]:
        """Safely restore or merge profiles from an uploaded backup ZIP archive."""
        if not zip_file_bytes:
            raise ValidationError("Backup archive is empty.")

        try:
            zf = zipfile.ZipFile(io.BytesIO(zip_file_bytes))
        except zipfile.BadZipFile:
            raise ValidationError(
                "Invalid ZIP archive. Please upload a valid backup file."
            )

        with zf:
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

            expected_hash = manifest_data.get("db_sha256")
            db_bytes = zf.read("people.db")
            actual_hash = hashlib.sha256(db_bytes).hexdigest()
            if expected_hash and actual_hash != expected_hash:
                raise ValidationError(
                    "Database integrity checksum mismatch. The backup file may be corrupt or tampered with."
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

                # Replace database atomically
                os.makedirs(os.path.dirname(live_db_path), exist_ok=True)
                shutil.copy2(temp_db_path, live_db_path)

                # A backup from an older version may lack newer columns or still hold
                # plaintext history thumbnails: upgrade and encrypt it now ([H7] #81).
                with sqlite3.connect(live_db_path) as live_conn:
                    live_conn.executescript(SCHEMA_SQL)
                    MigrationService.run_migrations(live_conn)
                live_conn.close()
                run_thumbnail_migration(current_app._get_current_object(), live_db_path)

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
