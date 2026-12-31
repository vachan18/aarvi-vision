import base64
import io
import time

import cv2

from app.db import get_db
from app.services.face_recognizer import get_face_recognizer
from app.services.liveness_service import FrameLivenessResult, LivenessModelNotLoadedError


def _register_person(client, image_bytes):
    response = client.post(
        "/api/persons",
        data={
            "name": "Ada Lovelace",
            "consent": "true",
            "image": (io.BytesIO(image_bytes), "ada.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    return response.get_json()["person"]["id"]


def test_registered_person_photo_never_returns_a_name_or_creates_history(
    client, app, sample_face_bytes
):
    person_id = _register_person(client, sample_face_bytes)
    encoded = base64.b64encode(sample_face_bytes).decode("ascii")

    response = client.post(
        "/api/recognize",
        json={"image": f"data:image/jpeg;base64,{encoded}"},
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["liveness"]["status"] == "required"
    assert result["faces_count"] == 0
    assert result["faces"] == []
    with app.app_context():
        assert get_db().execute(
            "SELECT COUNT(*) FROM recognition_logs WHERE person_id = ?", (person_id,)
        ).fetchone()[0] == 0


def test_repeated_still_frames_cannot_complete_a_live_challenge(
    client, sample_face_bytes
):
    stream_id = "photo-replay-test-01"
    encoded = f"data:image/jpeg;base64,{base64.b64encode(sample_face_bytes).decode('ascii')}"
    challenge_response = client.post(
        "/api/liveness/challenge",
        json={"stream_id": stream_id},
    )
    assert challenge_response.status_code == 200
    challenge = challenge_response.get_json()

    verify_response = client.post(
        "/api/liveness/verify",
        json={
            "stream_id": stream_id,
            "challenge_id": challenge["challenge_id"],
            "frames": [encoded] * 8,
        },
    )
    assert verify_response.status_code == 200
    assert verify_response.get_json()["verified"] is False

    recognize_response = client.post(
        "/api/recognize",
        json={"image": encoded, "stream_id": stream_id},
    )
    result = recognize_response.get_json()
    assert result["liveness"]["status"] == "required"
    assert result["faces"] == []


def test_liveness_verification_rejects_malformed_or_unbounded_sequences(client):
    response = client.post(
        "/api/liveness/verify",
        json={
            "stream_id": "valid-stream-001",
            "challenge_id": "a" * 32,
            "frames": ["not-enough-frames"],
        },
    )
    assert response.status_code == 400
    assert "8-24 frames" in response.get_json()["error"]["message"]


def test_recognition_does_not_expose_liveness_model_path(
    client, sample_face_bytes, monkeypatch
):
    def fail_recognition(*args, **kwargs):
        raise LivenessModelNotLoadedError(
            "Face anti-spoof model not found at '/internal/models/private.onnx'."
        )

    monkeypatch.setattr(
        "app.routes.api.RecognitionService.recognize_faces", fail_recognition
    )
    encoded = base64.b64encode(sample_face_bytes).decode("ascii")

    response = client.post(
        "/api/recognize",
        json={
            "image": f"data:image/jpeg;base64,{encoded}",
            "stream_id": "private-path-test-01",
        },
    )

    assert response.status_code == 503
    assert response.get_json()["error"]["message"] == (
        "Live identity checks are temporarily unavailable."
    )
    assert "private.onnx" not in response.get_data(as_text=True)


def test_challenge_time_limit_ignores_time_spent_waiting_and_decoding(
    client, sample_face_bytes, monkeypatch
):
    """The frames count as received once the request body is read, before any slow work."""
    seen = {}

    class Service:
        def verify_challenge(self, stream_key, challenge_id, frames, received_at=None):
            seen["received_at"] = received_at
            return {"status": "ok", "verified": False}

    def slow_decode(frames):
        seen["decoding_at"] = time.monotonic()
        return frames

    monkeypatch.setattr("app.routes.api.get_liveness_service", Service)
    monkeypatch.setattr("app.routes.api._decode_liveness_frames", slow_decode)
    response = client.post(
        "/api/liveness/verify",
        json={"stream_id": "valid-stream-001", "challenge_id": "a" * 32, "frames": []},
    )

    assert response.status_code == 200
    assert seen["received_at"] is not None
    assert seen["received_at"] <= seen["decoding_at"]


def test_opencv_uses_one_thread_per_frame_worker(app):
    assert cv2.getNumThreads() == 1


def test_recognition_tells_the_client_how_long_the_proof_lasts(client, sample_face_bytes, monkeypatch):
    class Service:
        def verify_frame(self, stream_key, image_bgr, detected_faces):
            embedding = get_face_recognizer().extract_feature(image_bgr, detected_faces[0]["raw_face"])
            return FrameLivenessResult("verified", 0, embedding, "proof-1", expires_in_seconds=8)

    monkeypatch.setattr("app.services.recognition_service.get_liveness_service", Service)
    encoded = base64.b64encode(sample_face_bytes).decode("ascii")
    response = client.post(
        "/api/recognize",
        json={"image": f"data:image/jpeg;base64,{encoded}", "stream_id": "extended-proof-01"},
    )

    assert response.get_json()["liveness"] == {"status": "verified", "expires_in_seconds": 8}
