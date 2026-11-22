"""CORS policy tests ([H3] Issue #77).

CORS must be off by default, allow credentials only for an explicit origin
allow-list, never send credentials for "*", and refuse unsafe configurations
at startup.
"""
import pytest

from app import create_app
from app.config import Config, TestingConfig
from app.security import parse_allowed_origins

EVIL = "https://evil.example"
GOOD = "https://a.example"


def _make_app(tmp_path, allowed_origins):
    class CorsTestConfig(TestingConfig):
        ALLOWED_ORIGINS = allowed_origins
        DATA_DIR = str(tmp_path / "data")
        DATABASE_PATH = str(tmp_path / "data" / "test.db")
        UPLOAD_DIR = str(tmp_path / "data" / "faces")

    return create_app(CorsTestConfig)


def _preflight(client, origin, path="/api/persons"):
    return client.options(
        path,
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )


# --- Default: same-origin only ----------------------------------------------

def test_default_config_preflight_sends_no_cors_headers(client):
    resp = _preflight(client, EVIL)
    assert "Access-Control-Allow-Origin" not in resp.headers
    assert "Access-Control-Allow-Credentials" not in resp.headers


def test_default_config_get_sends_no_cors_headers(client):
    resp = client.get("/api/persons", headers={"Origin": EVIL})
    assert resp.status_code == 200
    assert "Access-Control-Allow-Origin" not in resp.headers
    assert "Access-Control-Allow-Credentials" not in resp.headers


def test_same_origin_request_without_origin_header_works(client):
    resp = client.get("/api/persons")
    assert resp.status_code == 200


# --- Explicit allow-list: only those origins, with credentials --------------

def test_allow_list_permits_listed_origin_with_credentials(tmp_path):
    client = _make_app(tmp_path, GOOD).test_client()

    resp = _preflight(client, GOOD)
    assert resp.headers.get("Access-Control-Allow-Origin") == GOOD
    assert resp.headers.get("Access-Control-Allow-Credentials") == "true"

    resp = client.get("/api/persons", headers={"Origin": GOOD})
    assert resp.headers.get("Access-Control-Allow-Origin") == GOOD
    assert resp.headers.get("Access-Control-Allow-Credentials") == "true"


def test_multi_origin_allow_list_echoes_matching_origin_with_vary(tmp_path):
    other = "http://localhost:3000"
    client = _make_app(tmp_path, f"{GOOD},{other}").test_client()

    for origin in (GOOD, other):
        resp = client.get("/api/persons", headers={"Origin": origin})
        assert resp.headers.get("Access-Control-Allow-Origin") == origin
        assert resp.headers.get("Access-Control-Allow-Credentials") == "true"
        # The response depends on Origin, so caches must key on it.
        assert "Origin" in resp.headers.get("Vary", "")


def test_allow_list_rejects_unlisted_origin(tmp_path):
    client = _make_app(tmp_path, GOOD).test_client()

    resp = _preflight(client, EVIL)
    assert "Access-Control-Allow-Origin" not in resp.headers
    assert "Access-Control-Allow-Credentials" not in resp.headers

    resp = client.get("/api/persons", headers={"Origin": EVIL})
    assert "Access-Control-Allow-Origin" not in resp.headers
    assert "Access-Control-Allow-Credentials" not in resp.headers


def test_allow_list_does_not_match_lookalike_origins(tmp_path):
    client = _make_app(tmp_path, GOOD).test_client()
    for origin in ("https://a.example.evil.example", "http://a.example", "https://xa.example"):
        resp = _preflight(client, origin)
        assert "Access-Control-Allow-Origin" not in resp.headers, origin


# --- Wildcard: public, never with credentials --------------------------------

def test_wildcard_never_allows_credentials(tmp_path):
    client = _make_app(tmp_path, "*").test_client()

    resp = _preflight(client, EVIL)
    assert resp.headers.get("Access-Control-Allow-Origin") == "*"
    assert "Access-Control-Allow-Credentials" not in resp.headers

    resp = client.get("/api/persons", headers={"Origin": EVIL})
    assert resp.headers.get("Access-Control-Allow-Origin") == "*"
    assert "Access-Control-Allow-Credentials" not in resp.headers


# --- Unsafe configurations refuse to start -----------------------------------

@pytest.mark.parametrize(
    "value",
    [
        "*,https://a.example",
        "https://a.example, *",
        "https://*.example.com",
        "null",
        "https://a.example/",
        "https://a.example/path",
        "a.example",
        "ftp://a.example",
        "https://a.example:3000|https://b.example",
        "https://[::1]:3000",
    ],
)
def test_unsafe_config_refuses_to_start(tmp_path, value):
    with pytest.raises(ValueError, match="ALLOWED_ORIGINS"):
        _make_app(tmp_path, value)


# --- parse_allowed_origins unit tests ----------------------------------------

@pytest.mark.parametrize("value", [None, "", "   ", ",", " , ,", []])
def test_parse_empty_means_disabled(value):
    assert parse_allowed_origins(value) is None


def test_parse_wildcard():
    assert parse_allowed_origins(" * ") == "*"


def test_parse_list_strips_lowercases_and_dedupes():
    raw = " https://A.example ,http://localhost:3000,, https://a.example "
    assert parse_allowed_origins(raw) == ["https://a.example", "http://localhost:3000"]


def test_parse_accepts_iterable():
    assert parse_allowed_origins(["https://a.example", " "]) == ["https://a.example"]


def test_base_config_default_is_not_wildcard():
    # The class attribute reflects the environment at import time; when
    # ALLOWED_ORIGINS is not set it must be empty, never "*".
    import os

    if "ALLOWED_ORIGINS" not in os.environ:
        assert Config.ALLOWED_ORIGINS == ""
