"""Comprehensive tests for Phase 4 Facial Expression Classification."""
import base64
import cv2
import numpy as np
import pytest

from app.services.expressions import (
    EXPRESSION_LABELS,
    ExpressionClassifier,
    ModelNotLoadedError,
    REPORTED_EXPRESSION_LABELS,
    get_expression_classifier,
)
from app.services.face_detector import get_face_detector
from app.services.recognition_service import RecognitionService


# ---- Model Initialization & Error Handling -------------------------------

def test_fer_missing_model_raises_error(tmp_path):
    fake_path = str(tmp_path / "missing_fer_model.onnx")
    with pytest.raises(ModelNotLoadedError) as exc:
        ExpressionClassifier(model_path=fake_path)
    assert "not found" in str(exc.value).lower()


def test_fer_labels_are_universal_seven():
    labels = ExpressionClassifier.labels()
    assert len(labels) == 7
    expected = ["angry", "disgust", "fearful", "happy", "neutral", "sad", "surprised"]
    assert sorted(labels) == sorted(expected)


# ---- Face Expression Inference & Landmark Alignment ----------------------

def test_classify_face_on_valid_image(app, sample_face_bytes):
    with app.app_context():
        nparr = np.frombuffer(sample_face_bytes, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        detector = get_face_detector()
        faces = detector.detect_faces(img_bgr)
        assert len(faces) >= 1

        face_info = faces[0]
        classifier = get_expression_classifier()

        res = classifier.classify_face(
            img_bgr, landmarks=face_info["landmarks"], box=face_info["box"]
        )

        assert res["status"] in {"classified", "uncertain"}
        assert res["label"] in REPORTED_EXPRESSION_LABELS or res["label"] == "uncertain"
        assert isinstance(res["confidence"], float)
        assert 0.0 <= res["confidence"] <= 1.0

        # Probabilities for every reported class; "disgust" is never reported (#70)
        assert "scores" in res
        assert list(res["scores"]) == REPORTED_EXPRESSION_LABELS
        for label in REPORTED_EXPRESSION_LABELS:
            assert 0.0 <= res["scores"][label] <= 1.0

        scores_sum = sum(res["scores"].values())
        assert abs(scores_sum - 1.0) < 0.02  # Sums to ~1.0 with rounding


def test_classify_face_crop_directly(app, sample_face_bytes):
    with app.app_context():
        nparr = np.frombuffer(sample_face_bytes, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        detector = get_face_detector()
        faces = detector.detect_faces(img_bgr)
        assert len(faces) >= 1

        box = faces[0]["box"]
        crop = img_bgr[box["y"]:box["y"] + box["height"], box["x"]:box["x"] + box["width"]]

        classifier = get_expression_classifier()
        res = classifier.classify_crop(crop)

        assert res["status"] == "classified"
        assert res["label"] in EXPRESSION_LABELS
        assert res["confidence"] > 0.4


# ---- Unusable & Invalid Inputs --------------------------------------------

def test_fer_rejects_none_or_empty_inputs(app):
    with app.app_context():
        classifier = get_expression_classifier()

        res_none = classifier.classify_face(None)
        assert res_none["status"] == "unusable"
        assert res_none["label"] == "unusable"
        assert res_none["confidence"] == 0.0

        empty_img = np.zeros((0, 0, 3), dtype=np.uint8)
        res_empty = classifier.classify_crop(empty_img)
        assert res_empty["status"] == "unusable"


def test_fer_rejects_non_3channel_images(app):
    with app.app_context():
        classifier = get_expression_classifier()
        single_channel = np.zeros((112, 112), dtype=np.uint8)
        res = classifier.classify_crop(single_channel)
        assert res["status"] == "unusable"
        assert "3-channel" in res["warning"]


def test_fer_rejects_tiny_degraded_crops(app):
    with app.app_context():
        classifier = get_expression_classifier()
        tiny_crop = np.zeros((10, 10, 3), dtype=np.uint8)
        res = classifier.classify_crop(tiny_crop)
        assert res["status"] == "unusable"
        assert "too small" in res["warning"].lower()


# ---- Uncertainty Handling -------------------------------------------------

def test_fer_marks_uncertain_when_confidence_below_threshold(app, sample_face_bytes):
    with app.app_context():
        nparr = np.frombuffer(sample_face_bytes, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        # Create a classifier instance with an impossibly strict threshold of 0.999
        strict_classifier = ExpressionClassifier(confidence_threshold=0.999)
        res = strict_classifier.classify_face(img_bgr)

        assert res["status"] == "uncertain"
        assert res["label"] == "uncertain"
        assert "candidate" in res
        assert res["candidate"] in EXPRESSION_LABELS


# ---- Robust Error Handling Without Crashing -------------------------------

def test_fer_handles_inference_exceptions_gracefully(app, sample_face_bytes, monkeypatch):
    with app.app_context():
        nparr = np.frombuffer(sample_face_bytes, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        classifier = get_expression_classifier()

        def mock_blob(*args, **kwargs):
            raise RuntimeError("Simulated DNN blob preprocessing failure")

        monkeypatch.setattr(cv2.dnn, "blobFromImage", mock_blob)

        res = classifier.classify_face(img_bgr)
        assert res["status"] == "unusable"
        assert "Simulated DNN blob preprocessing failure" in res["warning"]


# ---- Pipeline and API Integration -----------------------------------------

def test_recognition_service_attaches_expression_data(app, sample_face_bytes):
    with app.app_context():
        nparr = np.frombuffer(sample_face_bytes, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        result = RecognitionService.recognize_faces(img_bgr, require_liveness=False)
        assert result["status"] == "ok"
        assert result["faces_count"] == 1

        face = result["faces"][0]
        assert "expression" in face
        expr = face["expression"]
        assert expr["status"] in {"classified", "uncertain"}
        assert expr["label"] in EXPRESSION_LABELS
        assert "confidence" in expr
        assert "scores" in expr


def test_api_recognize_returns_structured_expression_results(client, sample_face_bytes, verified_liveness):
    b64_img = f"data:image/jpeg;base64,{base64.b64encode(sample_face_bytes).decode('utf-8')}"
    payload = {
        "image": b64_img,
        "stream_id": "expression-stream-01",
    }
    first_response = client.post("/api/recognize", json=payload)
    assert first_response.status_code == 200
    resp = client.post(
        "/api/recognize",
        json=payload,
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["faces_count"] == 1

    face = data["faces"][0]
    assert "expression" in face
    assert face["expression"]["status"] == "classified"
    assert face["expression"]["label"] in REPORTED_EXPRESSION_LABELS
    assert list(face["expression"]["scores"]) == REPORTED_EXPRESSION_LABELS
    # The second proof-bound frame stabilizes the expression.
    assert face["expression"]["stable_label"] == face["expression"]["label"]


def test_disgust_is_never_reported(app, monkeypatch):
    """A face the model scores mostly as disgust comes back uncertain, never as disgust (#70)."""
    with app.app_context():
        classifier = get_expression_classifier()
        logits = np.log(np.array([0.05, 0.80, 0.02, 0.03, 0.06, 0.02, 0.02], dtype=np.float32))
        assert EXPRESSION_LABELS[int(np.argmax(logits))] == "disgust"

        class FakeNet:
            def setInput(self, *_args, **_kwargs):
                pass

            def forward(self, *_args, **_kwargs):
                return logits.reshape(1, -1)

        monkeypatch.setattr(classifier, "_net", FakeNet())
        res = classifier.classify_crop(np.full((112, 112, 3), 128, dtype=np.uint8))
        assert "disgust" not in res["scores"]
        assert res["status"] == "uncertain"
        assert res["candidate"] == "neutral"
        # The remaining probability is not renormalised, so confidence stays honest.
        assert res["confidence"] == pytest.approx(0.06, abs=1e-3)
