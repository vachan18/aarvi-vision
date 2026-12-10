"""[I6] #211: context-bound photos and thumbnails, no plaintext in production,
several previous keys, and secure deletion."""
import os
import sqlite3

import pytest

from app.db import connect, get_db
from app.secure_files import secure_remove
from app.services.image_encryption_service import (
    MAGIC_HEADER_V2,
    MAGIC_HEADER_V3,
    ImageEncryptionService,
    thumbnail_context,
)
from app.services.person_service import PersonService
from app.services.recognition_log_service import RecognitionLogService
from tests.biometric_helpers import data_url, enroll, jpeg, make_app


def _photo_path(app, pid):
    with app.app_context():
        name = get_db().execute(
            "SELECT file_path FROM facial_images WHERE person_id = ? ORDER BY id LIMIT 1", (pid,)
        ).fetchone()[0]
        return os.path.join(app.config["UPLOAD_DIR"], os.path.basename(name))


def _two_people(app):
    with app.app_context():
        ada, _, _ = enroll("Ada", seed=1)
        bob, _, _ = enroll("Bob", seed=2)
    return ada, bob


# ---- Photos are bound to their file name -------------------------------------------


def test_new_photos_are_v3_and_bound_to_their_file(tmp_path):
    app = make_app(tmp_path / "data")
    ada, _ = _two_people(app)
    path = _photo_path(app, ada)
    with open(path, "rb") as f:
        assert f.read().startswith(MAGIC_HEADER_V3)
    assert app.test_client().get(f"/api/persons/{ada}/image").data == jpeg(1)


def test_a_photo_copied_onto_another_person_does_not_decrypt(tmp_path):
    app = make_app(tmp_path / "data")
    ada, bob = _two_people(app)
    ada_path, bob_path = _photo_path(app, ada), _photo_path(app, bob)
    with open(ada_path, "rb") as f:
        ada_blob = f.read()
    with open(bob_path, "wb") as f:  # An attacker with disk access swaps the files.
        f.write(ada_blob)

    client = app.test_client()
    assert client.get(f"/api/persons/{bob}/image").status_code == 500
    assert client.get(f"/api/persons/{ada}/image").data == jpeg(1)
    with app.app_context():
        assert ImageEncryptionService.status()["stores"]["photos"]["unreadable"] == 1


def test_a_thumbnail_copied_onto_another_log_row_does_not_decrypt(tmp_path):
    app = make_app(tmp_path / "data")
    with app.app_context():
        ada, _, _ = enroll("Ada", seed=1)
        first = RecognitionLogService.log_recognition(person_id=ada, thumbnail_data=data_url(jpeg(10)), force=True)["id"]
        second = RecognitionLogService.log_recognition(person_id=ada, thumbnail_data=data_url(jpeg(20)), force=True)["id"]
        db = get_db()
        blob = db.execute("SELECT thumbnail_enc FROM recognition_logs WHERE id = ?", (first,)).fetchone()[0]
        assert bytes(blob).startswith(MAGIC_HEADER_V3)
        db.execute("UPDATE recognition_logs SET thumbnail_enc = ? WHERE id = ?", (blob, second))
        db.commit()
        assert RecognitionLogService.get_thumbnail(first) == jpeg(10)
        with pytest.raises(ValueError):
            RecognitionLogService.get_thumbnail(second)


def test_v2_photos_and_thumbnails_stay_readable_and_reencrypt_binds_them(tmp_path):
    app = make_app(tmp_path / "data")
    with app.app_context():
        ada, _, _ = enroll("Ada", seed=1)
        log_id = RecognitionLogService.log_recognition(person_id=ada, thumbnail_data=data_url(jpeg(10)), force=True)["id"]
        # Rewrite both as the unbound v2 format of earlier versions.
        path = _photo_path(app, ada)
        with open(path, "wb") as f:
            f.write(ImageEncryptionService.encrypt_bytes(jpeg(1)))
        db = get_db()
        db.execute(
            "UPDATE recognition_logs SET thumbnail_enc = ? WHERE id = ?",
            (ImageEncryptionService.encrypt_bytes(jpeg(10)), log_id),
        )
        db.commit()
        status = ImageEncryptionService.status()
        assert status["stores"]["photos"]["unbound"] == 1
        assert status["stores"]["thumbnails"]["unbound"] == 1
        assert status["outdated"] == 2 and status["unreadable"] == 0
        assert RecognitionLogService.get_thumbnail(log_id) == jpeg(10)
    assert app.test_client().get(f"/api/persons/{ada}/image").data == jpeg(1)

    assert app.test_cli_runner().invoke(args=["photos", "reencrypt"]).exit_code == 0
    with open(path, "rb") as f:
        assert f.read().startswith(MAGIC_HEADER_V3)
    with app.app_context():
        assert ImageEncryptionService.status()["outdated"] == 0
        thumb = get_db().execute("SELECT thumbnail_enc FROM recognition_logs WHERE id = ?", (log_id,)).fetchone()[0]
        assert bytes(thumb).startswith(MAGIC_HEADER_V3)
        assert RecognitionLogService.get_thumbnail(log_id) == jpeg(10)


