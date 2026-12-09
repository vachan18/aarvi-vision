"""Helpers for tests that look inside backup archives (format 3 is encrypted, [H13] #205).

Both functions need an app context: they use the instance key.
"""
import io
import json
import zipfile
from typing import Dict

from app.services.backup_service import PAYLOAD_NAME, _decrypt_payload, sign_manifest
from app.services.image_encryption_service import ImageEncryptionService


def open_payload(archive: bytes) -> Dict[str, bytes]:
    """The decrypted inner files ({name: bytes}) of a format-3 backup."""
    with zipfile.ZipFile(io.BytesIO(archive)) as outer:
        manifest = json.loads(outer.read("manifest.json"))
        inner_bytes = _decrypt_payload(outer.read(PAYLOAD_NAME), manifest)
    with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner:
        return {name: inner.read(name) for name in inner.namelist()}


def to_format_2(archive: bytes) -> bytes:
    """Rewrite a format-3 backup as the signed, unencrypted format 2 written before #205."""
    with zipfile.ZipFile(io.BytesIO(archive)) as outer:
        manifest = json.loads(outer.read("manifest.json"))
    files = open_payload(archive)
    legacy = {k: v for k, v in manifest.items() if k not in ("mac", "encrypted", "payload")}
    legacy["format_version"] = 2
    legacy = sign_manifest(legacy, ImageEncryptionService.get_keyring().primary)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
        zf.writestr("manifest.json", json.dumps(legacy, indent=2))
    return out.getvalue()
