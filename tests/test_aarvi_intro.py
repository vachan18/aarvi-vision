"""Tests for the AARVI cinematic first-visit intro (aarvi_intro.js / aarvi-intro.css).

The intro is a client-side canvas animation, so these tests cover what the
server and static files guarantee: assets are served, wired into every page
in the right order and CSP-safely, and the script keeps its accessibility,
performance and cleanup contracts.
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
JS = (STATIC / "js" / "aarvi_intro.js").read_text(encoding="utf-8")
CSS = (STATIC / "css" / "aarvi-intro.css").read_text(encoding="utf-8")


def test_intro_assets_served(client):
    js = client.get("/static/js/aarvi_intro.js")
    css = client.get("/static/css/aarvi-intro.css")
    assert js.status_code == 200 and "javascript" in js.mimetype
    assert css.status_code == 200 and css.mimetype == "text/css"


def test_intro_wired_into_pages_before_onboarding(client):
    for path in ("/classic", "/register", "/manage", "/history"):
        html = client.get(path).get_data(as_text=True)
        assert 'href="/static/css/aarvi-intro.css"' in html
        script = re.search(r'<script nonce="[^"]+" src="/static/js/aarvi_intro\.js" defer></script>', html)
        assert script, path
        # Must run before onboarding.js so the tour can wait for the intro.
        assert html.index("aarvi_intro.js") < html.index("onboarding.js")
        assert re.search(r'<button type="button" id="replay-intro-btn"[^>]*data-aarvi-intro-replay', html)


def test_intro_is_csp_safe_and_decorative():
    assert "eval(" not in JS and "new Function" not in JS
    assert "style=" not in JS  # style-src 'self' forbids inline style attributes
    assert "getUserMedia" not in JS and "fetch(" not in JS and "XMLHttpRequest" not in JS
    assert "localStorage.getItem(STORAGE_KEY)" in JS
    assert "'ai_person_intro_seen'" in JS


def test_intro_accessibility_contract():
    assert "prefers-reduced-motion: reduce" in JS
    assert "prefers-reduced-motion: reduce" in CSS
    assert "saveData" in JS
    assert 'class="aarvi-intro__skip">Skip intro</button>' in JS
    assert "listen(document, 'keydown'" in JS  # Escape / any key skips
    assert "'focusin'" in JS  # focus leaving the overlay ends it: no trap
    assert 'aria-label\', \'AARVI introduction\'' in JS
    assert '<canvas class="aarvi-intro__canvas" aria-hidden="true">' in JS
    assert ".aarvi-intro__skip:focus-visible" in CSS
    # No fake identification claims.
    assert "confidence" not in JS.lower()
    assert "identified" not in JS.lower()


def test_intro_performance_and_cleanup_contract():
    for needle in (
        "requestAnimationFrame",
        "cancelAnimationFrame",
        "visibilitychange",
        "removeEventListener",
        "devicePixelRatio",
        "hardwareConcurrency",
        "SAFETY_MS",
    ):
        assert needle in JS, needle


def test_onboarding_waits_for_intro():
    onboarding = (STATIC / "js" / "onboarding.js").read_text(encoding="utf-8")
    assert "window.AarviIntro.isActive()" in onboarding
    assert "'aarvi:intro-end'" in onboarding
    assert "aarvi:intro-end" in JS


AUDIO = (STATIC / "js" / "aarvi_intro_audio.js").read_text(encoding="utf-8")


def test_intro_audio_served_and_loaded_before_intro(client):
    resp = client.get("/static/js/aarvi_intro_audio.js")
    assert resp.status_code == 200 and "javascript" in resp.mimetype
    html = client.get("/classic").get_data(as_text=True)
    assert re.search(r'<script nonce="[^"]+" src="/static/js/aarvi_intro_audio\.js" defer></script>', html)
    assert html.index("aarvi_intro_audio.js") < html.index("aarvi_intro.js\"")


def test_intro_audio_is_synthesised_and_respects_preferences():
    # Web Audio synthesis + speech only: no audio files or network.
    assert "AudioContext" in AUDIO and "speechSynthesis" in AUDIO
    assert "fetch(" not in AUDIO and "new Audio(" not in AUDIO and ".mp3" not in AUDIO
    # Existing app preferences: chimes switch/volume, and no speech in screen-reader mode.
    assert "'ai_person_chimes_enabled'" in JS
    assert "'ai_person_chimes_volume'" in JS
    assert "'ai_person_audio_mode') !== 'aria'" in JS
    # Autoplay policy: only start without a click when the page already has activation.
    assert "navigator.userActivation" in JS and "hasBeenActive" in JS
    # Skipping silences audio; the context is always closed.
    assert "state.audio.stop(true)" in JS and "c.close()" in AUDIO


def test_intro_sound_toggle_is_accessible():
    assert 'class="aarvi-intro__sound" aria-pressed="false"' in JS
    assert "Turn sound on" in JS and "Turn sound off" in JS
    assert ".aarvi-intro__sound:focus-visible" in CSS


def test_intro_css_is_scoped():
    selectors = re.findall(r"^([^@\s/}][^{]*)\{", CSS, flags=re.M)
    for sel in selectors:
        for part in sel.split(","):
            part = part.strip()
            assert part.startswith((".aarvi-intro", "html.aarvi-intro-open")), part
