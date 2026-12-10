"""[H1] Issue #75: persistent photo-encryption key, decoupled from SECRET_KEY."""
import io
import logging
import os
import secrets
import sys
import zipfile

import cv2
import numpy as np
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from werkzeug.security import generate_password_hash

from app import create_app
from app.config import TestingConfig
from app.services.backup_service import BackupService
from app.services.image_encryption_service import (
    KEY_FILE_NAME,
    MAGIC_HEADER_V1,
    MAGIC_HEADER_V3,
    PREVIOUS_KEY_FILE_NAME,
    EncryptionKeyError,
    ImageEncryptionService,
    build_keyring,
    derive_legacy_v1_key,
)
from app.services.person_service import PersonService
from app.startup_checks import InsecureConfigError
from app.validators import ValidationError


@pytest.fixture
def face_jpeg():
    img = np.full((64, 64, 3), 120, dtype=np.uint8)
    cv2.circle(img, (32, 32), 20, (210, 210, 210), -1)
    ok, encoded = cv2.imencode(".jpg", img)
    assert ok
    return encoded.tobytes()


def make_app(data_dir, **overrides):
    """Build an app on ``data_dir``; each call simulates a fresh process start."""
    attrs = {
        "DATA_DIR": str(data_dir),
        "DATABASE_PATH": str(data_dir / "test.db"),
        "UPLOAD_DIR": str(data_dir / "faces"),
        "SECRET_KEY": secrets.token_hex(32),  # random per start, like an unset SECRET_KEY
    }
    attrs.update(overrides)
    return create_app(type("Cfg", (TestingConfig,), attrs))


def enroll(app, jpeg, name="Persisted Person"):
    with app.app_context():
        person = PersonService.create_person(
            name=name, photos=[(jpeg, "jpg", {"pose": "frontal"})], require_face=False
        )
        path, _ = PersonService.get_person_image_file(person["id"])
    return person["id"], path


def v1_blob(seed, plaintext):
    nonce = os.urandom(12)
    ct = AESGCM(derive_legacy_v1_key(seed)).encrypt(nonce, plaintext, MAGIC_HEADER_V1)
    return MAGIC_HEADER_V1 + nonce + ct


def test_photos_survive_restart_with_no_env_vars(tmp_path, face_jpeg):
    data_dir = tmp_path / "data"
    first = make_app(data_dir)
    pid, path = enroll(first, face_jpeg)
    with open(path, "rb") as f:
        assert f.read().startswith(MAGIC_HEADER_V3)

    restarted = make_app(data_dir)  # new random SECRET_KEY, same DATA_DIR
    resp = restarted.test_client().get(f"/api/persons/{pid}/image")
    assert resp.status_code == 200
    assert resp.data == face_jpeg


def test_secret_key_change_does_not_affect_photos(tmp_path, face_jpeg):
    data_dir = tmp_path / "data"
    pid, _ = enroll(make_app(data_dir, SECRET_KEY="first-session-secret"), face_jpeg)
    app = make_app(data_dir, SECRET_KEY="rotated-session-secret")
    assert app.test_client().get(f"/api/persons/{pid}/image").data == face_jpeg


def test_key_file_created_once_and_kept(tmp_path):
    data_dir = tmp_path / "data"
    make_app(data_dir)
    key_path = data_dir / KEY_FILE_NAME
    original = key_path.read_bytes()
    make_app(data_dir)
    assert key_path.read_bytes() == original
    if sys.platform != "win32":
        assert (os.stat(key_path).st_mode & 0o777) == 0o600


def test_env_key_takes_precedence_and_creates_no_file(tmp_path, face_jpeg):
    data_dir = tmp_path / "data"
    app = make_app(data_dir, ENCRYPTION_KEY="shared-photo-key")
    assert not (data_dir / KEY_FILE_NAME).exists()
    pid, _ = enroll(app, face_jpeg)
    again = make_app(data_dir, ENCRYPTION_KEY="shared-photo-key")
    assert again.test_client().get(f"/api/persons/{pid}/image").data == face_jpeg


