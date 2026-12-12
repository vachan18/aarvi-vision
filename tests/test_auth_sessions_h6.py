"""[H6] Issue #80: signed persistent sessions, hashed passcode, no API key in URLs.

"Workers" and "restarts" are separate app instances that share SECRET_KEY and
the database, the same state two Gunicorn workers or a restarted process share.
"""
import json
import logging
import secrets
import sqlite3

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

import app.auth as auth
from app import create_app
from app.auth import SESSION_COOKIE_NAME
from app.config import TestingConfig
from app.services.migration_service import MigrationService
from app.services.rate_limiter import get_login_guard

PASSCODE = "correct horse battery staple"
API_KEY = "k3y-" + "x" * 40
SECRET_KEY = "s" * 64
# One hash for every app instance: a re-generated hash (new salt) is a passcode
# change and correctly revokes sessions.
PASSCODE_HASH = generate_password_hash(PASSCODE)


def make_config(tmp_path, **overrides):
    attrs = {
        "SECRET_KEY": SECRET_KEY,
        "ADMIN_PASSCODE": PASSCODE_HASH,
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "test.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
    }
    attrs.update(overrides)
    return type("Cfg", (TestingConfig,), attrs)


def make_app(tmp_path, **overrides):
    return create_app(make_config(tmp_path, **overrides))


@pytest.fixture(autouse=True)
def _reset_login_guard():
    get_login_guard().reset()
    yield
    get_login_guard().reset()


def login(client, passcode=PASSCODE, **extra):
    return client.post("/api/auth/login", json={"passcode": passcode, **extra})


def session_cookie(client):
    cookie = client.get_cookie(SESSION_COOKIE_NAME)
    assert cookie is not None, "no session cookie was set"
    return cookie.value


def our_set_cookie(resp):
    """The Set-Cookie header for the session cookie (others may clear legacy cookies)."""
    matches = [h for h in resp.headers.getlist("Set-Cookie") if h.startswith(f"{SESSION_COOKIE_NAME}=")]
    assert len(matches) == 1, resp.headers.getlist("Set-Cookie")
    return matches[0]


def is_admin(client):
    return client.get("/api/auth/status").get_json()["is_admin"]


def with_cookie(app, value):
    client = app.test_client()
    client.set_cookie(SESSION_COOKIE_NAME, value)
    return client


# ---- Login response and cookie ------------------------------------------------

def test_login_body_has_no_token_and_cookie_is_httponly_lax(tmp_path):
    client = make_app(tmp_path).test_client()
    resp = login(client)
    assert resp.status_code == 200
    assert "token" not in resp.get_json()
    set_cookie = our_set_cookie(resp)
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie
    assert "Secure" not in set_cookie  # development over plain HTTP
    assert is_admin(client) is True


def test_production_session_cookie_is_secure(tmp_path):
    app = make_app(
        tmp_path,
        APP_ENV="production",
        APP_ENV_SOURCE="explicit",
        HOST="0.0.0.0",
        SECRET_KEY=secrets.token_hex(32),
        ENCRYPTION_KEY=secrets.token_urlsafe(32),
        API_KEY=secrets.token_urlsafe(32),
    )
    assert app.config["SESSION_COOKIE_SECURE"] is True
    resp = app.test_client().post(
        "/api/auth/login", json={"passcode": PASSCODE}, base_url="https://localhost"
    )
    assert resp.status_code == 200
    assert "Secure" in our_set_cookie(resp)


def test_session_cookie_secure_can_be_forced_off(tmp_path):
    app = make_app(tmp_path, SESSION_COOKIE_SECURE=False)
    assert app.config["SESSION_COOKIE_SECURE"] is False


# ---- Persistence across restarts and workers --------------------------------

def test_session_survives_restart(tmp_path):
    first = make_app(tmp_path).test_client()
    login(first)
    cookie = session_cookie(first)

    restarted = make_app(tmp_path)  # new process: same secret and database
    assert is_admin(with_cookie(restarted, cookie)) is True


