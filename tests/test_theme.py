import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def test_theme_static_assets_served(client):
    """theme.js and styles.css must be accessible as static assets."""
    resp_css = client.get("/static/css/styles.css")
    assert resp_css.status_code == 200
    assert resp_css.mimetype == "text/css"

    resp_js = client.get("/static/js/theme.js")
    assert resp_js.status_code == 200
    assert "javascript" in resp_js.mimetype


def test_theme_toggle_markup_in_all_templates(client):
    """All main views (/, /register, /manage, /history) must include the theme-toggle button and theme.js script."""
    for path in ("/classic", "/live", "/register", "/manage", "/history"):
        html = client.get(path).get_data(as_text=True)
        assert re.search(r'<script[^>]*src="/static/js/theme\.js"', html)
        assert 'id="theme-toggle"' in html
        assert 'class="icon-btn theme-toggle"' in html
        # Dark-first: the toggle names the action. It has no pressed state,
        # because a changing label plus aria-pressed contradicts itself.
        toggle = re.search(r'<button[^>]*id="theme-toggle"[^>]*>', html).group(0)
        assert 'aria-label="Switch to light theme"' in toggle
        assert "aria-pressed" not in toggle
        assert 'class="icon icon--sun"' in html
        assert 'class="icon icon--moon"' in html
        assert 'class="topbar__actions"' in html


def test_theme_js_features_and_security():
    """Verify theme.js includes required capabilities without violating security constraints."""
    js_path = STATIC / "js" / "theme.js"
    assert js_path.exists()
    code = js_path.read_text(encoding="utf-8")

    # LocalStorage key persistence
    assert "theme-preference" in code
    assert "localStorage.getItem" in code
    assert "localStorage.setItem" in code

    # System preference detection (prefers-color-scheme)
    assert "prefers-color-scheme: light" in code
    assert "window.matchMedia" in code

    # Event listening for dynamic OS changes and cross-tab storage sync
    assert "addEventListener" in code
    assert "'storage'" in code or '"storage"' in code

    # Strict CSP: no inline script injections, no eval
    assert "eval(" not in code
    assert "innerHTML" not in code
    assert "document.write" not in code


def test_styles_css_tokens_and_selectors():
    """Verify styles.css contains tokens for both dark (default) and light themes."""
    css_path = STATIC / "css" / "styles.css"
    assert css_path.exists()
    css = css_path.read_text(encoding="utf-8")

    # Dark theme tokens
    assert ":root {" in css
    assert "--bg:" in css
    assert "--surface:" in css
    assert "--ink:" in css

    # Light theme tokens and media query
    assert '[data-theme="light"]' in css
    assert "prefers-color-scheme: light" in css

    # Toggle button styling
    assert ".theme-toggle" in css
    assert ".theme-toggle__icon--sun" in css
    assert ".theme-toggle__icon--moon" in css


def _luminance(hex_code: str) -> float:
    """Calculate relative luminance for an sRGB hex color according to WCAG 2.1."""
    hex_code = hex_code.lstrip("#")
    r = int(hex_code[0:2], 16) / 255.0
    g = int(hex_code[2:4], 16) / 255.0
    b = int(hex_code[4:6], 16) / 255.0

    def adjust(channel):
        return channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4

    r_lin = adjust(r)
    g_lin = adjust(g)
    b_lin = adjust(b)
    return 0.2126 * r_lin + 0.7152 * g_lin + 0.0722 * b_lin


def _contrast_ratio(hex1: str, hex2: str) -> float:
    """Calculate contrast ratio between two hex colors."""
    l1 = _luminance(hex1)
    l2 = _luminance(hex2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def test_light_mode_wcag_contrast_ratios():
    """Audit contrast ratios for Light Mode palette against WCAG AA and AAA thresholds."""
    light_bg = "#ffffff"
    light_page_bg = "#f8fafc"

    # --ink (#0f172a): Must pass WCAG AAA (>= 7.0:1) on white and light backgrounds
    ratio_ink_white = _contrast_ratio("#0f172a", light_bg)
    assert ratio_ink_white >= 7.0, f"Ink on white is {ratio_ink_white:.2f}:1, expected >= 7:1 (AAA)"

    ratio_ink_page = _contrast_ratio("#0f172a", light_page_bg)
    assert ratio_ink_page >= 7.0, f"Ink on page bg is {ratio_ink_page:.2f}:1, expected >= 7:1 (AAA)"

    # --muted (#334155): Must pass WCAG AAA (>= 7.0:1) on white
    ratio_muted_white = _contrast_ratio("#334155", light_bg)
    assert ratio_muted_white >= 7.0, f"Muted on white is {ratio_muted_white:.2f}:1, expected >= 7:1 (AAA)"

    # --subtle (#475569): Must pass WCAG AA (>= 4.5:1) for normal text
    ratio_subtle_white = _contrast_ratio("#475569", light_bg)
    assert ratio_subtle_white >= 4.5, f"Subtle on white is {ratio_subtle_white:.2f}:1, expected >= 4.5:1 (AA)"

    # Semantic Status inks on light background:
    # --on-ink (#065f46): Must pass WCAG AAA (>= 7.0:1)
    ratio_success = _contrast_ratio("#065f46", light_bg)
    assert ratio_success >= 7.0, f"Success ink on white is {ratio_success:.2f}:1, expected >= 7:1 (AAA)"

    # --starting-ink (#92400e): Must pass WCAG AAA (>= 7.0:1)
    ratio_warning = _contrast_ratio("#92400e", light_bg)
    assert ratio_warning >= 7.0, f"Warning ink on white is {ratio_warning:.2f}:1, expected >= 7:1 (AAA)"

    # --error-ink (#9f1239): Must pass WCAG AAA (>= 7.0:1)
    ratio_error = _contrast_ratio("#9f1239", light_bg)
    assert ratio_error >= 7.0, f"Error ink on white is {ratio_error:.2f}:1, expected >= 7:1 (AAA)"


def test_dark_mode_wcag_contrast_ratios():
    """Audit contrast ratios for Dark Mode palette against WCAG AA and AAA thresholds."""
    dark_surface = "#0e1628"
    dark_bg = "#070b14"

    # --ink (#f1f5f9) on dark surface and dark page bg: Must pass WCAG AAA (>= 7.0:1)
    ratio_ink_surface = _contrast_ratio("#f1f5f9", dark_surface)
    assert ratio_ink_surface >= 7.0, f"Dark ink on surface is {ratio_ink_surface:.2f}:1, expected >= 7:1 (AAA)"

    ratio_ink_bg = _contrast_ratio("#f1f5f9", dark_bg)
    assert ratio_ink_bg >= 7.0, f"Dark ink on bg is {ratio_ink_bg:.2f}:1, expected >= 7:1 (AAA)"

    # --muted (#94a3b8) on dark surface: Must pass WCAG AA (>= 4.5:1)
    ratio_muted_surface = _contrast_ratio("#94a3b8", dark_surface)
    assert ratio_muted_surface >= 4.5, f"Dark muted on surface is {ratio_muted_surface:.2f}:1, expected >= 4.5:1 (AA)"
