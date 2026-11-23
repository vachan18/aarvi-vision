"""#168: classic upload previews must render under the page CSP.

The CSP allows ``img-src 'self' data:``. Previews built with
``URL.createObjectURL`` (blob: URLs) are blocked, so the classic register and
manage pages preview chosen files as data: URLs instead.
"""
from pathlib import Path

import pytest

STATIC_JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"


@pytest.mark.parametrize("script", ["register.js", "manage.js"])
def test_upload_previews_use_data_urls_not_blob_urls(script):
    js = (STATIC_JS / script).read_text(encoding="utf-8")
    assert "createObjectURL" not in js
    assert "readAsDataURL" in js


@pytest.mark.parametrize("path", ["/register", "/manage"])
def test_img_src_stays_self_and_data_only(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    directives = {
        d.strip().split(" ", 1)[0]: d.strip()
        for d in resp.headers["Content-Security-Policy"].split(";")
        if d.strip()
    }
    # The fix must not widen the policy with blob:.
    assert directives["img-src"] == "img-src 'self' data:"
