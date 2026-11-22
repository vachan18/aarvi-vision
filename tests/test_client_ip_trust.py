"""Client IP trust and admin-login brute-force protection ([H5] Issue #79).

X-Forwarded-For is only honoured for the number of proxy hops the operator
declares in TRUSTED_PROXY_COUNT; a client cannot pick its own rate-limit
bucket. Repeated failed logins trigger an exponential per-IP lockout and a
global pause.
"""
import io

import pytest

from app import create_app
from app.config import TestingConfig
from app.db import get_db
from app.services.consent_service import ConsentService
from app.services.rate_limiter import (
    LockoutPolicy,
    client_bucket_key,
    get_client_identifier,
    get_login_guard,
    get_rate_limiter,
)
from tests.conftest import ADMIN_TEST_PASSCODE

PEER = "10.0.0.1"  # the socket peer (the proxy, when there is one)
CLIENT = "198.51.100.7"  # the address a trusted proxy appends


@pytest.fixture(autouse=True)
def _reset_limiters():
    get_rate_limiter().reset()
    get_login_guard().reset()
    yield
    get_rate_limiter().reset()
    get_login_guard().reset()


@pytest.fixture()
def fake_clock():
    """Drive the login guard's clock by hand."""
    now = [1000.0]
    guard = get_login_guard()
    original = guard._clock
    guard._clock = lambda: now[0]
    yield now
    guard._clock = original


def _make_app(tmp_path, **overrides):
    attrs = {
        "ADMIN_PASSCODE": ADMIN_TEST_PASSCODE,
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "test.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
    }
    attrs.update(overrides)
    app = create_app(type("ScenarioConfig", (TestingConfig,), attrs))
    app.add_url_rule("/_probe/client-ip", "probe_client_ip", get_client_identifier)
    return app


def _login(client, passcode, peer=PEER, xff=None):
    headers = {"X-Forwarded-For": xff} if xff else {}
    return client.post(
        "/api/auth/login",
        json={"passcode": passcode},
        headers=headers,
        environ_base={"REMOTE_ADDR": peer},
    )


# ---- Client IP resolution ---------------------------------------------------------


def test_spoofed_forwarded_for_is_ignored_without_trusted_proxy(tmp_path):
    app = _make_app(tmp_path, TRUSTED_PROXY_COUNT=0)
    with app.test_client() as c:
        for spoof in ("1.2.3.4", "5.6.7.8, 9.9.9.9", "not-an-ip"):
            resp = c.get(
                "/_probe/client-ip",
                headers={"X-Forwarded-For": spoof},
                environ_base={"REMOTE_ADDR": PEER},
            )
            assert resp.get_data(as_text=True) == PEER


def test_one_trusted_proxy_uses_the_hop_it_appended(tmp_path):
    app = _make_app(tmp_path, TRUSTED_PROXY_COUNT=1)
    with app.test_client() as c:
        resp = c.get(
            "/_probe/client-ip",
            headers={"X-Forwarded-For": f"1.2.3.4, {CLIENT}"},
            environ_base={"REMOTE_ADDR": PEER},
        )
        assert resp.get_data(as_text=True) == CLIENT
        # No header at all: fall back to the socket peer.
        resp = c.get("/_probe/client-ip", environ_base={"REMOTE_ADDR": PEER})
        assert resp.get_data(as_text=True) == PEER


def test_two_trusted_proxies_render_cloudflare_shape(tmp_path):
    """Render: Cloudflare appends the client, Render's proxy appends the edge."""
    app = _make_app(tmp_path, TRUSTED_PROXY_COUNT="2")
    with app.test_client() as c:
        resp = c.get(
            "/_probe/client-ip",
            headers={"X-Forwarded-For": f"6.6.6.6, {CLIENT}, 104.22.17.40"},
            environ_base={"REMOTE_ADDR": PEER},
        )
        assert resp.get_data(as_text=True) == CLIENT


@pytest.mark.parametrize("bad", [-1, 6, "-1", "1.0", "one", "1 2", True])
def test_invalid_proxy_count_fails_at_startup(tmp_path, bad):
    with pytest.raises(ValueError, match="TRUSTED_PROXY_COUNT"):
        _make_app(tmp_path, TRUSTED_PROXY_COUNT=bad)


