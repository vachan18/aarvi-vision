from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"


def test_mixpanel_modern_stylesheet_is_served_and_loaded_last(client):
    response = client.get("/static/css/mixpanel-modern.css")
    assert response.status_code == 200
    assert response.mimetype == "text/css"

    html = client.get("/").get_data(as_text=True)
    assert 'href="/static/css/mixpanel-modern.css"' in html
    assert html.index('href="/static/css/mixpanel-modern.css"') > html.index(
        'href="/static/css/styles.css"'
    )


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
    html = client.get("/").get_data(as_text=True)
    assert 'aria-label="Switch to dark theme"' in html
    assert 'aria-pressed="true"' in html

    theme_js = (STATIC / "js" / "theme.js").read_text(encoding="utf-8")
    assert "defaulting to light" in theme_js
    assert "return 'light';" in theme_js
