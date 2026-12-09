"""System Diagnostics & Model Telemetry service ([C10] Issue #35)."""

from datetime import datetime, timezone
import os
import platform
from typing import Any, Dict

import cv2
from flask import current_app

from app.db import get_db
from app.services.face_detector import get_face_detector, largest_face
from app.services.face_recognizer import get_face_recognizer
from app.services.expressions import get_expression_classifier


class DiagnosticsService:
    """Provides system diagnostics, model runtime health, database telemetry, and maintenance tasks."""

    @classmethod
    def get_system_diagnostics(cls) -> Dict[str, Any]:
        """Aggregate system environment, model status, database metrics, and memory."""
        db_path = current_app.config["DATABASE_PATH"]
        upload_dir = current_app.config["UPLOAD_DIR"]

        # 1. Database metrics
        db_size_bytes = os.path.getsize(db_path) if os.path.exists(db_path) else 0
        uploads_size_bytes = 0
        uploads_file_count = 0
        if os.path.exists(upload_dir):
            for root, _, files in os.walk(upload_dir):
                for f in files:
                    fp = os.path.join(root, f)
                    uploads_size_bytes += os.path.getsize(fp)
                    uploads_file_count += 1

        with get_db() as db:
            person_count = db.execute("SELECT COUNT(*) as cnt FROM persons").fetchone()[
                "cnt"
            ]
            image_count = db.execute(
                "SELECT COUNT(*) as cnt FROM facial_images"
            ).fetchone()["cnt"]
            emb_count = db.execute(
                "SELECT COUNT(*) as cnt FROM face_embeddings"
            ).fetchone()["cnt"]
            log_count = db.execute(
                "SELECT COUNT(*) as cnt FROM recognition_logs"
            ).fetchone()["cnt"]

        # 2. Model runtimes
        detector = get_face_detector()
        recognizer = get_face_recognizer()
        classifier = get_expression_classifier()

        active_sig = (
            recognizer.get_model_signature()
            if recognizer and hasattr(recognizer, "get_model_signature")
            else ""
        )
        legacy_count = 0
        if active_sig:
            try:
                with get_db() as db:
                    legacy_row = db.execute(
                        "SELECT COUNT(*) as cnt FROM face_embeddings WHERE model_signature != ? OR model_signature IS NULL OR model_signature = ''",
                        (active_sig,),
                    ).fetchone()
                    if legacy_row:
                        legacy_count = legacy_row["cnt"]
            except Exception:
                pass

        # 3. Process memory estimation
        memory_mb = 0.0
        try:
            import psutil

            process = psutil.Process(os.getpid())
            memory_mb = round(process.memory_info().rss / (1024 * 1024), 2)
        except Exception:
            memory_mb = -1.0

        return {
            "status": "ok",
            "memory": {
                "process_mb": memory_mb,
                "rss_mb": memory_mb,
            },
            "environment": {
                "python": platform.python_version(),
                "opencv": cv2.__version__,
                "os": f"{platform.system()} {platform.release()}",
                "architecture": platform.machine(),
                "process_memory_mb": memory_mb,
            },
            "models": {
                "face_detector": {
                    "name": "YuNet",
                    "type": "ONNX Face Detection",
                    "loaded": getattr(detector, "_detector", None) is not None
                    if detector
                    else False,
                    "target_resolution": "640x640 / dynamic",
                },
                "face_recognizer": {
                    "name": "SFace",
                    "type": "ONNX 128-D Feature Embedding",
                    "loaded": getattr(recognizer, "_recognizer", None) is not None
                    if recognizer
                    else False,
                    "metric": "Cosine Similarity (Cutoff >= 0.363)",
                    "model_signature": active_sig,
                    "legacy_embeddings_count": legacy_count,
                    "needs_reindexing": legacy_count > 0,
                },
                "expression_classifier": {
                    "name": "MobileFaceNet",
                    "type": "ONNX 7-Class Emotion Softmax",
                    "loaded": getattr(classifier, "_net", None) is not None
                    if classifier
                    else False,
                    "classes": [
                        "neutral",
                        "happy",
                        "surprise",
                        "sad",
                        "angry",
                        "disgust",
                        "fearful",
                    ],
                },
            },
            "database": {
                "path": os.path.basename(db_path),
                "size_bytes": db_size_bytes,
                "persons_count": person_count,
                "images_count": image_count,
                "embeddings_count": emb_count,
                "logs_count": log_count,
                "upload_assets": {
                    "file_count": uploads_file_count,
                    "size_bytes": uploads_size_bytes,
                },
            },
            "request_queue": (
                cls._get_request_queue_telemetry()
            ),
            "retention": cls._get_retention_status(),
        }

    @classmethod
    def _get_retention_status(cls) -> Dict[str, Any]:
        """Scheduler state and pending retention work ([H8] Issue #82)."""
        from app.services.retention_service import RetentionService
        from app.services.scheduler_service import (
            EXTENSION_KEY,
            get_last_run_at,
            purge_interval_seconds,
        )

        app = current_app._get_current_object()
        scheduler = app.extensions.get(EXTENSION_KEY)
        status: Dict[str, Any] = {
            "scheduler_enabled": bool(app.config.get("RETENTION_SCHEDULER_ENABLED", True)),
            "scheduler_running_in_this_process": bool(scheduler and scheduler.is_running),
            "interval_seconds": purge_interval_seconds(app),
            "history_retention_days": int(app.config.get("DATA_RETENTION_DAYS", 0) or 0),
            "last_purge_at": None,
            "expired_pending_count": None,
        }
        try:
            status["last_purge_at"] = get_last_run_at(get_db())
            status["expired_pending_count"] = len(RetentionService.get_expired_candidates())
        except Exception:
            current_app.logger.exception("Could not read retention status.")
        return status

    @classmethod
    def _get_request_queue_telemetry(cls) -> Dict[str, Any]:
        try:
            from app.services.frame_queue import get_frame_queue
            return get_frame_queue().get_telemetry()
        except Exception:
            return {}

    @classmethod
    def recompute_embeddings(cls) -> Dict[str, Any]:
        """Re-extract SFace embeddings for all enrolled reference photos."""
        from app.services.face_recognizer import get_face_recognizer
        from app.services.face_detector import get_face_detector
        import numpy as np

        db = get_db()
        detector = get_face_detector()
        recognizer = get_face_recognizer()

        rows = db.execute(
            "SELECT id, person_id, file_path FROM facial_images"
        ).fetchall()
        recomputed = 0
        skipped = 0

        for r in rows:
            img_path = r["file_path"]
            if not os.path.isabs(img_path):
                img_path = os.path.join(
                    current_app.config["UPLOAD_DIR"], os.path.basename(img_path)
                )

            if not os.path.exists(img_path):
                skipped += 1
                continue

            from app.services.image_encryption_service import ImageEncryptionService
            try:
                raw_data = ImageEncryptionService.read_image_file(img_path)
                nparr = np.frombuffer(raw_data, np.uint8)
                img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            except Exception:
                img = None

            if img is None:
                skipped += 1
                continue

            faces = detector.detect_faces(img)
            if not faces:
                skipped += 1
                continue

            raw_face = largest_face(faces)["raw_face"]
            embedding = recognizer.extract_feature(img, raw_face)
            from app.services.embedding_crypto import seal_embedding

            # Encrypted at rest and bound to this row ([H9] #145).
            embedding_bytes = seal_embedding(embedding, r["person_id"], r["id"])

            # Check if embedding exists for this facial image
            existing = db.execute(
                "SELECT id FROM face_embeddings WHERE facial_image_id = ?", (r["id"],)
            ).fetchone()
            sig = (
                recognizer.get_model_signature()
                if hasattr(recognizer, "get_model_signature")
                else "sface-2021dec-default"
            )
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            if existing:
                db.execute(
                    "UPDATE face_embeddings SET embedding = ?, model_signature = ?, created_at = ? WHERE id = ?",
                    (embedding_bytes, sig, now, existing["id"]),
                )
            else:
                db.execute(
                    "INSERT INTO face_embeddings (person_id, facial_image_id, embedding, model_name, model_version, model_signature, created_at) VALUES (?, ?, ?, 'SFace', '2021dec', ?, ?)",
                    (r["person_id"], r["id"], embedding_bytes, sig, now),
                )
            recomputed += 1

        db.commit()
        return {
            "status": "ok",
            "message": f"Successfully recomputed {recomputed} embeddings ({skipped} skipped).",
            "recomputed": recomputed,
            "skipped": skipped,
        }

    get_system_telemetry = get_system_diagnostics
    reindex_embeddings = recompute_embeddings
