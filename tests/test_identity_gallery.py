"""Vectorised identity gallery cache ([I2] #85).

Covers parity with the per-candidate matching loop it replaced, invalidation on
every write path (and on time-based expiry, which has no write), no embeddings
query on a cache hit, and the matching-stage latency budget.
"""
import io
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from coverage import Coverage

from app.db import get_db
from app.services import identity_gallery, retention_service
from app.services.backup_service import BackupService
from app.services.diagnostics_service import DiagnosticsService
from app.services.face_recognizer import get_face_recognizer
from app.services.identity_gallery import GallerySnapshot
from app.services.person_service import PersonService
from app.services.retention_service import RetentionService


# ---------------------------------------------------------------------------
# Parity with the legacy loop
# ---------------------------------------------------------------------------

def legacy_best_match(recognizer, probe, identities):
    """The matching loop recognition_service.py used before #85, kept as the reference."""
    best_index, highest = None, -1.0
    for index, candidate in enumerate(identities):
        sim_centroid = recognizer.compute_similarity(probe, candidate["centroid"])
        exemplar_sims = [recognizer.compute_similarity(probe, emb) for emb in candidate["embeddings"]]
        candidate_sim = max(sim_centroid, max(exemplar_sims) if exemplar_sims else sim_centroid)
        if candidate_sim > highest:
            best_index, highest = index, candidate_sim
    return best_index, highest


def random_identities(rng, people, photos_per_person=(1, 5)):
    """Gallery entries shaped like PersonService.get_registered_identities_gallery() output."""
    identities = []
    for pid in range(1, people + 1):
        count = int(rng.integers(photos_per_person[0], photos_per_person[1] + 1))
        # Raw SFace features are not unit length: scale them to exercise normalisation.
        embs = [(rng.normal(size=(1, 128)) * rng.uniform(0.5, 3)).astype(np.float32) for _ in range(count)]
        mean = np.mean(np.vstack(embs), axis=0, keepdims=True)
        identities.append({
            "person_id": pid,
            "name": f"Person {pid}",
            "embeddings": embs,
            "centroid": mean / np.linalg.norm(mean),
            "photos_count": count,
        })
    return identities


def snapshot_of(identities):
    return GallerySnapshot.from_identities(
        identities, token="t", model_signature="m", database_path="db", next_expiry=None
    )


@pytest.mark.parametrize("people", [1, 2, 7, 50])
def test_vectorised_match_equals_legacy_loop(app, people):
    rng = np.random.default_rng(people)
    identities = random_identities(rng, people)
    snapshot = snapshot_of(identities)
    # Probes near enrolled faces (recognised), and random ones (unknown).
    probes = [identities[int(rng.integers(people))]["embeddings"][0] + rng.normal(size=(1, 128)) * 0.3
              for _ in range(20)]
    probes += [rng.normal(size=(1, 128)) for _ in range(20)]
    probes = [p.astype(np.float32) for p in probes]

    with app.app_context():
        recognizer = get_face_recognizer()
        matches = snapshot.match(np.vstack(probes))
        for probe, match in zip(probes, matches):
            index, similarity = legacy_best_match(recognizer, probe, identities)
            assert match.index == index
            assert match.similarity == pytest.approx(similarity, abs=1e-4)


def test_ties_go_to_the_lowest_person_id_like_the_legacy_loop(app):
    rng = np.random.default_rng(3)
    twin = random_identities(rng, 1)[0]
    identities = [dict(twin, person_id=4, name="First"), dict(twin, person_id=9, name="Second")]
    (match,) = snapshot_of(identities).match(twin["embeddings"][0])
    assert match.index == 0
    with app.app_context():
        assert legacy_best_match(get_face_recognizer(), twin["embeddings"][0], identities)[0] == 0


def test_empty_gallery_and_zero_probe():
    empty = snapshot_of([])
    assert len(empty) == 0
    assert empty.match(np.ones((2, 128), dtype=np.float32)) == [None, None]

    one = snapshot_of(random_identities(np.random.default_rng(1), 1))
    (match,) = one.match(np.zeros((1, 128), dtype=np.float32))
    assert match.similarity == 0.0  # OpenCV's normalize leaves a zero vector at zero


def test_snapshot_arrays_are_read_only():
    snapshot = snapshot_of(random_identities(np.random.default_rng(2), 3))
    with pytest.raises(ValueError):
        snapshot.exemplars[0, 0] = 1.0


# ---------------------------------------------------------------------------
# Cache behaviour against a real database
# ---------------------------------------------------------------------------

def _gallery(app):
    with app.app_context():
        return identity_gallery.get_gallery(get_face_recognizer().get_model_signature())


def _create(app, name, face, **kwargs):
    with app.app_context():
        return PersonService.create_person(name=name, photos=[(face, "jpg", {})], **kwargs)["id"]


@pytest.fixture()
def enrolled(app, sample_face_bytes):
    identity_gallery.invalidate()
    pid = _create(app, "Ada Lovelace", sample_face_bytes)
    yield pid
    identity_gallery.invalidate()


def test_cache_hit_reuses_snapshot_without_an_embeddings_query(app, enrolled):
    first = _gallery(app)
    assert first.person_ids == (enrolled,)

    statements = []
    with app.app_context():
        get_db().set_trace_callback(statements.append)
        again = identity_gallery.get_gallery(get_face_recognizer().get_model_signature())
    assert again is first
    assert statements, "the token is still read on every frame"
    assert not [s for s in statements if "face_embeddings" in s]


