"""[H8] #82: expired guests and stale-model embeddings are never matched, and the
retention purge runs on a schedule in exactly one process per database.

The clock is frozen by monkeypatching ``retention_service.utc_now``.
"""
import io
import logging
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.config import TestingConfig
from app.db import get_db
from app.services import retention_service
from app.services.person_service import PersonService
from app.services.retention_service import RetentionService
from app.validators import ValidationError


def _register(client, name, sample_face_bytes, **fields):
    data = {
        "name": name,
        "consent": "true",
        "image": (io.BytesIO(sample_face_bytes), "face.jpg"),
    }
    data.update(fields)
    resp = client.post("/api/persons", data=data, content_type="multipart/form-data")
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["person"]["id"]


def _recognize(client, sample_face_bytes):
    resp = client.post(
        "/api/recognize",
        data={
            "image": (io.BytesIO(sample_face_bytes), "probe.jpg"),
            "stream_id": "retention-stream-01",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["faces_count"] == 1
    return body["faces"][0]


def _set_expires_at(app, person_id, value):
    with app.app_context():
        db = get_db()
        db.execute("UPDATE persons SET expires_at = ? WHERE id = ?", (value, person_id))
        db.commit()


def _freeze(monkeypatch, moment):
    monkeypatch.setattr(retention_service, "utc_now", lambda: moment)


def _iso(moment):
    return moment.isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Matching: expired guests and stale signatures
# ---------------------------------------------------------------------------

def test_expired_guest_is_never_recognized(client, app, sample_face_bytes, verified_liveness):
    pid = _register(client, "Expired Guest", sample_face_bytes, is_guest="true")
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    _set_expires_at(app, pid, _iso(past))

    face = _recognize(client, sample_face_bytes)
    assert face["status"] != "recognized"
    assert face.get("person_id") != pid
    assert face["name"] != "Expired Guest"


def test_unexpired_guest_is_still_recognized(client, app, sample_face_bytes, verified_liveness):
    _register(client, "Current Guest", sample_face_bytes, is_guest="true", expires_in_days="5")

    face = _recognize(client, sample_face_bytes)
    assert face["status"] == "recognized"
    assert face["name"] == "Current Guest"


def test_stale_signature_embeddings_are_excluded_until_reindexed(
    client, app, sample_face_bytes, verified_liveness
):
    _register(client, "Legacy Person", sample_face_bytes)
    with app.app_context():
        db = get_db()
        db.execute("UPDATE face_embeddings SET model_signature = 'legacy-v1'")
        db.commit()

    face = _recognize(client, sample_face_bytes)
    assert face["status"] != "recognized"

    resp = client.post("/api/diagnostics/reindex-embeddings")
    assert resp.status_code == 200

    face = _recognize(client, sample_face_bytes)
    assert face["status"] == "recognized"
    assert face["name"] == "Legacy Person"


def test_gallery_honours_expiry_with_frozen_clock(client, app, sample_face_bytes, monkeypatch):
    pid = _register(client, "Boundary Guest", sample_face_bytes, is_guest="true")
    frozen = datetime(2030, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    _set_expires_at(app, pid, _iso(frozen + timedelta(seconds=1)))

    with app.app_context():
        _freeze(monkeypatch, frozen)
        ids = [g["person_id"] for g in PersonService.get_registered_identities_gallery()]
        assert pid in ids

        _freeze(monkeypatch, frozen + timedelta(seconds=1))
        ids = [g["person_id"] for g in PersonService.get_registered_identities_gallery()]
        assert pid not in ids, "a profile expires at its expires_at instant"


# ---------------------------------------------------------------------------
# Purge: what it deletes, idempotency, history retention, audit event
# ---------------------------------------------------------------------------

def _insert_log(db, person_id, timestamp):
    db.execute(
        "INSERT INTO recognition_logs (person_id, timestamp, confidence, expression, thumbnail_enc) "
        "VALUES (?, ?, 0.9, 'neutral', x'00')",
        (person_id, timestamp),
    )


def test_purge_removes_profile_photos_embeddings_and_their_history(client, app, sample_face_bytes, caplog):
    expired_id = _register(client, "Lapsed Consent", sample_face_bytes, is_guest="true")
    kept_id = _register(client, "Still Consented", sample_face_bytes, is_guest="true")
    _set_expires_at(app, expired_id, _iso(datetime.now(timezone.utc) - timedelta(seconds=1)))

    with app.app_context():
        db = get_db()
        photo_path, _ = PersonService.get_person_image_file(expired_id)
        assert os.path.exists(photo_path)
        recent = _iso(datetime.now(timezone.utc))
        _insert_log(db, expired_id, recent)
        _insert_log(db, kept_id, recent)
        db.commit()

        caplog.set_level(logging.INFO, logger="app.audit")
        result = RetentionService.purge_expired_profiles(trigger="scheduled")

        assert result["purged_count"] == 1
        assert [p["id"] for p in result["purged_persons"]] == [expired_id]
        assert result["trigger"] == "scheduled"
        assert PersonService.get_person(expired_id) is None
        assert not os.path.exists(photo_path)
        for table in ("facial_images", "face_embeddings", "recognition_logs"):
            count = db.execute(f"SELECT COUNT(*) FROM {table} WHERE person_id = ?", (expired_id,)).fetchone()[0]
            assert count == 0, table
        # The lapsed person's history is not left behind as orphaned rows either.
        assert db.execute("SELECT COUNT(*) FROM recognition_logs WHERE person_id IS NULL").fetchone()[0] == 0

        assert PersonService.get_person(kept_id) is not None
        assert db.execute("SELECT COUNT(*) FROM recognition_logs WHERE person_id = ?", (kept_id,)).fetchone()[0] == 1

    audits = [r for r in caplog.records if getattr(r, "event_type", None) == "retention_purge"]
    assert len(audits) == 1
    assert audits[0].audit["person_ids"] == [expired_id]
    assert audits[0].audit["trigger"] == "scheduled"
    assert "Lapsed Consent" not in audits[0].getMessage()
    assert "Lapsed Consent" not in str(audits[0].audit)


def test_purge_is_idempotent(client, app, sample_face_bytes):
    pid = _register(client, "Purge Twice", sample_face_bytes, is_guest="true")
    _set_expires_at(app, pid, _iso(datetime.now(timezone.utc) - timedelta(minutes=1)))

    with app.app_context():
        first = RetentionService.purge_expired_profiles()
        second = RetentionService.purge_expired_profiles()
    assert first["purged_count"] == 1
    assert second["purged_count"] == 0
    assert second["status"] == "ok"


def test_purge_skips_a_profile_another_run_already_deleted(client, app, sample_face_bytes, monkeypatch):
    pid = _register(client, "Raced", sample_face_bytes, is_guest="true")
    _set_expires_at(app, pid, _iso(datetime.now(timezone.utc) - timedelta(minutes=1)))

    with app.app_context():
        candidates = RetentionService.get_expired_candidates()
        PersonService.delete_person(pid)  # a concurrent run got there first
        monkeypatch.setattr(RetentionService, "get_expired_candidates", classmethod(lambda cls: candidates))
        result = RetentionService.purge_expired_profiles()
    assert result["status"] == "ok"
    assert result["purged_count"] == 0


def test_history_older_than_retention_days_is_deleted(app, monkeypatch):
    app.config["DATA_RETENTION_DAYS"] = 7
    frozen = datetime(2030, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    _freeze(monkeypatch, frozen)

    with app.app_context():
        db = get_db()
        _insert_log(db, None, _iso(frozen - timedelta(days=7, seconds=1)))  # outside the window
        _insert_log(db, None, _iso(frozen - timedelta(days=6, hours=23)))   # inside the window
        db.commit()

        dry = RetentionService.purge_expired_profiles(dry_run=True)
        assert dry["history_candidates_count"] == 1
        assert db.execute("SELECT COUNT(*) FROM recognition_logs").fetchone()[0] == 2

        result = RetentionService.purge_expired_profiles()
        assert result["history_purged_count"] == 1
        remaining = [r[0] for r in db.execute("SELECT timestamp FROM recognition_logs").fetchall()]
        assert remaining == [_iso(frozen - timedelta(days=6, hours=23))]


def test_history_is_kept_forever_when_retention_days_is_zero(app):
    app.config["DATA_RETENTION_DAYS"] = 0
    with app.app_context():
        db = get_db()
        _insert_log(db, None, "2000-01-01T00:00:00+00:00")
        db.commit()
        result = RetentionService.purge_expired_profiles()
        assert result["history_purged_count"] == 0
        assert db.execute("SELECT COUNT(*) FROM recognition_logs").fetchone()[0] == 1


def test_purge_api_keeps_existing_fields(client):
    resp = client.post("/api/retention/purge")
    assert resp.status_code == 200
    result = resp.get_json()["result"]
    for key in ("status", "purged_count", "purged_persons", "timestamp", "history_purged_count"):
        assert key in result
    assert result["trigger"] == "manual"


# ---------------------------------------------------------------------------
# expires_at normalisation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2026-12-24T00:00:00Z", "2026-12-24T00:00:00+00:00"),
        ("2026-12-24 00:00:00", "2026-12-24T00:00:00+00:00"),
        ("2026-12-24", "2026-12-24T00:00:00+00:00"),
        ("2026-12-24T05:30:00+05:30", "2026-12-24T00:00:00+00:00"),
        ("2026-12-24T00:00:00.123456+00:00", "2026-12-24T00:00:00+00:00"),
    ],
)
def test_expires_at_is_normalized_to_utc_iso(raw, expected):
    assert retention_service.normalize_expires_at(raw) == expected


@pytest.mark.parametrize("raw", ["next tuesday", "2026-13-40", "   "])
def test_invalid_expires_at_is_rejected(raw):
    with pytest.raises(ValidationError):
        retention_service.normalize_expires_at(raw)


def test_api_rejects_invalid_expires_at_without_saving(client, app, sample_face_bytes):
    resp = client.post(
        "/api/persons",
        data={
            "name": "Bad Expiry",
            "consent": "true",
            "is_guest": "true",
            "expires_at": "not-a-date",
            "image": (io.BytesIO(sample_face_bytes), "face.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 0
    upload_dir = app.config["UPLOAD_DIR"]
    assert not os.path.isdir(upload_dir) or os.listdir(upload_dir) == []


def test_migration_normalizes_legacy_expiry_values(tmp_path):
    from app.services.migration_service import _normalize_persons_expires_at

    conn = sqlite3.connect(tmp_path / "legacy.db")
    conn.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, expires_at TEXT)")
    conn.executemany(
        "INSERT INTO persons (id, expires_at) VALUES (?, ?)",
        [(1, "2026-12-24 00:00:00"), (2, "garbage"), (3, None), (4, "2026-12-24T00:00:00+00:00")],
    )
    _normalize_persons_expires_at(conn)
    rows = dict(conn.execute("SELECT id, expires_at FROM persons").fetchall())
    assert rows == {1: "2026-12-24T00:00:00+00:00", 2: "garbage", 3: None, 4: "2026-12-24T00:00:00+00:00"}
    conn.close()


# ---------------------------------------------------------------------------
# Scheduler and single-runner lease
# ---------------------------------------------------------------------------

def _shared_db_app(tmp_path, **overrides):
    attrs = {
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "shared.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
    }
    attrs.update(overrides)
    return create_app(type("SharedCfg", (TestingConfig,), attrs))


def _stub_purge(monkeypatch, runs=None):
    def fake(cls, dry_run=False, trigger="manual"):
        if runs is not None:
            runs.append(trigger)
        return {}

    monkeypatch.setattr(RetentionService, "purge_expired_profiles", classmethod(fake))


def test_only_one_instance_runs_the_purge_and_takeover_after_expiry(tmp_path, monkeypatch):
    from app.services.scheduler_service import MaintenanceScheduler, get_last_run_at

    app_a = _shared_db_app(tmp_path)
    app_b = _shared_db_app(tmp_path)
    sched_a, sched_b = MaintenanceScheduler(app_a), MaintenanceScheduler(app_b)
    assert sched_a.owner != sched_b.owner

    runs = []
    _stub_purge(monkeypatch, runs)
    frozen = datetime(2030, 1, 1, tzinfo=timezone.utc)
    _freeze(monkeypatch, frozen)

    assert sched_a.run_once() is True
    assert sched_b.run_once() is False
    assert sched_a.run_once() is True  # the holder renews
    assert sched_b.run_once() is False
    assert runs == ["scheduled", "scheduled"]

    # A dies without releasing: B takes over only once A's lease has expired.
    _freeze(monkeypatch, frozen + timedelta(seconds=sched_a.lease_ttl - 1))
    assert sched_b.run_once() is False
    _freeze(monkeypatch, frozen + timedelta(seconds=sched_a.lease_ttl + 1))
    assert sched_b.run_once() is True
    assert sched_a.run_once() is False
    assert len(runs) == 3

    with app_b.app_context():
        assert get_last_run_at(get_db()) == _iso(frozen + timedelta(seconds=sched_a.lease_ttl + 1))


def test_stopping_releases_the_lease_for_immediate_takeover(tmp_path, monkeypatch):
    from app.services.scheduler_service import MaintenanceScheduler

    _stub_purge(monkeypatch)
    sched_a = MaintenanceScheduler(_shared_db_app(tmp_path))
    sched_b = MaintenanceScheduler(_shared_db_app(tmp_path))
    assert sched_a.run_once() is True
    sched_a.stop()
    assert sched_b.run_once() is True


def test_scheduled_run_purges_an_expired_guest_end_to_end(client, app, sample_face_bytes):
    from app.services.scheduler_service import MaintenanceScheduler

    pid = _register(client, "Scheduled Purge", sample_face_bytes, is_guest="true")
    _set_expires_at(app, pid, _iso(datetime.now(timezone.utc) - timedelta(seconds=1)))

    assert MaintenanceScheduler(app).run_once() is True
    with app.app_context():
        assert PersonService.get_person(pid) is None


def test_scheduler_thread_runs_and_stops(tmp_path, monkeypatch):
    from app.services.scheduler_service import MaintenanceScheduler

    scheduler = MaintenanceScheduler(_shared_db_app(tmp_path))
    scheduler.initial_delay = 0
    ran = threading.Event()
    monkeypatch.setattr(scheduler, "run_once", lambda: ran.set() or True)

    scheduler.start()
    try:
        assert ran.wait(5), "the first tick did not run"
        assert scheduler.is_running
    finally:
        scheduler.stop(timeout=5)
    assert not scheduler.is_running


def test_scheduler_does_not_start_under_test_or_when_disabled(tmp_path):
    from app.services.scheduler_service import EXTENSION_KEY, start_maintenance_scheduler

    assert start_maintenance_scheduler(_shared_db_app(tmp_path)) is None

    disabled = _shared_db_app(tmp_path, TESTING=False, RETENTION_SCHEDULER_ENABLED=False)
    assert start_maintenance_scheduler(disabled) is None
    assert EXTENSION_KEY not in disabled.extensions


def test_scheduler_starts_in_a_normal_app(tmp_path):
    from app.services.scheduler_service import EXTENSION_KEY

    app = _shared_db_app(
        tmp_path, TESTING=False, RETENTION_SCHEDULER_ENABLED=True,
        RETENTION_SCHEDULER_INITIAL_DELAY_SECONDS=3600,
    )
    scheduler = app.extensions[EXTENSION_KEY]
    try:
        assert scheduler.is_running
        assert scheduler.interval == 3600
    finally:
        scheduler.stop(timeout=5)


def test_interval_has_a_floor_of_sixty_seconds(tmp_path):
    from app.services.scheduler_service import MaintenanceScheduler

    app = _shared_db_app(tmp_path, RETENTION_PURGE_INTERVAL_SECONDS=1)
    assert MaintenanceScheduler(app).interval == 60


def test_diagnostics_reports_retention_and_stale_embeddings(client, app, sample_face_bytes):
    pid = _register(client, "Diag Guest", sample_face_bytes, is_guest="true")
    _set_expires_at(app, pid, _iso(datetime.now(timezone.utc) - timedelta(seconds=1)))
    with app.app_context():
        db = get_db()
        db.execute("UPDATE face_embeddings SET model_signature = 'legacy-v1'")
        db.commit()

    data = client.get("/api/diagnostics").get_json()
    assert data["models"]["face_recognizer"]["legacy_embeddings_count"] == 1
    assert data["models"]["face_recognizer"]["needs_reindexing"] is True
    retention = data["retention"]
    assert retention["expired_pending_count"] == 1
    assert retention["interval_seconds"] == 3600
    assert retention["last_purge_at"] is None
    assert retention["scheduler_running_in_this_process"] is False
