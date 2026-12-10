"""[H13] Issue #205: backup archives are encrypted with the instance key."""
import io
import json
import zipfile

import numpy as np
import pytest

from app.db import get_db
from app.services.backup_service import PAYLOAD_NAME, BackupService
from app.services.embedding_crypto import is_encrypted, open_embedding
from app.services.recognition_log_service import RecognitionLogService
from app.validators import ValidationError
from tests.backup_helpers import open_payload, to_format_2
from tests.biometric_helpers import data_url, enroll, gallery_centroids, jpeg, make_app

NAME = "Zebediah Quillfeather"


def _export(app):
    with app.app_context():
        archive, _ = BackupService.export_backup()
    return archive.getvalue()


def _rewrite(archive: bytes, edit) -> bytes:
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        files = {name: zf.read(name) for name in zf.namelist()}
    edit(files)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return out.getvalue()


@pytest.fixture()
def source(tmp_path):
    """An instance with one person: photo, embedding and a history thumbnail."""
    app = make_app(tmp_path / "a", ENCRYPTION_KEY="shared-key")
    with app.app_context():
        pid, image_id, vec = enroll(NAME, seed=7)
        RecognitionLogService.log_recognition(person_id=pid, thumbnail_data=data_url(jpeg()), force=True)
    return app, pid, image_id, vec


def test_archive_holds_no_plaintext_personal_or_biometric_data(source):
    app, pid, _, vec = source
    archive = _export(app)
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        assert sorted(zf.namelist()) == ["manifest.json", PAYLOAD_NAME]
        manifest = json.loads(zf.read("manifest.json"))
    # Raw bytes of the whole download: no name, no SQLite file, no template.
    assert NAME.encode() not in archive
    assert b"SQLite format 3" not in archive
    assert vec.tobytes() not in archive
    assert manifest["format_version"] == 3 and manifest["encrypted"] is True
    assert NAME not in json.dumps(manifest)


def test_round_trip_to_another_instance_with_the_same_key(source, tmp_path):
    app, pid, image_id, vec = source
    archive = _export(app)
    target = make_app(tmp_path / "b", ENCRYPTION_KEY="shared-key")
    with target.app_context():
        result = BackupService.import_backup(archive)
        assert result["persons_restored"] == 1
        # A fresh instance has no ledger of its own: only that note, no key problem ([I6] #211).
        assert "different key" not in result.get("warning", "")
        blob = get_db().execute("SELECT embedding FROM face_embeddings").fetchone()[0]
        assert is_encrypted(blob)
        assert np.array_equal(open_embedding(blob, pid, image_id)[0], vec)
        assert get_db().execute("SELECT COUNT(*) FROM recognition_logs").fetchone()[0] == 1
        assert pid in gallery_centroids()
    assert target.test_client().get(f"/api/persons/{pid}/image").data == jpeg(7)


def test_flipped_payload_byte_is_refused(source):
    app, *_ = source
    archive = _export(app)

    def flip(files):
        payload = bytearray(files[PAYLOAD_NAME])
        payload[-1] ^= 0x01
        files[PAYLOAD_NAME] = bytes(payload)

    with app.app_context():
        with pytest.raises(ValidationError, match="could not be decrypted"):
            BackupService.import_backup(_rewrite(archive, flip))


def test_payload_cannot_be_moved_under_another_manifest(source):
    # Both backups are genuine and signed by the same key, but a payload is bound to its own manifest.
    app, *_ = source
    first = _export(app)
    with app.app_context():
        enroll("Second Person", seed=8)
    second = _export(app)
    with zipfile.ZipFile(io.BytesIO(second)) as zf:
        other_payload = zf.read(PAYLOAD_NAME)

    def swap(files):
        files[PAYLOAD_NAME] = other_payload

    with app.app_context():
        with pytest.raises(ValidationError, match="could not be decrypted"):
            BackupService.import_backup(_rewrite(first, swap))


def test_edited_manifest_is_refused(source):
    app, *_ = source

    def edit(files):
        manifest = json.loads(files["manifest.json"])
        manifest["person_count"] = 99
        files["manifest.json"] = json.dumps(manifest).encode()

    with app.app_context():
        with pytest.raises(ValidationError, match="signature is invalid"):
            BackupService.import_backup(_rewrite(_export(app), edit))


def test_encrypted_backup_without_signature_is_refused_even_with_allow_unsigned(source):
    app, *_ = source

    def strip(files):
        manifest = json.loads(files["manifest.json"])
        manifest.pop("mac")
        files["manifest.json"] = json.dumps(manifest).encode()

    with app.app_context():
        with pytest.raises(ValidationError, match="signature is missing"):
            BackupService.import_backup(_rewrite(_export(app), strip), allow_unsigned=True)


def test_backup_from_another_key_is_refused_with_its_key_id(source, tmp_path):
    app, *_ = source
    archive = _export(app)
    other = make_app(tmp_path / "c", ENCRYPTION_KEY="different-key")
    with other.app_context():
        with pytest.raises(ValidationError, match="different encryption key"):
            BackupService.import_backup(archive)
    previous = make_app(tmp_path / "d", ENCRYPTION_KEY="different-key", ENCRYPTION_KEY_PREVIOUS="shared-key")
    with previous.app_context():
        assert BackupService.import_backup(archive)["persons_restored"] == 1


def test_format_2_backup_still_imports_and_its_embeddings_get_encrypted(tmp_path):
    app = make_app(tmp_path / "a", ENCRYPTION_KEY="shared-key")
    with app.app_context():
        pid, image_id, vec = enroll(NAME, seed=9, plaintext=True)  # As stored before #145.
        legacy = to_format_2(BackupService.export_backup()[0].getvalue())
    db_bytes = zipfile.ZipFile(io.BytesIO(legacy)).read("people.db")
    assert vec.tobytes() in db_bytes  # The old format really carried the plaintext template.

    target = make_app(tmp_path / "b", ENCRYPTION_KEY="shared-key")
    with target.app_context():
        assert BackupService.import_backup(legacy)["persons_restored"] == 1
        blob = get_db().execute("SELECT embedding FROM face_embeddings").fetchone()[0]
        assert is_encrypted(blob)
        assert np.array_equal(open_embedding(blob, pid, image_id)[0], vec)


def test_inner_archive_is_size_checked_too(source):
    app, *_ = source
    archive = _export(app)
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        outer_size = sum(info.file_size for info in zf.infolist())
    with app.app_context():
        inner_size = sum(len(data) for data in open_payload(archive).values())
    assert inner_size > outer_size + 1  # The database compresses well inside the payload.

    app.config["BACKUP_MAX_UNCOMPRESSED_BYTES"] = outer_size + 1
    with app.app_context():
        with pytest.raises(ValidationError, match="expands to more than"):
            BackupService.import_backup(archive)


def test_export_endpoint_serves_the_encrypted_format(source):
    app, *_ = source
    resp = app.test_client().get("/api/database/export")
    assert resp.status_code == 200
    assert NAME.encode() not in resp.data
    names = zipfile.ZipFile(io.BytesIO(resp.data)).namelist()
    assert "people.db" not in names


def test_restored_database_file_has_no_plaintext_templates(source, tmp_path):
    app, _, _, vec = source
    target = make_app(tmp_path / "b", ENCRYPTION_KEY="shared-key")
    with target.app_context():
        BackupService.import_backup(_export(app))
    with open(target.config["DATABASE_PATH"], "rb") as f:
        assert vec.tobytes() not in f.read()
