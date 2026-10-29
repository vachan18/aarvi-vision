"""System Diagnostics & Model Telemetry service ([C10] Issue #35)."""
import os
import platform
import sys
from typing import Any, Dict

import cv2
from flask import current_app

from app.db import get_db
from app.services.face_detector import get_face_detector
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
            person_count = db.execute("SELECT COUNT(*) as cnt FROM persons").fetchone()["cnt"]
            image_count = db.execute("SELECT COUNT(*) as cnt FROM facial_images").fetchone()["cnt"]
            emb_count = db.execute("SELECT COUNT(*) as cnt FROM face_embeddings").fetchone()["cnt"]
            log_count = db.execute("SELECT COUNT(*) as cnt FROM recognition_logs").fetchone()["cnt"]

        # 2. Model runtimes
        detector = get_face_detector()
        recognizer = get_face_recognizer()
        classifier = get_expression_classifier()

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
                    "loaded": getattr(detector, "_detector", None) is not None if detector else False,
                    "target_resolution": "640x640 / dynamic",
                },
                "face_recognizer": {
                    "name": "SFace",
                    "type": "ONNX 128-D Feature Embedding",
                    "loaded": getattr(recognizer, "_recognizer", None) is not None if recognizer else False,
                    "metric": "Cosine Similarity (Cutoff >= 0.363)",
                },
                "expression_classifier": {
                    "name": "MobileFaceNet",
                    "type": "ONNX 7-Class Emotion Softmax",
                    "loaded": getattr(classifier, "_net", None) is not None if classifier else False,
                    "classes": ["neutral", "happy", "surprise", "sad", "angry", "disgust", "fearful"],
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
        }

    @classmethod
    def recompute_embeddings(cls) -> Dict[str, Any]:
        """Re-extract SFace embeddings for all enrolled reference photos."""
        from app.services.face_recognizer import get_face_recognizer
        from app.services.face_detector import get_face_detector
        import numpy as np

        db = get_db()
        detector = get_face_detector()
        recognizer = get_face_recognizer()

        rows = db.execute("SELECT id, person_id, file_path FROM facial_images").fetchall()
        recomputed = 0
        skipped = 0

        for r in rows:
            img_path = r["file_path"]
            if not os.path.isabs(img_path):
                img_path = os.path.join(current_app.config["UPLOAD_DIR"], os.path.basename(img_path))

            if not os.path.exists(img_path):
                skipped += 1
                continue

            img = cv2.imread(img_path)
            if img is None:
                skipped += 1
                continue

            faces = detector.detect_faces(img)
            if not faces:
                skipped += 1
                continue

            raw_face = faces[0]["raw_face"]
            embedding = recognizer.extract_feature(img, raw_face)
            embedding_bytes = embedding.astype(np.float32).tobytes()

            # Check if embedding exists
            existing = db.execute("SELECT id FROM face_embeddings WHERE image_id = ?", (r["id"],)).fetchone()
            if existing:
                db.execute(
                    "UPDATE face_embeddings SET embedding = ? WHERE id = ?",
                    (embedding_bytes, existing["id"]),
                )
            else:
                db.execute(
                    "INSERT INTO face_embeddings (person_id, image_id, embedding, model_name) VALUES (?, ?, ?, 'SFace')",
                    (r["person_id"], r["id"], embedding_bytes),
                )
            recomputed += 1

        db.commit()
        return {
            "status": "ok",
            "message": f"Successfully recomputed {recomputed} embeddings ({skipped} skipped).",
            "recomputed": recomputed,
            "skipped": skipped,
        }
