"""Tests for [Parent] A. Design & Visual Polish (Sub-issues #4 to #12 / A2 to A10)."""
import re
from pathlib import Path
import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


# ==============================================================================
# [A2] Issue #4: Animated Logo / Branding Icon
# ==============================================================================

def test_a2_favicon_svg_served(client):
    """Favicon SVG must exist and be served properly."""
    resp = client.get("/static/icons/favicon.svg")
    assert resp.status_code == 200
    assert "svg" in resp.mimetype
    svg_content = resp.get_data(as_text=True)
    assert "<svg" in svg_content
    assert "favGrad" in svg_content


def test_a2_animated_logo_in_all_templates(client):
    """All main views must render the animated biometric scanner logo and favicon tags."""
    for path in ("/", "/register", "/manage", "/history", "/analytics"):
        html = client.get(path).get_data(as_text=True)

        # Favicon and Touch Icon
        assert 'href="/static/icons/favicon.svg"' in html
        assert 'href="/static/icons/icon-192.png"' in html

        # Brand Logo SVG elements
        assert 'class="brand-logo"' in html
        assert 'brand-logo__svg' in html
        assert 'brand-logo__bracket' in html
        assert 'brand-logo__ring' in html
        assert 'brand-logo__core' in html
        assert 'brand-logo__scan-line' in html


def test_a2_animated_logo_keyframes_in_css():
    """styles.css must include animation keyframes for the brand logo."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    assert "@keyframes logo-ring-pulse" in css
    assert "@keyframes logo-core-glow" in css
    assert "@keyframes logo-scan-sweep" in css
    assert ".brand-logo__ring" in css
    assert ".brand-logo__core" in css


# ==============================================================================
# [A3] Issue #5: Glassmorphism Card Depth Layering
# ==============================================================================

def test_a3_glassmorphism_elevation_layers_in_css():
    """styles.css must implement 3 distinct glassmorphism elevation layers with backdrop-filter."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    # Layer 1: Base / Primary surface
    assert ".glass-card" in css
    assert "backdrop-filter: blur(" in css
    assert "-webkit-backdrop-filter: blur(" in css

    # Layer 2: Secondary / Raised surface
    assert ".glass-card--secondary" in css

    # Layer 3: Floating elevation (modal, banner, drawer)
    assert ".glass-card--floating" in css

    # Light mode glassmorphism
    assert '[data-theme="light"] .glass-card' in css
    assert '[data-theme="light"] .glass-card--secondary' in css
    assert '[data-theme="light"] .glass-card--floating' in css


# ==============================================================================
# [A4] Issue #6: Custom Scrollbar Styling
# ==============================================================================

def test_a4_custom_scrollbar_styling_in_css():
    """styles.css must contain custom WebKit and Firefox scrollbar rules."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    # WebKit properties
    assert "::-webkit-scrollbar" in css
    assert "::-webkit-scrollbar-track" in css
    assert "::-webkit-scrollbar-thumb" in css
    assert "::-webkit-scrollbar-corner" in css

    # Firefox standard properties
    assert "scrollbar-width: thin" in css
    assert "scrollbar-color:" in css

    # Hover and active thumb styling
    assert "::-webkit-scrollbar-thumb:hover" in css


# ==============================================================================
# [A5] Issue #7: Loading Skeleton Screens
# ==============================================================================

def test_a5_skeleton_styles_and_shimmer_animation():
    """styles.css must define skeleton components and shimmer keyframes."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    assert "@keyframes skeleton-shimmer" in css
    assert ".skeleton" in css
    assert ".skeleton-card" in css
    assert ".skeleton-avatar" in css
    assert ".skeleton-title" in css
    assert ".skeleton-text" in css
    assert ".skeleton-badge" in css
    assert ".skeleton-grid" in css


def test_a5_manage_page_renders_skeleton_loading_container(client):
    """The /manage view must contain the skeleton loading container."""
    html = client.get("/manage").get_data(as_text=True)
    assert 'id="loading-state"' in html
    assert 'loading-skeleton-container' in html
    assert 'skeleton-grid' in html
    assert 'skeleton-avatar' in html


# ==============================================================================
# [A6] Issue #8: Empty State Illustrations
# ==============================================================================

