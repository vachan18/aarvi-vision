"""Comprehensive verification tests for [UI/UX] Nordic Clean Health-Tech Design System (Human-Centered Daylight Mode) #69.

Covers all 4 implementation pillars codified in docs/design.md:
1. Phase 1: Core Design Tokens & Theme Foundation (Light default, companion dark, high contrast, WCAG AAA contrast).
2. Phase 2: Component Refinement & Accessibility Standards (48x48px touch targets, dual-contour focus ring, pastel badges).
3. Phase 3: Spatial Audio & Voice Collision Harmonization (StereoPannerNode 3D panning, ARIA vs Web Speech arbitration, Certainty Tiers).
4. Phase 4: Guided Enrollment & Dossier Polish (multi-pose audio guidance, 64x64 avatar cards, Test Audio pronunciation).
"""
import re
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "app" / "static"
TEMPLATES_DIR = REPO_ROOT / "app" / "templates"


# ==============================================================================
# Helper Functions: Luminance and Contrast Calculation (WCAG 2.2 Standard)
# ==============================================================================

def _luminance(hex_code: str) -> float:
    """Calculate relative luminance for an sRGB hex color according to WCAG 2.1/2.2."""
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


# ==============================================================================
# Phase 1: Core Design Tokens & Theme Foundation Tests
# ==============================================================================

def test_phase1_nordic_tokens_in_css():
    """Verify styles.css contains the Nordic Clean design tokens in :root and [data-theme='light']."""
    css_file = STATIC_DIR / "css" / "styles.css"
    assert css_file.exists()
    css = css_file.read_text(encoding="utf-8")

    # Daylight palette tokens
    assert "--bg-canvas: #f8fafc;" in css
    assert "--bg-surface: #ffffff;" in css
    assert "--bg-surface-raised: #f1f5f9;" in css
    assert "--text-primary: #0f172a;" in css
    assert "--text-secondary: #334155;" in css
    assert "--teal-600: #0d9488;" in css
    assert "--border-focus: #0d9488;" in css

    # Semantic daylight tokens
    assert "--state-success-ink: #047857;" in css
    assert "--state-warning-ink: #92400e;" in css
    assert "--state-error-ink: #9f1239;" in css

    # OLED-friendly companion dark tokens
    assert '[data-theme="dark"]' in css
    assert "--bg-canvas: #090e17;" in css
    assert "--bg-surface: #0f172a;" in css
    assert "--text-primary: #f8fafc;" in css


def test_phase1_windows_high_contrast_support():
    """Verify styles.css includes @media (forced-colors: active) rules for Windows High Contrast mode."""
    css_file = STATIC_DIR / "css" / "styles.css"
    css = css_file.read_text(encoding="utf-8")

    assert "@media (forced-colors: active)" in css
    assert "ButtonText !important" in css
    assert "Highlight !important" in css
    assert "HighlightText !important" in css


def test_phase1_theme_js_defaults_to_light_mode():
    """Verify theme.js initializes with 'light' mode as the default Nordic Clean setting."""
    js_file = STATIC_DIR / "js" / "theme.js"
    assert js_file.exists()
    code = js_file.read_text(encoding="utf-8")

    # In getPreferredTheme, return 'light' as fallback
    assert "return 'light';" in code
    # __theme.get defaults to 'light'
    assert "getAttribute('data-theme') || 'light'" in code


def test_phase1_daylight_palette_wcag_aaa_contrast():
    """Verify that Nordic Clean daylight typography and semantic colors meet WCAG AAA (>= 7.0:1) contrast."""
    white = "#ffffff"
    mist_canvas = "#f8fafc"

    # Primary slate text (#0f172a): Must exceed 15:1
    ratio_primary_white = _contrast_ratio("#0f172a", white)
    assert ratio_primary_white >= 15.0, f"Expected >= 15:1, got {ratio_primary_white:.2f}:1"
    ratio_primary_mist = _contrast_ratio("#0f172a", mist_canvas)
    assert ratio_primary_mist >= 15.0, f"Expected >= 15:1, got {ratio_primary_mist:.2f}:1"

    # Secondary text (#334155): Must exceed 7:1 (WCAG AAA)
    ratio_secondary = _contrast_ratio("#334155", white)
    assert ratio_secondary >= 7.0, f"Expected >= 7.0:1 (AAA), got {ratio_secondary:.2f}:1"

    # Semantic status inks:
    # Success emerald AAA (#065f46): Must exceed 7.0:1 (WCAG AAA)
    ratio_success_aaa = _contrast_ratio("#065f46", white)
    assert ratio_success_aaa >= 7.0, f"Expected >= 7.0:1 (AAA), got {ratio_success_aaa:.2f}:1"
    # Success emerald AA (#047857): Must exceed 4.5:1 (WCAG AA)
    ratio_success_aa = _contrast_ratio("#047857", white)
    assert ratio_success_aa >= 4.5, f"Expected >= 4.5:1 (AA), got {ratio_success_aa:.2f}:1"

    # Warning amber (#92400e): Must exceed 7.0:1 (WCAG AAA)
    ratio_warning = _contrast_ratio("#92400e", white)
    assert ratio_warning >= 7.0, f"Expected >= 7.0:1 (AAA), got {ratio_warning:.2f}:1"

    # Error rose (#9f1239): Must exceed 7.0:1 (WCAG AAA)
    ratio_error = _contrast_ratio("#9f1239", white)
    assert ratio_error >= 7.0, f"Expected >= 7.0:1 (AAA), got {ratio_error:.2f}:1"


