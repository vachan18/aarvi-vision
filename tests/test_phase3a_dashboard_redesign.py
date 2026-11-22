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

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "app" / "static"


def test_phase3a_dashboard_page_structure_a_to_e(client):
    """Verify all 5 logical sections (A to E) are present with exact required components and IDs."""
    # The recognition workspace (sections A-E) moved from the dashboard to /live.
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # A. Header and privacy
    assert '<header class="page-header">' in html
    assert 'id="page-title"' in html
    assert "Private processing" in html
    assert "never sent to a third-party service" in html
    assert 'id="upload-image-input"' in html
    assert 'id="live-recognition-toggle"' in html
    assert 'id="snapshot-btn"' in html

    # B. Camera stage
    assert 'class="live-layout"' in html
    assert 'id="camera-stage"' in html
    assert 'id="camera-video"' in html
    assert 'id="camera-overlay"' in html
    assert 'id="camera-placeholder"' in html
    assert 'id="camera-placeholder-title"' in html and "Camera is off" in html
    assert 'id="camera-status"' in html
    assert 'id="camera-status-text"' in html
    assert 'id="start-camera"' in html and "Start camera" in html
    assert 'id="stop-camera"' in html and "Stop camera" in html
    assert 'id="camera-device-select"' in html
    assert 'id="recognize-btn"' in html and "Recognize faces" in html
    assert 'id="camera-error"' in html and 'role="alert"' in html
    assert 'id="unknown-suggestion-banner"' in html

    # C. Results
    assert "observation-panel" in html
    assert 'id="results-heading"' in html
    assert 'id="recognition-announcement"' in html
    assert 'id="result-person"' in html
    assert 'id="result-expression"' in html
    assert 'id="result-faces-count"' in html
    assert 'id="telemetry-known-count"' in html
    assert 'id="telemetry-unknown-count"' in html
    assert 'id="confidence-dial-container"' in html
    assert 'id="confidence-dial-ring"' in html
    assert 'id="confidence-dial-text"' in html
    assert 'id="confidence-zone-badge"' in html

    # D. Voice feedback
    assert "voice-panel" in html
    assert 'id="speech-heading"' in html and "Voice feedback" in html
    assert 'id="speech-status-badge"' in html
    assert 'id="audio-waveform"' in html
    assert 'id="latest-announcement-text"' in html
    assert 'id="mute-speech-btn"' in html
    assert 'id="repeat-speech-btn"' in html
    assert 'id="audio-mode-select"' in html
    assert 'id="speech-rate-select"' in html
    assert 'id="speech-cooldown-select"' in html

    # E. Collapsible technical details
    assert re.search(r'<details[^>]*id="diagnostics-details"', html)
    assert "<summary" in html and "Technical details" in html
    assert 'id="result-similarity"' in html
    assert 'id="result-latency"' in html

    # Chime settings live on the accessibility page.
    access = client.get("/accessibility").get_data(as_text=True)
    assert 'id="toggle-chimes-enabled"' in access
    assert 'id="chime-volume-slider"' in access


def test_phase3a_dashboard_visual_hierarchy_and_collapsible_diagnostics(client):
    """Verify that camera & recognition have prominent cards, while diagnostics are in a collapsible details tag."""
    html = client.get("/live").get_data(as_text=True)
    assert "live-stage-panel" in html
    assert "observation-panel" in html
    diagnostics_match = re.search(r'<details[^>]*id="diagnostics-details"[^>]*>', html)
    assert diagnostics_match, "Technical diagnostics must be housed in a collapsible <details> tag"
    assert "open" not in diagnostics_match.group(0), "Diagnostics must be collapsed by default to prioritize operation"


def test_phase3a_dashboard_camera_states_readiness(client):
    """Verify all visual camera state anchors exist (offline placeholder, live overlays, boot HUD)."""
    html = client.get("/live").get_data(as_text=True)
    assert 'id="camera-placeholder"' in html
    assert "Camera is off" in html
    assert 'id="camera-boot-overlay"' in html
    assert "camera-boot-reticle" in html
    assert 'id="processing-indicator"' in html
    assert re.search(r'id="camera-status"[^>]*role="status"', html)
    assert re.search(r'data-state="off"', html)


def test_phase3a_dashboard_strict_csp_compliance(client):
    """Verify the redesigned dashboard strictly adheres to CSP (no inline styles or un-nonced scripts)."""
    for path in ("/", "/live"):
        html = client.get(path).get_data(as_text=True)
        assert "style=" not in html, f"{path}: strict CSP permits no inline styles"
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), f"{path}: no un-nonced inline scripts"
        assert not re.search(r"\son\w+=", html), f"{path}: no inline event handlers"

    live = client.get("/live").get_data(as_text=True)
    assert re.search(r'<script nonce="[^"]+" src="/static/js/camera\.js" defer></script>', live)
    assert re.search(r'<script nonce="[^"]+" src="/static/js/recognition\.js" defer></script>', live)


def test_phase3a_dashboard_touch_target_accessibility():
    """Verify CSS provides minimum 48px touch targets for primary camera controls."""
    css = (STATIC_DIR / "css" / "styles.css").read_text(encoding="utf-8")
    ds_css = (STATIC_DIR / "css" / "design-system.css").read_text(encoding="utf-8")

    combined = css + ds_css
    assert ".btn" in combined
    assert ".ds-btn" in combined
    assert "min-height: 48px" in combined or "--ds-touch-min-height: 48px" in combined

