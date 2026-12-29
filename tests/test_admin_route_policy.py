"""[H2] Issue #76: admin passcode must protect every sensitive /api endpoint.

Policy (see app/auth.py and docs/admin-access-policy.md):
  * every /api route accepting a method other than GET/HEAD/OPTIONS requires
    admin, except the endpoints in ADMIN_EXEMPT_ENDPOINTS;
  * every bulk-export GET in ADMIN_GUARDED_GET_ENDPOINTS requires admin.
"""
import io

import pytest

from app import create_app
from app.auth import (
    ADMIN_EXEMPT_ENDPOINTS,
    ADMIN_GUARDED_GET_ENDPOINTS,
    admin_exempt,
    admin_required,
    find_admin_policy_violations,
)
from app.config import TestingConfig
from app.services.benchmark_service import BenchmarkService
from app.services.rate_limiter import get_rate_limiter
from tests.conftest import ADMIN_TEST_PASSCODE

# (method, path, extra request kwargs) for every route newly guarded by #76.
NEWLY_GUARDED_ROUTES = [
    ("GET", "/api/database/export", {}),
    ("POST", "/api/database/import", {}),
    ("DELETE", "/api/history", {}),
    ("DELETE", "/api/history/999999", {}),
    ("GET", "/api/history/export", {}),
    ("GET", "/api/analytics/presence/export", {}),
    ("POST", "/api/suggestions/unknown/no-such-cluster/dismiss", {}),
    ("GET", "/api/suggestions/unknown", {}),  # [N1] #116
    ("POST", "/api/diagnostics/clear-cache", {}),
    ("GET", "/api/benchmark?iterations=1", {}),
    ("POST", "/api/benchmark?iterations=1", {}),
    # Names, face photos, consent records and history ([I6] #211).
    ("GET", "/api/persons", {}),
    ("GET", "/api/persons/999999", {}),
    ("GET", "/api/persons/999999/image", {}),
    ("GET", "/api/persons/999999/images", {}),
    ("GET", "/api/persons/999999/images/1", {}),
    ("GET", "/api/persons/999999/consent", {}),
    ("GET", "/api/history", {}),
    ("GET", "/api/history/999999", {}),
    ("GET", "/api/history/999999/thumbnail", {}),
    ("GET", "/api/analytics/presence", {}),
]


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    get_rate_limiter().reset()
    yield
    get_rate_limiter().reset()


@pytest.fixture(autouse=True)
def _fast_benchmark(monkeypatch):
    """Keep benchmark calls cheap; the real run loads models and burns CPU."""
    monkeypatch.setattr(
        BenchmarkService,
        "run_benchmark",
        staticmethod(lambda iterations=5: {"status": "ok", "iterations": iterations}),
    )


def _call(client, method, path, kwargs):
    return client.open(path, method=method, **kwargs)


def _login(client):
    resp = client.post("/api/auth/login", json={"passcode": ADMIN_TEST_PASSCODE})
    assert resp.status_code == 200, resp.get_json()


# ---- Route inventory -----------------------------------------------------------


def test_every_api_route_complies_with_admin_policy(app):
    violations = find_admin_policy_violations(app)
    assert not violations, (
        "These /api routes change state or bulk-export data but are neither "
        "@admin_required nor an @admin_exempt endpoint listed in "
        f"ADMIN_EXEMPT_ENDPOINTS: {violations}"
    )


def test_policy_endpoint_lists_reference_real_routes(app):
    endpoints = {rule.endpoint for rule in app.url_map.iter_rules()}
    missing = (ADMIN_EXEMPT_ENDPOINTS | ADMIN_GUARDED_GET_ENDPOINTS) - endpoints
    assert not missing, f"Policy lists endpoints that no longer exist: {missing}"


def test_inventory_flags_a_new_unguarded_write_route():
    """Adding an unguarded write route must make the inventory test fail."""
    app = create_app(TestingConfig)

    def probe():
        return "ok"

    app.add_url_rule("/api/__probe", "probe", probe, methods=["POST"])
    assert ("/api/__probe", ["OPTIONS", "POST"]) in find_admin_policy_violations(app)


def test_inventory_flags_exempt_marker_without_policy_entry():
    """@admin_exempt alone is not enough; the endpoint must be in the policy list."""
    app = create_app(TestingConfig)

    @admin_exempt
    def probe():
        return "ok"

    app.add_url_rule("/api/__probe", "probe", probe, methods=["DELETE"])
    assert any(rule == "/api/__probe" for rule, _ in find_admin_policy_violations(app))


def test_inventory_accepts_guarded_route():
    app = create_app(TestingConfig)

    @admin_required
    def probe():
        return "ok"

    app.add_url_rule("/api/__probe", "probe", probe, methods=["POST"])
    assert find_admin_policy_violations(app) == []


# ---- Behaviour in each mode -------------------------------------------------------


@pytest.mark.parametrize("method,path,kwargs", NEWLY_GUARDED_ROUTES)
def test_protected_mode_rejects_without_session(protected_client, method, path, kwargs):
    resp = _call(protected_client, method, path, kwargs)
    assert resp.status_code == 403
    body = resp.get_json()
    assert body["status"] == "error"
    assert body["error"]["code"] == 403
    assert "Admin authorization required" in body["error"]["message"]


@pytest.mark.parametrize("method,path,kwargs", NEWLY_GUARDED_ROUTES)
def test_protected_mode_with_session_matches_open_mode(
    client, protected_client, method, path, kwargs
):
    open_resp = _call(client, method, path, kwargs)
    _login(protected_client)
    admin_resp = _call(protected_client, method, path, kwargs)

    assert open_resp.status_code not in (401, 403)
    assert admin_resp.status_code == open_resp.status_code


def test_admin_can_clear_history_and_import_requires_file(protected_client):
    _login(protected_client)
    cleared = protected_client.delete("/api/history")
    assert cleared.status_code == 200
    assert cleared.get_json()["status"] == "ok"

    no_file = protected_client.post("/api/database/import")
    assert no_file.status_code == 400

    bad_zip = protected_client.post(
        "/api/database/import",
        data={"backup": (io.BytesIO(b"not a zip"), "backup.zip")},
        content_type="multipart/form-data",
    )
    assert bad_zip.status_code in (400, 500)


def test_exempt_routes_stay_open_in_protected_mode(protected_client):
    assert protected_client.post("/api/auth/logout").status_code == 200
    assert protected_client.post("/api/auth/login", json={"passcode": "wrong"}).status_code == 401
    # Live identity endpoints stay usable without an admin session.
    assert protected_client.post("/api/liveness/challenge", json={}).status_code != 403
    assert protected_client.post("/api/liveness/verify", json={}).status_code != 403
    assert protected_client.post("/api/recognize", json={}).status_code != 403


# ---- Rate limits ------------------------------------------------------------------


def test_benchmark_is_rate_limited(protected_app):
    protected_app.config["RATELIMIT_ENABLED"] = True
    with protected_app.test_client() as c:
        _login(c)
        codes = [c.post("/api/benchmark?iterations=1").status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200]
    assert codes[3] == 429


def test_unauthenticated_calls_do_not_consume_rate_limit(protected_app):
    """Admin check runs before the limiter, so 403s don't lock out the admin."""
    protected_app.config["RATELIMIT_ENABLED"] = True
    with protected_app.test_client() as c:
        for _ in range(5):
            assert c.post("/api/benchmark").status_code == 403
        _login(c)
        assert c.post("/api/benchmark?iterations=1").status_code == 200