def test_session_works_across_two_workers_and_logout_revokes_everywhere(tmp_path):
    worker_a, worker_b = make_app(tmp_path), make_app(tmp_path)
    browser = worker_a.test_client()
    login(browser)
    cookie = session_cookie(browser)

    on_b = with_cookie(worker_b, cookie)
    assert is_admin(on_b) is True
    assert on_b.post("/api/retention/purge?dry_run=true").status_code == 200

    other_device = with_cookie(worker_a, cookie)  # a copy of the same cookie
    assert on_b.post("/api/auth/logout").status_code == 200

    assert is_admin(other_device) is False
    assert other_device.post("/api/retention/purge?dry_run=true").status_code == 403
    assert is_admin(with_cookie(worker_b, cookie)) is False  # replayed cookie


def test_signing_in_again_after_logout_works(tmp_path):
    client = make_app(tmp_path).test_client()
    login(client)
    client.post("/api/auth/logout")
    assert is_admin(client) is False
    login(client)
    assert is_admin(client) is True


def test_anonymous_logout_does_not_sign_others_out(tmp_path):
    app = make_app(tmp_path)
    admin = app.test_client()
    login(admin)
    assert app.test_client().post("/api/auth/logout").status_code == 200
    assert is_admin(admin) is True


def test_passcode_change_invalidates_existing_sessions(tmp_path):
    client = make_app(tmp_path).test_client()
    login(client)
    cookie = session_cookie(client)

    changed = make_app(tmp_path, ADMIN_PASSCODE=generate_password_hash("a brand new passcode"))
    assert is_admin(with_cookie(changed, cookie)) is False


def test_plaintext_dev_passcode_sessions_survive_restart(tmp_path):
    first = make_app(tmp_path, ADMIN_PASSCODE="local-passcode").test_client()
    assert login(first, "local-passcode").status_code == 200
    cookie = session_cookie(first)
    restarted = make_app(tmp_path, ADMIN_PASSCODE="local-passcode")
    assert is_admin(with_cookie(restarted, cookie)) is True


def test_expired_session_is_rejected(tmp_path, monkeypatch):
    app = make_app(tmp_path, ADMIN_SESSION_TTL_SECONDS=3600)
    client = app.test_client()
    now = 1_900_000_000.0
    monkeypatch.setattr(auth, "_now", lambda: now)
    login(client)
    monkeypatch.setattr(auth, "_now", lambda: now + 3599)
    assert is_admin(client) is True
    monkeypatch.setattr(auth, "_now", lambda: now + 3601)
    assert is_admin(client) is False


def test_tampered_or_foreign_cookie_is_rejected(tmp_path):
    client = make_app(tmp_path).test_client()
    login(client)
    cookie = session_cookie(client)
    tampered = cookie[:-2] + ("AA" if not cookie.endswith("AA") else "BB")
    assert is_admin(with_cookie(make_app(tmp_path), tampered)) is False

    other_secret = make_app(tmp_path, SECRET_KEY="o" * 64)
    assert is_admin(with_cookie(other_secret, cookie)) is False


def test_legacy_admin_session_cookie_no_longer_authenticates(tmp_path):
    client = make_app(tmp_path).test_client()
    client.set_cookie("admin_session", "a" * 64)
    assert is_admin(client) is False


# ---- Hashed passcode only ---------------------------------------------------

def test_plaintext_passcode_is_hashed_in_memory(tmp_path):
    app = make_app(tmp_path, ADMIN_PASSCODE="local-passcode")
    stored = app.config["ADMIN_PASSCODE"]
    assert stored != "local-passcode"
    assert check_password_hash(stored, "local-passcode")


def test_hash_passcode_cli_prints_a_hash(tmp_path):
    app = make_app(tmp_path)
    result = app.test_cli_runner().invoke(args=["hash-passcode"], input="new-pass\nnew-pass\n")
    assert result.exit_code == 0, result.output
    printed = result.output.strip().splitlines()[-1]
    assert check_password_hash(printed, "new-pass")
    assert "new-pass" not in printed


