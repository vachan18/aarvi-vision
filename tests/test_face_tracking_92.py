"""Multi-frame confirmation of identities on live streams ([J1] #92)."""
import base64
import io
import threading

import numpy as np
import pytest

from app.db import get_db
from app.services.match_policy import threshold_for_gallery
from app.services.recognition_log_service import RecognitionLogService
from app.services.face_track_service import (
    CONFIRMED,
    NONE,
    PENDING,
    FaceTracker,
    TrackInput,
    majority_label,
    vote,
)

STREAM = ("127.0.0.1", "stream-abcdef12")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def _emb(seed):
    v = np.random.default_rng(seed).normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v)


def _box(x, y=50, size=100):
    return {"x": x, "y": y, "width": size, "height": size}


def _face(x, emb, person=None, expression=None):
    return TrackInput(box=_box(x), embedding=emb, person_id=person, expression=expression)


# ---- vote -------------------------------------------------------------------


@pytest.mark.parametrize(
    "decisions, required, expected",
    [
        ([7], 1, 7),
        ([7], 2, None),
        ([7, 7], 2, 7),
        ([7, None, 7], 2, 7),
        ([7, 8, 7], 2, None),  # someone else named in the window: never confirm
        ([None, None, None], 1, None),
        ([7, None, None], 2, None),
    ],
)
def test_vote(decisions, required, expected):
    assert vote(decisions, required) == expected


def test_majority_label():
    assert majority_label(["happy", "sad", "happy"], 2) == "happy"
    assert majority_label(["happy", "sad", None], 2) is None
    assert majority_label([None, None], 1) is None


# ---- tracker ----------------------------------------------------------------


def test_name_is_confirmed_on_the_second_agreeing_frame():
    tracker = FaceTracker(frames_required=2, window=3, clock=Clock())
    alice = _emb(1)
    first = tracker.update(STREAM, [_face(100, alice, person=7)])[0]
    assert (first.state, first.person_id, first.frames_agreeing) == (PENDING, None, 1)
    second = tracker.update(STREAM, [_face(110, alice, person=7)])[0]
    assert (second.state, second.person_id, second.frames_agreeing) == (CONFIRMED, 7, 2)
    assert second.track_id == first.track_id


def test_one_unknown_frame_keeps_the_confirmed_name():
    tracker = FaceTracker(frames_required=2, window=3, clock=Clock())
    alice = _emb(1)
    for _ in range(2):
        tracker.update(STREAM, [_face(100, alice, person=7)])
    result = tracker.update(STREAM, [_face(100, alice, person=None)])[0]
    assert (result.state, result.person_id) == (CONFIRMED, 7)


def test_a_conflicting_name_blocks_confirmation_until_it_leaves_the_window():
    tracker = FaceTracker(frames_required=2, window=3, clock=Clock())
    alice = _emb(1)
    tracker.update(STREAM, [_face(100, alice, person=7)])
    tracker.update(STREAM, [_face(100, alice, person=7)])
    flipped = tracker.update(STREAM, [_face(100, alice, person=8)])[0]
    assert flipped.state == PENDING and flipped.person_id is None
    tracker.update(STREAM, [_face(100, alice, person=7)])
    tracker.update(STREAM, [_face(100, alice, person=7)])  # the 8 is now out of the window
    assert tracker.update(STREAM, [_face(100, alice, person=7)])[0].state == CONFIRMED


def test_unknown_faces_have_state_none():
    tracker = FaceTracker(clock=Clock())
    result = tracker.update(STREAM, [_face(100, _emb(1))])[0]
    assert (result.state, result.person_id, result.frames_agreeing) == (NONE, None, 0)


def test_two_people_crossing_keep_their_own_tracks():
    tracker = FaceTracker(frames_required=2, window=3, clock=Clock())
    alice, bob = _emb(1), _emb(2)
    a1, b1 = tracker.update(STREAM, [_face(0, alice, 1), _face(300, bob, 2)])
    # They swap places: boxes overlap the other's old track, embeddings do not agree.
    b2, a2 = tracker.update(STREAM, [_face(20, bob, 2), _face(280, alice, 1)])
    assert a2.track_id != a1.track_id and b2.track_id != b1.track_id
    # Same places again: each face joins its own track and is confirmed there.
    a3, b3 = tracker.update(STREAM, [_face(0, alice, 1), _face(300, bob, 2)])
    assert a3.track_id == a1.track_id and (a3.state, a3.person_id) == (CONFIRMED, 1)
    assert b3.track_id == b1.track_id and (b3.state, b3.person_id) == (CONFIRMED, 2)


