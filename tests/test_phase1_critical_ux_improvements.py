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
        ("/classic", "Dashboard"),
        ("/live", "Live Vision"),
        ("/register", "Register person"),
        ("/manage", "Manage people"),
        ("/history", "Recognition history"),
        ("/analytics", "Analytics"),
    ]
    for path, active_label in routes:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

        assert '<nav class="sidebar__nav" aria-label="Main">' in html
        # Exactly one active link, and it is the current page.
        active = re.findall(r'class="nav-link is-active" aria-current="page"[^>]*>.*?<span class="nav-link__label">([^<]+)</span>', html, re.S)
        assert active == [active_label], (path, active)

        # The sidebar doubles as the mobile drawer.
        assert 'id="app-sidebar"' in html
        assert 'id="nav-backdrop"' in html
        assert 'id="nav-toggle"' in html

        for label in ("Dashboard", "Live Vision", "Register person", "Manage people", "Recognition history", "Analytics"):
            assert label in html

        assert 'class="skip-link"' in html
        assert 'id="main"' in html


def test_navigation_clear_page_titles(client):
    """Every view must provide a clear, descriptive document title and page heading."""
    routes = [
        ("/classic", "AARVI Dashboard", None),
        ("/live", "Live Vision", "Live Vision"),
        ("/register", "Register Person", "Register a person"),
        ("/manage", "Manage People", "Manage people"),
        ("/history", "Recognition History", "Recognition history"),
        ("/analytics", "AARVI Analytics", "Analytics"),
    ]
    for path, title, h1 in routes:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert f"<title>{title} | Your vision companion</title>" in html
        assert "<h1" in html
        if h1:
            assert re.search(rf'<h1 id="page-title"[^>]*>{re.escape(h1)}</h1>', html), path


# ==============================================================================
# 2. Dashboard Operational Clarity Tests
# ==============================================================================

def test_dashboard_operational_clarity_three_core_questions(client):
    """Dashboard must explicitly address the 3 core user questions: camera active, recognized identity, speech communicated."""
    # The live camera workspace moved from the dashboard to /live.
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Q1: Is the camera working?
    assert 'id="camera-status"' in html
    assert 'id="camera-placeholder"' in html
    assert "Camera is off" in html
    assert 'id="start-camera"' in html
    assert 'id="stop-camera"' in html
    assert 'id="camera-error"' in html

    # Q2: Who is in front of the camera?
    assert re.search(r'<h2 id="results-heading"[^>]*>Recognition</h2>', html)
    assert 'id="result-person"' in html
    assert 'id="result-expression"' in html
    assert 'id="recognize-btn"' in html
    assert 'id="confidence-dial-container"' in html

    # Q3: What is being announced?
    assert re.search(r'<h2 id="speech-heading"[^>]*>Voice feedback</h2>', html)
    assert 'id="speech-status-badge"' in html
    assert 'id="latest-announcement-text"' in html
    assert 'id="repeat-speech-btn"' in html
    assert 'id="mute-speech-btn"' in html

    # The dashboard links to Live Vision.
    assert 'href="/live"' in client.get("/classic").get_data(as_text=True)


def test_dashboard_neutral_expression_terminology_and_secondary_diagnostics(client):
    """Facial expressions must be phrased neutrally as estimates, and advanced diagnostics must be collapsible."""
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Visible expression estimate" in html
    assert "Spoken announcements describe visible facial cues as probabilistic estimates" in html
    assert "not proof of how someone feels" in html
    assert '<details class="disclosure" id="diagnostics-details">' in html
    assert "Technical details" in html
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

    assert '<nav class="stepper" aria-label="Registration steps">' in html
    assert 'id="step-nav-1"' in html and 'aria-current="step"' in html
    assert 'id="step-nav-2"' in html
    assert 'id="step-nav-3"' in html
    assert "Details &amp; consent" in html

    assert 'id="person-name"' in html
    assert 'id="duplicate-warning-banner"' in html
    assert 'id="consent-checkbox"' in html
    assert "Biometric data &amp; privacy" in html

    for n in range(4):
        assert f'id="slot-card-{n}"' in html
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
    assert '<th scope="col" class="th-expr">Expression estimate</th>' in html
    assert "Expression estimates are probabilistic readings of visible facial features" in html
    assert 'id="export-csv-btn"' in html
    assert 'id="history-table"' in html
    assert 'id="history-pagination"' in html


def test_analytics_neutral_terminology_and_metric_descriptions(client):
    """Analytics view uses neutral terminology and provides informative metric card descriptions."""
    resp = client.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Observed facial expression estimates" in html
    assert "They don’t establish how a person feels" in html
    assert "Recognition events today" in html
    assert "People recognized today" in html
    # The score label is honest about what is averaged.
    assert "Average recorded score" in html
    assert "match similarity or face-detection confidence" in html
    assert 'id="export-all-presence-btn"' in html


def test_strict_csp_and_no_inline_scripts_styles_on_all_views(client):
    """All refreshed views maintain zero inline style attributes and valid CSP nonces."""
    paths = ("/classic", "/register", "/manage", "/history", "/analytics")
    for path in paths:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert 'style="' not in html, f"Found prohibited inline style in {path}"
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), f"Found un-nonced inline script in {path}"

