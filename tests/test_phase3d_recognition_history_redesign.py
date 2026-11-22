"""Phase 03D — Recognition History Redesign Tests.

Validates:
1. Complete page composition, Nordic Clean Health-Tech design tokens, and semantic layout:
   - Header, lead, badges, action triggers (Export CSV, Clear History)
   - Telemetry metric cards (Total Recognitions, Recognized Matches, Unknown Faces, Unique Persons)
   - Filter toolbar (Search, Identity filter, Expression filter, Date range, Quick date presets, Reset)
   - History table & feed (Responsive table, headers, neutral expression disclaimer)
   - Empty states and pagination controls
   - Clear history confirmation modal
2. Strict Content Security Policy (CSP) compliance:
   - Zero inline styles (style=)
   - Zero inline event handlers (onclick=, etc.)
   - Nonced script tag with defer
   - No unsafe eval or document.write in history.js
3. End-to-end data workflows, filtering, export, and history-management actions:
   - Event creation, listing with filters, stats verification, CSV export, and deletion
"""
import re
from pathlib import Path
import pytest

from app.services.person_service import PersonService
from app.services.recognition_log_service import RecognitionLogService

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


@pytest.fixture(autouse=True)
def clean_history(app):
    """Ensure clean history before and after each test."""
    with app.app_context():
        RecognitionLogService.clear_logs()
        RecognitionLogService.reset_debounce_tracker()
    yield
    with app.app_context():
        RecognitionLogService.clear_logs()
        RecognitionLogService.reset_debounce_tracker()


def test_phase3d_history_page_composition_elements(client):
    """Verify all required Phase 03D semantic elements and design system components exist."""
    resp = client.get("/history")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # 1. Header & Lead
    assert "Recognition History" in html
    assert 'id="page-title"' in html
    assert "Biometric Activity Log" in html
    assert "Phase 7 Archive" in html
    assert 'id="export-csv-btn"' in html
    assert 'id="export-btn-label"' in html
    assert 'id="clear-logs-btn"' in html

    # 2. Summary Metric Cards
    assert 'id="stat-total-logs"' in html
    assert 'id="stat-recognized-count"' in html
    assert 'id="stat-unknown-count"' in html
    assert 'id="stat-unique-persons"' in html
    assert "Total Recognitions" in html
    assert "Recognized Matches" in html
    assert "Unknown Faces" in html
    assert "Unique Persons" in html

    # 3. Filter Controls
    assert 'id="history-search"' in html
    assert 'id="person-filter"' in html
    assert 'id="expression-filter"' in html
    assert 'id="start-date"' in html
    assert 'id="end-date"' in html
    assert 'data-quick-date="today"' in html
    assert 'data-quick-date="week"' in html
    assert 'data-quick-date="all"' in html
    assert 'id="reset-filters-btn"' in html

    # 4. History Table & Feedback
    assert 'id="history-table"' in html
    assert 'id="history-table-body"' in html
    assert "Observed Expression Estimate" in html
    assert "Observed expressions are probabilistic visual estimates based on surface facial features" in html
    assert 'id="expression-disclaimer"' in html
    assert 'id="history-loading"' in html
    assert 'id="history-empty-state"' in html
    assert 'id="empty-state-title"' in html
    assert 'id="empty-state-desc"' in html
    assert 'id="empty-state-action-btn"' in html
    assert 'id="history-pagination"' in html
    assert 'id="page-info"' in html
    assert 'id="prev-page-btn"' in html
    assert 'id="next-page-btn"' in html

    # 5. Clear History Modal
    assert 'id="clear-modal"' in html
    assert 'id="clear-modal-title"' in html
    assert 'id="confirm-clear-btn"' in html
    assert 'data-close-modal' in html


