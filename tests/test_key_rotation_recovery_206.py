"""[H14] Issue #206: key rotation and recovery across photos, thumbnails, embeddings and backups."""
import numpy as np
import pytest

from app.db import get_db
from app.services.backup_service import BackupService
from app.services.embedding_crypto import seal_embedding
from app.services.image_encryption_service import (
    EncryptionKeyError,
    KEY_FILE_NAME,
    PREVIOUS_KEY_FILE_NAME,
    ImageEncryptionService,
    PhotoKey,
)
from app.services.recognition_log_service import RecognitionLogService
from app.validators import ValidationError
from tests.biometric_helpers import data_url, enroll, gallery_centroids, jpeg, make_app


def _populate(app, name="Ada", seed=1):
    with app.app_context():
        pid, image_id, vec = enroll(name, seed=seed)
        RecognitionLogService.log_recognition(person_id=pid, thumbnail_data=data_url(jpeg()), force=True)
    return pid, image_id, vec


def _status(app):
    with app.app_context():
        return ImageEncryptionService.status()


def _cli(app, *args, **kwargs):
    return app.test_cli_runner().invoke(args=list(args), **kwargs)


def test_status_reports_every_store_as_current(tmp_path):
    app = make_app(tmp_path / "data")
    _populate(app)
    status = _status(app)
    assert status["unreadable"] == 0 and status["outdated"] == 0
    for store in ("photos", "thumbnails", "embeddings"):
        assert status["stores"][store]["current"] == 1, store

    result = _cli(app, "keys", "status")
    assert result.exit_code == 0, result.output
    assert "Every encrypted item is readable." in result.output
    assert status["key_id"] in result.output


def test_full_rotation_moves_every_store_to_the_new_key(tmp_path):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    pid, _, _ = _populate(app)
    with app.app_context():
        before = gallery_centroids()
    old_id = _status(app)["key_id"]

    result = _cli(app, "rotate-encryption-key")
    assert result.exit_code == 0, result.output
    assert "1 face embedding(s)" in result.output
    assert not (data_dir / PREVIOUS_KEY_FILE_NAME).exists()

    restarted = make_app(data_dir)
    status = _status(restarted)
    assert status["key_id"] != old_id
    assert status["unreadable"] == 0 and status["outdated"] == 0
    assert all(status["stores"][s]["current"] == 1 for s in ("photos", "thumbnails", "embeddings"))
    with restarted.app_context():
        assert np.array_equal(gallery_centroids()[pid], before[pid])
    assert restarted.test_client().get(f"/api/persons/{pid}/image").data == jpeg(1)


def test_interrupted_rotation_keeps_embeddings_readable_and_reencrypt_finishes(tmp_path):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    pid, _, _ = _populate(app)
    with app.app_context():
        before = gallery_centroids()

    # Crash right after the key swap: the old key survives only as the previous key file.
    (data_dir / PREVIOUS_KEY_FILE_NAME).write_bytes((data_dir / KEY_FILE_NAME).read_bytes())
    (data_dir / KEY_FILE_NAME).unlink()
    crashed = make_app(data_dir)
    status = _status(crashed)
    assert status["unreadable"] == 0
    assert status["stores"]["embeddings"]["previous"] == 1
    with crashed.app_context():
        assert np.array_equal(gallery_centroids()[pid], before[pid])

    assert _cli(crashed, "photos", "reencrypt").exit_code == 0
    assert not (data_dir / PREVIOUS_KEY_FILE_NAME).exists()
    assert _status(make_app(data_dir))["outdated"] == 0


def test_rotation_is_refused_while_an_embedding_is_unreadable(tmp_path):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    _populate(app)
    with app.app_context():
        db = get_db()
        pid, image_id = db.execute("SELECT person_id, facial_image_id FROM face_embeddings").fetchone()
        foreign = PhotoKey.from_secret(b"lost-key")
        db.execute(
            "UPDATE face_embeddings SET embedding = ?",
            (seal_embedding(np.ones(128, dtype=np.float32), pid, image_id, key=foreign),),
        )
        db.commit()
    key_before = (data_dir / KEY_FILE_NAME).read_bytes()

    status_cli = _cli(app, "keys", "status")
    assert status_cli.exit_code == 1
    assert "cannot be decrypted" in status_cli.output

    result = _cli(app, "photos", "rotate-key")
    assert result.exit_code != 0 and "was not rotated" in result.output
    assert (data_dir / KEY_FILE_NAME).read_bytes() == key_before
    assert not (data_dir / PREVIOUS_KEY_FILE_NAME).exists()