def test_v3_needs_its_context(tmp_path):
    app = make_app(tmp_path / "data")
    with app.app_context():
        blob = ImageEncryptionService.encrypt_bytes(b"\xff\xd8 face", context=thumbnail_context(7))
        assert ImageEncryptionService.decrypt_bytes(blob, context=thumbnail_context(7)) == b"\xff\xd8 face"
        for wrong in (None, thumbnail_context(8), "file=7"):
            with pytest.raises(ValueError):
                ImageEncryptionService.decrypt_bytes(blob, context=wrong)
        # The v2 writer is still available for callers without a context.
        assert ImageEncryptionService.encrypt_bytes(b"x").startswith(MAGIC_HEADER_V2)


# ---- No plaintext in production ------------------------------------------------------


def test_plaintext_photo_is_refused_in_production_and_encrypted_by_reencrypt(tmp_path):
    app = make_app(tmp_path / "data")
    ada, _ = _two_people(app)
    path = _photo_path(app, ada)
    with open(path, "wb") as f:  # A photo restored from a very old, unencrypted backup.
        f.write(jpeg(1))

    assert app.test_client().get(f"/api/persons/{ada}/image").data == jpeg(1)  # Development
    app.config["APP_ENV"] = "production"
    assert app.test_client().get(f"/api/persons/{ada}/image").status_code == 500

    assert app.test_cli_runner().invoke(args=["photos", "reencrypt"]).exit_code == 0
    with open(path, "rb") as f:
        assert f.read().startswith(MAGIC_HEADER_V3)
    assert app.test_client().get(f"/api/persons/{ada}/image").data == jpeg(1)


# ---- Several previous keys -------------------------------------------------------------


def test_encryption_key_previous_accepts_several_comma_separated_keys(tmp_path):
    data_dir = tmp_path / "data"
    key_a, key_b, key_c = ("key-a-" + "a" * 40), ("key-b-" + "b" * 40), ("key-c-" + "c" * 40)
    first = make_app(data_dir, ENCRYPTION_KEY=key_a)
    with first.app_context():
        ada, _, _ = enroll("Ada", seed=1)
    second = make_app(data_dir, ENCRYPTION_KEY=key_b, ENCRYPTION_KEY_PREVIOUS=key_a)
    with second.app_context():
        bob, _, _ = enroll("Bob", seed=2)

    # Two rotations later both generations still open with a list of previous keys.
    third = make_app(data_dir, ENCRYPTION_KEY=key_c, ENCRYPTION_KEY_PREVIOUS=f"{key_a}, {key_b}")
    with third.app_context():
        status = ImageEncryptionService.status()
    assert status["unreadable"] == 0
    client = third.test_client()
    assert client.get(f"/api/persons/{ada}/image").data == jpeg(1)
    assert client.get(f"/api/persons/{bob}/image").data == jpeg(2)


# ---- Secure deletion -------------------------------------------------------------------


def test_every_connection_sets_secure_delete(tmp_path):
    app = make_app(tmp_path / "data")
    with app.app_context():
        assert get_db().execute("PRAGMA secure_delete").fetchone()[0] == 1
    conn = connect(app.config["DATABASE_PATH"])
    try:
        assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()
    # A plain connection does not, which is why every code path uses connect().
    plain = sqlite3.connect(app.config["DATABASE_PATH"])
    try:
        assert plain.execute("PRAGMA secure_delete").fetchone()[0] == 0
    finally:
        plain.close()


def test_secure_remove_overwrites_before_deleting(tmp_path, monkeypatch):
    target = tmp_path / "photo.jpg"
    target.write_bytes(b"secret face bytes" * 100)
    seen = {}
    real_remove = os.remove

    def spy(path):
        with open(path, "rb") as f:
            seen["content"] = f.read()
        real_remove(path)

    monkeypatch.setattr(os, "remove", spy)
    assert secure_remove(str(target)) is True
    assert not target.exists()
    assert seen["content"] == b"\0" * len(b"secret face bytes" * 100)
    assert secure_remove(str(target)) is True  # Missing file: nothing to do.


def test_erasing_a_person_overwrites_their_photo_file(tmp_path, monkeypatch):
    app = make_app(tmp_path / "data")
    ada, _ = _two_people(app)
    path = _photo_path(app, ada)
    removed = []
    import app.services.person_service as person_service

    monkeypatch.setattr(person_service, "secure_remove", lambda p: removed.append(p) or secure_remove(p))
    with app.app_context():
        PersonService.erase_person(ada)
    assert os.path.normpath(path) in [os.path.normpath(p) for p in removed]
    assert not os.path.exists(path)
