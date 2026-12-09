"""Service layer for Person profiles, facial images, and facial embeddings."""
import hashlib
import json
import logging
import mimetypes
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from flask import current_app

from app.db import get_db
from app.services.consent_service import ConsentService
from app.services.embedding_crypto import open_embedding, seal_embedding
from app.services.face_detector import ModelNotLoadedError, get_face_detector
from app.services.face_recognizer import get_face_recognizer
from app.services.image_encryption_service import ImageEncryptionService
from app.services import retention_service
from app.services.retention_service import RetentionService, to_storage_iso
from app.validators import ValidationError

log = logging.getLogger(__name__)

ERASE_REASON_DELETED = "deleted"
ERASE_REASON_CONSENT_WITHDRAWN = "consent_withdrawn"
ERASE_REASON_RETENTION = "retention_expired"
ERASE_REASONS = (ERASE_REASON_DELETED, ERASE_REASON_CONSENT_WITHDRAWN, ERASE_REASON_RETENTION)
_FINGERPRINT_LABEL = "aarvi-erasure-ledger:v1"


def erasure_fingerprint(person_id: Any, created_at: Any, consent_given_at: Any) -> str:
    """Identify an erased person record without storing personal data ([H15] #207).

    A plain hash of the row id and its creation and consent timestamps: no
    name, photo or template. Not keyed, so it still matches after a key rotation
    and on another instance restoring the same backup.
    """
    material = f"{_FINGERPRINT_LABEL}|{int(person_id)}|{created_at or ''}|{consent_given_at or ''}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _get_upload_dir() -> str:
    """Return the absolute path to the protected upload directory."""
    upload_dir = current_app.config.get("UPLOAD_DIR")
    if not upload_dir:
        upload_dir = os.path.join(current_app.config["DATA_DIR"], "faces")
    abs_dir = os.path.abspath(upload_dir)
    os.makedirs(abs_dir, exist_ok=True)
    return abs_dir


def _safe_remove_file(file_path: str) -> None:
    """Safely delete a file from disk, logging warnings if missing or error occurs."""
    if not file_path:
        return
    try:
        if os.path.isfile(file_path):
            os.remove(file_path)
            log.info("Safely removed file: %s", os.path.basename(file_path))
    except OSError as exc:
        log.warning("Could not delete file %s: %s", file_path, exc)


def _resolve_safe_file_path(filename: str) -> Optional[str]:
    """Verify that a filename resolves strictly within the protected upload directory."""
    if not filename:
        return None
    upload_dir = _get_upload_dir()
    base_name = os.path.basename(filename)
    full_path = os.path.abspath(os.path.join(upload_dir, base_name))
    
    # Path traversal protection check
    if not full_path.startswith(upload_dir + os.sep) and full_path != upload_dir:
        log.warning("Path traversal attempt detected with filename: %s", filename)
        return None
    return full_path


