"""Flask serving of the React app at /app/* ([O1] #140).

Uses a fake build directory, so these tests do not need Node or `npm run build`.
"""

import re
from pathlib import Path

import pytest

from app import create_app
from app.config import TestingConfig

ROOT = Path(__file__).resolve().parent.parent

INDEX = """<!doctype html><html><head>
<meta name="csp-nonce" content="__CSP_NONCE__" />
<script src="/app/theme-init.js"></script>
<script type="module" crossorigin src="/app/assets/index-abc123.js"></script>
</head><body><div id="root"></div></body></html>"""


def _make_app(tmp_path, dist):
    attrs = {
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "test.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
        "FRONTEND_DIST_DIR": str(dist),
    }
    return create_app(type("Cfg", (TestingConfig,), attrs))


@pytest.fixture()
def dist(tmp_path):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(INDEX, encoding="utf-8")
    (d / "assets" / "index-abc123.js").write_text("console.log('app')", encoding="utf-8")
    (d / "theme-init.js").write_text("/* init */", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("do not serve", encoding="utf-8")
    return d


@pytest.fixture()
def frontend_client(tmp_path, dist):
    return _make_app(tmp_path, dist).test_client()


@pytest.mark.parametrize("path", ["/app", "/app/"])
def test_index_is_served_with_the_request_csp_nonce(frontend_client, path):
    resp = frontend_client.get(path)
    assert resp.status_code == 200
    assert resp.mimetype == "text/html"
    html = resp.get_data(as_text=True)
    assert "__CSP_NONCE__" not in html
    page_nonce = re.search(r'<meta name="csp-nonce" content="([^"]+)"', html).group(1)
    csp = resp.headers["Content-Security-Policy"]
    assert f"'nonce-{page_nonce}'" in csp
    # The page never caches: it carries a per-request nonce.
    assert resp.headers["Cache-Control"] == "no-store"


def test_each_request_gets_a_fresh_nonce(frontend_client):
    first = frontend_client.get("/app/").get_data(as_text=True)
    second = frontend_client.get("/app/").get_data(as_text=True)
    nonce = re.compile(r'name="csp-nonce" content="([^"]+)"')
    assert nonce.search(first).group(1) != nonce.search(second).group(1)


@pytest.mark.parametrize(
    "deep_link",
    ["/app/history", "/app/live", "/app/manage", "/app/register", "/app/person/1", "/app/some/unknown/page"],
)
def test_deep_links_fall_back_to_index_for_the_client_router(frontend_client, deep_link):
    resp = frontend_client.get(deep_link)
    assert resp.status_code == 200
    assert '<div id="root"></div>' in resp.get_data(as_text=True)


def test_hashed_assets_are_cached_immutably(frontend_client):
    resp = frontend_client.get("/app/assets/index-abc123.js")
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert "javascript" in resp.mimetype


def test_unhashed_public_file_is_served_but_not_cached_long(frontend_client):
    resp = frontend_client.get("/app/theme-init.js")
    assert resp.status_code == 200
    assert "immutable" not in resp.headers["Cache-Control"]


@pytest.mark.parametrize("missing", ["/app/assets/index-gone.js", "/app/missing.css", "/app/favicon.ico"])
def test_missing_files_are_404_not_index_html(frontend_client, missing):
    resp = frontend_client.get(missing)
    assert resp.status_code == 404
    assert '<div id="root">' not in resp.get_data(as_text=True)


@pytest.mark.parametrize("attack", ["/app/../secret.txt", "/app/..%2Fsecret.txt", "/app/assets/..%2F..%2Fsecret.txt"])
def test_path_traversal_outside_the_build_is_refused(frontend_client, attack):
    resp = frontend_client.get(attack)
    assert "do not serve" not in resp.get_data(as_text=True)


def test_missing_build_returns_a_clear_503(tmp_path):
    client = _make_app(tmp_path, tmp_path / "no-build-here").test_client()
    resp = client.get("/app/")
    assert resp.status_code == 503
    assert "npm run build" in resp.get_data(as_text=True)
    # The classic interface is unaffected.
    assert client.get("/").status_code == 200


def test_classic_pages_and_api_are_unaffected(frontend_client):
    assert frontend_client.get("/").status_code == 200
    assert frontend_client.get("/api/health").get_json()["status"] == "ok"


# ---- Design tokens: the React copy must match the classic stylesheet ------------------------

def test_frontend_tokens_match_the_classic_stylesheet():
    """frontend/src/styles/tokens.css is a verbatim copy of the token section of aarvi.css.

    Regenerate with: sed -n '8,197p' app/static/css/aarvi.css > frontend/src/styles/tokens.css
    (until the classic pages are removed in O5 #144 and only one copy remains).
    """
    classic = (ROOT / "app" / "static" / "css" / "aarvi.css").read_text(encoding="utf-8")
    react = (ROOT / "frontend" / "src" / "styles" / "tokens.css").read_text(encoding="utf-8")
    start = classic.index("/* 1. Tokens")
    end = classic.index("/* 2. Base")
    assert react.strip() == classic[start:end].strip()