def test_verify_backup_copy_matches_only_the_active_key(tmp_path):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    key_text = (data_dir / KEY_FILE_NAME).read_text()

    ok = _cli(app, "keys", "verify-backup-copy", input=key_text)
    assert ok.exit_code == 0 and "Match" in ok.output
    assert key_text.strip() not in ok.output

    wrong = _cli(app, "keys", "verify-backup-copy", input="not-the-key\n")
    assert wrong.exit_code == 1 and "No match" in wrong.output

    empty = _cli(app, "keys", "verify-backup-copy", input="")
    assert empty.exit_code != 0


def test_verify_backup_copy_with_an_env_key(tmp_path, monkeypatch):
    app = make_app(tmp_path / "data", ENCRYPTION_KEY="escrowed-env-key")
    monkeypatch.setenv("AARVI_KEY_CANDIDATE", "escrowed-env-key")
    result = _cli(app, "keys", "verify-backup-copy")
    assert result.exit_code == 0 and "Match" in result.output
    assert "escrowed-env-key" not in result.output


def test_backup_from_before_a_rotation_restores_with_the_old_key_file_contents(tmp_path):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    pid, _, _ = _populate(app)
    old_key_text = (data_dir / KEY_FILE_NAME).read_text().strip()
    with app.app_context():
        archive = BackupService.export_backup()[0].getvalue()
    assert _cli(app, "rotate-encryption-key").exit_code == 0

    # After the rotation the old key is gone, so the old backup is refused clearly...
    rotated = make_app(data_dir)
    with rotated.app_context():
        with pytest.raises(ValidationError, match="different encryption key"):
            BackupService.import_backup(archive)

    # ...and restores once the escrowed key file contents are set as the previous key.
    recovering = make_app(data_dir, ENCRYPTION_KEY_PREVIOUS=old_key_text)
    with recovering.app_context():
        assert BackupService.import_backup(archive)["persons_restored"] == 1
        assert pid in gallery_centroids()
    assert recovering.test_client().get(f"/api/persons/{pid}/image").data == jpeg(1)
    # Re-encrypting then moves the restored data to the current key.
    assert _cli(recovering, "photos", "reencrypt").exit_code == 0
    assert _status(make_app(data_dir))["outdated"] == 0


def test_lost_key_file_refuses_to_start_instead_of_making_a_new_key(tmp_path):
    """A new key would leave every photo, thumbnail and embedding unreadable ([I6] #211)."""
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    _populate(app)
    key = (data_dir / KEY_FILE_NAME).read_bytes()
    (data_dir / KEY_FILE_NAME).unlink()

    with pytest.raises(EncryptionKeyError, match="is missing, but encrypted photos or face data"):
        make_app(data_dir)
    assert not (data_dir / KEY_FILE_NAME).exists()

    # Restoring the key file brings everything back.
    (data_dir / KEY_FILE_NAME).write_bytes(key)
    assert _status(make_app(data_dir))["unreadable"] == 0


def test_lost_key_is_reported_not_crashed(tmp_path, caplog):
    """A key that exists but does not match the data (a wrong ENCRYPTION_KEY) is reported."""
    data_dir = tmp_path / "data"
    app = make_app(data_dir, ENCRYPTION_KEY="the-original-key-" + "x" * 32)
    pid, _, _ = _populate(app)

    with caplog.at_level("ERROR"):
        lost = make_app(data_dir, ENCRYPTION_KEY="a-different-key-" + "y" * 32)
    assert "cannot be decrypted" in caplog.text
    status = _status(lost)
    assert status["unreadable"] == 3  # Photo, thumbnail and embedding.
    with lost.app_context():
        assert gallery_centroids() == {}  # Recognition keeps running; the person just is not matched.
    assert _cli(lost, "keys", "status").exit_code == 1