class PersonService:
    """Manages Person profiles, associated facial images, and facial embeddings."""

    @staticmethod
    def list_persons(search_query: Optional[str] = None) -> List[Dict[str, Any]]:
        """List registered persons with optional case-insensitive name filtering."""
        db = get_db()
        sql = """
            SELECT 
                p.id, 
                p.name, 
                COALESCE(p.is_guest, 0) AS is_guest,
                p.expires_at,
                p.consent_given_at,
                p.consent_version,
                p.created_at, 
                p.updated_at,
                (SELECT id FROM facial_images WHERE person_id = p.id ORDER BY id ASC LIMIT 1) AS image_id,
                (SELECT COUNT(*) FROM facial_images WHERE person_id = p.id) AS images_count,
                (SELECT COUNT(*) FROM face_embeddings WHERE person_id = p.id) AS embeddings_count
            FROM persons p
        """
        params: List[Any] = []

        if search_query and search_query.strip():
            sql += " WHERE LOWER(p.name) LIKE ? ORDER BY p.name COLLATE NOCASE ASC"
            params.append(f"%{search_query.strip().lower()}%")
        else:
            sql += " ORDER BY p.created_at DESC"

        rows = db.execute(sql, params).fetchall()
        result = []
        for row in rows:
            has_image = row["image_id"] is not None
            img_count = row["images_count"] or 0
            result.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "is_guest": bool(row["is_guest"]),
                    "expires_at": row["expires_at"],
                    "consent_given_at": row["consent_given_at"],
                    "consent_version": row["consent_version"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                    "has_image": has_image,
                    "image_url": f"/api/persons/{row['id']}/image" if has_image else None,
                    "images_count": img_count,
                    "has_multiple_photos": img_count > 1,
                    "has_embedding": row["embeddings_count"] > 0,
                    "embeddings_count": row["embeddings_count"] or 0,
                }
            )
        return result

    @staticmethod
    def get_person(person_id: int) -> Optional[Dict[str, Any]]:
        """Retrieve a person's profile, image metadata, and embedding status by ID."""
        db = get_db()
        row = db.execute(
            """
            SELECT 
                p.id, 
                p.name, 
                COALESCE(p.is_guest, 0) AS is_guest,
                p.expires_at,
                p.consent_given_at,
                p.consent_version,
                p.consent_policy_hash,
                p.client_ip_hash,
                p.created_at, 
                p.updated_at,
                (SELECT id FROM facial_images WHERE person_id = p.id ORDER BY id ASC LIMIT 1) AS image_id,
                (SELECT COUNT(*) FROM facial_images WHERE person_id = p.id) AS images_count,
                (SELECT COUNT(*) FROM face_embeddings WHERE person_id = p.id) AS embeddings_count
            FROM persons p
            WHERE p.id = ?
            """,
            (person_id,),
        ).fetchone()

        if not row:
            return None

        # Fetch all registered photos for this identity
        img_rows = db.execute(
            """
            SELECT id, file_path, created_at, metadata
            FROM facial_images
            WHERE person_id = ?
            ORDER BY id ASC
            """,
            (person_id,),
        ).fetchall()

        images_list = []
        primary_metadata = None
        for img in img_rows:
            meta = None
            if img["metadata"]:
                try:
                    meta = json.loads(img["metadata"])
                except (json.JSONDecodeError, TypeError):
                    meta = None
            if primary_metadata is None and meta is not None:
                primary_metadata = meta

            is_primary = len(images_list) == 0
            pose = (meta or {}).get("pose", "frontal" if is_primary else "unspecified")

            images_list.append(
                {
                    "id": img["id"],
                    "url": f"/api/persons/{person_id}/images/{img['id']}",
                    "created_at": img["created_at"],
                    "metadata": meta,
                    "pose": pose,
                    "is_primary": is_primary,
                }
            )

        has_image = len(images_list) > 0
        img_count = row["images_count"] or len(images_list)
        return {
            "id": row["id"],
            "name": row["name"],
            "is_guest": bool(row["is_guest"]),
            "expires_at": row["expires_at"],
            "consent_given_at": row["consent_given_at"],
            "consent_version": row["consent_version"],
            "consent_policy_hash": row["consent_policy_hash"],
            "client_ip_hash": row["client_ip_hash"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "has_image": has_image,
            "image_url": f"/api/persons/{row['id']}/image" if has_image else None,
            "image_metadata": primary_metadata,
            "images_count": img_count,
            "has_multiple_photos": img_count > 1,
            "images": images_list,
            "has_embedding": row["embeddings_count"] > 0,
            "embeddings_count": row["embeddings_count"] or 0,
        }

    @staticmethod
    def create_person(
        name: str,
        image_bytes: Optional[bytes] = None,
        extension: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        require_face: bool = True,
        photos: Optional[List[Tuple[bytes, str, Dict[str, Any]]]] = None,
        photo_list: Optional[List[Tuple[bytes, str, Dict[str, Any]]]] = None,
        is_guest: bool = False,
        expires_in_days: Optional[int] = None,
        expires_at: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a new person record, validate face presence, and store embeddings transactionally.
        Supports single photo or multi-photo registration (1 to 5 photos).
        """
        if photos is not None:
            photo_list = list(photos)
        elif photo_list is not None:
            photo_list = list(photo_list)
        elif image_bytes is not None:
            photo_list = [(image_bytes, extension or "jpg", metadata or {})]
        else:
            raise ValidationError("At least one facial photo is required for person registration.")

        if not photo_list:
            raise ValidationError("At least one facial photo is required for person registration.")

        if len(photo_list) > 5:
            raise ValidationError("Maximum 5 photos allowed per person enrollment.")

        # Validated before any photo is written: a malformed expiry is a 400, not a half-saved person.
        expires_at_val = RetentionService.calculate_expiration(
            is_guest=is_guest, expires_in_days=expires_in_days, expires_at=expires_at
        )

        detector = get_face_detector() if require_face else None
        recognizer = get_face_recognizer() if require_face else None
        upload_dir = _get_upload_dir()

        processed_photos = []
        written_files = []

        try:
            for idx, item in enumerate(photo_list):
                p_bytes, p_ext, p_meta = item
                p_meta_copy = dict(p_meta or {})

                if require_face:
                    nparr = np.frombuffer(p_bytes, np.uint8)
                    img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                    if img_bgr is None:
                        raise ValidationError(
                            f"Photo {idx + 1} could not be decoded as an image for face analysis."
                        )

                    try:
                        faces = detector.detect_faces(img_bgr) if detector else []
                    except ModelNotLoadedError as err:
                        log.warning("Face detector model not loaded: %s", err)
                        faces = []

                    if not faces:
                        raise ValidationError(
                            f"No face was detected in photo {idx + 1}. "
                            "Please provide a clear frontal portrait with a visible face."
                            if len(photo_list) > 1
                            else "No face was detected in the uploaded photo. Please provide a clear frontal portrait with a visible face."
                        )

                    if len(faces) > 1:
                        raise ValidationError(
                            f"Multiple faces ({len(faces)}) detected in photo {idx + 1}. "
                            "Please upload a portrait containing only one person."
                            if len(photo_list) > 1
                            else f"Multiple faces ({len(faces)}) detected. Please upload a portrait containing only one person."
                        )

                    face_detected = faces[0]
                    p_meta_copy["face_detected"] = {
                        "box": face_detected["box"],
                        "confidence": face_detected["confidence"],
                    }

                    try:
                        embedding = (
                            recognizer.extract_feature(img_bgr, face_detected["raw_face"])
                            if recognizer
                            else None
                        )
                        embedding_blob = embedding.tobytes() if embedding is not None else None
                    except ModelNotLoadedError as err:
                        log.warning("Face recognizer model not loaded: %s", err)
                        embedding_blob = None
                else:
                    embedding_blob = None

                safe_filename = f"{uuid.uuid4().hex}.{p_ext}"
                file_path = os.path.join(upload_dir, safe_filename)
                # Encrypt facial photo at rest with AES-256-GCM ([E2] Issue #54)
                ImageEncryptionService.write_encrypted_image(file_path, p_bytes)
                written_files.append(file_path)

                processed_photos.append(
                    {
                        "filename": safe_filename,
                        "metadata": p_meta_copy,
                        "embedding_blob": embedding_blob,
                    }
                )

            # Insert into database in a single transaction
            db = get_db()
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            consent_rec = ConsentService.build_consent_record(client_ip=client_ip)

            cursor = db.execute(
                """
                INSERT INTO persons 
                (name, is_guest, expires_at, consent_given_at, consent_version, consent_policy_hash, client_ip_hash, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    int(is_guest),
                    expires_at_val,
                    consent_rec["consent_given_at"],
                    consent_rec["consent_version"],
                    consent_rec["consent_policy_hash"],
                    consent_rec["client_ip_hash"],
                    now,
                    now,
                ),
            )
            person_id = cursor.lastrowid

            for photo in processed_photos:
                img_cursor = db.execute(
                    """
                    INSERT INTO facial_images (person_id, file_path, created_at, metadata)
                    VALUES (?, ?, ?, ?)
                    """,
                    (person_id, photo["filename"], now, json.dumps(photo["metadata"])),
                )
                img_id = img_cursor.lastrowid

                if photo["embedding_blob"] is not None:
                    model_sig = ""
                    try:
                        rec = get_face_recognizer()
                        if rec and hasattr(rec, "get_model_signature"):
                            model_sig = rec.get_model_signature()
                    except Exception:
                        pass
                    db.execute(
                        """
                        INSERT INTO face_embeddings 
                        (person_id, facial_image_id, embedding, model_name, model_version, model_signature, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            person_id,
                            img_id,
                            seal_embedding(photo["embedding_blob"], person_id, img_id),
                            "SFace",
                            "2021dec",
                            model_sig,
                            now,
                        ),
                    )

            db.commit()

        except Exception:
            db = get_db()
            db.rollback()
            for fp in written_files:
                _safe_remove_file(fp)
            log.exception("Failed to insert person with photos into database, rolled back.")
            raise

        person = PersonService.get_person(person_id)
        if not person:
            raise RuntimeError("Person was inserted but could not be retrieved.")
        return person

    @staticmethod
    def update_person_name(person_id: int, new_name: str) -> Optional[Dict[str, Any]]:
        """Update a person's name."""
        db = get_db()
        exists = db.execute("SELECT id FROM persons WHERE id = ?", (person_id,)).fetchone()
        if not exists:
            return None

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db.execute(
            "UPDATE persons SET name = ?, updated_at = ? WHERE id = ?",
            (new_name, now, person_id),
        )
        db.commit()
        return PersonService.get_person(person_id)

    @staticmethod
    def replace_person_image(
        person_id: int,
        image_bytes: bytes,
        extension: str,
        metadata: Dict[str, Any],
        require_face: bool = True,
        image_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Replace one of a person's facial images and its embedding transactionally.

        ``image_id`` picks the photo to replace; without it the person's first
        photo is replaced. Only that photo's embedding is replaced: the person's
        other photos stay matchable (#209). Returns None when the person, or the
        given ``image_id`` for this person, does not exist.
        """
        db = get_db()
        person_row = db.execute("SELECT id FROM persons WHERE id = ?", (person_id,)).fetchone()
        if not person_row:
            return None

        if image_id is not None:
            existing_img_row = db.execute(
                "SELECT id, file_path FROM facial_images WHERE person_id = ? AND id = ?",
                (person_id, image_id),
            ).fetchone()
            if not existing_img_row:
                return None
        else:
            existing_img_row = db.execute(
                "SELECT id, file_path FROM facial_images WHERE person_id = ? ORDER BY id LIMIT 1",
                (person_id,),
            ).fetchone()

        old_file_path = None
        if existing_img_row and existing_img_row["file_path"]:
            old_file_path = _resolve_safe_file_path(existing_img_row["file_path"])

        # 1. Face detection & feature extraction
        embedding_blob = None
        face_info = None

        if require_face:
            nparr = np.frombuffer(image_bytes, np.uint8)
            img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if img_bgr is None:
                raise ValidationError("Uploaded file could not be decoded as an image for face analysis.")

            try:
                detector = get_face_detector()
                faces = detector.detect_faces(img_bgr)
            except ModelNotLoadedError as err:
                log.warning("Face detector model not loaded: %s", err)
                faces = []

            if not faces:
                raise ValidationError(
                    "No face was detected in the replacement photo. "
                    "Please provide a clear frontal portrait with a visible face."
                )

            if len(faces) > 1:
                raise ValidationError(
                    f"Multiple faces ({len(faces)}) detected. "
                    "Please upload a portrait containing only one person."
                )

            face_detected = faces[0]
            face_info = {
                "box": face_detected["box"],
                "confidence": face_detected["confidence"],
            }

            try:
                recognizer = get_face_recognizer()
                embedding = recognizer.extract_feature(img_bgr, face_detected["raw_face"])
                embedding_blob = embedding.tobytes()
            except ModelNotLoadedError as err:
                log.warning("Face recognizer model not loaded: %s", err)
                embedding_blob = None

        upload_dir = _get_upload_dir()
        new_filename = f"{uuid.uuid4().hex}.{extension}"
        new_file_path = os.path.join(upload_dir, new_filename)

        # Encrypt replacement photo at rest with AES-256-GCM ([E2] Issue #54)
        ImageEncryptionService.write_encrypted_image(new_file_path, image_bytes)

        if face_info:
            metadata["face_detected"] = face_info

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            if existing_img_row:
                img_id = existing_img_row["id"]
                db.execute(
                    """
                    UPDATE facial_images 
                    SET file_path = ?, created_at = ?, metadata = ?
                    WHERE id = ?
                    """,
                    (new_filename, now, json.dumps(metadata), img_id),
                )
            else:
                cursor_img = db.execute(
                    """
                    INSERT INTO facial_images (person_id, file_path, created_at, metadata)
                    VALUES (?, ?, ?, ?)
                    """,
                    (person_id, new_filename, now, json.dumps(metadata)),
                )
                img_id = cursor_img.lastrowid

            # Replace only this photo's embedding; the other photos keep theirs (#209).
            # Legacy rows without a photo id cannot be attributed, so they go too,
            # as they did before.
            db.execute(
                "DELETE FROM face_embeddings WHERE person_id = ? "
                "AND (facial_image_id = ? OR facial_image_id IS NULL)",
                (person_id, img_id),
            )
            if embedding_blob is not None:
                model_sig = ""
                try:
                    rec = get_face_recognizer()
                    if rec and hasattr(rec, "get_model_signature"):
                        model_sig = rec.get_model_signature()
                except Exception:
                    pass
                db.execute(
                    """
                    INSERT INTO face_embeddings 
                    (person_id, facial_image_id, embedding, model_name, model_version, model_signature, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        person_id,
                        img_id,
                        seal_embedding(embedding_blob, person_id, img_id),
                        "SFace",
                        "2021dec",
                        model_sig,
                        now,
                    ),
                )

            db.execute("UPDATE persons SET updated_at = ? WHERE id = ?", (now, person_id))
            db.commit()
        except Exception:
            db.rollback()
            _safe_remove_file(new_file_path)
            log.exception("Failed to update facial image in database, rolled back.")
            raise

        if old_file_path:
            _safe_remove_file(old_file_path)

        return PersonService.get_person(person_id)

    @staticmethod
    def erase_person(person_id: int, reason: str = ERASE_REASON_DELETED) -> Optional[Dict[str, Any]]:
        """Erase every trace of a person's biometric data ([H15] #207). None if not found.

        The single erase path for delete, consent withdrawal and the retention
        purge. One transaction removes the person's history rows (their face
        thumbnails; the FK would only null them), the person (cascading to photos
        and embeddings) and records a tombstone without personal data, so a later
        backup restore cannot bring them back. The photo files are removed after
        the commit; the identity gallery is invalidated by its triggers.
        """
        if reason not in ERASE_REASONS:
            raise ValueError(f"Unknown erase reason: {reason}")
        db = get_db()
        person_row = db.execute(
            "SELECT id, created_at, consent_given_at FROM persons WHERE id = ?", (person_id,)
        ).fetchone()
        if not person_row:
            return None

        files_to_delete = []
        for img in db.execute("SELECT file_path FROM facial_images WHERE person_id = ?", (person_id,)).fetchall():
            path = _resolve_safe_file_path(img["file_path"])
            if path:
                files_to_delete.append(path)

        fingerprint = erasure_fingerprint(person_id, person_row["created_at"], person_row["consent_given_at"])
        erased_at = to_storage_iso(retention_service.utc_now())
        try:
            history = db.execute("DELETE FROM recognition_logs WHERE person_id = ?", (person_id,)).rowcount
            # Cascades to facial_images and face_embeddings.
            db.execute("DELETE FROM persons WHERE id = ?", (person_id,))
            db.execute(
                "INSERT OR IGNORE INTO erasure_ledger (person_fingerprint, erased_at, reason) VALUES (?, ?, ?)",
                (fingerprint, erased_at, reason),
            )
            db.commit()
        except Exception:
            db.rollback()
            log.exception("Failed to erase person with ID %s from database.", person_id)
            raise

        for path in files_to_delete:
            _safe_remove_file(path)

        return {
            "person_id": person_id,
            "fingerprint": fingerprint,
            "erased_at": erased_at,
            "reason": reason,
            "photos_deleted": len(files_to_delete),
            "history_deleted": max(history or 0, 0),
        }

    @staticmethod
    def delete_person(person_id: int) -> bool:
        """Delete a person completely (see ``erase_person``)."""
        return PersonService.erase_person(person_id, ERASE_REASON_DELETED) is not None

    @staticmethod
    def get_person_image_file(person_id: int) -> Optional[Tuple[str, str]]:
        """Return the absolute path and MIME type of a person's facial image."""
        db = get_db()
        img_row = db.execute(
            "SELECT file_path, metadata FROM facial_images WHERE person_id = ?",
            (person_id,),
        ).fetchone()

        if not img_row or not img_row["file_path"]:
            return None

        full_path = _resolve_safe_file_path(img_row["file_path"])
        if not full_path or not os.path.isfile(full_path):
            log.warning("Image file for person %s not found on disk: %s", person_id, full_path)
            return None

        mime_type, _ = mimetypes.guess_type(full_path)
        if not mime_type:
            ext = os.path.splitext(full_path)[1].lower()
            if ext in {".jpg", ".jpeg"}:
                mime_type = "image/jpeg"
            elif ext == ".png":
                mime_type = "image/png"
            elif ext == ".webp":
                mime_type = "image/webp"
            else:
                mime_type = "application/octet-stream"

        return full_path, mime_type

    @staticmethod
    def get_registered_identities_gallery(model_signature: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch matchable identities and their embeddings grouped by person,
        calculating the L2-normalized mean centroid for multi-photo matching.

        Only identities whose consent has not expired, and only embeddings made by
        the current model (``model_signature``), are matchable ([H8] #82). Expired
        profiles stay excluded until the retention purge deletes them; embeddings
        from another model stay excluded until they are re-indexed.
        """
        if model_signature is None:
            model_signature = get_face_recognizer().get_model_signature()
        now_iso = to_storage_iso(retention_service.utc_now())
        db = get_db()
        rows = db.execute(
            """
            SELECT fe.id, fe.person_id, p.name, fe.embedding, fe.facial_image_id, fe.model_name
            FROM face_embeddings fe
            JOIN persons p ON fe.person_id = p.id
            WHERE (p.expires_at IS NULL OR p.expires_at = '' OR p.expires_at > ?)
              AND fe.model_signature = ?
            ORDER BY fe.person_id ASC, fe.id ASC
            """,
            (now_iso, model_signature),
        ).fetchall()

        grouped: Dict[int, Dict[str, Any]] = {}
        for row in rows:
            pid = row["person_id"]
            try:
                # Decrypted once per gallery rebuild, never per frame ([H9] #145).
                emb = open_embedding(row["embedding"], pid, row["facial_image_id"])
            except ValueError as exc:
                # One unreadable row (wrong key, tampering) must not stop recognition for everyone.
                log.error("Skipping face embedding %s: %s", row["id"], exc)
                continue
            if pid not in grouped:
                grouped[pid] = {
                    "person_id": pid,
                    "name": row["name"],
                    "embeddings": [],
                }
            grouped[pid]["embeddings"].append(emb)

        results = []
        for pid, data in grouped.items():
            embs = data["embeddings"]
            if not embs:
                continue

            # Calculate L2-normalized mean centroid across all registered photos
            stacked = np.vstack(embs)
            mean_vec = np.mean(stacked, axis=0, keepdims=True)
            norm = np.linalg.norm(mean_vec)
            centroid = mean_vec / norm if norm > 1e-6 else mean_vec

            results.append(
                {
                    "person_id": pid,
                    "name": data["name"],
                    "embeddings": embs,
                    "centroid": centroid,
                    "photos_count": len(embs),
                }
            )
        return results

    @staticmethod
    def add_person_photo(
        person_id: int,
        image_bytes: bytes,
        extension: str,
        metadata: Dict[str, Any],
        require_face: bool = True,
    ) -> Dict[str, Any]:
        """Add an additional facial photo and embedding to an existing person profile."""
        db = get_db()
        person_row = db.execute("SELECT id FROM persons WHERE id = ?", (person_id,)).fetchone()
        if not person_row:
            raise ValidationError("Person not found.")

        # Check existing count
        count = db.execute(
            "SELECT COUNT(*) FROM facial_images WHERE person_id = ?", (person_id,)
        ).fetchone()[0]
        if count >= 10:
            raise ValidationError("Maximum photo limit reached (10 photos max per person).")

        detector = get_face_detector() if require_face else None
        recognizer = get_face_recognizer() if require_face else None
        meta_copy = dict(metadata or {})
        embedding_blob = None

        if require_face:
            nparr = np.frombuffer(image_bytes, np.uint8)
            img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if img_bgr is None:
                raise ValidationError(
                    "Uploaded file could not be decoded as an image for face analysis."
                )

            faces = detector.detect_faces(img_bgr) if detector else []
            if not faces:
                raise ValidationError(
                    "No face was detected in the uploaded photo. Please provide a clear portrait."
                )
            if len(faces) > 1:
                raise ValidationError(
                    f"Multiple faces ({len(faces)}) detected. Please upload a portrait containing one person."
                )

            face_detected = faces[0]
            meta_copy["face_detected"] = {
                "box": face_detected["box"],
                "confidence": face_detected["confidence"],
            }
            if recognizer:
                emb = recognizer.extract_feature(img_bgr, face_detected["raw_face"])
                embedding_blob = emb.tobytes()

        upload_dir = _get_upload_dir()
        safe_filename = f"{uuid.uuid4().hex}.{extension}"
        file_path = os.path.join(upload_dir, safe_filename)
        # Encrypt added photo at rest with AES-256-GCM ([E2] Issue #54)
        ImageEncryptionService.write_encrypted_image(file_path, image_bytes)

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            img_cursor = db.execute(
                """
                INSERT INTO facial_images (person_id, file_path, created_at, metadata)
                VALUES (?, ?, ?, ?)
                """,
                (person_id, safe_filename, now, json.dumps(meta_copy)),
            )
            img_id = img_cursor.lastrowid

            if embedding_blob is not None:
                model_sig = ""
                try:
                    rec = get_face_recognizer()
                    if rec and hasattr(rec, "get_model_signature"):
                        model_sig = rec.get_model_signature()
                except Exception:
                    pass
                db.execute(
                    """
                    INSERT INTO face_embeddings 
                    (person_id, facial_image_id, embedding, model_name, model_version, model_signature, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        person_id,
                        img_id,
                        seal_embedding(embedding_blob, person_id, img_id),
                        "SFace",
                        "2021dec",
                        model_sig,
                        now,
                    ),
                )

            db.execute("UPDATE persons SET updated_at = ? WHERE id = ?", (now, person_id))
            db.commit()
        except Exception:
            db.rollback()
            _safe_remove_file(file_path)
            raise

        person = PersonService.get_person(person_id)
        if not person:
            raise RuntimeError("Person was updated but could not be retrieved.")
        return person

    @staticmethod
    def get_person_images(person_id: int) -> List[Dict[str, Any]]:
        """List all facial images for a person."""
        db = get_db()
        rows = db.execute(
            """
            SELECT id, file_path, created_at, metadata
            FROM facial_images
            WHERE person_id = ?
            ORDER BY id ASC
            """,
            (person_id,),
        ).fetchall()
        result = []
        for r in rows:
            meta = None
            if r["metadata"]:
                try:
                    meta = json.loads(r["metadata"])
                except Exception:
                    meta = None
            is_primary = len(result) == 0
            pose = (meta or {}).get("pose", "frontal" if is_primary else "unspecified")
            result.append(
                {
                    "id": r["id"],
                    "person_id": person_id,
                    "url": f"/api/persons/{person_id}/images/{r['id']}",
                    "created_at": r["created_at"],
                    "metadata": meta,
                    "pose": pose,
                    "is_primary": is_primary,
                }
            )
        return result

    @staticmethod
    def get_person_image_by_id(person_id: int, image_id: int) -> Optional[Tuple[str, str]]:
        """Serve a specific facial image for a person."""
        db = get_db()
        row = db.execute(
            "SELECT file_path FROM facial_images WHERE person_id = ? AND id = ?",
            (person_id, image_id),
        ).fetchone()
        if not row or not row["file_path"]:
            return None

        full_path = _resolve_safe_file_path(row["file_path"])
        if not full_path or not os.path.isfile(full_path):
            return None

        mime_type, _ = mimetypes.guess_type(full_path)
        if not mime_type:
            mime_type = "image/jpeg"
        return full_path, mime_type

    @staticmethod
    def delete_person_image(person_id: int, image_id: int) -> bool:
        """Delete an individual facial image and its embedding, ensuring at least one remains."""
        db = get_db()
        rows = db.execute(
            "SELECT id, file_path FROM facial_images WHERE person_id = ? ORDER BY id ASC",
            (person_id,),
        ).fetchall()

        if len(rows) <= 1:
            raise ValidationError(
                "Cannot delete the only reference photo. A person must have at least one photo."
            )

        target = None
        for r in rows:
            if r["id"] == image_id:
                target = r
                break

        if not target:
            return False

        file_path = _resolve_safe_file_path(target["file_path"])
        db.execute("DELETE FROM face_embeddings WHERE facial_image_id = ?", (image_id,))
        db.execute("DELETE FROM facial_images WHERE id = ?", (image_id,))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db.execute("UPDATE persons SET updated_at = ? WHERE id = ?", (now, person_id))
        db.commit()

        if file_path:
            _safe_remove_file(file_path)
        return True
