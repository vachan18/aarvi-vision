import cv2
import numpy as np

from app.services import liveness_service as liveness


class FakeDetector:
    def detect_faces(self, frame):
        nose_offset = float(frame[0, 0, 0]) / 10.0
        raw_face = np.zeros(15, dtype=np.float32)
        return [
            {
                "box": {"x": 20, "y": 20, "width": 80, "height": 80},
                "raw_face": raw_face,
                "landmarks": [
                    (40.0, 40.0),
                    (80.0, 40.0),
                    (60.0 + nose_offset, 60.0),
                    (45.0, 80.0),
                    (75.0, 80.0),
                ],
            }
        ]


class FakeRecognizer:
    def extract_feature(self, frame, raw_face):
        return np.ones((1, 128), dtype=np.float32)

    def compute_similarity(self, first, second):
        return 1.0


class FakeExpressionClassifier:
    def classify_face(self, frame, landmarks=None, box=None):
        return {"scores": {"happy": float(frame[0, 0, 1]) / 255.0}}


class FakeClassifier:
    def score(self, frame, box):
        return -1.0 if frame[0, 0, 2] else 1.0


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def make_service(clock=None):
    return liveness.LivenessService(
        FakeClassifier(),
        detector_getter=FakeDetector,
        recognizer_getter=FakeRecognizer,
        expression_getter=FakeExpressionClassifier,
        clock=clock or Clock(),
    )


def frame(yaw=0, happy=0, spoof=0):
    result = np.zeros((120, 120, 3), dtype=np.uint8)
    result[0, 0] = (yaw, happy, spoof)
    return result


def test_randomized_turn_challenge_rejects_a_static_photo_even_when_pad_score_is_real(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    service = make_service()
    stream_key = ("client", "stream-0001")
    challenge = service.issue_challenge(stream_key)

    result = service.verify_challenge(
        stream_key,
        challenge["challenge_id"],
        [frame() for _ in range(liveness.MIN_CHALLENGE_FRAMES)],
    )

    assert challenge["action"] == "turn_head"
    assert result["verified"] is False
    replay = service.verify_challenge(
        stream_key,
        challenge["challenge_id"],
        [frame(100) for _ in range(liveness.MIN_CHALLENGE_FRAMES)],
    )
    assert replay["verified"] is False


def test_turn_challenge_accepts_head_motion_and_binds_the_following_face(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    service = make_service()
    stream_key = ("client", "stream-0002")
    challenge = service.issue_challenge(stream_key)
    frames = [frame() for _ in range(4)] + [frame(100) for _ in range(4)]

    result = service.verify_challenge(stream_key, challenge["challenge_id"], frames)
    detected = FakeDetector().detect_faces(frame(100))
    current = service.verify_frame(stream_key, frame(100), detected)

    assert result["verified"] is True
    assert current.status == "verified"
    assert current.target_index == 0
    assert current.embedding is not None
    assert current.proof_id is not None


def test_smile_challenge_requires_a_change_in_expression(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "smile")
    service = make_service()
    stream_key = ("client", "stream-0003")
    challenge = service.issue_challenge(stream_key)

    static = service.verify_challenge(
        stream_key,
        challenge["challenge_id"],
        [frame(happy=220) for _ in range(liveness.MIN_CHALLENGE_FRAMES)],
    )
    assert static["verified"] is False

    challenge = service.issue_challenge(stream_key)
    changed = service.verify_challenge(
        stream_key,
        challenge["challenge_id"],
        [frame() for _ in range(4)] + [frame(happy=220) for _ in range(4)],
    )
    assert changed["verified"] is True


def test_spoof_pad_score_and_expired_proof_fail_closed(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    clock = Clock()
    service = make_service(clock)
    stream_key = ("client", "stream-0004")
    challenge = service.issue_challenge(stream_key)
    spoofed = service.verify_challenge(
        stream_key,
        challenge["challenge_id"],
        [frame(100, spoof=1) for _ in range(liveness.MIN_CHALLENGE_FRAMES)],
    )
    assert spoofed["verified"] is False

    challenge = service.issue_challenge(stream_key)
    passed = service.verify_challenge(
        stream_key,
        challenge["challenge_id"],
        [frame() for _ in range(4)] + [frame(100) for _ in range(4)],
    )
    assert passed["verified"] is True
    clock.now += liveness.PROOF_TTL_SECONDS
    assert service.verify_frame(stream_key, frame(), FakeDetector().detect_faces(frame())).status == "required"


def test_pinned_pad_model_loads_and_returns_a_finite_score(app, sample_face_bytes):
    image = cv2.imdecode(np.frombuffer(sample_face_bytes, np.uint8), cv2.IMREAD_COLOR)
    with app.app_context():
        detector = liveness.get_face_detector()
        face = detector.detect_faces(image)[0]
        classifier = liveness.FaceAntiSpoofClassifier(app.config["PAD_MODEL_PATH"])

    score = classifier.score(image, face["box"])

    assert np.isfinite(score)


def passing_frames():
    return [frame() for _ in range(4)] + [frame(100) for _ in range(4)]


def slow_service(clock, during_detection=lambda service: None):
    """A service whose detector takes 5 s per frame, like a small shared CPU."""

    class SlowDetector(FakeDetector):
        def detect_faces(self, image):
            clock.now += 5.0
            during_detection(service)
            return super().detect_faces(image)

    service = liveness.LivenessService(
        FakeClassifier(),
        detector_getter=SlowDetector,
        recognizer_getter=FakeRecognizer,
        expression_getter=FakeExpressionClassifier,
        clock=clock,
    )
    return service


def test_slow_processing_does_not_expire_a_challenge_answered_in_time(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    clock = Clock()
    # Another client's challenge purges expired state while this one is being processed.
    service = slow_service(clock, lambda s: s.issue_challenge(("other", "stream-9999")))
    challenge = service.issue_challenge(("client", "stream-0005"))

    result = service.verify_challenge(("client", "stream-0005"), challenge["challenge_id"], passing_frames())

    assert clock.now > liveness.CHALLENGE_TTL_SECONDS
    assert result["verified"] is True


def test_challenge_expiry_uses_the_time_the_frames_were_received(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    clock = Clock()
    service = make_service(clock)
    key = ("client", "stream-0006")

    challenge = service.issue_challenge(key)
    clock.now = 30.0  # waited in the queue
    assert service.verify_challenge(
        key, challenge["challenge_id"], passing_frames(), received_at=19.0
    )["verified"] is True

    challenge = service.issue_challenge(key)
    late = clock.now + liveness.CHALLENGE_TTL_SECONDS
    assert service.verify_challenge(
        key, challenge["challenge_id"], passing_frames(), received_at=late
    )["verified"] is False


def test_a_newer_challenge_invalidates_the_one_being_processed(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    key = ("client", "stream-0007")
    service = slow_service(Clock(), lambda s: s.issue_challenge(key))
    challenge = service.issue_challenge(key)

    assert service.verify_challenge(key, challenge["challenge_id"], passing_frames())["verified"] is False
