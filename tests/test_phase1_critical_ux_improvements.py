"""Comprehensive test suite for Phase 01: Critical UX and Functional Improvements.

Covers:
1. Consistent Navigation & Active States (Dashboard, Register, Manage, History, Analytics)
2. Dashboard Operational Clarity (3 core user questions, neutral terminology, secondary diagnostics)
3. Registration Workflow (2-step progression, duplicate detection, multi-pose guidance, consent)
4. Manage People (Search & filter by profile type, editing, replace photo, delete, backup/restore)
5. Recognition History & Analytics (Filter clarity, neutral expression estimates, table readability, export feedback)
"""
import re
from pathlib import Path
import pytest
from app.db import get_db
from app.services.person_service import PersonService
from app.services.recognition_log_service import RecognitionLogService

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "app" / "static"
TEMPLATES_DIR = REPO_ROOT / "app" / "templates"


# ==============================================================================
# 1. Navigation Tests
# ==============================================================================

def test_navigation_consistency_and_active_states(client):
    """All main views must render desktop and mobile navigation with consistent active states."""
    routes = [
        ("/", "dashboard"),
        ("/register", "register"),
        ("/manage", "manage"),
        ("/history", "history"),
        ("/analytics", "analytics"),
    ]

    for path, active_key in routes:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

        # 1. Desktop Nav & active indicators
        assert '<nav aria-label="Main">' in html
        assert f'class="nav__link is-active"' in html or f'class="nav__link is-active"' in html
        assert 'aria-current="page"' in html

        # 2. Mobile Drawer Nav & active indicators
        assert 'id="mobile-nav-drawer"' in html
        assert 'id="nav-backdrop"' in html
        assert 'id="nav-toggle"' in html
        assert f'class="nav-drawer__link is-active"' in html

        # 3. All navigation destinations present
        for label in ("Dashboard", "Register Person", "Manage People", "History", "Analytics"):
            assert label in html

        # 4. Skip link and main landmark
        assert 'class="skip-link"' in html
        assert 'id="main"' in html


def test_navigation_clear_page_titles(client):
    """Every view must provide a clear, descriptive document title and page heading."""
    routes_and_expected_titles = [
        ("/", "Vision Command Center"),
        ("/register", "Register Person"),
        ("/manage", "Manage People"),
        ("/history", "Recognition History"),
        ("/analytics", "Analytics &amp; Insights Dashboard"),
    ]

    for path, expected_fragment in routes_and_expected_titles:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

        assert f"<title>" in html
        assert expected_fragment in html
        assert "<h1" in html


# ==============================================================================
# 2. Dashboard Operational Clarity Tests
# ==============================================================================

def test_dashboard_operational_clarity_three_core_questions(client):
    """Dashboard must explicitly address the 3 core user questions: camera active, recognized identity, speech communicated."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Question 1: Is the camera active?
    assert 'id="camera-status"' in html
    assert 'id="camera-placeholder"' in html
    assert "Camera is offline" in html
    assert 'id="start-camera"' in html
    assert 'id="stop-camera"' in html
    assert 'id="camera-error"' in html

    # Question 2: What has been recognized?
    assert 'id="results-heading"' in html
    assert "Recognition results" in html
    assert 'id="result-person"' in html
    assert 'id="result-expression"' in html
    assert 'id="recognize-btn"' in html
    assert 'id="confidence-dial-container"' in html

    # Question 3: Has the system communicated the result?
    assert 'id="speech-heading"' in html
    assert "Speech feedback" in html
    assert 'id="speech-status-badge"' in html
    assert 'id="latest-announcement-text"' in html
    assert 'id="repeat-speech-btn"' in html
    assert 'id="mute-speech-btn"' in html


def test_dashboard_neutral_expression_terminology_and_secondary_diagnostics(client):
    """Facial expressions must be phrased neutrally as estimates, and advanced diagnostics must be collapsible."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Neutral phrasing
    assert "Observed Facial Expression" in html or "Facial Expression" in html
    assert "Spoken announcements describe visible facial cues as probabilistic estimates" in html

    # Advanced diagnostics must be secondary in collapsible <details>
    assert '<details class="diagnostics-panel" id="diagnostics-details">' in html
    assert "Technical Diagnostics" in html
    assert 'id="result-similarity"' in html
    assert 'id="result-latency"' in html


# ==============================================================================
# 3. Registration Workflow Tests
# ==============================================================================

