"""[H7] Issue #81: recognition-log face thumbnails are encrypted at rest.

Covers the HISTORY_THUMBNAILS policy, the encrypted column, the thumbnail endpoint,
the migration of pre-#81 plaintext rows (raw-row and raw-file inspection, idempotency),
backup export/restore and photo-key rotation.
"""
import base64
import io
import json
import os
import sqlite3
import zipfile

import cv2
import numpy as np
import pytest

from app import create_app
from app.config import TestingConfig
from app.db import SCHEMA_SQL, get_db
from app.services.image_encryption_service import (
    EncryptionKeyError,
    MAGIC_HEADER_V3,
    PREVIOUS_KEY_FILE_NAME,
    ImageEncryptionService,
    PhotoKey,
)
from app.services.recognition_log_service import RecognitionLogService
from tests.backup_helpers import open_payload

NOW = "2026-11-23T10:00:00+00:00"


def _jpeg(color=(0, 128, 255)) -> bytes:
    img = np.zeros((40, 40, 3), dtype=np.uint8)
    img[:] = color
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    return enc.tobytes()


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


def _make_app(tmp_path, **overrides):
    attrs = {
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "test.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
        **overrides,
    }
    return create_app(type("H7Config", (TestingConfig,), attrs))


def _add_person(db, name="Ada") -> int:
    cur = db.execute(
        "INSERT INTO persons (name, created_at, updated_at) VALUES (?, ?, ?)", (name, NOW, NOW)
    )
    db.commit()
    return cur.lastrowid


def _columns(conn) -> set:
    return {row[1] for row in conn.execute("PRAGMA table_info(recognition_logs)").fetchall()}