def test_streams_are_isolated():
    tracker = FaceTracker(frames_required=2, window=3, clock=Clock())
    alice = _emb(1)
    tracker.update(("1.1.1.1", "s1"), [_face(100, alice, 7)])
    other = tracker.update(("2.2.2.2", "s1"), [_face(100, alice, 7)])[0]
    assert other.state == PENDING  # another client's frames never count


def test_tracks_expire_after_ttl():
    clock = Clock()
    tracker = FaceTracker(frames_required=2, window=3, ttl_seconds=5, clock=clock)
    alice = _emb(1)
    first = tracker.update(STREAM, [_face(100, alice, 7)])[0]
    clock.now = 6
    again = tracker.update(STREAM, [_face(100, alice, 7)])[0]
    assert again.track_id != first.track_id and again.state == PENDING


def test_tracks_and_streams_are_capped():
    tracker = FaceTracker(max_tracks_per_stream=3, max_streams=2, clock=Clock())
    faces = [_face(i * 200, _emb(i)) for i in range(5)]
    tracker.update(STREAM, faces)
    assert len(tracker._streams[STREAM].tracks) == 3
    tracker.update(("a", "1"), faces[:1])
    tracker.update(("b", "2"), faces[:1])
    assert tracker.stream_count() == 2
    assert STREAM not in tracker._streams  # least recently used went first


def test_expression_is_smoothed_over_the_window():
    tracker = FaceTracker(frames_required=2, window=3, clock=Clock())
    alice = _emb(1)
    assert tracker.update(STREAM, [_face(100, alice, expression="happy")])[0].expression is None
    assert tracker.update(STREAM, [_face(100, alice, expression="sad")])[0].expression is None
    assert tracker.update(STREAM, [_face(100, alice, expression="happy")])[0].expression == "happy"


def test_concurrent_updates_are_safe():
    tracker = FaceTracker(clock=Clock())
    errors = []

    def worker(n):
        try:
            for i in range(200):
                tracker.update(("ip", f"stream{n % 4}"), [_face(i % 50, _emb(n), person=n)])
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert tracker.stream_count() == 4


def test_invalid_window_rejected():
    with pytest.raises(ValueError):
        FaceTracker(frames_required=4, window=3)


# ---- API --------------------------------------------------------------------


