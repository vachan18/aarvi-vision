"""Shared helpers for the biometric-data hardening tests (#145, #205, #206, #207)."""
import base64
import secrets
from datetime import datetime, timezone

import cv2
import numpy as np

from app import create_app
from app.config import TestingConfig
from app.db import get_db
from app.services.embedding_crypto import seal_embedding
from app.services.person_service import PersonService

SIGNATURE = "test-model-signature"


def make_app(data_dir, **overrides):
    """Build an app on ``data_dir``; each call simulates a fresh process start."""
    attrs = {
        "DATA_DIR": str(data_dir),
        "DATABASE_PATH": str(data_dir / "test.db"),
        "UPLOAD_DIR": str(data_dir / "faces"),
        "SECRET_KEY": secrets.token_hex(32),
    }
    attrs.update(overrides)
    return create_app(type("Cfg", (TestingConfig,), attrs))


def jpeg(shade: int = 120) -> bytes:
    img = np.full((64, 64, 3), shade, dtype=np.uint8)
    cv2.circle(img, (32, 32), 20, (210, 210, 210), -1)
    ok, encoded = cv2.imencode(".jpg", img)
    assert ok
    return encoded.tobytes()


def data_url(image: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")


def vector(seed: int) -> np.ndarray:
    vec = np.random.default_rng(seed).standard_normal(128).astype(np.float32)
    return vec / np.linalg.norm(vec)


def enroll(name: str, seed: int, plaintext: bool = False):
    """Enrol ``name`` with one photo and one embedding (call inside an app context).

    ``plaintext`` stores the embedding the way versions before #145 did.
    Returns (person_id, facial_image_id, vector).
    """
    person = PersonService.create_person(name=name, photos=[(jpeg(seed % 200), "jpg", {})], require_face=False)
    pid = person["id"]
    image_id = PersonService.get_person_images(pid)[0]["id"]
    vec = vector(seed)
    blob = vec.tobytes() if plaintext else seal_embedding(vec, pid, image_id)
    db = get_db()
    db.execute(
        "INSERT INTO face_embeddings (person_id, facial_image_id, embedding, model_name, model_version, "
        "model_signature, created_at) VALUES (?, ?, ?, 'SFace', '2021dec', ?, ?)",
        (pid, image_id, blob, SIGNATURE, datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    db.commit()
    return pid, image_id, vec


def gallery_centroids():
    """{person_id: centroid} of the matchable gallery for the test signature."""
    return {
        entry["person_id"]: entry["centroid"]
        for entry in PersonService.get_registered_identities_gallery(model_signature=SIGNATURE)
    }