def test_hash_passcode_cli_rejects_mismatch_and_empty(tmp_path):
    runner = make_app(tmp_path).test_cli_runner()
    mismatch = runner.invoke(args=["hash-passcode"], input="one\ntwo\n")
    assert mismatch.exit_code != 0
    empty = runner.invoke(args=["hash-passcode"], input="  \n  \n")
    assert empty.exit_code != 0


def test_revoke_sessions_cli_signs_everyone_out(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    login(client)
    result = app.test_cli_runner().invoke(args=["auth", "revoke-sessions", "--scope", "admin"])
    assert result.exit_code == 0, result.output
    assert is_admin(client) is False


def test_auth_state_migration_is_seeded_and_idempotent(tmp_path):
    make_app(tmp_path)
    with sqlite3.connect(tmp_path / "data" / "test.db") as conn:
        rows = dict(conn.execute("SELECT scope, epoch FROM auth_state").fetchall())
        assert rows == {"admin": 0, "api": 0}
        assert MigrationService.run_migrations(conn) == []
    make_app(tmp_path)  # a second start applies nothing twice


# ---- X-Admin-Token for scripts ----------------------------------------------

def test_admin_token_is_off_by_default(tmp_path):
    client = make_app(tmp_path).test_client()
    resp = login(client, issue_token=True)
    assert "token" not in resp.get_json()
    script = make_app(tmp_path).test_client()
    assert script.post(
        "/api/retention/purge?dry_run=true", headers={"X-Admin-Token": "anything"}
    ).status_code == 403


def test_admin_token_when_enabled_is_revoked_by_logout(tmp_path):
    app = make_app(tmp_path, ADMIN_TOKEN_HEADER_ENABLED=True)
    assert "token" not in login(app.test_client()).get_json()  # browsers never get one

    token = login(app.test_client(), issue_token=True).get_json()["token"]
    script = app.test_client()  # no cookie jar use: header only
    headers = {"X-Admin-Token": token}
    assert script.post("/api/retention/purge?dry_run=true", headers=headers).status_code == 200
    assert script.post("/api/auth/logout", headers=headers).status_code == 200
    assert script.post("/api/retention/purge?dry_run=true", headers=headers).status_code == 403


def test_forged_admin_token_is_rejected(tmp_path):
    client = make_app(tmp_path, ADMIN_TOKEN_HEADER_ENABLED=True).test_client()
    for token in ("garbage", "a" * 64, "eyJlcG9jaCI6MH0.forged.sig"):
        assert client.post(
            "/api/retention/purge?dry_run=true", headers={"X-Admin-Token": token}
        ).status_code == 403


def test_bearer_header_no_longer_counts_as_admin(tmp_path):
    client = make_app(tmp_path).test_client()
    assert client.post(
        "/api/retention/purge?dry_run=true", headers={"Authorization": "Bearer " + "a" * 64}
    ).status_code == 403


# ---- API key ----------------------------------------------------------------

def api_app(tmp_path, **overrides):
    return make_app(tmp_path, API_KEY=API_KEY, **overrides)


def test_api_key_in_query_string_no_longer_authenticates(tmp_path):
    client = api_app(tmp_path).test_client()
    resp = client.get(f"/api/persons?api_key={API_KEY}")
    assert resp.status_code == 401
    assert resp.get_json()["error"]["reason"] == "api_key_required"


def test_api_key_cookie_no_longer_authenticates(tmp_path):
    client = api_app(tmp_path).test_client()
    client.set_cookie("api_key", API_KEY)
    assert client.get("/api/persons").status_code == 401


def test_api_key_headers_still_work(tmp_path):
    client = api_app(tmp_path).test_client()
    url = "/api/history/stats"
    assert client.get(url, headers={"X-API-Key": API_KEY}).status_code == 200
    assert client.get(url, headers={"Authorization": f"Bearer {API_KEY}"}).status_code == 200
    assert client.get(url, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get(url, headers={"X-API-Key": "ünïcode"}).status_code == 401


def test_api_key_alone_cannot_read_biometric_data(tmp_path):
    """The API key opens the API, not names, photos or history ([I6] #211)."""
    client = api_app(tmp_path).test_client()
    headers = {"X-API-Key": API_KEY}
    for url in ("/api/persons", "/api/persons/1/image", "/api/history", "/api/analytics/presence"):
        assert client.get(url, headers=headers).status_code == 403, url
    assert login(client).status_code == 200
    assert client.get("/api/persons", headers=headers).status_code == 200


def test_api_key_sign_in_sets_a_session_for_api_and_events(tmp_path):
    app = api_app(tmp_path)
    client = app.test_client()
    status = client.get("/api/auth/status").get_json()
    assert status["api_key_required"] is True
    assert status["api_authenticated"] is False

    resp = client.post("/api/auth/key", json={"api_key": API_KEY})
    assert resp.status_code == 200
    assert API_KEY not in resp.get_data(as_text=True)
    assert "HttpOnly" in our_set_cookie(resp)

    assert client.get("/api/history/stats").status_code == 200
    assert client.get("/api/auth/status").get_json()["api_authenticated"] is True
    events = client.get("/api/events")  # EventSource: the cookie, no query string
    assert events.status_code == 200
    assert events.mimetype == "text/event-stream"
    events.close()

    # The API grant is not an admin grant.
    assert client.post("/api/retention/purge?dry_run=true").status_code == 403


def test_api_key_session_survives_restart_and_logout_revokes_it(tmp_path):
    client = api_app(tmp_path).test_client()
    client.post("/api/auth/key", json={"api_key": API_KEY})
    cookie = session_cookie(client)
    other = with_cookie(api_app(tmp_path), cookie)
    assert other.get("/api/history/stats").status_code == 200

    assert client.post("/api/auth/key/logout").status_code == 200
    assert other.get("/api/history/stats").status_code == 401


def test_api_key_change_invalidates_key_sessions(tmp_path):
    client = api_app(tmp_path).test_client()
    client.post("/api/auth/key", json={"api_key": API_KEY})
    changed = make_app(tmp_path, API_KEY="another-" + "y" * 40)
    assert with_cookie(changed, session_cookie(client)).get("/api/persons").status_code == 401


def test_admin_session_grants_api_access(tmp_path):
    client = api_app(tmp_path).test_client()
    assert login(client).status_code == 200  # login is reachable without the key
    assert client.get("/api/persons").status_code == 200
    assert client.get("/api/auth/status").get_json()["api_authenticated"] is True


def test_open_admin_mode_does_not_grant_api_access(tmp_path):
    client = api_app(tmp_path, ADMIN_PASSCODE=None).test_client()
    assert client.get("/api/persons").status_code == 401


def test_wrong_api_key_counts_toward_lockout(tmp_path):
    client = api_app(tmp_path, LOGIN_LOCKOUT_ENABLED=True, LOGIN_LOCKOUT_THRESHOLD=3).test_client()
    for _ in range(3):
        assert client.post("/api/auth/key", json={"api_key": "wrong"}).status_code == 401
    locked = client.post("/api/auth/key", json={"api_key": API_KEY})
    assert locked.status_code == 429
    assert client.get("/api/persons").status_code == 401


def test_api_key_sign_in_when_disabled_or_empty(tmp_path):
    assert make_app(tmp_path).test_client().post(
        "/api/auth/key", json={"api_key": "x"}
    ).status_code == 400
    assert api_app(tmp_path).test_client().post("/api/auth/key", json={}).status_code == 400


# ---- No secrets in logs -------------------------------------------------------

def test_no_secret_reaches_structured_logs(tmp_path, caplog, capsys):
    raw_passcode = "plain-dev-passcode-123"
    app = make_app(tmp_path, API_KEY=API_KEY, ADMIN_PASSCODE=raw_passcode)
    client = app.test_client()
    secrets_to_hide = [API_KEY, raw_passcode, SECRET_KEY, app.config["ADMIN_PASSCODE"]]

    with caplog.at_level(logging.DEBUG):
        client.get(f"/api/persons?api_key={API_KEY}")
        client.get("/api/persons", headers={"X-API-Key": API_KEY, "Authorization": f"Bearer {API_KEY}"})
        client.post("/api/auth/key", json={"api_key": API_KEY})
        client.post("/api/auth/login", json={"passcode": raw_passcode})
        app.logger.info("Headers: %s", {"X-API-Key": API_KEY, "Authorization": f"Bearer {API_KEY}"})
        app.logger.warning("passcode was %s and key %s", raw_passcode, API_KEY)
        app.logger.info(f"signing with {SECRET_KEY}")
        logging.getLogger("werkzeug").info(
            '%s - - "%s" %s -', "127.0.0.1", f"GET /api/events?api_key={API_KEY} HTTP/1.1", 200
        )

    stdout = capsys.readouterr().out
    json_lines = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
    assert json_lines, "expected structured JSON log lines on stdout"
    for secret in secrets_to_hide:
        assert secret not in caplog.text
        assert secret not in stdout
    assert "[REDACTED]" in caplog.text


# ---- Passcode sign-in keeps app access for 30 days (#236) --------------------

def test_passcode_sign_in_outlasts_admin_rights(tmp_path, monkeypatch):
    app = api_app(tmp_path, ADMIN_SESSION_TTL_SECONDS=3600, API_SESSION_TTL_SECONDS=7200)
    client = app.test_client()
    now = 1_900_000_000.0
    monkeypatch.setattr(auth, "_now", lambda: now)
    assert login(client).status_code == 200

    monkeypatch.setattr(auth, "_now", lambda: now + 3601)  # admin grant expired
    status = client.get("/api/auth/status").get_json()
    assert status["is_admin"] is False
    assert status["api_authenticated"] is True
    assert client.get("/api/health/ready").status_code == 200

    monkeypatch.setattr(auth, "_now", lambda: now + 7201)  # app access expired too
    assert client.get("/api/auth/status").get_json()["api_authenticated"] is False
    assert client.get("/api/persons").status_code == 401


def test_api_session_default_is_thirty_days_and_cookie_outlives_it(tmp_path):
    app = api_app(tmp_path)
    assert app.config["API_SESSION_TTL_SECONDS"] == 30 * 86400
    assert app.config["ADMIN_SESSION_TTL_SECONDS"] == 86400
    assert app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 30 * 86400


def test_api_key_sign_in_uses_the_api_session_lifetime(tmp_path, monkeypatch):
    client = api_app(tmp_path, API_SESSION_TTL_SECONDS=7200).test_client()
    now = 1_900_000_000.0
    monkeypatch.setattr(auth, "_now", lambda: now)
    assert client.post("/api/auth/key", json={"api_key": API_KEY}).status_code == 200
    monkeypatch.setattr(auth, "_now", lambda: now + 7199)
    assert client.get("/api/auth/status").get_json()["api_authenticated"] is True
    monkeypatch.setattr(auth, "_now", lambda: now + 7201)
    assert client.get("/api/auth/status").get_json()["api_authenticated"] is False


def test_wrong_passcode_grants_no_api_access(tmp_path):
    client = api_app(tmp_path).test_client()
    assert login(client, passcode="wrong").status_code == 401
    assert client.get("/api/persons").status_code == 401


def test_passcode_sign_in_without_api_key_adds_no_api_grant(tmp_path):
    client = make_app(tmp_path).test_client()
    assert login(client).status_code == 200
    with client.session_transaction() as sess:
        assert set(sess["auth"]) == {"admin"}