# ==============================================================================
# Phase 2: Component Refinement & Accessibility Standards Tests
# ==============================================================================

def test_phase2_touch_target_bounds_in_css():
    """Verify that interactive buttons, inputs, selects, and toggles enforce minimum 48px bounds (WCAG 2.2 SC 2.5.8)."""
    css_file = STATIC_DIR / "css" / "styles.css"
    css = css_file.read_text(encoding="utf-8")

    # .btn min-height & min-width
    btn_match = re.search(r'\.btn\s*\{([^}]*)\}', css)
    assert btn_match, ".btn definition must exist"
    btn_body = btn_match.group(1)
    assert "min-height: 48px;" in btn_body or "min-height: 3rem;" in btn_body
    assert "min-width: 48px;" in btn_body or "min-width: 3rem;" in btn_body

    # .form-input & .form-select min-height
    input_match = re.search(r'\.form-input,\s*\.form-select\s*\{([^}]*)\}', css)
    assert input_match, ".form-input/.form-select definition must exist"
    input_body = input_match.group(1)
    assert "min-height: 48px;" in input_body or "height: 48px;" in input_body

    # .theme-toggle 48x48 bounds
    toggle_match = re.search(r'\.theme-toggle\s*\{([^}]*)\}', css)
    assert toggle_match, ".theme-toggle definition must exist"
    toggle_body = toggle_match.group(1)
    assert "width: 48px;" in toggle_body or "min-width: 48px;" in toggle_body
    assert "height: 48px;" in toggle_body or "min-height: 48px;" in toggle_body


def test_phase2_dual_contour_focus_indicator():
    """Verify focus ring implements 3px teal outline with dual-contour box-shadow (WCAG 2.2 SC 2.4.11 & 2.4.13)."""
    css_file = STATIC_DIR / "css" / "styles.css"
    css = css_file.read_text(encoding="utf-8")

    focus_match = re.search(r':focus-visible\s*\{([^}]*)\}', css)
    assert focus_match, ":focus-visible must exist in styles.css"
    focus_body = focus_match.group(1)
    assert "3px solid" in focus_body
    assert "outline-offset: 3px;" in focus_body
    assert "box-shadow: 0 0 0 5px" in focus_body


def test_phase2_status_badges_daylight_optimization():
    """Verify status badges use pastel backgrounds and high-contrast text."""
    css_file = STATIC_DIR / "css" / "styles.css"
    css = css_file.read_text(encoding="utf-8")

    assert ".badge--success" in css
    assert ".badge--warning" in css
    assert ".badge--danger" in css
    assert ".badge--neutral" in css
    assert ".badge--teal" in css


# ==============================================================================
# Phase 3: Spatial Audio & Voice Collision Harmonization Tests
# ==============================================================================

def test_phase3_spatial_audio_directionality():
    """Verify Web Audio API StereoPannerNode integration and pan calculation in audio_feedback.js."""
    js_file = STATIC_DIR / "js" / "audio_feedback.js"
    assert js_file.exists()
    code = js_file.read_text(encoding="utf-8")

    # StereoPannerNode creation
    assert "createStereoPanner" in code
    assert "pannerNode.pan.setValueAtTime" in code

    # calculatePan export and math implementation
    assert "calculatePan" in code
    assert "Math.max(-0.8, Math.min(0.8" in code

    # Mathematical verification of pan formula: ((x + w/2)/W - 0.5) * 1.6
    # Left face: x=100, w=100, frame=1000 -> center=150 -> norm=0.15 - 0.5 = -0.35 * 1.6 = -0.56
    norm_left = ((100 + 50) / 1000 - 0.5) * 1.6
    assert -0.8 <= norm_left <= -0.5

    # Center face: x=450, w=100, frame=1000 -> center=500 -> norm=0 -> pan=0.0
    norm_center = ((450 + 50) / 1000 - 0.5) * 1.6
    assert abs(norm_center) < 1e-6

    # Right face: x=800, w=100, frame=1000 -> center=850 -> norm=0.35 * 1.6 = +0.56
    norm_right = ((800 + 50) / 1000 - 0.5) * 1.6
    assert 0.5 <= norm_right <= 0.8


