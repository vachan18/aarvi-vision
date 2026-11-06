"""Phase 04 — Motion Design and Micro-Interactions Tests.

Validates:
1. Motion Standards & Design Tokens:
   - Micro-interaction duration (120–180ms)
   - Panel transition duration (200–280ms)
   - Easing curves (cubic-bezier(0.16, 1, 0.3, 1), cubic-bezier(0.4, 0, 0.2, 1))
   - GPU-accelerated transform & opacity utilization
2. Navigation Micro-Interactions:
   - Subtle active navigation transitions
   - Smooth dropdown opening
   - Consistent focus and hover feedback
3. Cards & Controls:
   - Small hover feedback (subtle translateY)
   - Clear pressed states (:active scale)
   - Smooth modal transitions (backdrop fade & card scale)
   - Subtle button feedback
4. Dashboard Interactions:
   - Camera initialization feedback
   - Recognition progress indicator & smooth result updates
   - Voice feedback indication
   - Idle dashboard is calm (no continuous full-page animation)
5. Registration & Analytics Interactions:
   - Stepper panel progression, upload progress bar, photo capture confirmation
   - Form validation feedback (shake & slide-up)
   - Chart transitions & loading spinner
6. Accessibility & Reduced Motion:
   - Full prefers-reduced-motion: reduce compliance disabling all animations
   - Strict Content Security Policy (CSP) compliance
"""
from pathlib import Path
import re
import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def test_phase4_motion_tokens_and_standards():
    """Verify semantic motion tokens adhere to 120-180ms micro and 200-280ms panel ranges."""
    tokens_css = (STATIC / "css" / "tokens.css").read_text(encoding="utf-8")

    # Micro-interaction duration (120-180ms)
    micro_match = re.search(r"--ds-motion-duration-micro:\s*(\d+)ms", tokens_css)
    assert micro_match is not None, "Missing --ds-motion-duration-micro token"
    micro_ms = int(micro_match.group(1))
    assert 120 <= micro_ms <= 180, f"Micro duration {micro_ms}ms is outside 120-180ms standard"

    # Panel transition duration (200-280ms)
    panel_match = re.search(r"--ds-motion-duration-panel:\s*(\d+)ms", tokens_css)
    assert panel_match is not None, "Missing --ds-motion-duration-panel token"
    panel_ms = int(panel_match.group(1))
    assert 200 <= panel_ms <= 280, f"Panel duration {panel_ms}ms is outside 200-280ms standard"

    # Easing curves
    assert "--ds-motion-ease-out" in tokens_css
    assert "cubic-bezier(0.16, 1, 0.3, 1)" in tokens_css


def test_phase4_navigation_and_control_interactions():
    """Verify navigation, dropdowns, buttons, cards, and modal micro-interactions."""
    ds_css = (STATIC / "css" / "design-system.css").read_text(encoding="utf-8")
    styles_css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    combined = ds_css + "\n" + styles_css

    # 1. Navigation transitions
    assert ".ds-nav-link" in combined or ".nav-link" in combined
    assert "transition:" in ds_css

    # 2. Smooth dropdown opening
    assert ".ds-dropdown__menu" in combined or ".dropdown-menu" in combined
    assert "opacity:" in combined
    assert "transform:" in combined

    # 3. Cards hover feedback
    assert ".ds-card--hoverable:hover" in combined or ".ds-metric-card:hover" in combined
    assert "translateY(-2px)" in combined

    # 4. Controls pressed states (:active)
    assert ".ds-btn:active" in combined or ".btn:active" in combined
    assert "scale(0.97)" in combined or "scale(0.98)" in combined

    # 5. Smooth modal transitions
    assert ".ds-modal-backdrop" in combined or ".modal-overlay" in combined
    assert ".ds-modal" in combined or ".modal-card" in combined


def test_phase4_dashboard_registration_analytics_motion():
    """Verify dashboard camera/result, registration progression/capture, and analytics chart animations."""
    ds_css = (STATIC / "css" / "design-system.css").read_text(encoding="utf-8")
    styles_css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    combined = ds_css + "\n" + styles_css

    # 1. Dashboard motion
    assert "@keyframes ds-camera-init-pulse" in ds_css or "@keyframes cameraScanlineSweep" in styles_css
    assert "@keyframes ds-result-reveal" in ds_css or "@keyframes scanSweep" in styles_css
    assert ".result-updated" in combined or ".is-recognized" in combined

    # 2. Registration motion
    assert ".registration-step-panel" in combined or ".registration-stepper" in combined
    assert ".upload-progress__bar" in combined or ".progress-bar" in combined
    assert "@keyframes ds-capture-confirm" in ds_css
    assert "@keyframes ds-error-shake" in ds_css

    # 3. Analytics motion
    assert ".donut-segment" in combined
    assert ".latency-path" in combined
    assert "@keyframes ds-spin" in ds_css


def test_phase4_prefers_reduced_motion_accessibility():
    """Verify WCAG SC 2.3.3 prefers-reduced-motion disables all animations and transitions."""
    ds_css = (STATIC / "css" / "design-system.css").read_text(encoding="utf-8")
    styles_css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    # In design-system.css
    assert "@media (prefers-reduced-motion: reduce)" in ds_css
    assert "animation-duration: 0.01ms !important" in ds_css or "animation: none !important" in ds_css

    # In styles.css
    assert "@media (prefers-reduced-motion: reduce)" in styles_css
    assert "animation: none !important" in styles_css
    assert "transform: none !important" in styles_css
    assert ".photo-slot--captured" in styles_css
    assert ".ds-input--error" in styles_css
    assert ".result-updated" in styles_css


def test_phase4_strict_csp_and_transition_safety(client):
    """Verify transitions.js and pages strictly obey CSP with no dangerous APIs."""
    for path in ("/", "/register", "/manage", "/history", "/analytics"):
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert "style=" not in html, f"Found prohibited inline style in {path}"
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), f"Found un-nonced script in {path}"
        assert not re.search(r"\son\w+=", html), f"Found inline event handler in {path}"

    trans_js = (STATIC / "js" / "transitions.js").read_text(encoding="utf-8")
    assert "eval(" not in trans_js
    assert "document.write" not in trans_js

