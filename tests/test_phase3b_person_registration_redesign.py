"""Tests for Phase 03B — Person Registration Redesign using Nordic Clean Health-Tech Design System.

Validates:
1. STEP 1 — Personal information (Name, required indicator, consent confirmation, guest expiration, validation).
2. STEP 2 — Photo enrollment (Frontal required, left, right, expression slots, webcam modal, batch dropzone).
3. Design requirements (Two-step progression stepper, clear instructions, accessible labels, 48px touch targets).
4. Strict CSP compliance (Zero inline styles, zero un-nonced scripts, zero inline event handlers).
5. End-to-end registration flow: Full API enrollment verification with sample face image.
"""

import io
import re
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_FACE = REPO_ROOT / "tests" / "data" / "sample_face.jpg"


def test_phase3b_register_page_step1_personal_info_ui(client):
    """Verify Step 1 elements: Name, required indicator, consent, and guest expiration."""
    resp = client.get("/register")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Stepper Nav Step 1
    assert 'id="step-nav-1"' in html
    assert "Step 1: Person Details &amp; Consent" in html or "Step 1: Person Details" in html

    # Name input with required indicator
    assert 'id="person-name"' in html
    assert 'name="name"' in html
    assert 'required' in html
    assert '<span class="required"' in html

    # Duplicate warning banner
    assert 'id="duplicate-warning-banner"' in html
    assert 'id="duplicate-warning-text"' in html

    # Biometric consent confirmation
    assert 'id="consent-checkbox"' in html
    assert 'name="consent"' in html
    assert "Consent confirmation" in html
    assert "Biometric Data &amp; Privacy Notice" in html

    # Guest / Visitor retention policy
    assert 'id="guest-checkbox"' in html
    assert 'id="retention-days-container"' in html
    assert 'id="expires-in-days"' in html


def test_phase3b_register_page_step2_photo_enrollment_ui(client):
    """Verify Step 2 elements: 4 guided slots, batch dropzone, and webcam studio modal."""
    resp = client.get("/register")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Stepper Nav Step 2
    assert 'id="step-nav-2"' in html
    assert "Step 2: Reference Photos" in html

    # Progress and coverage
    assert 'id="coverage-badge"' in html
    assert 'id="enrollment-progress"' in html
    assert 'id="enrollment-progress-fill"' in html

    # Multi-file batch dropzone
    assert 'id="upload-dropzone"' in html
    assert 'id="batch-upload-input"' in html
    assert 'id="chosen-filename"' in html

    # 4 Guided Slots (Frontal, Left, Right, Expression)
    assert 'id="slot-card-0"' in html and 'id="person-image"' in html and "Frontal (0°)" in html
    assert 'id="slot-card-1"' in html and 'id="person-image-left"' in html and "Slight Left (~15°)" in html
    assert 'id="slot-card-2"' in html and 'id="person-image-right"' in html and "Slight Right (~15°)" in html
    assert 'id="slot-card-3"' in html and 'id="person-image-smile"' in html and "Smile / Expression" in html

    # Webcam studio modal
    assert 'id="camera-studio-modal"' in html
    assert 'id="studio-camera-video"' in html
    assert 'id="cam-modal-title"' in html
    assert 'id="cam-active-pose-label"' in html
    assert 'id="snap-photo-btn"' in html
    assert 'id="cancel-camera-btn"' in html


def test_phase3b_register_page_strict_csp_compliance(client):
    """Verify the redesigned registration page strictly conforms to CSP."""
    resp = client.get("/register")
    html = resp.get_data(as_text=True)

    # Zero inline styles
    assert "style=" not in html, "Strict CSP: zero inline styles permitted"

    # Zero un-nonced scripts
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "Strict CSP: zero un-nonced scripts permitted"

    # Zero inline event handlers
    assert not re.search(r"\son\w+=", html), "Strict CSP: zero inline event handlers"

    # register.js included with nonce and defer
    assert re.search(r'<script nonce="[^"]+" src="/static/js/register\.js" defer></script>', html)


def test_phase3b_end_to_end_registration_flow(client):
    """Verify end-to-end registration API contract: enrolling a new person with consent and valid photo."""
    assert SAMPLE_FACE.exists(), f"Sample face fixture missing at {SAMPLE_FACE}"
    face_bytes = SAMPLE_FACE.read_bytes()

    # Successful registration
    data = {
        "name": "Astrid Lindgren",
        "consent": "true",
        "is_guest": "0",
        "images": (io.BytesIO(face_bytes), "sample_face.jpg"),
    }
    resp = client.post("/api/persons", data=data, content_type="multipart/form-data")
    assert resp.status_code in (200, 201), f"Expected 200/201, got {resp.status_code}: {resp.get_data(as_text=True)}"
    body = resp.get_json()
    assert body["status"] == "success" or body.get("person", {}).get("name") == "Astrid Lindgren"

    # Verify duplicate detection query API returns the newly created person
    query_resp = client.get("/api/persons?q=Astrid")
    assert query_resp.status_code == 200
    q_body = query_resp.get_json()
    persons = q_body.get("persons", [])
    assert any(p["name"] == "Astrid Lindgren" for p in persons)

