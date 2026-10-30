"""Tests for [Parent] B. Animations & Micro-Interactions (#13) and sub-issues #15-#24.

Verifies:
- [B2] #15: Card Entrance Animations (Staggered Fade & Scale in Manage page)
- [B3] #16: Recognition Result Reveal Animation (Laser/radar scanning sweep & badge pulse)
- [B4] #17: Face Detection Bounding Box Pulse & Glow (Sci-fi reticle, breathing glow, lerp)
- [B5] #18: Waveform Visualizer Real-Time Amplitude Variance (Audio frequency jitter & speaking glow)
- [B6] #19: Button Press Ripple & Haptic Visual Effect (Coordinate-tracked click ripple, scale(0.97))
- [B7] #20: Toast / Notification Slide-In System (Toast manager, progress countdown, stacking)
- [B8] #21: Modal Open/Close Animated Transitions (Backdrop blur fade, scale spring easing, smooth exit)
- [B9] #22: Camera Start 'Powering Up' Futuristic Boot Animation (CRT scanline sweep, HUD reticle)
- [B10] #23: Emotion Probability Bars Animated Fill Transition (CSS width transition, dominant pulse)
- [B11] #24: Scroll-Triggered Section Entrance Effects (IntersectionObserver, counter ticker)
- Accessibility: prefers-reduced-motion: reduce compliance across all animations
- Security: Strict Content Security Policy (CSP) compliance
"""
import re
from pathlib import Path
import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"


def test_b2_card_entrance_animations_css_and_js():
    """[B2] #15: Verify card entrance animations and stagger delay rules."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    js = (STATIC / "js" / "manage.js").read_text(encoding="utf-8")

    # Keyframes & card styling
    assert "@keyframes cardEntranceFadeUp" in css
    assert ".person-card" in css
    assert ".card-entrance" in css
    assert "animation: cardEntranceFadeUp" in css
    assert "--card-index" in css

    # Staggered delays in CSS fallback
    assert ":nth-child(1)" in css
    assert ":nth-child(2)" in css

    # Manage.js dynamic property assignment
    assert "--card-index" in js
    assert "card-entrance" in js


def test_b3_result_reveal_scan_sweep_and_badge_pulse():
    """[B3] #16: Verify recognition result sweep and badge pulse glow."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    js = (STATIC / "js" / "recognition.js").read_text(encoding="utf-8")

    # CSS scanning sweep & badge pulse
    assert "@keyframes scanSweep" in css
    assert "@keyframes matchBadgeGlow" in css
    assert ".badge--recognized-pulse" in css
    assert ".is-recognized" in css

    # JS recognition result reveal triggering
    assert "triggerResultSweep" in js
    assert "badge--recognized-pulse" in js
    assert "is-recognized" in js


def test_b4_face_bounding_box_pulse_glow_and_lerp():
    """[B4] #17: Verify canvas overlay face detection reticle, breathing glow, and lerp."""
    js = (STATIC / "js" / "recognition.js").read_text(encoding="utf-8")

    # Coordinate smoothing (lerp)
    assert "smoothedBoxes" in js
    assert "alpha" in js or "lerp" in js

    # Breathing pulse glow in canvas
    assert "shadowBlur" in js
    assert "shadowColor" in js
    assert "Math.sin" in js

    # Futuristic HUD Corner brackets & reticle ticks
    assert "cornerLen" in js
    assert "overlayCtx.lineTo" in js
    assert "cx - tick" in js or "tick" in js


def test_b5_waveform_visualizer_amplitude_variance():
    """[B5] #18: Verify dynamic amplitude variance loop and glowing shift."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    js = (STATIC / "js" / "recognition.js").read_text(encoding="utf-8")

    # CSS glowing styles for waveform speaking state
    assert ".audio-waveform.is-speaking" in css
    assert ".waveform-bar" in css
    assert "box-shadow:" in css

    # JS requestAnimationFrame variance loop
    assert "startWaveformVariance" in js
    assert "stopWaveformVariance" in js
    assert "requestAnimationFrame" in js
    assert "harmonic" in js or "Math.sin" in js


def test_b6_button_press_ripple_and_tactile_compression():
    """[B6] #19: Verify button ripple coordinator and active scale."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    js = (STATIC / "js" / "transitions.js").read_text(encoding="utf-8")

    # CSS button ripple & active compression
    assert "@keyframes buttonRipple" in css
    assert ".btn-ripple" in css
    assert ".btn:active" in css
    assert "transform: scale(0.97)" in css

    # JS coordinate tracking
    assert "initButtonRipples" in js
    assert "btn-ripple" in js
    assert "clientX" in js
    assert "clientY" in js