def test_registration_progression_stepper_and_duplicate_warning(client):
    """Registration view must render the 2-step stepper and duplicate-warning banner."""
    resp = client.get("/register")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # 2-Step Stepper
    assert 'class="registration-stepper"' in html
    assert 'id="step-nav-1"' in html
    assert 'id="step-nav-2"' in html
    assert "Step 1: Person Details &amp; Consent" in html

    # Form Fields & Duplicate Warning
    assert 'id="person-name"' in html
    assert 'id="duplicate-warning-banner"' in html
    assert 'id="consent-checkbox"' in html
    assert "Biometric Data &amp; Privacy Notice" in html

    # Multi-angle photo guidance slots
    assert 'id="slot-card-0"' in html  # Frontal (0°)
    assert 'id="slot-card-1"' in html  # Slight Left
    assert 'id="slot-card-2"' in html  # Slight Right
    assert 'id="slot-card-3"' in html  # Smile / Expression

    # Camera Studio Modal & Viewfinder
    assert 'id="camera-studio-modal"' in html
    assert 'id="snap-photo-btn"' in html


# ==============================================================================
# 4. Manage People Tests
# ==============================================================================

def test_manage_people_filtering_and_actions(client):
    """Manage People view must provide profile type filtering, export backup, restore, and batch modal."""
    resp = client.get("/manage")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Search & Profile Filter
    assert 'id="search-input"' in html
    assert 'id="filter-type-select"' in html
    assert 'value="all"' in html
    assert 'value="standard"' in html
    assert 'value="guest"' in html
    assert 'id="people-count"' in html

    # Export & Restore Backup
    assert 'id="export-backup-btn"' in html
    assert 'id="open-restore-modal-btn"' in html
    assert 'id="restore-modal"' in html

    # Modals
    assert 'id="edit-modal"' in html
    assert 'id="replace-photo-modal"' in html
    assert 'id="delete-modal"' in html
    assert 'id="cancel-delete-btn"' in html
    assert 'id="batch-modal"' in html


# ==============================================================================
# 5. Recognition History & Analytics Tests
# ==============================================================================

def test_history_filters_recognized_sentinel(app):
    """RecognitionLogService supports filtering by recognized faces only (person_id=-2)."""
    with app.app_context():
        db = get_db()
        db.execute("INSERT INTO recognition_logs (timestamp, confidence, expression) VALUES ('2026-11-06T10:00:00Z', 0.1, 'neutral')")
        # Registered person log
        p = PersonService.create_person(name="Filter Test Subject", photos=[(b"fake", ".jpg", {})], require_face=False)
        db.execute(
            "INSERT INTO recognition_logs (person_id, timestamp, confidence, expression) VALUES (?, '2026-11-06T10:05:00Z', 0.88, 'happy')",
            (p["id"],)
        )
        db.commit()

        # Unknown faces only (-1)
        unknown_res = RecognitionLogService.list_logs(person_id=-1)
        for log in unknown_res["logs"]:
            assert log["status"] == "unknown"

        # Recognized faces only (-2)
        rec_res = RecognitionLogService.list_logs(person_id=-2)
        for log in rec_res["logs"]:
            assert log["status"] == "recognized"
            assert log["person_id"] is not None


def test_history_neutral_expression_and_export_feedback(client):
    """History view renders neutral expression headers and export CSV button."""
    resp = client.get("/history")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Observed Expression Estimate" in html
    assert "Observed expressions are probabilistic visual estimates based on surface facial features" in html
    assert 'id="export-csv-btn"' in html
    assert 'id="history-table"' in html
    assert 'id="history-pagination"' in html


def test_analytics_neutral_terminology_and_metric_descriptions(client):
    """Analytics view uses neutral terminology and provides informative metric card descriptions."""
    resp = client.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Observed Facial Expression Breakdown" in html
    assert "facial-expression estimates" in html
    assert "Observed expressions are probabilistic visual estimates based on surface facial features" in html
    assert "Total facial scans processed today" in html
    assert "Distinct individuals recognized in front of camera" in html
    assert "Mean SFace cosine certainty across identified faces" in html
    assert 'id="export-all-presence-btn"' in html


def test_strict_csp_and_no_inline_scripts_styles_on_all_views(client):
    """All refreshed views maintain zero inline style attributes and valid CSP nonces."""
    paths = ("/", "/register", "/manage", "/history", "/analytics")
    for path in paths:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert 'style="' not in html, f"Found prohibited inline style in {path}"
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), f"Found un-nonced inline script in {path}"