def _second_image_id(app, pid):
    with app.app_context():
        return PersonService.get_person_images(pid)[-1]["id"]


WRITE_PATHS = {
    "create person": lambda app, pid, face: _create(app, "Grace Hopper", face),
    "rename person": lambda app, pid, face: PersonService.update_person_name(pid, "Ada King"),
    "add photo": lambda app, pid, face: PersonService.add_person_photo(pid, face, "jpg", {}),
    "replace image": lambda app, pid, face: PersonService.replace_person_image(pid, face, "jpg", {}),
    "delete person": lambda app, pid, face: PersonService.delete_person(pid),
    "re-index embeddings": lambda app, pid, face: DiagnosticsService.recompute_embeddings(),
}


@pytest.mark.parametrize("path", sorted(WRITE_PATHS))
def test_every_write_path_invalidates(app, enrolled, sample_face_bytes, path):
    before = _gallery(app)
    with app.app_context():
        WRITE_PATHS[path](app, enrolled, sample_face_bytes)
    after = _gallery(app)
    assert after is not before
    assert after.token != before.token


def test_delete_photo_invalidates(app, enrolled, sample_face_bytes):
    with app.app_context():
        PersonService.add_person_photo(enrolled, sample_face_bytes, "jpg", {})
    before = _gallery(app)
    assert before.photos_count == (2,)
    with app.app_context():
        assert PersonService.delete_person_image(enrolled, _second_image_id(app, enrolled))
    after = _gallery(app)
    assert after.photos_count == (1,)


def test_rename_is_visible_in_the_next_snapshot(app, enrolled):
    _gallery(app)
    with app.app_context():
        PersonService.update_person_name(enrolled, "Ada King")
    assert _gallery(app).names == ("Ada King",)


def _iso(moment):
    return moment.isoformat(timespec="seconds")


def test_retention_purge_invalidates(app, enrolled):
    with app.app_context():
        db = get_db()
        db.execute("UPDATE persons SET expires_at = ? WHERE id = ?",
                   (_iso(datetime.now(timezone.utc) - timedelta(minutes=5)), enrolled))
        db.commit()
    before = _gallery(app)
    assert len(before) == 0
    with app.app_context():
        assert RetentionService.purge_expired_profiles()["purged_count"] == 1
    assert _gallery(app).token != before.token


def test_backup_restore_invalidates(app, enrolled, sample_face_bytes):
    with app.app_context():
        archive, _ = BackupService.export_backup()
    _create(app, "Added After Backup", sample_face_bytes)
    assert len(_gallery(app)) == 2
    with app.app_context():
        BackupService.import_backup(archive.getvalue())
    assert _gallery(app).person_ids == (enrolled,)


def test_profile_drops_out_when_it_expires_with_no_write(
    app, client, sample_face_bytes, monkeypatch, verified_liveness
):
    """Expiry is time-based: the cache must notice it without any DB change ([H8] #82)."""
    identity_gallery.invalidate()
    frozen = datetime(2030, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    pid = _create(app, "Day Guest", sample_face_bytes, expires_at=_iso(frozen + timedelta(seconds=1)))

    def recognise():
        resp = client.post(
            "/api/recognize",
            data={
                "image": (io.BytesIO(sample_face_bytes), "p.jpg"),
                "stream_id": "expiry-gallery-01",
            },
            content_type="multipart/form-data",
        )
        assert resp.status_code == 200
        return resp.get_json()["faces"][0]

    monkeypatch.setattr(retention_service, "utc_now", lambda: frozen)
    face = recognise()
    assert (face["status"], face["person_id"]) == ("recognized", pid)
    cached = _gallery(app)

    monkeypatch.setattr(retention_service, "utc_now", lambda: frozen + timedelta(seconds=1))
    assert _gallery(app) is not cached
    assert recognise()["status"] != "recognized"
    identity_gallery.invalidate()


def test_other_model_signature_never_reuses_a_snapshot(app, enrolled):
    first = _gallery(app)
    with app.app_context():
        other = identity_gallery.get_gallery("some-other-model")
    assert other is not first
    assert len(other) == 0


# ---------------------------------------------------------------------------
# Latency budget: p95 < 5 ms at 500 identities x 5 photos
# ---------------------------------------------------------------------------

def test_matching_p95_under_5ms_at_500_identities():
    rng = np.random.default_rng(500)
    snapshot = snapshot_of(random_identities(rng, 500, photos_per_person=(5, 5)))
    probes = rng.normal(size=(3, 128)).astype(np.float32)  # a frame with three faces
    snapshot.match(probes)  # warm up BLAS
    timings = []
    coverage = Coverage.current()
    if coverage is not None:
        coverage.stop()
    try:
        for _ in range(200):
            start = time.perf_counter()
            snapshot.match(probes)
            timings.append((time.perf_counter() - start) * 1000)
    finally:
        if coverage is not None:
            coverage.start()
    assert float(np.percentile(timings, 95)) < 5.0


def test_benchmark_reports_the_matching_stage():
    from app.services.benchmark_service import BenchmarkService

    report = BenchmarkService.benchmark_matching(sizes=(1, 50), runs=5)
    assert [g["identities"] for g in report["galleries"]] == [1, 50]
    assert all(g["embeddings"] == g["identities"] * 5 for g in report["galleries"])
    assert all(0 <= g["p50_ms"] <= g["p95_ms"] for g in report["galleries"])