def test_phase3d_history_strict_csp_compliance(client):
    """Verify strict CSP compliance on /history: zero inline styles, no inline scripts, no inline event handlers."""
    resp = client.get("/history")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # No inline style attributes
    assert "style=" not in html, "Found prohibited inline style= attribute in /history"

    # No inline script elements without src
    inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)", html)
    assert len(inline_scripts) == 0, f"Found un-nonced inline script: {inline_scripts}"

    # Verify history.js script tag has defer and src
    assert re.search(r'<script[^>]*src="/static/js/history\.js"[^>]*defer', html)

    # No inline event handlers (e.g. onclick=, onchange=)
    assert not re.search(r"\son\w+=", html), "Found prohibited inline event handler in /history"

    # Verify history.js file safety
    js_path = STATIC / "js" / "history.js"
    assert js_path.exists()
    js_code = js_path.read_text(encoding="utf-8")
    assert "eval(" not in js_code, "Found prohibited eval in history.js"
    assert "document.write" not in js_code, "Found prohibited document.write in history.js"


def test_phase3d_history_data_and_management_workflows(client, app, sample_face_bytes):
    """Test full cycle: Logging event -> Query list -> Filter by identity/expression -> Stats -> CSV export -> Delete -> Clear."""
    # 1. Create a person
    with app.app_context():
        person = PersonService.create_person(
            name="Ada Lovelace",
            image_bytes=sample_face_bytes,
            extension=".jpg",
            is_guest=False,
        )
        ada_id = person["id"]

        # Log recognized event for Ada
        log1 = RecognitionLogService.log_recognition(
            person_id=ada_id,
            confidence=0.92,
            expression="happy",
            force=True,
        )
        assert log1 is not None
        log1_id = log1["id"]

        # Log unknown face detection
        log2 = RecognitionLogService.log_recognition(
            person_id=None,
            confidence=0.45,
            expression="neutral",
            force=True,
        )
        assert log2 is not None
        log2_id = log2["id"]

    # 2. Test /api/history list
    list_resp = client.get("/api/history")
    assert list_resp.status_code == 200
    data = list_resp.get_json()
    assert data["status"] == "ok"
    assert data["total"] == 2
    logs = data["logs"]
    assert any(entry["id"] == log1_id and entry["person_name"] == "Ada Lovelace" for entry in logs)
    assert any(entry["id"] == log2_id and entry["status"] == "unknown" for entry in logs)

    # 3. Test filtering by recognized only (person_id=-2)
    rec_resp = client.get("/api/history?person_id=-2")
    assert rec_resp.status_code == 200
    rec_data = rec_resp.get_json()
    assert rec_data["total"] == 1
    assert rec_data["logs"][0]["id"] == log1_id

    # 4. Test filtering by unknown only (person_id=-1)
    unk_resp = client.get("/api/history?person_id=-1")
    assert unk_resp.status_code == 200
    unk_data = unk_resp.get_json()
    assert unk_data["total"] == 1
    assert unk_data["logs"][0]["id"] == log2_id

    # 5. Test filtering by expression
    expr_resp = client.get("/api/history?expression=happy")
    assert expr_resp.status_code == 200
    expr_data = expr_resp.get_json()
    assert expr_data["total"] == 1
    assert expr_data["logs"][0]["expression"] == "happy"

    # 6. Test /api/history/stats
    stats_resp = client.get("/api/history/stats")
    assert stats_resp.status_code == 200
    stats = stats_resp.get_json()["stats"]
    assert stats["total_logs"] == 2
    assert stats["recognized_count"] == 1
    assert stats["unknown_count"] == 1
    assert stats["unique_persons"] == 1

    # 7. Test /api/history/export CSV
    export_resp = client.get("/api/history/export")
    assert export_resp.status_code == 200
    assert export_resp.mimetype == "text/csv"
    csv_text = export_resp.get_data(as_text=True)
    assert "Log ID,Timestamp (UTC),Person ID,Person Name,Status,Confidence / Similarity,Visible Expression" in csv_text
    assert "Ada Lovelace" in csv_text

    # 8. Test deleting single log record
    del_resp = client.delete(f"/api/history/{log1_id}")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["status"] == "ok"

    # Verify log1 is gone
    get_del = client.get(f"/api/history/{log1_id}")
    assert get_del.status_code == 404

    # 9. Test clearing all remaining history
    clear_resp = client.delete("/api/history")
    assert clear_resp.status_code == 200
    assert clear_resp.get_json()["status"] == "ok"

    # Verify history is empty
    empty_resp = client.get("/api/history")
    assert empty_resp.get_json()["total"] == 0
