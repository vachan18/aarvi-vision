"""Tests for Phase 03A — Dashboard Redesign using the Nordic Clean Health-Tech Design System.

Validates:
1. Complete logical page structure (Sections A through E):
   - A. Application header (Title, local engine status, on-device privacy guarantee, controls)
   - B. Primary monitoring area (Stage, video, canvas, boot HUD, placeholder, start/stop controls)
   - C. Recognition information panel (Hero identified person, expression estimate, people telemetry, confidence gauge)
   - D. Voice companion (Speech status, waveform visualizer, latest spoken message, mute/repeat, audio settings)
   - E. Secondary diagnostics (Collapsible details panel, latency, similarity score)
2. Visual hierarchy (Camera and recognition prioritized, diagnostics secondary & collapsed).
3. Camera experience states (Offline, active, starting, error alerts).
4. Accessibility & touch targets (48px buttons, dual contour focus, ARIA live regions).
5. Strict Content Security Policy (Zero inline styles, zero un-nonced scripts, zero inline handlers).
6. Operational integration (Camera and recognition scripts loaded with nonce and defer).
"""

import re
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "app" / "static"


def test_phase3a_dashboard_page_structure_a_to_e(client):
    """Verify all 5 logical sections (A to E) are present with exact required components and IDs."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # --- A. Application Header ---
    assert '<header class="command-header' in html
    assert 'id="page-title"' in html
    assert "Local Engine Nominal" in html or "Local Engine" in html
    assert "On-Device Privacy" in html or "100% On-Device" in html
    assert 'id="upload-image-input"' in html
    assert 'id="live-recognition-toggle"' in html
    assert 'id="snapshot-btn"' in html

    # --- B. Primary Monitoring Area ---
    assert "vision-workspace" in html
    assert 'id="camera-stage"' in html
    assert 'id="camera-video"' in html
    assert 'id="camera-overlay"' in html
    assert 'id="camera-placeholder"' in html
    assert 'id="camera-placeholder-title"' in html and "Camera is offline" in html
    assert 'id="camera-status"' in html
    assert 'id="camera-status-text"' in html
    assert 'id="start-camera"' in html and "Start camera" in html
    assert 'id="stop-camera"' in html and "Stop camera" in html
    assert 'id="camera-device-select"' in html
    assert 'id="recognize-btn"' in html and "Recognize Face" in html
    assert 'id="camera-error"' in html and 'role="alert"' in html
    assert 'id="unknown-suggestion-banner"' in html

    # --- C. Recognition Information Panel ---
    assert "observation-panel" in html
    assert 'id="results-heading"' in html and "Recognition results" in html
    assert 'id="recognition-announcement"' in html
    assert 'id="result-person"' in html
    assert 'id="result-expression"' in html
    assert 'id="telemetry-people-widget"' in html
    assert 'id="result-faces-count"' in html
    assert 'id="telemetry-known-count"' in html
    assert 'id="telemetry-unknown-count"' in html
    assert 'id="confidence-dial-container"' in html
    assert 'id="confidence-dial-ring"' in html
    assert 'id="confidence-dial-text"' in html
    assert 'id="confidence-zone-badge"' in html

    # --- D. Voice Companion ---
    assert "voice-companion" in html
    assert 'id="speech-heading"' in html and "Speech feedback" in html
    assert 'id="speech-status-badge"' in html
    assert 'id="audio-waveform"' in html
    assert 'id="latest-announcement-text"' in html
    assert 'id="mute-speech-btn"' in html
    assert 'id="repeat-speech-btn"' in html
    assert 'id="audio-mode-select"' in html
    assert 'id="speech-rate-select"' in html
    assert 'id="speech-cooldown-select"' in html
    assert 'id="toggle-chimes-enabled"' in html
    assert 'id="chime-volume-slider"' in html

    # --- E. Secondary Diagnostics ---
    assert 'id="diagnostics-details"' in html
    assert "<details" in html and 'id="diagnostics-details"' in html
    assert "<summary" in html and "Technical Diagnostics" in html
    assert 'id="result-similarity"' in html
    assert 'id="result-latency"' in html


def test_phase3a_dashboard_visual_hierarchy_and_collapsible_diagnostics(client):
    """Verify that camera & recognition have prominent cards, while diagnostics are in a collapsible details tag."""
    html = client.get("/").get_data(as_text=True)

    # Main camera viewport uses dominant layout card
    assert "vision-workspace" in html

    # Observation results are framed in dedicated card
    assert "observation-panel" in html

    # Diagnostics are enclosed in a collapsible details element
    diagnostics_match = re.search(r'<details[^>]*id="diagnostics-details"[^>]*>', html)
    assert diagnostics_match, "Technical diagnostics must be housed in a collapsible <details> tag"
    # Ensure it's not open by default
    assert "open" not in diagnostics_match.group(0), "Diagnostics must be collapsed by default to prioritize operation"


def test_phase3a_dashboard_camera_states_readiness(client):
    """Verify all visual camera state anchors exist (offline placeholder, live overlays, boot HUD)."""
    html = client.get("/").get_data(as_text=True)

    # Inactive state
    assert 'id="camera-placeholder"' in html
    assert "Camera is offline" in html

    # Camera boot overlay
    assert 'id="camera-boot-overlay"' in html
    assert "camera-boot-reticle" in html

    # Processing indicator
    assert 'id="processing-indicator"' in html

    # Status live region
    assert re.search(r'id="camera-status"[^>]*role="status"', html)
    assert re.search(r'data-state="off"', html)


def test_phase3a_dashboard_strict_csp_compliance(client):
    """Verify the redesigned dashboard strictly adheres to CSP (no inline styles or un-nonced scripts)."""
    html = client.get("/").get_data(as_text=True)

    # No inline style="..." attributes
    assert "style=" not in html, "Strict CSP: zero inline styles permitted"

    # No inline scripts without nonce
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "Strict CSP: zero un-nonced scripts permitted"

    # No inline event handlers
    assert not re.search(r"\son\w+=", html), "Strict CSP: zero inline event handlers"

    # Camera and recognition scripts properly included with nonce and defer
    assert re.search(r'<script nonce="[^"]+" src="/static/js/camera\.js" defer></script>', html)
    assert re.search(r'<script nonce="[^"]+" src="/static/js/recognition\.js" defer></script>', html)


def test_phase3a_dashboard_touch_target_accessibility():
    """Verify CSS provides minimum 48px touch targets for primary camera controls."""
    css = (STATIC_DIR / "css" / "styles.css").read_text(encoding="utf-8")
    ds_css = (STATIC_DIR / "css" / "design-system.css").read_text(encoding="utf-8")

    combined = css + ds_css
    assert ".btn" in combined
    assert ".ds-btn" in combined
    assert "min-height: 48px" in combined or "--ds-touch-min-height: 48px" in combined

