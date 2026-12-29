"""Tests for [C1] Recognition History & Activity Log (#26).

Covers:
- SQLite recognition_logs table schema, foreign key ON DELETE SET NULL, and indexing
- RecognitionLogService thumbnail generation, debounce window enforcement, and filtering
- CSV export generation and header formatting
- REST API endpoints (/api/history, /api/history/export, /api/history/stats, DELETE endpoints)
- Automatic activity logging during /api/recognize
- /history page rendering, controls, and strict CSP compliance
"""
import re
from pathlib import Path
import numpy as np
import pytest

from app.db import get_db
from app.services.recognition_log_service import RecognitionLogService

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


@pytest.fixture(autouse=True)
def reset_debounce():
    """Reset the in-memory debounce tracker before each test."""
    RecognitionLogService.reset_debounce_tracker()
    yield
    RecognitionLogService.reset_debounce_tracker()


def test_recognition_logs_table_created(app):
    """Verify that recognition_logs table exists with expected schema and indices."""
    with app.app_context():
        db = get_db()
        tables = {
            row["name"]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "recognition_logs" in tables

        # Verify columns
        cols = {
            row["name"]: row["type"].upper()
            for row in db.execute("PRAGMA table_info(recognition_logs)").fetchall()
        }
        assert "id" in cols
        assert "person_id" in cols
        assert "timestamp" in cols
        assert "confidence" in cols
        assert "expression" in cols
        assert "thumbnail_enc" in cols
        assert "thumbnail" not in cols  # plaintext column removed ([H7] #81)

        # Verify index exists
        indices = {
            row["name"]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        assert "idx_recognition_logs_timestamp" in indices
        assert "idx_recognition_logs_person_id" in indices


def test_foreign_key_set_null_on_person_deletion(app):
    """When a registered person is deleted, associated recognition logs must retain records with person_id=NULL."""
    with app.app_context():
        db = get_db()
        cursor = db.execute(
            "INSERT INTO persons (name, created_at, updated_at) VALUES (?, ?, ?)",
            ("Audit Candidate", "2026-10-29T12:00:00Z", "2026-10-29T12:00:00Z"),
        )
        person_id = cursor.lastrowid
        db.commit()

        log_entry = RecognitionLogService.log_recognition(
            person_id=person_id,
            confidence=0.88,
            expression="happy",
            force=True,
        )
        assert log_entry is not None
        log_id = log_entry["id"]

        # Delete the person
        db.execute("DELETE FROM persons WHERE id = ?", (person_id,))
        db.commit()

        # The log entry must still exist, with person_id set to NULL
        retrieved = RecognitionLogService.get_log(log_id)
        assert retrieved is not None
        assert retrieved["person_id"] is None
        assert retrieved["person_name"] == "Unknown Person"
        assert retrieved["status"] == "unknown"


def test_thumbnail_generation():
    """Verify thumbnail generation produces small JPEG bytes."""
    img = np.zeros((200, 200, 3), dtype=np.uint8)
    img[50:150, 50:150] = [0, 255, 0]  # green box

    thumb = RecognitionLogService.encode_thumbnail(img, box=[50, 50, 100, 100], max_dim=80)
    assert thumb is not None
    assert thumb.startswith(b"\xff\xd8\xff")


def test_debounce_mechanism(app):
    """Recognition events for the same individual must be debounced within the window."""
    with app.app_context():
        db = get_db()
        cursor = db.execute(
            "INSERT INTO persons (name, created_at, updated_at) VALUES (?, ?, ?)",
            ("Debounce Test", "2026-10-29T12:00:00Z", "2026-10-29T12:00:00Z"),
        )
        person_id = cursor.lastrowid
        db.commit()

        # First log should succeed
        log1 = RecognitionLogService.log_recognition(
            person_id=person_id,
            confidence=0.75,
            expression="neutral",
            force=False,
        )
        assert log1 is not None

        # Immediate second log for the same person must be skipped by debounce
        log2 = RecognitionLogService.log_recognition(
            person_id=person_id,
            confidence=0.76,
            expression="neutral",
            force=False,
        )
        assert log2 is None

        # Forced logging bypasses debounce
        log3 = RecognitionLogService.log_recognition(
            person_id=person_id,
            confidence=0.77,
            expression="neutral",
            force=True,
        )
        assert log3 is not None


def test_filtering_and_querying(app):
    """Verify listing logs with search, person filter, and date filters."""
    with app.app_context():
        db = get_db()
        cursor = db.execute(
            "INSERT INTO persons (name, created_at, updated_at) VALUES (?, ?, ?)",
            ("Samantha Ray", "2026-10-29T10:00:00Z", "2026-10-29T10:00:00Z"),
        )
        samantha_id = cursor.lastrowid
        db.commit()

        RecognitionLogService.clear_logs()

        # Log recognized person
        RecognitionLogService.log_recognition(
            person_id=samantha_id,
            confidence=0.92,
            expression="happy",
            force=True,
        )

        # Log unknown person
        RecognitionLogService.log_recognition(
            person_id=None,
            confidence=0.32,
            expression="surprised",
            force=True,
        )

        # List all
        all_logs = RecognitionLogService.list_logs()
        assert all_logs["total"] == 2

        # Search by name
        search_res = RecognitionLogService.list_logs(query="Samantha")
        assert search_res["total"] == 1
        assert search_res["logs"][0]["person_name"] == "Samantha Ray"

        # Search by expression
        expr_res = RecognitionLogService.list_logs(query="surprised")
        assert expr_res["total"] == 1
        assert expr_res["logs"][0]["person_name"] == "Unknown Person"

        # Filter by recognized person_id
        pers_res = RecognitionLogService.list_logs(person_id=samantha_id)
        assert pers_res["total"] == 1

        # Filter by unknown (-1)
        unk_res = RecognitionLogService.list_logs(person_id=-1)
        assert unk_res["total"] == 1


def test_csv_export(app):
    """Verify CSV export contains correct headers and rows."""
    with app.app_context():
        RecognitionLogService.clear_logs()
        RecognitionLogService.log_recognition(
            person_id=None,
            confidence=0.45,
            expression="neutral",
            force=True,
        )

        csv_content = RecognitionLogService.export_csv()
        assert "Log ID,Timestamp (UTC),Person ID,Person Name,Status,Confidence / Similarity,Visible Expression" in csv_content
        assert "Unknown Person" in csv_content
        assert "neutral" in csv_content


def test_api_history_endpoints(client, app):
    """Verify REST API endpoints for history listing, stats, export, and deletion."""
    with app.app_context():
        RecognitionLogService.clear_logs()
        entry = RecognitionLogService.log_recognition(
            person_id=None,
            confidence=0.55,
            expression="happy",
            force=True,
        )
        log_id = entry["id"]

    # 1. GET /api/history
    resp = client.get("/api/history")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["total"] >= 1
    assert any(entry["id"] == log_id for entry in data["logs"])

    # 2. GET /api/history/stats
    resp_stats = client.get("/api/history/stats")
    assert resp_stats.status_code == 200
    stats_data = resp_stats.get_json()["stats"]
    assert "total_logs" in stats_data
    assert "recognized_count" in stats_data
    assert "unknown_count" in stats_data

    # 3. GET /api/history/export
    resp_csv = client.get("/api/history/export")
    assert resp_csv.status_code == 200
    assert "text/csv" in resp_csv.mimetype
    # One charset parameter, not "charset=utf-8; charset=utf-8".
    assert resp_csv.headers["Content-Type"] == "text/csv; charset=utf-8"
    assert "attachment; filename=" in resp_csv.headers["Content-Disposition"]

    # 4. GET /api/history/<id>
    resp_item = client.get(f"/api/history/{log_id}")
    assert resp_item.status_code == 200
    assert resp_item.get_json()["log"]["id"] == log_id

    # 5. DELETE /api/history/<id>
    resp_del = client.delete(f"/api/history/{log_id}")
    assert resp_del.status_code == 200
    assert resp_del.get_json()["status"] == "ok"

    # Confirm 404 after deletion
    resp_after = client.get(f"/api/history/{log_id}")
    assert resp_after.status_code == 404

    # 6. DELETE /api/history (Clear all)
    with app.app_context():
        RecognitionLogService.log_recognition(person_id=None, confidence=0.5, force=True)
    resp_clear = client.delete("/api/history")
    assert resp_clear.status_code == 200
    assert resp_clear.get_json()["status"] == "ok"


def test_history_html_page_rendering_and_csp(client):
    """Verify /history page renders semantic layout and strictly respects CSP."""
    resp = client.get("/history")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Required markup elements
    assert "Recognition History" in html
    assert 'id="history-table"' in html
    assert 'id="history-search"' in html
    assert 'id="export-csv-btn"' in html
    assert 'id="clear-logs-btn"' in html
    assert 'id="clear-modal"' in html
    assert re.search(r'<script[^>]*src="/static/js/history\.js"[^>]*defer', html)

    # Strict CSP: no inline script execution or style attributes
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert "style=" not in html
    assert not re.search(r"\son\w+=", html)


def test_history_js_features_and_security():
    """Verify history.js has required event listeners and no dangerous APIs."""
    js_path = STATIC / "js" / "history.js"
    assert js_path.exists()
    code = js_path.read_text(encoding="utf-8")

    # Strict CSP invariants
    assert "eval(" not in code
    assert "document.write" not in code

    # Expected logic
    assert "fetch('/api/history" in code or 'fetch("/api/history' in code
    assert "createElement" in code
    assert "formatTimestamp" in code
    assert "updateExportLink" in code


def test_auto_logging_on_recognize_api(client, app, sample_face_bytes, verified_liveness):
    """Calling /api/recognize with a face must automatically create a debounced recognition log."""
    import base64

    app.config["HISTORY_THUMBNAILS"] = "all"  # the face is unknown; keep its thumbnail
    with app.app_context():
        RecognitionLogService.clear_logs()

    b64_img = f"data:image/jpeg;base64,{base64.b64encode(sample_face_bytes).decode('utf-8')}"
    resp = client.post(
        "/api/recognize",
        json={"image": b64_img, "stream_id": "history-stream-01"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["faces_count"] >= 1

    with app.app_context():
        logs_res = RecognitionLogService.list_logs()
        assert logs_res["total"] >= 1
        first_log = logs_res["logs"][0]
        assert first_log["thumbnail_url"] == f"/api/history/{first_log['id']}/thumbnail"
        assert "thumbnail" not in first_log
        assert first_log["expression"] is not None
