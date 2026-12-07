"""Thread safety of the in-memory recognition state ([I6] #89).

Frame workers add unknown faces while request threads list, dismiss, enroll
and clear them, and request threads log recognitions in parallel.
"""
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from app.services import unknown_face_service
from app.services.recognition_log_service import RecognitionLogService
from app.services.unknown_face_service import UnknownFaceTracker
from app.validators import ValidationError

THREADS = 8
OPS_PER_THREAD = 125  # 1,000 operations in total


@pytest.fixture()
def fast_thread_switching():
    """Switch threads as often as possible so races show up reliably."""
    previous = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(previous)


def _unit_vectors(count, seed=0):
    vecs = np.random.default_rng(seed).normal(size=(count, 128)).astype(np.float32)
    return vecs / np.linalg.norm(vecs, axis=1, keepdims=True)


def test_mixed_operations_across_threads_raise_nothing(fast_thread_switching):
    tracker = UnknownFaceTracker()
    vecs = _unit_vectors(20)
    errors = []
    adds = [0] * THREADS
    barrier = threading.Barrier(THREADS)

    def worker(index):
        rng = np.random.default_rng(index)
        barrier.wait()
        for _ in range(OPS_PER_THREAD):
            op = int(rng.integers(5))
            try:
                if op <= 1:
                    tracker.add_unknown_face(vecs[int(rng.integers(len(vecs)))])
                    adds[index] += 1
                elif op == 2:
                    for suggestion in tracker.get_suggestions():
                        assert suggestion["sightings_count"] >= 1
                elif op == 3:
                    for cid in list(tracker._clusters)[:2]:
                        tracker.dismiss_suggestion(cid)
                else:
                    tracker.cleanup_expired()
            except Exception as exc:  # noqa: BLE001 - the test records every failure
                errors.append(repr(exc))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)

    assert errors == []
    # No sighting is lost: every add landed in exactly one cluster. Dismissed
    # clusters are skipped when matching, so the same face can start a second one.
    with tracker._lock:
        sightings = sum(c["sightings_count"] for c in tracker._clusters.values())
    assert sightings == sum(adds)


def test_clear_while_adding_keeps_counts_consistent(fast_thread_switching):
    tracker = UnknownFaceTracker()
    vecs = _unit_vectors(5, seed=1)
    stop = threading.Event()
    errors = []

    def add_forever():
        i = 0
        while not stop.is_set():
            try:
                tracker.add_unknown_face(vecs[i % len(vecs)])
            except Exception as exc:  # noqa: BLE001
                errors.append(repr(exc))
            i += 1

    adders = [threading.Thread(target=add_forever) for _ in range(4)]
    for t in adders:
        t.start()
    cleared = sum(tracker.clear() for _ in range(200))
    stop.set()
    for t in adders:
        t.join(10)

    assert errors == []
    assert cleared >= 0
    assert len(tracker._clusters) <= len(vecs)


def _seed_cluster(tracker, sightings=3):
    emb = _unit_vectors(1, seed=7)[0]
    for _ in range(sightings):
        tracker.add_unknown_face(emb)
    (cid,) = list(tracker._clusters)
    return cid


def test_concurrent_enrolls_of_one_cluster_create_one_person(monkeypatch):
    tracker = UnknownFaceTracker()
    cid = _seed_cluster(tracker)
    created = []
    gate = threading.Barrier(THREADS)

    def fake_create_person(name, photo_list, require_face, client_ip=None):
        created.append(name)
        return {"id": len(created), "name": name}

    monkeypatch.setattr(unknown_face_service.PersonService, "create_person", staticmethod(fake_create_person))

    def enroll(_):
        gate.wait()
        try:
            return tracker.enroll_suggestion(cid, "Visitor Name", require_face=False)
        except ValidationError:
            return None

    with ThreadPoolExecutor(THREADS) as pool:
        results = list(pool.map(enroll, range(THREADS)))

    assert len(created) == 1
    assert sum(r is not None for r in results) == 1
    assert cid not in tracker._clusters


def test_failed_enroll_puts_the_cluster_back(monkeypatch):
    tracker = UnknownFaceTracker()
    cid = _seed_cluster(tracker)

    def failing_create_person(**kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(unknown_face_service.PersonService, "create_person", staticmethod(failing_create_person))
    with pytest.raises(RuntimeError):
        tracker.enroll_suggestion(cid, "Visitor Name", require_face=False)

    assert cid in tracker._clusters
    assert tracker._clusters[cid]["sightings_count"] == 3


def test_parallel_log_recognition_writes_one_row_per_debounce_window(app, fast_thread_switching):
    from app.db import get_db

    app.config["RECOGNITION_LOG_DEBOUNCE_SECONDS"] = 60
    RecognitionLogService.reset_debounce_tracker()
    gate = threading.Barrier(THREADS)

    def log_once(_):
        with app.app_context():
            gate.wait()
            return RecognitionLogService.log_recognition(person_id=None, confidence=0.2, expression="neutral")

    with ThreadPoolExecutor(THREADS) as pool:
        results = list(pool.map(log_once, range(THREADS)))

    with app.app_context():
        rows = get_db().execute("SELECT COUNT(*) FROM recognition_logs").fetchone()[0]
    assert rows == 1
    assert sum(r is not None for r in results) == 1
    RecognitionLogService.reset_debounce_tracker()


def test_failed_insert_releases_the_debounce_claim(app, monkeypatch):
    RecognitionLogService.reset_debounce_tracker()

    def broken_insert(*args, **kwargs):
        raise RuntimeError("database is locked")

    with app.app_context():
        monkeypatch.setattr(RecognitionLogService, "_insert_log", classmethod(broken_insert))
        with pytest.raises(RuntimeError):
            RecognitionLogService.log_recognition(person_id=None, confidence=0.2)
        monkeypatch.undo()
        # The failed attempt must not swallow the next event for this identity.
        assert RecognitionLogService.should_log(None, 60) is True
        assert RecognitionLogService.log_recognition(person_id=None, confidence=0.2) is not None
    RecognitionLogService.reset_debounce_tracker()