def test_switching_from_key_file_to_env_key_keeps_photos_readable(tmp_path, face_jpeg):
    data_dir = tmp_path / "data"
    pid, path = enroll(make_app(data_dir), face_jpeg)
    app = make_app(data_dir, ENCRYPTION_KEY="new-env-key")
    assert app.test_client().get(f"/api/persons/{pid}/image").data == face_jpeg
    result = app.test_cli_runner().invoke(args=["photos", "reencrypt"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        with open(path, "rb") as f:
            assert ImageEncryptionService.key_id_of(f.read()) == ImageEncryptionService.get_keyring().primary.key_id


def test_production_without_encryption_key_fails_fast(tmp_path):
    passcode_hash = generate_password_hash("prod-admin-passcode")
    with pytest.raises(InsecureConfigError, match="ENCRYPTION_KEY is not set"):
        make_app(
            tmp_path / "data",
            APP_ENV="production",
            ADMIN_PASSCODE=passcode_hash,
            API_KEY=secrets.token_urlsafe(32),
        )
    assert not (tmp_path / "data" / KEY_FILE_NAME).exists()
    make_app(
        tmp_path / "data",
        APP_ENV="production",
        ADMIN_PASSCODE=passcode_hash,
        ENCRYPTION_KEY=secrets.token_urlsafe(32),
        API_KEY=secrets.token_urlsafe(32),
    )


def test_keyring_refuses_production_without_key_on_its_own(tmp_path):
    """Defense in depth: the photo keyring keeps its own production guard."""
    config = {"APP_ENV": "production", "DATA_DIR": str(tmp_path / "data")}
    with pytest.raises(EncryptionKeyError, match="ENCRYPTION_KEY is required when APP_ENV=production"):
        build_keyring(config)
    assert not (tmp_path / "data" / KEY_FILE_NAME).exists()


def test_corrupt_key_file_fails_startup_instead_of_regenerating(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / KEY_FILE_NAME).write_text("not-a-key")
    with pytest.raises(EncryptionKeyError, match="empty or corrupt"):
        make_app(data_dir)
    assert (data_dir / KEY_FILE_NAME).read_text() == "not-a-key"


def test_key_file_never_created_under_static(tmp_path):
    static_dir = os.path.join(os.path.dirname(__file__), "..", "app", "static")
    with pytest.raises(EncryptionKeyError, match="static"):
        make_app(tmp_path / "data", DATA_DIR=os.path.abspath(static_dir))
    assert not os.path.exists(os.path.join(static_dir, KEY_FILE_NAME))


def test_v1_files_readable_then_migrated_to_v2(tmp_path, face_jpeg):
    data_dir = tmp_path / "data"
    app = make_app(data_dir, SECRET_KEY="legacy-session-secret")
    pid, path = enroll(app, face_jpeg)
    with open(path, "wb") as f:  # Replace with a pre-#75 file keyed from SECRET_KEY.
        f.write(v1_blob("legacy-session-secret", face_jpeg))

    assert app.test_client().get(f"/api/persons/{pid}/image").data == face_jpeg

    result = app.test_cli_runner().invoke(args=["photos", "reencrypt"])
    assert result.exit_code == 0, result.output
    assert "Re-encrypted 1 photo" in result.output
    with open(path, "rb") as f:
        assert f.read().startswith(MAGIC_HEADER_V3)

    # Once migrated, the old session secret is no longer needed.
    later = make_app(data_dir, SECRET_KEY="something-else")
    assert later.test_client().get(f"/api/persons/{pid}/image").data == face_jpeg


def test_reencrypt_accepts_legacy_secret_and_reports_failures(tmp_path, face_jpeg):
    app = make_app(tmp_path / "data")
    _, path = enroll(app, face_jpeg)
    with open(path, "wb") as f:
        f.write(v1_blob("lost-secret", face_jpeg))

    failed = app.test_cli_runner().invoke(args=["photos", "reencrypt"])
    assert failed.exit_code == 1
    ok = app.test_cli_runner().invoke(args=["photos", "reencrypt", "--legacy-secret", "lost-secret"])
    assert ok.exit_code == 0, ok.output
    with app.app_context():
        assert ImageEncryptionService.read_image_file(path) == face_jpeg


def test_unknown_key_id_and_tampering_raise(tmp_path, face_jpeg):
    other = make_app(tmp_path / "other")
    with other.app_context():
        foreign = ImageEncryptionService.encrypt_bytes(face_jpeg)
    app = make_app(tmp_path / "data")
    with app.app_context():
        with pytest.raises(ValueError, match="unknown key"):
            ImageEncryptionService.decrypt_bytes(foreign)
        tampered = bytearray(ImageEncryptionService.encrypt_bytes(face_jpeg))
        tampered[-1] ^= 0xFF
        with pytest.raises(ValueError, match="Failed to decrypt image"):
            ImageEncryptionService.decrypt_bytes(bytes(tampered))


def test_backup_restores_on_another_instance_with_same_key(tmp_path, face_jpeg):
    instance_a = make_app(tmp_path / "a", ENCRYPTION_KEY="shared-photo-key")
    pid, _ = enroll(instance_a, face_jpeg)
    with instance_a.app_context():
        archive, _ = BackupService.export_backup()

    instance_b = make_app(tmp_path / "b", ENCRYPTION_KEY="shared-photo-key")
    with instance_b.app_context():
        result = BackupService.import_backup(archive.getvalue())
    assert "different key" not in result.get("warning", "")
    assert instance_b.test_client().get(f"/api/persons/{pid}/image").data == face_jpeg


def test_backup_from_an_unknown_key_is_refused(tmp_path, face_jpeg):
    # The manifest MAC is keyed from the photo key ([N1] #116): without the source
    # key the backup can neither be authenticated nor have its photos read.
    instance_a = make_app(tmp_path / "a", ENCRYPTION_KEY="key-a")
    enroll(instance_a, face_jpeg)
    with instance_a.app_context():
        archive, _ = BackupService.export_backup()
    instance_b = make_app(tmp_path / "b", ENCRYPTION_KEY="key-b")
    with instance_b.app_context():
        with pytest.raises(ValidationError, match="different encryption key"):
            BackupService.import_backup(archive.getvalue())

    # With the source key configured as a previous key, it verifies and restores.
    instance_c = make_app(tmp_path / "c", ENCRYPTION_KEY="key-c", ENCRYPTION_KEY_PREVIOUS="key-a")
    with instance_c.app_context():
        result = BackupService.import_backup(archive.getvalue())
    assert result["status"] == "ok"
    # The key itself is never part of a backup.
    names = zipfile.ZipFile(io.BytesIO(archive.getvalue())).namelist()
    assert not any(".encryption_key" in n for n in names)


def test_rotate_key_cli_and_interrupted_rotation(tmp_path, face_jpeg):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    pid, _ = enroll(app, face_jpeg)
    old_key = (data_dir / KEY_FILE_NAME).read_bytes()

    result = app.test_cli_runner().invoke(args=["rotate-encryption-key"])
    assert result.exit_code == 0, result.output
    assert (data_dir / KEY_FILE_NAME).read_bytes() != old_key
    assert not (data_dir / PREVIOUS_KEY_FILE_NAME).exists()
    assert make_app(data_dir).test_client().get(f"/api/persons/{pid}/image").data == face_jpeg

    # Simulate a crash after the key was swapped but before photos were re-encrypted:
    # the previous key file keeps them readable, and reencrypt finishes the job.
    current = (data_dir / KEY_FILE_NAME).read_bytes()
    (data_dir / PREVIOUS_KEY_FILE_NAME).write_bytes(current)
    (data_dir / KEY_FILE_NAME).unlink()
    crashed = make_app(data_dir)
    assert crashed.test_client().get(f"/api/persons/{pid}/image").data == face_jpeg
    refused = crashed.test_cli_runner().invoke(args=["photos", "rotate-key"])
    assert refused.exit_code != 0 and "did not finish" in refused.output
    assert crashed.test_cli_runner().invoke(args=["photos", "reencrypt"]).exit_code == 0
    assert not (data_dir / PREVIOUS_KEY_FILE_NAME).exists()
    assert make_app(data_dir).test_client().get(f"/api/persons/{pid}/image").data == face_jpeg


def test_rotate_key_refused_in_env_mode(tmp_path):
    app = make_app(tmp_path / "data", ENCRYPTION_KEY="env-key")
    result = app.test_cli_runner().invoke(args=["photos", "rotate-key"])
    assert result.exit_code != 0
    assert "ENCRYPTION_KEY_PREVIOUS" in result.output


def test_self_check_logs_error_and_migration_hint(tmp_path, face_jpeg, caplog):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    _, path = enroll(app, face_jpeg)
    with open(path, "wb") as f:
        f.write(v1_blob("unrecoverable-secret", face_jpeg))

    with caplog.at_level(logging.WARNING, logger="app.services.image_encryption_service"):
        make_app(data_dir)
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "self-check failed" in messages
    assert "photos reencrypt" in messages


def test_self_check_passes_on_healthy_store(tmp_path, face_jpeg):
    data_dir = tmp_path / "data"
    enroll(make_app(data_dir), face_jpeg)
    app = make_app(data_dir)
    with app.app_context():
        status = ImageEncryptionService.self_check()
    assert status["ok"] is True and status["outdated"] == 0