def test_proxy_count_env_value_is_read_raw(monkeypatch):
    """A malformed env value must reach the validator, not become 0 silently."""
    import importlib

    import app.config as config_module

    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "1.0")
    try:
        assert importlib.reload(config_module).Config.TRUSTED_PROXY_COUNT == "1.0"
    finally:
        monkeypatch.delenv("TRUSTED_PROXY_COUNT", raising=False)
        importlib.reload(config_module)


@pytest.mark.parametrize(
    "ip, key",
    [
        ("203.0.113.9", "203.0.113.9"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:ffff:ffff:ffff:ffff", "2001:db8:1:2::/64"),
        ("::ffff:203.0.113.9", "203.0.113.9"),
        ("not-an-ip", "not-an-ip"),
    ],
)
def test_client_bucket_key_groups_ipv6_by_64(ip, key):
    assert client_bucket_key(ip) == key


def test_rotating_ipv6_within_64_does_not_escape_lockout(tmp_path, fake_clock):
    app = _lockout_app(tmp_path)
    with app.test_client() as c:
        for i in range(3):
            _login(c, "wrong", peer=f"2001:db8:1:2::{i + 1:x}")
        assert _login(c, ADMIN_TEST_PASSCODE, peer="2001:db8:1:2::ff").status_code == 429
        assert _login(c, ADMIN_TEST_PASSCODE, peer="2001:db8:1:3::1").status_code == 200


# ---- Rate limit on login cannot be bypassed ---------------------------------------


def test_rotating_forwarded_for_does_not_bypass_login_rate_limit(tmp_path):
    app = _make_app(tmp_path, RATELIMIT_ENABLED=True, TRUSTED_PROXY_COUNT=0)
    with app.test_client() as c:
        codes = [_login(c, "wrong", xff=f"203.0.113.{i}").status_code for i in range(11)]
        assert codes[:10] == [401] * 10
        assert codes[10] == 429
        resp = _login(c, "wrong", xff="203.0.113.250")
        assert resp.status_code == 429
        assert int(resp.headers["Retry-After"]) >= 1


def test_rotating_spoofed_prefix_behind_trusted_proxy_does_not_bypass(tmp_path):
    app = _make_app(tmp_path, RATELIMIT_ENABLED=True, TRUSTED_PROXY_COUNT=1)
    with app.test_client() as c:
        codes = [
            _login(c, "wrong", xff=f"203.0.113.{i}, {CLIENT}").status_code for i in range(11)
        ]
        assert codes[:10] == [401] * 10
        assert codes[10] == 429


# ---- Exponential lockout ----------------------------------------------------------


def _lockout_app(tmp_path, **overrides):
    settings = {
        "LOGIN_LOCKOUT_ENABLED": True,
        "LOGIN_LOCKOUT_THRESHOLD": 3,
        "LOGIN_LOCKOUT_BASE_SECONDS": 30,
        "LOGIN_LOCKOUT_MAX_SECONDS": 100,
        "LOGIN_GLOBAL_FAILURE_LIMIT": 1000,
        "LOGIN_GLOBAL_WINDOW_SECONDS": 600,
    }
    settings.update(overrides)
    return _make_app(tmp_path, **settings)


def test_lockout_starts_after_threshold_and_blocks_correct_passcode(tmp_path, fake_clock):
    app = _lockout_app(tmp_path)
    with app.test_client() as c:
        assert [_login(c, "wrong").status_code for _ in range(3)] == [401, 401, 401]
        locked = _login(c, ADMIN_TEST_PASSCODE)
        assert locked.status_code == 429
        assert locked.headers["Retry-After"] == "30"
        body = locked.get_json()
        assert "token" not in body
        assert "locked" in body["error"]["message"]


def test_lockout_doubles_then_caps_and_expires(tmp_path, fake_clock):
    app = _lockout_app(tmp_path)
    with app.test_client() as c:
        for _ in range(3):
            _login(c, "wrong")
        assert _login(c, "wrong").headers["Retry-After"] == "30"

        fake_clock[0] += 30
        assert _login(c, "wrong").status_code == 401  # 4th failure -> 60 s
        assert _login(c, "wrong").headers["Retry-After"] == "60"

        fake_clock[0] += 60
        assert _login(c, "wrong").status_code == 401  # 5th failure -> 120 s, capped at 100
        assert _login(c, "wrong").headers["Retry-After"] == "100"

        fake_clock[0] += 100
        assert _login(c, ADMIN_TEST_PASSCODE).status_code == 200


def test_successful_login_resets_failure_count(tmp_path, fake_clock):
    app = _lockout_app(tmp_path)
    with app.test_client() as c:
        _login(c, "wrong")
        _login(c, "wrong")
        assert _login(c, ADMIN_TEST_PASSCODE).status_code == 200
        assert [_login(c, "wrong").status_code for _ in range(3)] == [401, 401, 401]
        assert _login(c, "wrong").status_code == 429


def test_per_ip_lockout_does_not_affect_other_clients(tmp_path, fake_clock):
    app = _lockout_app(tmp_path)
    with app.test_client() as c:
        for _ in range(3):
            _login(c, "wrong", peer="192.0.2.1")
        assert _login(c, ADMIN_TEST_PASSCODE, peer="192.0.2.1").status_code == 429
        assert _login(c, ADMIN_TEST_PASSCODE, peer="192.0.2.2").status_code == 200


def test_spoofed_forwarded_for_does_not_escape_lockout(tmp_path, fake_clock):
    app = _lockout_app(tmp_path, TRUSTED_PROXY_COUNT=0)
    with app.test_client() as c:
        for i in range(3):
            _login(c, "wrong", xff=f"203.0.113.{i}")
        assert _login(c, ADMIN_TEST_PASSCODE, xff="203.0.113.99").status_code == 429


def test_global_failure_limit_pauses_every_client(tmp_path, fake_clock):
    app = _lockout_app(tmp_path, LOGIN_LOCKOUT_THRESHOLD=50, LOGIN_GLOBAL_FAILURE_LIMIT=4)
    with app.test_client() as c:
        for i in range(4):
            assert _login(c, "wrong", peer=f"192.0.2.{i}").status_code == 401
        paused = _login(c, ADMIN_TEST_PASSCODE, peer="192.0.2.200")
        assert paused.status_code == 429
        assert paused.headers["Retry-After"] == "30"

        fake_clock[0] += 30
        assert _login(c, ADMIN_TEST_PASSCODE, peer="192.0.2.200").status_code == 200


def test_empty_passcode_does_not_count_as_failure(tmp_path, fake_clock):
    app = _lockout_app(tmp_path)
    with app.test_client() as c:
        for _ in range(5):
            assert _login(c, "").status_code == 400
        assert _login(c, ADMIN_TEST_PASSCODE).status_code == 200


def test_concurrent_attempts_cannot_exceed_threshold(fake_clock):
    """Check and count are atomic: no attempt passes once the threshold is used up."""
    guard = get_login_guard()
    policy = LockoutPolicy(
        threshold=3, base_seconds=30, max_seconds=100,
        global_limit=1000, global_window_seconds=600,
    )
    # Three attempts "in flight" at once (none has reported its result yet).
    results = [guard.begin_attempt("192.0.2.1", policy)[0] for _ in range(5)]
    assert results[:3] == [0, 0, 0]
    assert all(r > 0 for r in results[3:])


def test_success_takes_back_its_global_count(fake_clock):
    guard = get_login_guard()
    policy = LockoutPolicy(
        threshold=50, base_seconds=30, max_seconds=100,
        global_limit=3, global_window_seconds=600,
    )
    for i in range(5):  # five successful logins never trip the global pause
        _, attempt = guard.begin_attempt(f"192.0.2.{i}", policy)
        guard.record_success(f"192.0.2.{i}", attempt)
        fake_clock[0] += 1
    assert guard.begin_attempt("192.0.2.99", policy)[0] == 0


# ---- Consent record uses the same resolver ----------------------------------------


def test_consent_ip_hash_ignores_spoofed_forwarded_for(tmp_path, sample_face_bytes):
    app = _make_app(tmp_path, ADMIN_PASSCODE=None, TRUSTED_PROXY_COUNT=0)
    with app.test_client() as c:
        resp = c.post(
            "/api/persons",
            data={
                "name": "Ada Lovelace",
                "consent": "yes",
                "image": (io.BytesIO(sample_face_bytes), "ada.jpg"),
            },
            content_type="multipart/form-data",
            headers={"X-Forwarded-For": "1.2.3.4"},
            environ_base={"REMOTE_ADDR": PEER},
        )
        assert resp.status_code == 201
        person_id = resp.get_json()["person"]["id"]
        with app.test_request_context():
            stored = get_db().execute(
                "SELECT client_ip_hash FROM persons WHERE id = ?", (person_id,)
            ).fetchone()["client_ip_hash"]
            assert stored == ConsentService.hash_client_ip(PEER)
            assert stored != ConsentService.hash_client_ip("1.2.3.4")
