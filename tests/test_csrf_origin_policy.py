"""CSRF protection for state-changing API requests ([H10] #146).

A browser attaches the aarvi_session cookie to same-site requests, and in open
mode (no ADMIN_PASSCODE) no credential is needed at all, so any web page could
make a visitor's browser POST to a local AARVI. State-changing /api requests
from a browser must therefore come from AARVI's own origin, or from an origin
listed exactly in ALLOWED_ORIGINS. Non-browser clients (no Origin and no
Sec-Fetch-Site header) are unaffected.
"""

import re

import pytest

from app import create_app
from app.config import TestingConfig

from tests.conftest import ADMIN_TEST_PASSCODE

UNSAFE = ("POST", "PUT", "PATCH", "DELETE")
CROSS_SITE = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
SAME_SITE_SIBLING = {"Origin": "https://evil.aarvi.example", "Sec-Fetch-Site": "same-site"}


def _is_csrf_rejection(resp) -> bool:
    body = resp.get_json(silent=True) or {}
    error = body.get("error") or {}
    return resp.status_code == 403 and error.get("reason") == "csrf_failed"


def _app(tmp_path, **overrides):
    attrs = {
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "test.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
        **overrides,
    }
    return create_app(type("Cfg", (TestingConfig,), attrs))


@pytest.fixture()
def admin_client(protected_app):
    """Protected app with a logged-in admin session cookie."""
    client = protected_app.test_client()
    resp = client.post("/api/auth/login", json={"passcode": ADMIN_TEST_PASSCODE})
    assert resp.status_code == 200
    return client


# ---- Attacks that must be rejected ----------------------------------------------------------

def test_cross_site_post_with_admin_cookie_is_rejected(admin_client):
    resp = admin_client.post("/api/retention/purge?dry_run=1", headers=CROSS_SITE)
    assert _is_csrf_rejection(resp)


def test_cross_site_multipart_form_post_is_rejected(admin_client, sample_image_bytes):
    # multipart/form-data is a "simple" request: browsers send it cross-site without a preflight.
    import io
    resp = admin_client.post(
        "/api/persons",
        data={"name": "Mallory", "consent": "true", "image": (io.BytesIO(sample_image_bytes), "x.jpg")},
        content_type="multipart/form-data",
        headers=CROSS_SITE,
    )
    assert _is_csrf_rejection(resp)


def test_same_site_sibling_subdomain_is_rejected(admin_client):
    resp = admin_client.post("/api/retention/purge?dry_run=1", headers=SAME_SITE_SIBLING)
    assert _is_csrf_rejection(resp)


def test_open_mode_drive_by_post_without_cookie_is_rejected(client):
    resp = client.post("/api/retention/purge?dry_run=1", headers=CROSS_SITE)
    assert _is_csrf_rejection(resp)


def test_opaque_null_origin_is_rejected(client):
    # Sandboxed iframes and file:// pages send Origin: null.
    resp = client.post("/api/retention/purge?dry_run=1", headers={"Origin": "null"})
    assert _is_csrf_rejection(resp)


def test_foreign_origin_without_fetch_metadata_is_rejected(client):
    # Older browsers send Origin but not Sec-Fetch-Site.
    resp = client.post("/api/retention/purge?dry_run=1", headers={"Origin": "https://evil.example"})
    assert _is_csrf_rejection(resp)


def test_cross_site_header_cannot_be_bypassed_with_an_unverified_api_key_header(client):
    resp = client.post(
        "/api/retention/purge?dry_run=1", headers={**CROSS_SITE, "X-API-Key": "anything"}
    )
    assert _is_csrf_rejection(resp)


def test_wildcard_cors_never_authorises_cross_origin_writes(tmp_path):
    client = _app(tmp_path, ALLOWED_ORIGINS="*").test_client()
    resp = client.post("/api/retention/purge?dry_run=1", headers=CROSS_SITE)
    assert _is_csrf_rejection(resp)


def test_rejection_does_not_trigger_the_admin_passcode_prompt(client):
    """admin_auth.js prompts on error.code 403; the reason field lets it tell the two apart."""
    resp = client.post("/api/retention/purge?dry_run=1", headers=CROSS_SITE)
    body = resp.get_json()
    assert body["status"] == "error"
    assert body["error"]["reason"] == "csrf_failed"
    js = (
        __import__("pathlib").Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "admin_auth.js"
    ).read_text(encoding="utf-8")
    assert "csrf_failed" in js


# ---- Legitimate requests that must still work -----------------------------------------------

def test_same_origin_browser_request_is_allowed(admin_client):
    resp = admin_client.post(
        "/api/retention/purge?dry_run=1",
        headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"},
    )
    assert resp.status_code == 200


def test_matching_origin_without_fetch_metadata_is_allowed(admin_client):
    resp = admin_client.post("/api/retention/purge?dry_run=1", headers={"Origin": "http://localhost"})
    assert resp.status_code == 200


def test_https_origin_behind_tls_terminating_proxy_is_allowed(admin_client):
    # Render terminates TLS: Flask sees http while the browser's Origin is https.
    resp = admin_client.post("/api/retention/purge?dry_run=1", headers={"Origin": "https://localhost"})
    assert resp.status_code == 200


def test_non_browser_client_without_origin_is_allowed(admin_client):
    resp = admin_client.post("/api/retention/purge?dry_run=1")
    assert resp.status_code == 200


def test_explicitly_allowed_origin_may_write(tmp_path):
    client = _app(tmp_path, ALLOWED_ORIGINS="https://console.example").test_client()
    resp = client.post(
        "/api/retention/purge?dry_run=1",
        headers={"Origin": "https://console.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert resp.status_code == 200


@pytest.mark.parametrize("method", ["GET", "OPTIONS"])
def test_safe_methods_are_not_checked(client, method):
    resp = client.open("/api/health", method=method, headers=CROSS_SITE)
    assert not _is_csrf_rejection(resp)


# ---- Route inventory: every state-changing /api route is covered ----------------------------

def _unsafe_api_routes(app):
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue
        for method in sorted(set(rule.methods) & set(UNSAFE)):
            url = re.sub(r"<(?:int:)?(\w+)>", lambda m: "1" if "int:" in m.group(0) else "x", rule.rule)
            yield method, url


def test_every_state_changing_api_route_rejects_cross_site_requests(admin_client, protected_app):
    routes = list(_unsafe_api_routes(protected_app))
    # Sanity check that the inventory found the high-risk routes.
    for expected in (("POST", "/api/persons"), ("DELETE", "/api/persons/1"), ("POST", "/api/database/import"),
                     ("DELETE", "/api/history"), ("POST", "/api/retention/purge"), ("POST", "/api/auth/login")):
        assert expected in routes, expected
    unprotected = []
    for method, url in routes:
        resp = admin_client.open(url, method=method, headers=CROSS_SITE)
        if not _is_csrf_rejection(resp):
            unprotected.append(f"{method} {url} -> {resp.status_code}")
    assert not unprotected, "State-changing routes accept cross-site requests:\n" + "\n".join(unprotected)