def _build_legacy_db(path: str, rows) -> None:
    """A pre-#81 database: plaintext ``thumbnail TEXT`` column, no schema_version table."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_SQL.replace("thumbnail_enc BLOB", "thumbnail TEXT"))
    conn.execute(
        "INSERT INTO persons (id, name, created_at, updated_at) VALUES (1, 'Known', ?, ?)", (NOW, NOW)
    )
    for person_id, thumb in rows:
        conn.execute(
            "INSERT INTO recognition_logs (person_id, timestamp, confidence, expression, thumbnail) "
            "VALUES (?, ?, 0.9, 'neutral', ?)",
            (person_id, NOW, thumb),
        )
    conn.commit()
    conn.close()


# --------------------------------------------------------------------------- #
# Policy and storage of new events
# --------------------------------------------------------------------------- #
def test_default_policy_is_known_only(app):
    assert app.config["HISTORY_THUMBNAILS"] == "known_only"


def test_invalid_policy_fails_at_startup(tmp_path):
    with pytest.raises(ValueError, match="HISTORY_THUMBNAILS"):
        _make_app(tmp_path, HISTORY_THUMBNAILS="sometimes")


@pytest.mark.parametrize(
    "policy, known, stored",
    [
        ("known_only", True, True),
        ("known_only", False, False),
        ("all", True, True),
        ("all", False, True),
        ("off", True, False),
        ("off", False, False),
    ],
)
def test_policy_decides_which_events_keep_a_thumbnail(app, policy, known, stored):
    app.config["HISTORY_THUMBNAILS"] = policy
    with app.app_context():
        pid = _add_person(get_db()) if known else None
        entry = RecognitionLogService.log_recognition(
            person_id=pid, thumbnail_data=_data_url(_jpeg()), force=True
        )
        blob = get_db().execute(
            "SELECT thumbnail_enc FROM recognition_logs WHERE id = ?", (entry["id"],)
        ).fetchone()[0]
    assert (blob is not None) is stored
    assert (entry["thumbnail_url"] is not None) is stored


def test_new_thumbnail_is_stored_encrypted_never_plaintext(app):
    jpeg = _jpeg()
    with app.app_context():
        pid = _add_person(get_db())
        img = np.full((120, 120, 3), 200, dtype=np.uint8)
        entry = RecognitionLogService.log_recognition(
            person_id=pid, image_bgr=img, box=[10, 10, 50, 50], force=True
        )
        entry2 = RecognitionLogService.log_recognition(
            person_id=pid, thumbnail_data=_data_url(jpeg), force=True
        )
        rows = get_db().execute("SELECT id, thumbnail_enc FROM recognition_logs").fetchall()
        assert len(rows) == 2
        for row in rows:
            assert bytes(row["thumbnail_enc"]).startswith(MAGIC_HEADER_V3)
        assert RecognitionLogService.get_thumbnail(entry2["id"]) == jpeg
        assert RecognitionLogService.get_thumbnail(entry["id"]).startswith(b"\xff\xd8\xff")
        assert "thumbnail" not in _columns(get_db())


def test_non_jpeg_thumbnail_data_is_ignored(app):
    with app.app_context():
        pid = _add_person(get_db())
        entry = RecognitionLogService.log_recognition(
            person_id=pid, thumbnail_data="data:image/jpeg;base64,AAAA", force=True
        )
    assert entry["thumbnail_url"] is None


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
def test_thumbnail_endpoint_serves_decrypted_jpeg_with_private_headers(app, client):
    jpeg = _jpeg()
    with app.app_context():
        pid = _add_person(get_db())
        entry = RecognitionLogService.log_recognition(
            person_id=pid, thumbnail_data=_data_url(jpeg), force=True
        )

    resp = client.get(entry["thumbnail_url"])
    assert resp.status_code == 200
    assert resp.mimetype == "image/jpeg"
    assert resp.data == jpeg
    # Same final headers as person images: the app forces no-store on every /api response.
    assert resp.headers["Cache-Control"] == "no-store"
    assert resp.headers["Pragma"] == "no-cache"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


def test_thumbnail_endpoint_404s(app, client):
    with app.app_context():
        entry = RecognitionLogService.log_recognition(person_id=None, force=True)
    assert client.get(f"/api/history/{entry['id']}/thumbnail").status_code == 404
    assert client.get("/api/history/999999/thumbnail").status_code == 404


def test_thumbnail_endpoint_500s_on_undecryptable_blob(app, client):
    foreign = PhotoKey.from_secret(b"some-other-instance-key")
    with app.app_context():
        pid = _add_person(get_db())
        entry = RecognitionLogService.log_recognition(person_id=pid, force=True)
        get_db().execute(
            "UPDATE recognition_logs SET thumbnail_enc = ? WHERE id = ?",
            (ImageEncryptionService.encrypt_bytes(_jpeg(), key=foreign), entry["id"]),
        )
        get_db().commit()
    resp = client.get(f"/api/history/{entry['id']}/thumbnail")
    assert resp.status_code == 500
    assert b"\xff\xd8" not in resp.data


def test_history_api_returns_urls_not_image_data(app, client):
    with app.app_context():
        pid = _add_person(get_db())
        entry = RecognitionLogService.log_recognition(
            person_id=pid, thumbnail_data=_data_url(_jpeg()), force=True
        )

    for payload in (
        client.get("/api/history").get_json()["logs"][0],
        client.get(f"/api/history/{entry['id']}").get_json()["log"],
    ):
        assert payload["thumbnail_url"] == f"/api/history/{entry['id']}/thumbnail"
        assert "thumbnail" not in payload
    assert b"base64" not in client.get("/api/history").data


def test_person_analytics_sightings_use_thumbnail_url(app, client):
    with app.app_context():
        pid = _add_person(get_db())
        entry = RecognitionLogService.log_recognition(
            person_id=pid, thumbnail_data=_data_url(_jpeg()), force=True
        )
        from app.services.analytics_service import AnalyticsService

        data = AnalyticsService.get_presence_overview(person_id=pid)
    sighting = data["recent_sightings"][0]
    assert sighting["has_thumbnail"] is True
    assert sighting["thumbnail_url"] == f"/api/history/{entry['id']}/thumbnail"
    assert "thumbnail" not in sighting


# --------------------------------------------------------------------------- #
# Migration of pre-#81 plaintext rows
# --------------------------------------------------------------------------- #
def test_startup_migration_encrypts_known_drops_unknown_and_scrubs_file(tmp_path):
    db_path = str(tmp_path / "data" / "test.db")
    known_jpeg = _jpeg((10, 20, 30))
    _build_legacy_db(
        db_path,
        [
            (1, _data_url(known_jpeg)),          # known -> encrypted
            (None, _data_url(_jpeg((1, 2, 3)))),  # unknown -> discarded (known_only)
            (1, "data:image/jpeg;base64,AAAA"),  # not a JPEG -> discarded
            (1, None),                           # no thumbnail
        ],
    )
    raw_before = open(db_path, "rb").read()
    assert b"data:image" in raw_before

    app = _make_app(tmp_path)

    conn = sqlite3.connect(db_path)
    try:
        assert "thumbnail" not in _columns(conn)
        assert 9 in {r[0] for r in conn.execute("SELECT version FROM schema_version")}
        rows = conn.execute("SELECT id, person_id, thumbnail_enc FROM recognition_logs ORDER BY id").fetchall()
    finally:
        conn.close()
    assert len(rows) == 4  # every log row survives
    assert rows[0][2].startswith(MAGIC_HEADER_V3)
    assert [r[2] for r in rows[1:]] == [None, None, None]

    raw_after = open(db_path, "rb").read()
    assert b"data:image" not in raw_after
    assert b"/9j/" not in raw_after  # base64 of a JPEG start marker

    with app.app_context():
        assert RecognitionLogService.get_thumbnail(rows[0][0]) == known_jpeg


def test_migration_with_policy_all_keeps_unknown_faces_encrypted(tmp_path):
    db_path = str(tmp_path / "data" / "test.db")
    _build_legacy_db(db_path, [(None, _data_url(_jpeg()))])
    _make_app(tmp_path, HISTORY_THUMBNAILS="all")
    conn = sqlite3.connect(db_path)
    blob = conn.execute("SELECT thumbnail_enc FROM recognition_logs").fetchone()[0]
    conn.close()
    assert blob.startswith(MAGIC_HEADER_V3)


def test_migration_is_idempotent(tmp_path):
    db_path = str(tmp_path / "data" / "test.db")
    _build_legacy_db(db_path, [(1, _data_url(_jpeg()))])
    _make_app(tmp_path)
    conn = sqlite3.connect(db_path)
    first = conn.execute("SELECT thumbnail_enc FROM recognition_logs").fetchone()[0]
    conn.close()

    app = _make_app(tmp_path)  # restart: nothing left to migrate
    from app.services.recognition_log_service import run_thumbnail_migration

    assert run_thumbnail_migration(app) == {"encrypted": 0, "discarded": 0, "column_dropped": False}
    conn = sqlite3.connect(db_path)
    second = conn.execute("SELECT thumbnail_enc FROM recognition_logs").fetchone()[0]
    conn.close()
    assert second == first


def test_migration_resumes_a_partial_run(tmp_path):
    """Rows already moved by an interrupted run are left alone; the rest are migrated."""
    from app.services.recognition_log_service import migrate_plaintext_thumbnails

    db_path = str(tmp_path / "data" / "test.db")
    _build_legacy_db(db_path, [(1, _data_url(_jpeg())), (1, _data_url(_jpeg((9, 9, 9))))])
    key = PhotoKey.from_secret(b"k" * 32)
    conn = sqlite3.connect(db_path)
    conn.execute("ALTER TABLE recognition_logs ADD COLUMN thumbnail_enc BLOB")
    done = ImageEncryptionService.encrypt_bytes(_jpeg(), key=key)
    conn.execute("UPDATE recognition_logs SET thumbnail_enc = ?, thumbnail = NULL WHERE id = 1", (done,))
    conn.commit()

    result = migrate_plaintext_thumbnails(conn, key, "known_only", batch_size=1)
    rows = conn.execute("SELECT thumbnail_enc FROM recognition_logs ORDER BY id").fetchall()
    cols = _columns(conn)
    conn.close()
    assert result["encrypted"] == 1 and result["column_dropped"] is True
    assert rows[0][0] == done
    assert rows[1][0].startswith(MAGIC_HEADER_V3)
    assert "thumbnail" not in cols


def test_cli_encrypt_thumbnails_reports_nothing_left(app):
    result = app.test_cli_runner().invoke(args=["history", "encrypt-thumbnails"])
    assert result.exit_code == 0, result.output
    assert "Encrypted 0 thumbnail(s)" in result.output


# --------------------------------------------------------------------------- #
# Backups
# --------------------------------------------------------------------------- #
def test_backup_export_contains_only_encrypted_thumbnails(app, client):
    with app.app_context():
        pid = _add_person(get_db())
        RecognitionLogService.log_recognition(person_id=pid, thumbnail_data=_data_url(_jpeg()), force=True)

    resp = client.get("/api/database/export")
    assert resp.status_code == 200
    with app.app_context():
        db_bytes = open_payload(resp.data)["people.db"]
    assert b"data:image" not in db_bytes and b"/9j/" not in db_bytes

    path = os.path.join(app.config["DATA_DIR"], "exported.db")
    with open(path, "wb") as f:
        f.write(db_bytes)
    conn = sqlite3.connect(path)
    try:
        assert "thumbnail" not in _columns(conn)
        blob = conn.execute("SELECT thumbnail_enc FROM recognition_logs").fetchone()[0]
    finally:
        conn.close()
    assert blob.startswith(MAGIC_HEADER_V3)


def test_restoring_a_pre_h7_backup_encrypts_its_thumbnails(app, tmp_path):
    from app.services.backup_service import BackupService

    legacy_path = str(tmp_path / "legacy" / "people.db")
    known_jpeg = _jpeg((40, 50, 60))
    _build_legacy_db(legacy_path, [(1, _data_url(known_jpeg)), (None, _data_url(_jpeg()))])
    legacy_bytes = open(legacy_path, "rb").read()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("people.db", legacy_bytes)
        zf.writestr("manifest.json", json.dumps({"format_version": 1}))

    with app.test_request_context():
        BackupService.import_backup(buf.getvalue(), allow_unsigned=True)
        rows = get_db().execute("SELECT id, thumbnail_enc FROM recognition_logs ORDER BY id").fetchall()
        assert "thumbnail" not in _columns(get_db())
        assert bytes(rows[0]["thumbnail_enc"]).startswith(MAGIC_HEADER_V3)
        assert rows[1]["thumbnail_enc"] is None
        assert RecognitionLogService.get_thumbnail(rows[0]["id"]) == known_jpeg
    assert b"data:image" not in open(app.config["DATABASE_PATH"], "rb").read()


# --------------------------------------------------------------------------- #
# Key rotation
# --------------------------------------------------------------------------- #
def test_rotate_key_reencrypts_history_thumbnails(app):
    jpeg = _jpeg()
    with app.app_context():
        pid = _add_person(get_db())
        entry = RecognitionLogService.log_recognition(person_id=pid, thumbnail_data=_data_url(jpeg), force=True)
        result = ImageEncryptionService.rotate_key()
        assert result["failed"] == []
        assert result["thumbnails_reencrypted"] == 1
        blob = bytes(get_db().execute("SELECT thumbnail_enc FROM recognition_logs").fetchone()[0])
        assert ImageEncryptionService.key_id_of(blob) == ImageEncryptionService.get_keyring().primary.key_id
        assert RecognitionLogService.get_thumbnail(entry["id"]) == jpeg


def test_rotate_key_keeps_previous_key_when_a_thumbnail_cannot_be_read(app):
    foreign = PhotoKey.from_secret(b"some-other-instance-key")
    with app.app_context():
        pid = _add_person(get_db())
        entry = RecognitionLogService.log_recognition(person_id=pid, force=True)
        get_db().execute(
            "UPDATE recognition_logs SET thumbnail_enc = ? WHERE id = ?",
            (ImageEncryptionService.encrypt_bytes(_jpeg(), key=foreign), entry["id"]),
        )
        get_db().commit()
        # Rotating now would bury the only key that might still open it ([H14] #206).
        with pytest.raises(EncryptionKeyError, match="cannot be decrypted"):
            ImageEncryptionService.rotate_key()
        # Re-encryption with the current keys reports it and keeps any previous key.
        result = ImageEncryptionService.reencrypt_all()
    assert result["failed"] == [f"history thumbnail {entry['id']}"]
    assert not os.path.exists(os.path.join(app.config["DATA_DIR"], PREVIOUS_KEY_FILE_NAME))