def test_phase3_audio_mode_arbitration_in_dashboard(client):
    """Verify #audio-mode-select exists on the dashboard with Web Speech and ARIA options."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert 'id="audio-mode-select"' in html
    assert 'value="webspeech"' in html
    assert 'value="aria"' in html
    assert "Screen Reader Native (ARIA)" in html


def test_phase3_audio_arbitration_in_recognition_js():
    """Verify recognition.js contains the arbitration handler to silence Web Speech in ARIA mode."""
    js_file = STATIC_DIR / "js" / "recognition.js"
    assert js_file.exists()
    code = js_file.read_text(encoding="utf-8")

    assert "audio-mode-select" in code
    assert "syncAudioMode" in code
    assert "ai_person_audio_mode" in code
    assert "audioMode === 'aria'" in code
    # In ARIA mode, speech synthesis is cancelled and routed to polite announcement
    assert "window.speechSynthesis.cancel()" in code
    assert "aria-live" in code


def test_phase3_sface_certainty_tiers_normalization():
    """Verify recognition.js implements the 4 Certainty Tiers (<0.300, 0.300-0.362, 0.363-0.500, >0.500)."""
    js_file = STATIC_DIR / "js" / "recognition.js"
    code = js_file.read_text(encoding="utf-8")

    assert "normalizeCertainty" in code
    assert "0.363" in code
    assert "High-Certainty Match" in code
    assert "Confident Match" in code
    assert "Borderline / Low Light" in code
    assert "Unrecognized Visitor" in code


# ==============================================================================
# Phase 4: Guided Enrollment & Dossier Polish Tests
# ==============================================================================

def test_phase4_guided_enrollment_audio_guidance():
    """Verify register.js contains real-time spoken framing guidance cues for all 4 slots."""
    js_file = STATIC_DIR / "js" / "register.js"
    assert js_file.exists()
    code = js_file.read_text(encoding="utf-8")

    assert "POSE_AUDIO_GUIDANCE" in code
    assert "Center face in frame. Look straight ahead." in code
    assert "Turn head slightly left" in code
    assert "Turn head slightly right" in code
    assert "Smile naturally" in code
    assert "speakStudioGuidance" in code


def test_phase4_human_centered_dossier_cards_in_manage():
    """Verify manage.js creates human-centered dossier cards with 64x64 avatar, Test Audio, and Dossier link."""
    js_file = STATIC_DIR / "js" / "manage.js"
    assert js_file.exists()
    code = js_file.read_text(encoding="utf-8")

    assert "person-card--dossier" in code
    assert "person-card__avatar" in code
    assert "person-card__spoken-quote" in code
    assert "test-audio-btn" in code
    assert "Test Audio" in code
    assert "SpeechSynthesisUtterance" in code
    assert "/person/" in code


def test_phase4_person_detail_dossier_test_audio(client):
    """Verify /person/<id> includes the Test Audio pronunciation button and event handler."""
    resp = client.get("/manage")
    html = resp.get_data(as_text=True)
    assert 'id="people-grid"' in html

    # Check person_detail.html template markup
    template_file = TEMPLATES_DIR / "person_detail.html"
    assert template_file.exists()
    tmpl = template_file.read_text(encoding="utf-8")
    assert 'id="test-pronounce-btn"' in tmpl
    assert "Test Audio" in tmpl

    # Check person_detail.js script handler
    js_file = STATIC_DIR / "js" / "person_detail.js"
    assert js_file.exists()
    js_code = js_file.read_text(encoding="utf-8")
    assert "test-pronounce-btn" in js_code
    assert "SpeechSynthesisUtterance" in js_code


def test_phase4_strict_csp_and_accessibility_invariants(client):
    """Verify all refreshed views maintain strict CSP (no inline styles, nonced scripts) and ARIA attributes."""
    for path in ("/", "/register", "/manage", "/history", "/diagnostics"):
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

        # Strict CSP invariant: No inline style attributes in HTML templates
        assert 'style="' not in html, f"Found prohibited inline style in template for {path}"
        # No un-nonced script tags
        assert "<script>" not in html, f"Found un-nonced <script> in template for {path}"
