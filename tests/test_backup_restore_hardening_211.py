"""[I6] #211: staged restore, orphan cleanup, erasure ledger export, production rules."""
import io
import json
import os
import zipfile

import pytest

import app.services.backup_service as backup_service
from app.db import get_db
from app.services.backup_service import BackupService, export_ledger, import_ledger, parse_ledger
from app.services.image_encryption_service import MAGIC_HEADER_V3, ImageEncryptionService
from app.services.person_service import PersonService
from app.validators import ValidationError
from tests.biometric_helpers import enroll, gallery_centroids, make_app
from tests.conftest import ADMIN_TEST_PASSCODE

KEY = "shared-instance-key-" + "k" * 32


def _export(app) -> bytes:
    with app.app_context():
        buf, _ = BackupService.export_backup()
    return buf.getvalue()


def _person_ids(app):
    with app.app_context():
        return {row[0] for row in get_db().execute("SELECT id FROM persons")}


def _face_files(app):
    return sorted(os.listdir(app.config["UPLOAD_DIR"]))


def _leftovers(app):
    """Staging directories a restore must never leave behind."""
    places = {app.config["DATA_DIR"], os.path.dirname(os.path.abspath(app.config["UPLOAD_DIR"]))}
    return [
        name
        for place in places
        for name in os.listdir(place)
        if name.startswith((".restore-", ".faces-"))
    ]


# ---- Staged, atomic restore -------------------------------------------------------------


def test_restore_removes_photos_of_people_enrolled_after_the_backup(tmp_path):
    app = make_app(tmp_path / "data")
    with app.app_context():
        ada, _, _ = enroll("Ada", seed=1)
    archive = _export(app)
    ada_files = _face_files(app)
    with app.app_context():
        enroll("Bob", seed=2)
    assert len(_face_files(app)) == 2

    with app.app_context():
        result = BackupService.import_backup(archive)
    assert result["persons_restored"] == 1
    assert _person_ids(app) == {ada}
    assert _face_files(app) == ada_files  # Bob's photo did not survive as an orphan.
    assert _leftovers(app) == []
    assert app.test_client().get(f"/api/persons/{ada}/image").status_code == 200


def test_a_failure_while_staging_leaves_live_data_untouched(tmp_path, monkeypatch):
    app = make_app(tmp_path / "data")
    with app.app_context():
        enroll("Ada", seed=1)
    archive = _export(app)
    with app.app_context():
        bob, _, _ = enroll("Bob", seed=2)
    before_ids, before_files = _person_ids(app), _face_files(app)

    def boom(_faces_dir):
        raise RuntimeError("disk full")

    monkeypatch.setattr(BackupService, "_encrypt_plaintext_photos", staticmethod(boom))
    with app.app_context(), pytest.raises(RuntimeError):
        BackupService.import_backup(archive)
    assert _person_ids(app) == before_ids
    assert _face_files(app) == before_files
    assert _leftovers(app) == []
    assert app.test_client().get(f"/api/persons/{bob}/image").status_code == 200


def test_a_failed_database_swap_puts_the_old_photos_back(tmp_path, monkeypatch):
    app = make_app(tmp_path / "data")
    with app.app_context():
        enroll("Ada", seed=1)
    archive = _export(app)
    with app.app_context():
        bob, _, _ = enroll("Bob", seed=2)
    before_ids, before_files = _person_ids(app), _face_files(app)
    live_db = os.path.abspath(app.config["DATABASE_PATH"])
    real_connect = backup_service.connect
    state = {"armed": False}

    def flaky_connect(path, **kwargs):
        # Fail when the swap opens the live database, after the photos moved.
        if state["armed"] and os.path.abspath(path) == live_db:
            raise OSError("database is locked")
        return real_connect(path, **kwargs)

    real_reapply = backup_service._reapply_erasures

    def arm_after_staging(*args, **kwargs):
        result = real_reapply(*args, **kwargs)
        state["armed"] = True
        return result

    monkeypatch.setattr(backup_service, "connect", flaky_connect)
    monkeypatch.setattr(backup_service, "_reapply_erasures", arm_after_staging)
    with app.app_context(), pytest.raises(OSError):
        BackupService.import_backup(archive)
    assert _person_ids(app) == before_ids
    assert _face_files(app) == before_files
    assert _leftovers(app) == []
    assert app.test_client().get(f"/api/persons/{bob}/image").status_code == 200


def test_only_one_restore_runs_at_a_time(tmp_path):
    app = make_app(tmp_path / "data")
    archive = _export(app)
    assert backup_service._RESTORE_LOCK.acquire(blocking=False)
    try:
        with app.app_context(), pytest.raises(ValidationError, match="Another restore"):
            BackupService.import_backup(archive)
    finally:
        backup_service._RESTORE_LOCK.release()


def test_plaintext_photos_from_old_backups_are_encrypted_in_the_stage(tmp_path):
    app = make_app(tmp_path / "data")
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "old.jpg").write_bytes(b"\xff\xd8 plaintext face")
    with app.app_context():
        assert BackupService._encrypt_plaintext_photos(str(stage)) == 1
        data = (stage / "old.jpg").read_bytes()
        assert data.startswith(MAGIC_HEADER_V3)
        assert ImageEncryptionService.read_image_file(str(stage / "old.jpg")) == b"\xff\xd8 plaintext face"


# ---- Erasure ledger for a fresh instance ------------------------------------------------


