from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"


def test_mixpanel_modern_stylesheet_is_served_and_loaded_last(client):
    # The AARVI redesign (#139) replaced the layered legacy sheets with one token layer.
    html = client.get("/classic").get_data(as_text=True)
    assert 'href="/static/css/aarvi.css"' in html
    assert html.index('href="/static/css/aarvi-pages.css"') > html.index('href="/static/css/aarvi.css"')
    for legacy in ("mixpanel-modern.css", "styles.css", "design-system.css"):
        assert f'href="/static/css/{legacy}"' not in html


def test_mixpanel_modern_tokens_and_components():
    css = (STATIC / "css" / "mixpanel-modern.css").read_text(encoding="utf-8")

    for token in (
        "--bg-canvas: #f6f8fa",
        "--bg-surface: #ffffff",
        "--text-primary: #0b1f33",
        "--text-muted: #4a5868",
        "--accent: #0f766e",
        "--accent-mint: #c4f1ed",
        "--state-error-bg",
        "--font-display:",
    ):
        assert token in css

    assert "min-height: 40px" in css
    assert "border-radius: var(--radius-full)" in css
    assert "@media (max-width: 48rem), (pointer: coarse)" in css
    assert '[data-theme="dark"]' in css


def test_mixpanel_modern_light_theme_is_the_default(client):
    # AARVI is dark-first (#139); light remains one click away and follows a saved preference.
    html = client.get("/classic").get_data(as_text=True)
    assert '<html lang="en" data-theme="dark">' in html
    assert 'aria-label="Switch to light theme"' in html

    theme_js = (STATIC / "js" / "theme.js").read_text(encoding="utf-8")
    assert "defaulting to dark" in theme_js
    assert "return 'dark';" in theme_js
