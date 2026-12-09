"""Backup integrity ([N1] #116): signed manifests, per-file hashes, kept session
epochs, and limits on how far an archive may expand.

Most tests here use the signed, unencrypted format 2, which still imports; the
encrypted format 3 has its own tests in test_backup_archive_encryption_205.py."""
import hashlib
import io
import json
import zipfile

import pytest

from app.auth import bump_auth_epoch, get_auth_epoch
from app.db import get_db
from app.services.backup_service import BackupService
from app.services.person_service import PersonService
from app.validators import ValidationError
from tests.backup_helpers import open_payload, to_format_2


@pytest.fixture()
def exported(app, sample_image_bytes):
    """A current (format 3, encrypted) backup of one person with one photo."""
    with app.app_context():
        PersonService.create_person(
            name="Backup Person", photos=[(sample_image_bytes, "jpg", {})], require_face=False
        )
        archive, _ = BackupService.export_backup()
    return archive.getvalue()


@pytest.fixture()
def backup(app, exported):
    """The same backup in the signed, unencrypted format 2."""
    with app.app_context():
        return to_format_2(exported)


def _rewrite(archive: bytes, edit) -> bytes:
    """Copy ``archive``, letting ``edit(files)`` change the {name: bytes} map."""
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        files = {name: zf.read(name) for name in zf.namelist()}
    edit(files)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return out.getvalue()


def _import(client, archive: bytes, **form):
    return client.post(
        "/api/database/import",
        data={"backup": (io.BytesIO(archive), "backup.zip"), **form},
        content_type="multipart/form-data",
    )


def test_export_signs_manifest_and_lists_every_photo(app, exported):
    with zipfile.ZipFile(io.BytesIO(exported)) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        assert sorted(zf.namelist()) == ["manifest.json", "payload.enc"]
    with app.app_context():
        files = open_payload(exported)
    faces = [n for n in files if n.startswith("faces/")]
    assert faces and sorted(manifest["files"]) == sorted(faces)
    for name in faces:
        assert manifest["files"][name] == hashlib.sha256(files[name]).hexdigest()
    assert manifest["format_version"] == 3
    assert manifest["mac"]["alg"] == "HMAC-SHA256"
    assert manifest["mac"]["key_id"] == manifest["photo_key_id"]


def test_untouched_signed_backup_restores(client, backup):
    resp = _import(client, backup)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["persons_restored"] == 1


def test_database_edited_with_matching_checksum_is_rejected(client, backup):
    # An attacker can recompute the plain SHA-256, but not the keyed MAC.
    def edit(files):
        files["people.db"] = files["people.db"] + b"\0"
        manifest = json.loads(files["manifest.json"])
        manifest["db_sha256"] = manifest["people_db_sha256"] = hashlib.sha256(files["people.db"]).hexdigest()
        files["manifest.json"] = json.dumps(manifest).encode()

    resp = _import(client, _rewrite(backup, edit))
    assert resp.status_code == 400
    assert "signature is invalid" in resp.get_json()["error"]["message"]


def test_photo_swapped_inside_archive_is_rejected(client, backup):
    def edit(files):
        name = next(n for n in files if n.startswith("faces/"))
        files[name] = b"replaced"

    resp = _import(client, _rewrite(backup, edit))
    assert resp.status_code == 400
    assert "checksum mismatch" in resp.get_json()["error"]["message"]


def test_extra_photo_not_in_manifest_is_rejected(client, backup):
    def edit(files):
        files["faces/planted.jpg"] = b"planted"

    resp = _import(client, _rewrite(backup, edit))
    assert resp.status_code == 400
    assert "do not match the signed manifest" in resp.get_json()["error"]["message"]


def test_unsigned_backup_needs_explicit_opt_in(client, backup):
    def strip_mac(files):
        manifest = json.loads(files["manifest.json"])
        manifest.pop("mac")
        files["manifest.json"] = json.dumps(manifest).encode()

    unsigned = _rewrite(backup, strip_mac)
    refused = _import(client, unsigned)
    assert refused.status_code == 400
    assert "not signed" in refused.get_json()["error"]["message"]

    accepted = _import(client, unsigned, allow_unsigned="true")
    assert accepted.status_code == 200, accepted.get_json()


def test_restore_cannot_roll_back_a_session_revocation(app, client, backup):
    with app.app_context():
        conn = get_db()
        before = get_auth_epoch(conn, "admin")
        revoked = bump_auth_epoch(conn, "admin")  # e.g. "sign out everywhere" after the export
    assert revoked == before + 1

    assert _import(client, backup).status_code == 200
    with app.app_context():
        assert get_auth_epoch(get_db(), "admin") == revoked


def test_archive_that_expands_past_the_limit_is_rejected(app, client, backup):
    app.config["BACKUP_MAX_UNCOMPRESSED_BYTES"] = 1024
    resp = _import(client, backup)
    assert resp.status_code == 400
    assert "BACKUP_MAX_UNCOMPRESSED_BYTES" in resp.get_json()["error"]["message"]


def test_archive_with_too_many_entries_is_rejected(app):
    app.config["BACKUP_MAX_ENTRIES"] = 3
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for i in range(4):
            zf.writestr(f"faces/{i}.jpg", b"x")
    with app.app_context():
        with pytest.raises(ValidationError, match="too many files"):
            BackupService.import_backup(out.getvalue())