def _enrol(client, sample_face_bytes):
    resp = client.post(
        "/api/persons",
        data={"name": "Grace Hopper", "consent": "true", "image": (io.BytesIO(sample_face_bytes), "g.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    return resp.get_json()["person"]["id"]


def _frame(client, sample_face_bytes, stream_id=None):
    body = {"image": "data:image/jpeg;base64," + base64.b64encode(sample_face_bytes).decode()}
    if stream_id is not None:
        body["stream_id"] = stream_id
    return client.post("/api/recognize", json=body)


def _logged_people(app):
    with app.app_context():
        return [r[0] for r in get_db().execute("SELECT person_id FROM recognition_logs").fetchall()]


def test_live_stream_confirms_on_the_second_frame_and_logs_once(client, app, sample_face_bytes):
    RecognitionLogService.reset_debounce_tracker()  # process-wide: other tests log person ids too
    person_id = _enrol(client, sample_face_bytes)

    first = _frame(client, sample_face_bytes, "live-session-0001").get_json()["faces"][0]
    assert first["status"] == "recognized"  # this frame's own decision
    assert first["confirmation"] == {
        "state": "pending",
        "person_id": None,
        "name": None,
        "frames_agreeing": 1,
        "frames_required": 2,
    }
    assert first["track_id"]
    assert person_id not in _logged_people(app)  # an unconfirmed name is never logged

    second = _frame(client, sample_face_bytes, "live-session-0001").get_json()["faces"][0]
    assert second["track_id"] == first["track_id"]
    assert second["confirmation"]["state"] == "confirmed"
    assert second["confirmation"]["person_id"] == person_id
    assert second["confirmation"]["name"] == "Grace Hopper"
    assert _logged_people(app).count(person_id) == 1


def test_single_image_is_confirmed_from_its_one_frame(client, sample_face_bytes):
    person_id = _enrol(client, sample_face_bytes)
    data = _frame(client, sample_face_bytes).get_json()
    face = data["faces"][0]
    assert face["track_id"] is None
    assert face["confirmation"]["state"] == "confirmed"
    assert face["confirmation"]["person_id"] == person_id
    assert data["match_threshold"] == pytest.approx(threshold_for_gallery(1))


def test_multipart_upload_accepts_a_stream_id(client, sample_face_bytes):
    _enrol(client, sample_face_bytes)
    resp = client.post(
        "/api/recognize",
        data={"image": (io.BytesIO(sample_face_bytes), "f.jpg"), "stream_id": "live-session-0002"},
        content_type="multipart/form-data",
    )
    assert resp.get_json()["faces"][0]["confirmation"]["state"] == "pending"


@pytest.mark.parametrize("bad", ["short", "x" * 65, "has space!", "../../etc", 12345678])
def test_invalid_stream_id_is_rejected(client, sample_face_bytes, bad):
    resp = _frame(client, sample_face_bytes, bad)
    assert resp.status_code == 400
    assert "stream_id" in resp.get_json()["error"]["message"]


def test_motion_tolerant_association_keeps_track_when_iou_is_zero():
    tracker = FaceTracker(frames_required=2, window=3, clock=Clock())
    alice = _emb(1)
    first = tracker.update(STREAM, [_face(100, alice, 7)])[0]
    # Shift by 110px (box width is 100, so IoU == 0, centre distance ratio == 1.1 <= 1.5).
    second = tracker.update(STREAM, [_face(210, alice, 7)])[0]
    assert second.track_id == first.track_id
    assert (second.state, second.person_id) == (CONFIRMED, 7)


def test_confirmation_hysteresis_holds_one_transient_miss_and_clears_on_conflict():
    tracker = FaceTracker(frames_required=2, window=3, confirm_hold_frames=1, clock=Clock())
    alice = _emb(1)
    tracker.update(STREAM, [_face(100, alice, 7)])
    assert tracker.update(STREAM, [_face(100, alice, 7)])[0].state == CONFIRMED
    # Window becomes [7, None, None]: vote() is None, hysteresis holds 1 frame.
    tracker.update(STREAM, [_face(100, alice, None)])
    held = tracker.update(STREAM, [_face(100, alice, None)])[0]
    assert (held.state, held.person_id) == (CONFIRMED, 7)
    # Next miss exhausts hold_remaining.
    dropped = tracker.update(STREAM, [_face(100, alice, None)])[0]
    assert (dropped.state, dropped.person_id) == (NONE, None)

    # Conflict clears immediately without holding.
    tracker.update(STREAM, [_face(100, alice, 7)])
    assert tracker.update(STREAM, [_face(100, alice, 7)])[0].state == CONFIRMED
    conflict = tracker.update(STREAM, [_face(100, alice, 9)])[0]
    assert conflict.state == PENDING and conflict.person_id is None


def test_unknown_face_recording_is_throttled_per_track():
    clock = Clock()
    tracker = FaceTracker(frames_required=2, window=3, unknown_throttle_seconds=10.0, clock=clock)
    stranger = _emb(3)
    assert tracker.update(STREAM, [_face(100, stranger, None)])[0].should_record_unknown is True
    clock.now = 2.0
    assert tracker.update(STREAM, [_face(100, stranger, None)])[0].should_record_unknown is False
    clock.now = 11.0
    assert tracker.update(STREAM, [_face(100, stranger, None)])[0].should_record_unknown is True


def test_detect_with_cap_downscales_oversized_images_and_rescales_boxes():
    from app.services.recognition_service import MAX_DETECT_LONG_SIDE, _detect_with_cap

    seen_shapes = []

    class FakeDetector:
        def detect_faces(self, img):
            seen_shapes.append(img.shape)
            return [
                {
                    "box": {"x": 100, "y": 50, "width": 80, "height": 80},
                    "landmarks": [(120.0, 70.0), (160.0, 70.0)],
                    "raw_face": np.array([100, 50, 80, 80] + [10] * 10 + [0.99], dtype=np.float32),
                    "confidence": 0.99,
                }
            ]

    oversized = np.zeros((1080, 2560, 3), dtype=np.uint8)
    faces = _detect_with_cap(FakeDetector(), oversized)
    assert seen_shapes[0][1] == MAX_DETECT_LONG_SIDE
    assert faces[0]["box"] == {"x": 200, "y": 100, "width": 160, "height": 160}
    assert faces[0]["landmarks"] == [(240.0, 140.0), (320.0, 140.0)]
    assert faces[0]["raw_face"][0] == pytest.approx(200.0)
    assert faces[0]["raw_face"][14] == pytest.approx(0.99)