def test_b7_toast_notification_slide_in_system(client):
    """[B7] #20: Verify toast container markup, styles, and centralized manager."""
    html = client.get("/").get_data(as_text=True)
    assert 'id="toast-container"' in html
    assert 'class="toast-container"' in html
    assert 'aria-live="polite"' in html

    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    assert ".toast-container" in css
    assert ".toast" in css
    assert ".toast__progress" in css
    assert "@keyframes toastSlideIn" in css
    assert "@keyframes toastSlideOut" in css
    assert "@keyframes toastProgressShrink" in css

    js = (STATIC / "js" / "transitions.js").read_text(encoding="utf-8")
    assert "showToast" in js
    assert "AIToast" in js
    assert "toast--exiting" in js
    # Strict CSP: no innerHTML in transitions.js
    assert "innerHTML" not in js


def test_b8_modal_animated_transitions():
    """[B8] #21: Verify modal open/close animated transitions and spring easing."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    js_trans = (STATIC / "js" / "transitions.js").read_text(encoding="utf-8")
    js_manage = (STATIC / "js" / "manage.js").read_text(encoding="utf-8")

    # CSS transitions
    assert "@keyframes modalOverlayFadeIn" in css
    assert "@keyframes modalOverlayFadeOut" in css
    assert "@keyframes modalCardSlideUp" in css
    assert "@keyframes modalCardSlideDown" in css
    assert ".modal-overlay--closing" in css or ".modal--closing" in css

    # JS animated modal helpers
    assert "openAnimatedModal" in js_trans
    assert "closeAnimatedModal" in js_trans
    assert "openAnimatedModal" in js_manage
    assert "closeAnimatedModal" in js_manage


def test_b9_camera_start_powering_up_boot_animation(client):
    """[B9] #22: Verify camera start boot sequence markup, CSS, and JS trigger."""
    dashboard_html = (TEMPLATES / "dashboard.html").read_text(encoding="utf-8")
    assert 'id="camera-boot-overlay"' in dashboard_html
    assert 'class="camera-boot-scanline"' in dashboard_html
    assert 'class="camera-boot-reticle"' in dashboard_html
    assert 'class="camera-boot-hud"' in dashboard_html

    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    assert ".camera-boot-overlay" in css
    assert ".camera-boot-scanline" in css
    assert "@keyframes cameraScanlineSweep" in css

    camera_js = (STATIC / "js" / "camera.js").read_text(encoding="utf-8")
    assert "playBootAnimation" in camera_js
    assert "camera-boot-overlay" in camera_js


def test_b10_emotion_bars_animated_fill_and_dominant_pulse():
    """[B10] #23: Verify emotion bar CSS transitions and dominant pulse."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    recognition_js = (STATIC / "js" / "recognition.js").read_text(encoding="utf-8")

    # CSS width transition & dominant pulse
    assert "transition: width 0.35s" in css or "0.35s cubic-bezier" in css
    assert "@keyframes emotionDominantPulse" in css
    assert ".emotion-bar-fill--dominant" in css

    # JS dominant class assignment
    assert "emotion-bar-fill--dominant" in recognition_js


def test_b11_scroll_triggered_section_entrance_effects(client):
    """[B11] #24: Verify IntersectionObserver scroll triggers and counter ticker."""
    dashboard_html = (TEMPLATES / "dashboard.html").read_text(encoding="utf-8")
    analytics_html = (TEMPLATES / "analytics.html").read_text(encoding="utf-8")

    assert "reveal-on-scroll" in dashboard_html
    assert "reveal-on-scroll" in analytics_html

    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    assert ".reveal-on-scroll" in css
    assert ".reveal-on-scroll.is-revealed" in css

    js = (STATIC / "js" / "transitions.js").read_text(encoding="utf-8")
    assert "initScrollReveals" in js
    assert "IntersectionObserver" in js
    assert "animateCounter" in js


def test_prefers_reduced_motion_accessibility_compliance():
    """Verify prefers-reduced-motion media query disables all animation systems."""
    css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css

    # Extract reduced motion section
    reduced_blocks = [m.start() for m in re.finditer(r"@media\s*\(prefers-reduced-motion:\s*reduce\)", css)]
    assert len(reduced_blocks) > 0
    last_block = css[reduced_blocks[-1]:]

    assert ".person-card" in last_block or "animation: none !important" in last_block
    assert ".camera-boot-overlay" in last_block
    assert ".btn-ripple" in last_block
    assert ".reveal-on-scroll" in last_block