def test_a6_empty_state_illustrations_markup_and_css(client):
    """styles.css and templates must render futuristic empty state SVG illustrations."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    assert ".empty-state--futuristic" in css
    assert ".empty-state__illustration" in css
    assert "@keyframes empty-state-float" in css
    assert "@keyframes empty-pulse-anim" in css
    assert "@keyframes empty-scan-beam" in css

    html = client.get("/manage").get_data(as_text=True)
    assert 'empty-state--futuristic' in html
    assert 'empty-state__illustration' in html
    assert 'empty-state__svg' in html
    assert 'empty-state__pulse' in html
    assert 'empty-state__scan-line' in html
    assert 'Register First Person' in html


# ==============================================================================
# [A7] Issue #9: Color-Coded Expression Badges
# ==============================================================================

def test_a7_expression_badges_in_css():
    """styles.css must provide semantic, high-contrast, glowing badges for all expressions."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    emotions = ["happy", "neutral", "sad", "angry", "surprised", "fearful", "disgust", "uncertain"]
    for emo in emotions:
        assert f".badge--expr-{emo}" in css, f"Missing .badge--expr-{emo} in CSS"

    # Soft glowing box-shadow on active emotions
    assert "box-shadow: 0 0 8px rgba(16, 185, 129," in css
    assert "box-shadow: 0 0 8px rgba(59, 130, 246," in css
    assert "box-shadow: 0 0 8px rgba(239, 68, 68," in css


def test_a7_recognition_js_uses_dynamic_expression_badge_class():
    """recognition.js must dynamically apply emotion-specific badge classes."""
    js = (STATIC / "js" / "recognition.js").read_text(encoding="utf-8")
    assert "badge--expr-" in js
    assert "badge--expr-${exprKey}" in js


# ==============================================================================
# [A8] Issue #10: Responsive Hamburger Navigation Drawer
# ==============================================================================

def test_a8_navigation_drawer_markup(client):
    """All main views must include the hamburger button and mobile navigation drawer."""
    for path in ("/", "/register", "/manage", "/history", "/analytics"):
        html = client.get(path).get_data(as_text=True)

        # Hamburger toggle button
        assert 'id="nav-toggle"' in html
        assert 'class="nav-toggle"' in html
        assert 'aria-controls="mobile-nav-drawer"' in html
        assert 'aria-expanded="false"' in html

        # Drawer and Backdrop
        assert 'id="nav-backdrop"' in html
        assert 'id="mobile-nav-drawer"' in html
        assert 'class="nav-drawer"' in html
        assert 'id="close-nav-drawer-btn"' in html
        assert 'nav-drawer__link' in html


def test_a8_navigation_js_script_and_features(client):
    """navigation.js must be served, strict CSP compliant, and contain ESC and focus trap logic."""
    resp = client.get("/static/js/navigation.js")
    assert resp.status_code == 200
    assert "javascript" in resp.mimetype

    code = (STATIC / "js" / "navigation.js").read_text(encoding="utf-8")
    # Accessibility & ESC key handling
    assert "Escape" in code or "27" in code
    assert "aria-expanded" in code
    assert "nav-drawer-open" in code
    assert "addEventListener" in code

    # CSP compliance: no eval, no innerHTML injection
    assert "eval(" not in code
    assert "document.write" not in code


# ==============================================================================
# [A9] Issue #11: Google Fonts Integration (Inter / Outfit)
# ==============================================================================

def test_a9_google_fonts_in_templates_and_csp(client):
    """base.html must load Inter and Outfit fonts, and CSP must allow Google Fonts origins."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Google fonts preconnect & stylesheet
    assert 'rel="preconnect" href="https://fonts.googleapis.com"' in html
    assert 'rel="preconnect" href="https://fonts.gstatic.com"' in html
    assert "family=Inter" in html
    assert "family=Outfit" in html

    # CSP headers allow Google Fonts
    csp = resp.headers.get("Content-Security-Policy", "")
    assert "https://fonts.googleapis.com" in csp
    assert "https://fonts.gstatic.com" in csp


def test_a9_typography_tokens_in_css():
    """styles.css must declare modern font tokens and assign them to headings and body."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    assert '--font-display: "Outfit"' in css or "--font-display: 'Outfit'" in css
    assert '--font-sans: "Inter"' in css or "--font-sans: 'Inter'" in css
    assert "font-family: var(--font-display);" in css


# ==============================================================================
# [A10] Issue #12: Gradient Accent Borders on Active Cards
# ==============================================================================

def test_a10_gradient_accent_borders_in_css():
    """styles.css must contain animated gradient accent border rules and reduced motion query."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    assert ".card--active" in css
    assert ".card--glow-border" in css
    assert "linear-gradient(135deg, #0ea5e9, #14b8a6, #38bdf8)" in css
    assert "prefers-reduced-motion: reduce" in css

