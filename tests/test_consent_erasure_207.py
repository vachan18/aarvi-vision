"""[H15] Issue #207: consent withdrawal and complete erasure of a person's biometric data."""
import os
from datetime import datetime, timedelta, timezone

from app.db import get_db
from app.services.backup_service import BackupService
from app.services.person_service import PersonService, erasure_fingerprint
from app.services.recognition_log_service import RecognitionLogService
from app.services.retention_service import RetentionService
from tests.biometric_helpers import data_url, enroll, gallery_centroids, jpeg, make_app
from tests.conftest import ADMIN_TEST_PASSCODE
from tests.test_csrf_origin_policy import CROSS_SITE

NAME = "Philippa Wexcombe"
TABLES = ("persons", "facial_images", "face_embeddings", "recognition_logs")


def _person_with_history(app, name=NAME, seed=4):
    """A person with a photo, an embedding and two history rows with thumbnails."""
    with app.app_context():
        pid, _, _ = enroll(name, seed=seed)
        for _ in range(2):
            RecognitionLogService.log_recognition(person_id=pid, thumbnail_data=data_url(jpeg()), force=True)
        photo_path, _ = PersonService.get_person_image_file(pid)
    assert os.path.exists(photo_path)
    return pid, photo_path


def _rows_for(app, pid):
    with app.app_context():
        db = get_db()
        counts = {
            table: db.execute(
                f"SELECT COUNT(*) FROM {table} WHERE {'id' if table == 'persons' else 'person_id'} = ?", (pid,)
            ).fetchone()[0]
            for table in TABLES
        }
        counts["orphaned_history"] = db.execute(
            "SELECT COUNT(*) FROM recognition_logs WHERE person_id IS NULL"
        ).fetchone()[0]
    return counts


def _assert_erased(app, pid, photo_path):
    assert all(count == 0 for count in _rows_for(app, pid).values()), _rows_for(app, pid)
    assert not os.path.exists(photo_path)
    with app.app_context():
        assert pid not in gallery_centroids()


def test_withdraw_erases_everything_and_returns_a_receipt_without_the_name(app, client):
    pid, photo_path = _person_with_history(app)
    with app.app_context():
        assert pid in gallery_centroids()

    resp = client.post(f"/api/persons/{pid}/consent/withdraw")
    assert resp.status_code == 200, resp.get_json()
    receipt = resp.get_json()["erasure"]
    assert receipt["reason"] == "consent_withdrawn"
    assert receipt["photos_deleted"] == 1 and receipt["history_deleted"] == 2
    assert NAME not in resp.get_data(as_text=True)
    _assert_erased(app, pid, photo_path)

    with app.app_context():
        ledger = [tuple(r) for r in get_db().execute("SELECT person_fingerprint, reason FROM erasure_ledger")]
    assert ledger == [(receipt["fingerprint"], "consent_withdrawn")]


def test_plain_delete_also_removes_history_thumbnails(app, client):
    # Before #207 the FK nulled person_id and the face thumbnails stayed in history.
    pid, photo_path = _person_with_history(app)
    assert client.delete(f"/api/persons/{pid}").status_code == 200
    _assert_erased(app, pid, photo_path)


def test_erased_name_is_not_left_in_the_database_file(app, client):
    pid, _ = _person_with_history(app)
    with open(app.config["DATABASE_PATH"], "rb") as f:
        assert NAME.encode() in f.read()
    assert client.post(f"/api/persons/{pid}/consent/withdraw").status_code == 200
    with open(app.config["DATABASE_PATH"], "rb") as f:
        assert NAME.encode() not in f.read()  # secure_delete zeroes the freed cells.


def test_second_withdraw_and_unknown_person_are_404(app, client):
    pid, _ = _person_with_history(app)
    assert client.post(f"/api/persons/{pid}/consent/withdraw").status_code == 200
    assert client.post(f"/api/persons/{pid}/consent/withdraw").status_code == 404
    assert client.post("/api/persons/99999/consent/withdraw").status_code == 404


def test_restoring_an_older_backup_does_not_bring_an_erased_person_back(tmp_path):
    app = make_app(tmp_path / "data")
    pid, photo_path = _person_with_history(app)
    keeper, _ = _person_with_history(app, name="Kept Person", seed=6)
    with app.app_context():
        archive = BackupService.export_backup()[0].getvalue()

    client = app.test_client()
    assert client.post(f"/api/persons/{pid}/consent/withdraw").status_code == 200

    with app.app_context():
        result = BackupService.import_backup(archive)
    assert result["re_erased"] == 1 and result["persons_restored"] == 1
    _assert_erased(app, pid, photo_path)
    with app.app_context():
        assert PersonService.get_person(keeper) is not None
        assert get_db().execute("SELECT COUNT(*) FROM erasure_ledger").fetchone()[0] == 1


def test_fingerprint_holds_no_personal_data_and_tracks_the_record():
    a = erasure_fingerprint(1, "2026-12-01T10:00:00+00:00", "2026-12-01T10:00:00+00:00")
    assert len(a) == 64 and NAME not in a
    # The same id reused by a later, different person does not match.
    assert a != erasure_fingerprint(1, "2026-12-05T09:00:00+00:00", "2026-12-05T09:00:00+00:00")


def test_retention_purge_uses_the_same_erasure(app):
    pid, photo_path = _person_with_history(app)
    with app.app_context():
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        get_db().execute("UPDATE persons SET expires_at = ? WHERE id = ?", (past, pid))
        get_db().commit()
        result = RetentionService.purge_expired_profiles()
        assert result["purged_count"] == 1
        reasons = [r[0] for r in get_db().execute("SELECT reason FROM erasure_ledger")]
    assert reasons == ["retention_expired"]
    _assert_erased(app, pid, photo_path)


def test_cli_erase(app):
    pid, photo_path = _person_with_history(app)
    result = app.test_cli_runner().invoke(args=["persons", "erase", str(pid)])
    assert result.exit_code == 0, result.output
    assert NAME not in result.output
    _assert_erased(app, pid, photo_path)
    missing = app.test_cli_runner().invoke(args=["persons", "erase", str(pid)])
    assert missing.exit_code != 0 and "not found" in missing.output


def test_withdraw_requires_admin(protected_app, protected_client):
    pid, photo_path = _person_with_history(protected_app)
    refused = protected_client.post(f"/api/persons/{pid}/consent/withdraw")
    assert refused.status_code == 403
    assert _rows_for(protected_app, pid)["persons"] == 1

    login = protected_client.post("/api/auth/login", json={"passcode": ADMIN_TEST_PASSCODE})
    assert login.status_code == 200
    assert protected_client.post(f"/api/persons/{pid}/consent/withdraw").status_code == 200
    _assert_erased(protected_app, pid, photo_path)


def test_cross_site_withdraw_is_rejected(app, client):
    pid, _ = _person_with_history(app)
    resp = client.post(f"/api/persons/{pid}/consent/withdraw", headers=CROSS_SITE)
    assert resp.status_code == 403 and resp.get_json()["error"]["reason"] == "csrf_failed"
    assert _rows_for(app, pid)["persons"] == 1
