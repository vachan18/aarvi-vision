"""Tests for Phase 06: Performance, Security, SEO, and Quality Assurance."""
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "app"
STATIC_DIR = APP_DIR / "static"


# ==============================================================================
# 1. SEO & Metadata Verification
# ==============================================================================

def test_seo_meta_tags_present_on_dashboard(client):
    """Dashboard HTML renders valid canonical, Open Graph, Twitter cards, and indexable robots."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Robots meta tag must allow indexing on public landing
    assert '<meta name="robots" content="index, follow">' in html

    # Canonical URL tag
    assert '<link rel="canonical" href=' in html

    # Open Graph meta tags
    assert '<meta property="og:site_name"' in html
    assert '<meta property="og:type" content="website">' in html
    assert '<meta property="og:title"' in html
    assert '<meta property="og:description"' in html
    assert '<meta property="og:url"' in html
    assert '<meta property="og:image"' in html

    # Twitter Card tags
    assert '<meta name="twitter:card" content="summary_large_image">' in html
    assert '<meta name="twitter:title"' in html
    assert '<meta name="twitter:description"' in html
    assert '<meta name="twitter:image"' in html

    # Font loading performance: prefetch and preconnect
    assert '<link rel="dns-prefetch" href="https://fonts.googleapis.com">' in html
    assert '<link rel="dns-prefetch" href="https://fonts.gstatic.com">' in html
    assert '<link rel="preconnect" href="https://fonts.googleapis.com">' in html
    assert '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>' in html


def test_seo_biometric_routes_protected_with_noindex(client):
    """Biometric, identity-management, and diagnostic pages must enforce noindex, nofollow."""
    private_routes = [
        "/register",
        "/manage",
        "/history",
        "/analytics",
        "/diagnostics",
        "/design-system",
    ]
    for path in private_routes:
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed accessing {path}"
        html = resp.get_data(as_text=True)
        assert '<meta name="robots" content="noindex, nofollow">' in html, (
            f"Route {path} lacks noindex, nofollow robots tag!"
        )


def test_robots_txt_directives(client):
    """robots.txt returns 200 text/plain disallowing private biometric and internal endpoints."""
    resp = client.get("/robots.txt")
    assert resp.status_code == 200
    assert "text/plain" in resp.mimetype
    text = resp.get_data(as_text=True)

    assert "User-agent: *" in text
    assert "Allow: /$\n" in text
    assert "Disallow: /register" in text
    assert "Disallow: /manage" in text
    assert "Disallow: /history" in text
    assert "Disallow: /analytics" in text
    assert "Disallow: /diagnostics" in text
    assert "Disallow: /person/" in text
    assert "Disallow: /api/" in text
    assert "Sitemap:" in text
    assert "/sitemap.xml" in text


def test_sitemap_xml_validity(client):
    """sitemap.xml returns valid XML exposing only public indexable endpoints."""
    resp = client.get("/sitemap.xml")
    assert resp.status_code == 200
    assert "application/xml" in resp.mimetype
    xml_data = resp.get_data(as_text=True)

    root = ET.fromstring(xml_data)
    assert root.tag.endswith("urlset")
    urls = [elem.text for elem in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert len(urls) >= 1
    # Check that root URL is included
    assert any(u.endswith("/") for u in urls)
    # Check that private routes are excluded from sitemap
    for u in urls:
        assert "/manage" not in u
        assert "/register" not in u
        assert "/history" not in u
        assert "/api/" not in u


# ==============================================================================
# 2. Security Headers & Caching Strategy
# ==============================================================================

def test_enhanced_security_headers_on_all_responses(client):
    """All responses must deliver strict COOP, CORP, and cross-domain security headers."""
    for path in ["/", "/register", "/manage", "/history", "/api/health"]:
        resp = client.get(path)
        assert resp.status_code == 200
        headers = resp.headers
        assert headers.get("X-Content-Type-Options") == "nosniff"
        assert headers.get("X-Frame-Options") == "DENY"
        assert headers.get("Referrer-Policy") == "no-referrer"
        assert headers.get("Cross-Origin-Opener-Policy") == "same-origin"
        assert headers.get("Cross-Origin-Resource-Policy") == "same-origin"
        assert headers.get("X-Permitted-Cross-Domain-Policies") == "none"
        assert "camera=(self)" in headers.get("Permissions-Policy", "")


def test_cache_control_headers_dynamic_vs_static(client):
    """Dynamic routes enforce no-store, while static assets have long cache with stale-while-revalidate."""
    # Dynamic routes
    dyn_resp = client.get("/")
    assert dyn_resp.headers.get("Cache-Control") == "no-store"
    assert dyn_resp.headers.get("Pragma") == "no-cache"

    health_resp = client.get("/api/health")
    assert health_resp.headers.get("Cache-Control") == "no-store"

    # Static assets
    static_resp = client.get("/static/css/styles.css")
    assert static_resp.status_code == 200
    static_cc = static_resp.headers.get("Cache-Control", "")
    assert "public" in static_cc
    assert "max-age=" in static_cc
    assert "stale-while-revalidate=" in static_cc


# ==============================================================================
# 3. XSS Protection & Output Sanitization
# ==============================================================================

def test_xss_sanitization_in_manage_and_recognition_scripts():
    """Client scripts must sanitize user-controlled dynamic content and avoid raw innerHTML injection."""
    manage_js = (STATIC_DIR / "js" / "manage.js").read_text(encoding="utf-8")
    # Verify spokenQuote uses safe textContent
    assert "spokenQuote.textContent =" in manage_js
    assert "spokenQuote.innerHTML =" not in manage_js

    recog_js = (STATIC_DIR / "js" / "recognition.js").read_text(encoding="utf-8")
    # Verify escapeHtml utility exists and is used on person/face names
    assert "function escapeHtml(str)" in recog_js
    assert "escapeHtml(f.name)" in recog_js
    assert "escapeHtml(face.name" in recog_js


# ==============================================================================
# 4. Performance & Lifecycle Resource Cleanup
# ==============================================================================

def test_lifecycle_resource_cleanup_listeners():
    """Client modules must register pagehide/beforeunload listeners to prevent background resource leaks."""
    register_js = (STATIC_DIR / "js" / "register.js").read_text(encoding="utf-8")
    assert "window.addEventListener('pagehide', stopStudioCamera)" in register_js
    assert "window.addEventListener('beforeunload', stopStudioCamera)" in register_js

    recog_js = (STATIC_DIR / "js" / "recognition.js").read_text(encoding="utf-8")
    assert "window.addEventListener('pagehide', teardownResources)" in recog_js
    assert "window.addEventListener('beforeunload', teardownResources)" in recog_js

    events_js = (STATIC_DIR / "js" / "events.js").read_text(encoding="utf-8")
    assert "window.addEventListener('pagehide', closeSSE)" in events_js
    assert "window.addEventListener('beforeunload', closeSSE)" in events_js

    analytics_js = (STATIC_DIR / "js" / "analytics.js").read_text(encoding="utf-8")
    assert "!document.hidden" in analytics_js
    assert "window.addEventListener('pagehide', stopPolling)" in analytics_js
    assert "window.addEventListener('beforeunload', stopPolling)" in analytics_js


# ==============================================================================
# 5. Zero External Cloud Calls (Privacy Invariant)
# ==============================================================================

def test_zero_external_network_calls_in_backend():
    """Verify backend has zero external network calls (no requests, urllib.request, etc.)."""
    forbidden_patterns = [
        r"\brequests\.(get|post|put|delete|patch)\b",
        r"\burllib\.request\.urlopen\b",
        r"\bhttpx\.(get|post|Client|AsyncClient)\b",
        r"\baiohttp\.ClientSession\b",
    ]
    for root, _, files in os.walk(APP_DIR):
        for f in files:
            if f.endswith(".py"):
                file_path = Path(root) / f
                content = file_path.read_text(encoding="utf-8")
                for pat in forbidden_patterns:
                    assert not re.search(pat, content), (
                        f"Found external network call matching '{pat}' in {file_path}"
                    )