def test_fresh_instance_restore_warns_and_a_ledger_keeps_erased_people_erased(tmp_path):
    old = make_app(tmp_path / "old", ENCRYPTION_KEY=KEY)
    with old.app_context():
        ada, _, _ = enroll("Ada", seed=1)
        bob, _, _ = enroll("Bob", seed=2)
    archive = _export(old)  # Made while Bob was still enrolled.
    with old.app_context():
        PersonService.erase_person(bob)
        ledger = export_ledger()
    assert b"Bob" not in ledger and b"Ada" not in ledger

    # The old server is lost. Without the ledger, Bob comes back, with a warning.
    blind = make_app(tmp_path / "blind", ENCRYPTION_KEY=KEY)
    with blind.app_context():
        result = BackupService.import_backup(archive)
    assert _person_ids(blind) == {ada, bob}
    assert "no erasure record" in result["warning"]

    # With the ledger, he stays erased.
    fresh = make_app(tmp_path / "fresh", ENCRYPTION_KEY=KEY)
    with fresh.app_context():
        result = BackupService.import_backup(archive, ledger_bytes=ledger)
        assert bob not in gallery_centroids()
    assert result["re_erased"] == 1
    assert _person_ids(fresh) == {ada}
    assert "no erasure record" not in result.get("warning", "")

    # Importing the ledger afterwards repairs the blind restore too.
    with blind.app_context():
        assert import_ledger(ledger) == {"entries_added": 1, "re_erased": 1}
    assert _person_ids(blind) == {ada}


def test_a_tampered_or_foreign_ledger_is_refused(tmp_path):
    app = make_app(tmp_path / "data", ENCRYPTION_KEY=KEY)
    with app.app_context():
        bob, _, _ = enroll("Bob", seed=2)
        PersonService.erase_person(bob)
        ledger = json.loads(export_ledger())
        ledger["entries"].append(["0" * 64, "2026-01-01T00:00:00+00:00", "deleted"])
        with pytest.raises(ValidationError, match="Erasure ledger signature is invalid"):
            parse_ledger(json.dumps(ledger).encode())
        with pytest.raises(ValidationError, match="not an AARVI erasure ledger"):
            parse_ledger(json.dumps({"kind": "something-else"}).encode())
    other = make_app(tmp_path / "other", ENCRYPTION_KEY="another-key-" + "z" * 32)
    with app.app_context():
        genuine = export_ledger()
    with other.app_context(), pytest.raises(ValidationError, match="different encryption key"):
        parse_ledger(genuine)


def test_ledger_cli_round_trip(tmp_path):
    app = make_app(tmp_path / "data", ENCRYPTION_KEY=KEY)
    with app.app_context():
        bob, _, _ = enroll("Bob", seed=2)
        PersonService.erase_person(bob)
    path = tmp_path / "ledger.json"
    runner = app.test_cli_runner()
    assert runner.invoke(args=["ledger", "export", str(path)]).exit_code == 0
    assert parse_ledger_in(app, path.read_bytes())
    result = runner.invoke(args=["ledger", "import", str(path)])
    assert result.exit_code == 0, result.output
    assert "Added 0 erasure record(s)" in result.output


def parse_ledger_in(app, raw):
    with app.app_context():
        return parse_ledger(raw)


# ---- Production rules, export contents, upload size --------------------------------------


def test_unsigned_imports_are_refused_in_production(tmp_path):
    app = make_app(tmp_path / "data")
    app.config["APP_ENV"] = "production"
    with app.app_context(), pytest.raises(ValidationError, match="Unsigned backups cannot be imported in production"):
        BackupService.import_backup(b"PK\x05\x06" + b"\0" * 18, allow_unsigned=True)


def test_export_contains_only_stored_photos(tmp_path):
    app = make_app(tmp_path / "data")
    with app.app_context():
        enroll("Ada", seed=1)
    upload_dir = app.config["UPLOAD_DIR"]
    for junk in ("photo.jpg.tmp_123_abcd", ".DS_Store"):
        with open(os.path.join(upload_dir, junk), "wb") as f:
            f.write(b"junk")
    with zipfile.ZipFile(io.BytesIO(_export(app))) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    assert len(manifest["files"]) == 1
    assert all(".tmp" not in name and "DS_Store" not in name for name in manifest["files"])


def _multipart_backup(size):
    """A multipart body held in memory: the test client spools a large `data=`
    dict to a temporary file that it never closes."""
    boundary = "aarvi-test-boundary"
    head = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"backup\"; filename=\"backup.zip\"\r\n"
        "Content-Type: application/zip\r\n\r\n"
    ).encode()
    body = head + b"\0" * size + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def test_backup_upload_above_the_global_10mb_limit_reaches_the_restore(tmp_path):
    app = make_app(tmp_path / "data", ADMIN_PASSCODE=ADMIN_TEST_PASSCODE)
    client = app.test_client()
    assert client.post("/api/auth/login", json={"passcode": ADMIN_TEST_PASSCODE}).status_code == 200
    body, content_type = _multipart_backup(20 * 1024 * 1024)
    resp = client.post("/api/database/import", data=body, content_type=content_type)
    # Parsed and rejected as "not a ZIP" by the service, not cut off with 413 by the 10 MB limit.
    assert resp.status_code == 400, resp.get_json()
    assert "Invalid ZIP archive" in resp.get_json()["error"]["message"]

    body, content_type = _multipart_backup(52 * 1024 * 1024)
    resp = client.post("/api/database/import", data=body, content_type=content_type)
    assert resp.status_code == 413
