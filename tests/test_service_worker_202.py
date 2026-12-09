"""The PWA service worker must control the pages it serves offline (#202).

It used to be registered at /static/sw.js, so its scope was /static/ and it never
controlled a page: the /offline fallback never ran. It is now served from /sw.js.
"""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
SW = (STATIC / "sw.js").read_text(encoding="utf-8")
PWA = (STATIC / "js" / "pwa.js").read_text(encoding="utf-8")


def _precache_list():
    block = SW.split("STATIC_ASSETS = [", 1)[1].split("];", 1)[0]
    return re.findall(r"'([^']+)'", block)


def test_worker_is_served_from_the_root(client):
    resp = client.get("/sw.js")
    assert resp.status_code == 200
    assert resp.mimetype in ("text/javascript", "application/javascript")
    assert resp.get_data() == (STATIC / "sw.js").read_bytes()
    # Never cached, so browsers pick up a new worker on the next visit.
    assert resp.headers["Cache-Control"] == "no-store"


def test_pages_register_the_root_worker_with_root_scope():
    assert "register('/sw.js', { scope: '/' })" in PWA
    assert "register('/static/sw.js'" not in PWA


def test_old_static_scoped_registrations_are_removed():
    assert "getRegistrations()" in PWA
    assert "/static/" in PWA and ".unregister()" in PWA


def test_only_the_offline_page_is_precached():
    # Pages are no-store (security.py): they may contain personal data.
    pages = [p for p in _precache_list() if not p.startswith("/static/")]
    assert pages == ["/offline"]


def test_worker_only_handles_same_origin_navigations_and_static_files():
    assert "url.origin !== self.location.origin" in SW
    assert "req.mode === 'navigate'" in SW
    # Navigations fall back to /offline and are never written to the cache.
    nav = SW.split("req.mode === 'navigate'", 1)[1]
    assert "caches.match('/offline')" in nav
    assert "cache.put" not in nav


def test_static_files_are_network_first():
    # Classic static URLs are not versioned, so cache-first would keep old CSS and
    # JS after a deploy. The network answer wins; the cache is the offline copy.
    static = SW.split("url.pathname.startsWith('/static/')", 1)[1].split("req.mode", 1)[0]
    assert static.index("fetch(req)") < static.index("caches.match(req)")


def test_offline_page_assets_are_all_precached(client):
    # Offline, /offline can only use what the worker cached at install. Without its
    # CSS it renders unstyled; without offline.js its Retry button does nothing.
    html = client.get("/offline").get_data(as_text=True)
    referenced = {url.split("#")[0] for url in re.findall(r'(?:href|src)="(/static/[^"?]+)', html)}
    missing = referenced - set(_precache_list())
    assert not missing, f"precache these in app/static/sw.js: {sorted(missing)}"


def test_every_precached_file_exists(client):
    # cache.addAll fails the whole install if one URL is not 200.
    for path in _precache_list():
        assert client.get(path).status_code == 200, path
