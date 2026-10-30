"""Tests for [B1] Page Transition Animations (#14).

Covers:
- CSS View Transitions API & Cross-Document View Transitions
- Page Enter and Exit CSS animations
- Top viewport progress loading bar
- prefers-reduced-motion media query and JS detection
- Strict CSP compliance (no inline scripts/styles, no eval)
"""
import re
from pathlib import Path
import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def test_transitions_static_asset_served(client):
    """transitions.js must be served as a valid static JavaScript asset."""
    resp = client.get("/static/js/transitions.js")
    assert resp.status_code == 200
    assert "javascript" in resp.mimetype


def test_transitions_markup_in_all_templates(client):
    """All main views (/, /register, /manage) must include the progress bar markup and transitions script."""
    for path in ("/", "/register", "/manage", "/history"):
        html = client.get(path).get_data(as_text=True)

        # transitions.js in <head> with defer
        assert re.search(r'<script[^>]*src="/static/js/transitions\.js"[^>]*defer', html)

        # Top progress bar element with accessibility attributes
        assert 'id="page-progress"' in html
        assert 'class="page-progress"' in html
        assert 'role="progressbar"' in html
        assert 'aria-hidden="true"' in html
        assert 'class="page-progress__bar"' in html


def test_styles_css_view_transitions_and_animations():
    """styles.css must include View Transitions API rules, enter/exit animations, and progress bar styling."""
    css_path = STATIC / "css" / "styles.css"
    assert css_path.exists()
    css = css_path.read_text(encoding="utf-8")

    # Native cross-document View Transitions API
    assert "@view-transition" in css
    assert "navigation: auto" in css
    assert "::view-transition-old(root)" in css
    assert "::view-transition-new(root)" in css

    # Keyframe definitions
    assert "@keyframes pageEnter" in css
    assert "@keyframes pageExit" in css
    assert "@keyframes pageFadeIn" in css
    assert "@keyframes pageFadeOut" in css

    # Page container animations
    assert "main#main" in css
    assert "animation: pageEnter" in css
    assert "main#main.is-exiting" in css or ".page-transitioning-out main#main" in css

    # Progress bar styling
    assert ".page-progress" in css
    assert ".page-progress__bar" in css
    assert "position: fixed" in css
    assert "linear-gradient" in css

    # prefers-reduced-motion overrides
    assert "@media (prefers-reduced-motion: reduce)" in css
    reduced_section = css[css.find("@media (prefers-reduced-motion: reduce)"):]
    assert "animation: none !important" in reduced_section
    assert ".page-progress" in reduced_section


def test_transitions_js_implementation_and_security():
    """Verify transitions.js implementation details, event listeners, and strict CSP compliance."""
    js_path = STATIC / "js" / "transitions.js"
    assert js_path.exists()
    code = js_path.read_text(encoding="utf-8")

    # Strict CSP: no inline script execution or dynamic HTML injection
    assert "eval(" not in code
    assert "innerHTML" not in code
    assert "document.write" not in code

    # prefers-reduced-motion detection
    assert "prefers-reduced-motion" in code
    assert "window.matchMedia" in code

    # Smooth transition triggers & class states
    assert "page-transitioning-out" in code
    assert "is-exiting" in code
    assert "is-finishing" in code
    assert "is-active" in code

    # bfcache / navigation restoration
    assert "pageshow" in code
    assert "persisted" in code

    # Link interception logic
    assert "closest('a[href]')" in code or 'closest("a[href]")' in code
    assert "shouldTransition" in code or "shouldTransitionLink" in code
    assert "origin" in code

    # Window export for programmatic control
    assert "window.__transitions" in code
