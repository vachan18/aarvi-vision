"""Recognition pipeline concurrency ([I8] #148).

The SFace and expression nets are shared by the frame workers and request
threads, so parallel calls must give the same answers as serial ones. A full
frame queue is back-pressure: 503 with Retry-After, not a 500.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytest

from app import create_app
from app.config import TestingConfig
from app.services import frame_queue as frame_queue_module
from app.services.frame_queue import FrameQueueFullError, FrameQueueManager, get_frame_queue, reset_frame_queue

PARALLEL_CALLS = 400


@pytest.fixture()
def face_variants():
    """Ten distinct frames of the sample face (brightness steps, mirrored)."""
    img = cv2.imread("tests/data/sample_face.jpg")
    variants = [cv2.convertScaleAbs(img, alpha=1.0, beta=b) for b in (-40, -20, 0, 20, 40)]
    return variants + [cv2.flip(v, 1) for v in variants]


def test_parallel_embeddings_and_expressions_match_serial_run(app, face_variants):
    from app.services.expressions import get_expression_classifier
    from app.services.face_detector import get_face_detector
    from app.services.face_recognizer import get_face_recognizer

    with app.app_context():
        detector = get_face_detector()
        recognizer = get_face_recognizer()
        classifier = get_expression_classifier()
        faces = [detector.detect_faces(v)[0] for v in face_variants]

        def run(i):
            face = faces[i]
            embedding = recognizer.extract_feature(face_variants[i], face["raw_face"])
            expression = classifier.classify_face(
                face_variants[i], landmarks=face.get("landmarks"), box=face["box"]
            )
            return embedding, expression

        serial = [run(i) for i in range(len(face_variants))]
        assert all(exp["status"] != "unusable" for _, exp in serial)

        jobs = [i % len(face_variants) for i in range(PARALLEL_CALLS)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            parallel = list(pool.map(run, jobs))

    for i, (embedding, expression) in zip(jobs, parallel):
        np.testing.assert_allclose(embedding, serial[i][0], atol=1e-5)
        assert expression["scores"] == serial[i][1]["scores"]
        assert expression["label"] == serial[i][1]["label"]


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("condition not reached in time")
        time.sleep(0.005)


def test_saturated_queue_raises_frame_queue_full():
    queue = FrameQueueManager(max_queue_size=1, num_workers=1)
    release = threading.Event()
    results = {}

    def blocking():
        release.wait(5)
        return "done"

    def submit(client):
        results[client] = queue.submit_frame(client, blocking)

    running = threading.Thread(target=submit, args=("a",))
    running.start()
    _wait_for(lambda: "a" in queue._pending_tasks and queue._pending_tasks["a"]["started"].is_set())
    waiting = threading.Thread(target=submit, args=("b",))
    waiting.start()
    _wait_for(lambda: "b" in queue._pending_tasks)

    try:
        with pytest.raises(FrameQueueFullError):
            queue.submit_frame("c", blocking)
        assert isinstance(FrameQueueFullError("x"), RuntimeError)  # old callers still catch it
    finally:
        release.set()
        running.join(5)
        waiting.join(5)
    assert results == {"a": "done", "b": "done"}
    assert queue.get_telemetry()["dropped_frames"] == 1


def test_recognize_returns_503_with_retry_after_when_queue_is_full(client, monkeypatch, sample_face_bytes):
    class FullQueue:
        def submit_frame(self, *args, **kwargs):
            raise FrameQueueFullError("Frame queue full.")

    monkeypatch.setattr("app.routes.api.get_frame_queue", lambda: FullQueue())
    resp = client.post("/api/recognize", data={"image": (__import__("io").BytesIO(sample_face_bytes), "f.jpg")})

    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "1"
    error = resp.get_json()["error"]
    assert error["code"] == 503
    assert error["reason"] == "recognition_busy"


@pytest.fixture()
def fresh_frame_queue():
    reset_frame_queue()
    yield
    reset_frame_queue()


def test_frame_queue_max_size_comes_from_config(tmp_path, fresh_frame_queue):
    class SmallQueueConfig(TestingConfig):
        DATA_DIR = str(tmp_path / "data")
        DATABASE_PATH = str(tmp_path / "data" / "test.db")
        UPLOAD_DIR = str(tmp_path / "data" / "faces")
        FRAME_QUEUE_MAX_SIZE = 3

    app = create_app(SmallQueueConfig)
    with app.app_context():
        assert get_frame_queue().max_queue_size == 3


def test_frame_queue_outside_app_context_uses_default(fresh_frame_queue):
    assert get_frame_queue().max_queue_size == frame_queue_module.DEFAULT_MAX_QUEUE_SIZE
