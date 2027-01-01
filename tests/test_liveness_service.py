import cv2
import numpy as np
import pytest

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
    """A service whose detector takes 10 s per frame, like a small shared CPU."""

    class SlowDetector(FakeDetector):
        def detect_faces(self, image):
            clock.now += 10.0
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


NO_FACE, TWO_FACES, FAR_FACE = 1, 2, 3


class ImperfectDetector(FakeDetector):
    """Frames marked by :func:`bad` have no face, two faces, or one that is too small."""

    def detect_faces(self, image):
        faces = super().detect_faces(image)
        kind = int(image[0, 1, 0])
        if kind == NO_FACE:
            return []
        if kind == TWO_FACES:
            return faces * 2
        if kind == FAR_FACE:
            faces[0]["box"] = {"x": 20, "y": 20, "width": 40, "height": 40}
        return faces


def bad(kind):
    result = frame()
    result[0, 1, 0] = kind
    return result


def verify(monkeypatch, frames, action="turn_head"):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: action)
    service = make_service()
    service._detector_getter = ImperfectDetector
    key = ("client", "stream-0010")
    return service.verify_challenge(key, service.issue_challenge(key)["challenge_id"], frames)


@pytest.mark.parametrize("kind", [NO_FACE, TWO_FACES, FAR_FACE])
def test_two_bad_frames_in_ten_do_not_fail_a_live_person(monkeypatch, kind):
    frames = passing_frames()
    result = verify(monkeypatch, [frames[0], bad(kind), *frames[1:5], bad(kind), *frames[5:]])

    assert result["verified"] is True


@pytest.mark.parametrize(
    ("kind", "reason"),
    [(NO_FACE, "no_face"), (TWO_FACES, "multiple_faces"), (FAR_FACE, "too_far")],
)
def test_more_bad_frames_fail_and_say_why(monkeypatch, kind, reason):
    result = verify(monkeypatch, [*passing_frames(), *[bad(kind)] * 3])

    assert result["verified"] is False
    assert result["reason"] == reason
    assert result["message"] == liveness.FAILURE_MESSAGES[reason]


def test_skipped_frames_never_leave_fewer_than_the_minimum(monkeypatch):
    result = verify(monkeypatch, [*passing_frames()[1:], bad(NO_FACE)])

    assert result["verified"] is False


def test_a_second_person_in_every_frame_is_never_verified(monkeypatch):
    result = verify(monkeypatch, [bad(TWO_FACES)] * 10)

    assert (result["verified"], result["reason"]) == (False, "multiple_faces")


def test_someone_already_smiling_can_relax_and_smile_again(monkeypatch):
    smiling, neutral = frame(happy=220), frame()
    result = verify(monkeypatch, [smiling] * 3 + [neutral] * 3 + [smiling] * 4, action="smile")

    assert result["verified"] is True


@pytest.mark.parametrize("happy", [0, 220])
def test_an_unchanging_face_does_not_pass_the_smile_check(monkeypatch, happy):
    result = verify(monkeypatch, [frame(happy=happy)] * 10, action="smile")

    assert (result["verified"], result["reason"]) == (False, "action_not_seen")


def test_a_smile_that_only_fades_does_not_pass(monkeypatch):
    result = verify(monkeypatch, [frame(happy=220)] * 5 + [frame()] * 5, action="smile")

    assert (result["verified"], result["reason"]) == (False, "action_not_seen")


def test_spoofed_and_expired_checks_have_their_own_reasons(monkeypatch):
    assert verify(monkeypatch, [frame(spoof=1)] * 10)["reason"] == "not_live"

    service = make_service()
    key = ("client", "stream-0011")
    challenge = service.issue_challenge(key)
    late = service.verify_challenge(
        key, challenge["challenge_id"], passing_frames(), received_at=liveness.CHALLENGE_TTL_SECONDS
    )
    assert late["reason"] == "expired"


def verified_stream(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    clock = Clock()
    service = make_service(clock)
    key = ("client", "stream-0012")
    challenge = service.issue_challenge(key)
    assert service.verify_challenge(key, challenge["challenge_id"], passing_frames())["verified"] is True

    def check(image=None):
        image = frame() if image is None else image
        return service.verify_frame(key, image, FakeDetector().detect_faces(image))

    return service, clock, check


def test_a_passing_face_keeps_its_proof_for_at_most_a_minute(monkeypatch):
    _, clock, check = verified_stream(monkeypatch)
    first = check()
    assert (first.status, first.expires_in_seconds) == ("verified", 8)

    while clock.now < 55.0:
        clock.now += 5.0
        result = check()
        assert result.status == "verified"
        assert result.proof_id == first.proof_id  # the name tracker is keyed on it
    assert result.expires_in_seconds == 5  # the cap is near, so less than the usual 8 s

    clock.now = liveness.PROOF_MAX_SECONDS
    assert check().status == "required"


def test_a_gap_longer_than_the_proof_ends_it(monkeypatch):
    _, clock, check = verified_stream(monkeypatch)
    clock.now = 5.0
    assert check().status == "verified"
    clock.now += liveness.PROOF_TTL_SECONDS
    assert check().status == "required"


def test_a_spoof_or_another_face_ends_an_extended_proof(monkeypatch):
    _, clock, check = verified_stream(monkeypatch)
    clock.now = 5.0
    assert check().status == "verified"
    assert check(frame(spoof=1)).status == "rejected"
    assert check().status == "required"

    _, _, check = verified_stream(monkeypatch)
    assert check().status == "verified"
    monkeypatch.setattr(FakeRecognizer, "compute_similarity", lambda *args: 0.0)
    assert check().status == "rejected"
    monkeypatch.undo()
    assert check().status == "required"


def test_a_lost_or_replaced_challenge_is_not_called_a_timeout():
    service = make_service()
    key = ("client", "stream-0013")
    lost = service.verify_challenge(key, "a" * 32, passing_frames())
    assert (lost["verified"], lost["reason"]) == (False, "interrupted")
    assert lost["message"] == "The live check was interrupted. Please try again."

    old = service.issue_challenge(key)
    service.issue_challenge(key)
    assert service.verify_challenge(key, old["challenge_id"], passing_frames())["reason"] == "interrupted"


def test_a_challenge_purged_after_its_deadline_is_still_called_a_timeout():
    clock = Clock()
    service = make_service(clock)
    key = ("client", "stream-0014")
    challenge = service.issue_challenge(key)
    clock.now = liveness.CHALLENGE_TTL_SECONDS + 1
    service.issue_challenge(("other", "stream-9999"))  # purges expired challenges

    late = service.verify_challenge(key, challenge["challenge_id"], passing_frames())
    assert late["reason"] == "expired"


def test_a_slow_upload_has_time_to_arrive(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda actions: "turn_head")
    service = make_service()
    key = ("client", "stream-0015")
    challenge = service.issue_challenge(key)

    assert challenge["expires_in_seconds"] == 40
    assert service.verify_challenge(
        key, challenge["challenge_id"], passing_frames(), received_at=39.0
    )["verified"] is True


def test_a_failed_check_logs_why_without_identifying_anyone(caplog):
    service = make_service()
    key = ("203.0.113.5", "stream-0016")
    challenge = service.issue_challenge(key)
    with caplog.at_level("INFO", logger=liveness.__name__):
        service.verify_challenge(key, challenge["challenge_id"], passing_frames(), received_at=45.0)

    assert "expired" in caplog.text and "45.0" in caplog.text
    for private in ("203.0.113.5", "stream-0016", challenge["challenge_id"]):
        assert private not in caplog.text
