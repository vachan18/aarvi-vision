"""Phase 03E — Analytics Redesign Tests.

Validates:
1. Complete page composition, Nordic Clean Health-Tech design tokens, and semantic layout:
   - Header, lead, badges ("Operational Intelligence", "Phase 7 Active"), action triggers (Refresh, Export Presence)
   - Overview metrics cards (Total Recognitions, Unique People, Avg Confidence, Peak Activity Hour)
   - Data visualisations (Observed Expression Distribution donut, System Latency Trends sparkline, Person Interaction Timeline)
   - Filter controls (Date ranges, Person dropdown, Name filter)
   - Strict adherence to neutral facial expression terminology
2. Strict Content Security Policy (CSP) compliance:
   - Zero inline styles (style=)
   - Zero inline event handlers (onclick=, etc.)
   - Nonced script tag with defer
   - No unsafe eval or document.write in analytics.js
3. End-to-end analytics API workflows and mathematical calculation integrity:
   - Daily summary calculation, expression aggregation, latency sampling, and presence tracking
"""
import re
from datetime import datetime, timezone
from pathlib import Path
import pytest

from app.db import get_db
from app.services.analytics_service import AnalyticsService
from app.services.person_service import PersonService
from app.services.recognition_log_service import RecognitionLogService

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


@pytest.fixture(autouse=True)
def clean_analytics_state(app):
    """Ensure clean recognition log and latency history state before and after each test."""
    with app.app_context():
        RecognitionLogService.clear_logs()
        RecognitionLogService.reset_debounce_tracker()
        AnalyticsService.invalidate_metrics_cache()
        AnalyticsService.reset_latency_history()
    yield
    with app.app_context():
        RecognitionLogService.clear_logs()
        RecognitionLogService.reset_debounce_tracker()
        AnalyticsService.invalidate_metrics_cache()
        AnalyticsService.reset_latency_history()


def test_phase3e_analytics_page_composition_elements(client):
    """Verify all required Phase 03E semantic elements and design system components exist."""
    resp = client.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # 1. Header & Lead
    assert "Analytics &amp; Insights Dashboard" in html or "Analytics & Insights Dashboard" in html
    assert 'id="page-title"' in html
    assert "Operational Intelligence" in html
    assert "Phase 7 Active" in html
    assert "facial-expression estimates" in html
    assert 'id="refresh-analytics-btn"' in html
    assert 'id="export-all-presence-btn"' in html

    # 2. Overview Metrics Cards
    assert 'id="card-total-recognitions"' in html
    assert 'id="metric-total-recognitions"' in html
    assert 'id="metric-total-change"' in html
    assert "Total facial scans processed today" in html

    assert 'id="card-unique-people"' in html
    assert 'id="metric-unique-people"' in html
    assert 'id="metric-unique-change"' in html
    assert "Distinct individuals recognized in front of camera" in html

    assert 'id="card-avg-confidence"' in html
    assert 'id="metric-avg-confidence"' in html
    assert 'id="metric-confidence-change"' in html
    assert "Mean SFace cosine certainty across identified faces" in html

    assert 'id="card-peak-hour"' in html
    assert 'id="metric-peak-hour"' in html
    assert 'id="metric-peak-count"' in html
    assert "Time interval with highest concentration of sightings" in html

    # 3. Data Visualisations & Neutral Terminology
    assert "Observed Expression Distribution" in html
    assert "Observed Facial Expression Breakdown" in html
    assert 'id="expression-donut-svg"' in html
    assert 'id="donut-segments"' in html
    assert 'id="expression-donut-total"' in html
    assert 'id="expression-breakdown-list"' in html
    assert 'data-range="today"' in html
    assert 'data-range="7d"' in html
    assert 'data-range="30d"' in html
    assert 'data-range="all"' in html
    assert "Observed expressions are probabilistic visual estimates based on surface facial features" in html
    assert 'id="analytics-expression-disclaimer"' in html

    # 4. Latency Trends Graph
    assert "System Latency Trends" in html
    assert 'id="realtime-fps-badge"' in html
    assert 'id="latency-avg-badge"' in html
    assert 'id="latency-trend-svg"' in html
    assert 'id="latency-detect-path"' in html
    assert 'id="latency-total-path"' in html
    assert 'id="latency-data-points"' in html
    assert 'id="stat-avg-detection"' in html
    assert 'id="stat-avg-recognition"' in html
    assert 'id="stat-latency-spikes"' in html

    # 5. Presence & Interaction Timeline
    assert "Person Interaction Timeline &amp; Presence" in html or "Person Interaction Timeline & Presence" in html
    assert 'id="presence-person-select"' in html
    assert 'id="presence-search-input"' in html
    assert 'id="presence-person-detail-banner"' in html
    assert 'id="presence-table"' in html
    assert 'id="presence-table-body"' in html
    assert 'id="presence-empty-state"' in html


def test_phase3e_analytics_strict_csp_compliance(client):
    """Verify strict CSP compliance on /analytics: zero inline styles, no inline scripts, no inline event handlers."""
    resp = client.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # No inline style attributes
    assert "style=" not in html, "Found prohibited inline style= attribute in /analytics"

    # No inline script elements without src
    inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)", html)
    assert len(inline_scripts) == 0, f"Found un-nonced inline script: {inline_scripts}"

    # Verify analytics.js script tag has defer and src
    assert re.search(r'<script[^>]*src="/static/js/analytics\.js"[^>]*defer', html)

    # No inline event handlers (e.g. onclick=, onchange=)
    assert not re.search(r"\son\w+=", html), "Found prohibited inline event handler in /analytics"

    # Verify analytics.js file safety
    js_path = STATIC / "js" / "analytics.js"
    assert js_path.exists()
    js_code = js_path.read_text(encoding="utf-8")
    assert "eval(" not in js_code, "Found prohibited eval in analytics.js"
    assert "document.write" not in js_code, "Found prohibited document.write in analytics.js"


def test_phase3e_analytics_api_and_data_workflows(client, app, sample_face_bytes):
    """Test full cycle: Logging events -> Daily metrics API -> Expression distribution -> Latency tracking -> Presence tracking -> CSV Export."""
    # 1. Enroll test individuals
    with app.app_context():
        p1 = PersonService.create_person(
            name="Grace Hopper",
            image_bytes=sample_face_bytes,
            extension=".jpg",
            is_guest=False,
        )
        p1_id = p1["id"]

        now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")

        # Log recognized sightings for Grace Hopper
        RecognitionLogService.log_recognition(person_id=p1_id, confidence=0.94, expression="happy", force=True)
        RecognitionLogService.log_recognition(person_id=p1_id, confidence=0.88, expression="neutral", force=True)

        # Log unknown sightings
        RecognitionLogService.log_recognition(person_id=None, confidence=0.42, expression="neutral", force=True)

        # Record latency samples
        AnalyticsService.record_latency(total_ms=45.2, detection_ms=18.1, recognition_ms=27.1)
        AnalyticsService.record_latency(total_ms=52.0, detection_ms=19.5, recognition_ms=32.5)

    # 2. Test /api/analytics/metrics
    metrics_resp = client.get("/api/analytics/metrics?refresh=true")
    assert metrics_resp.status_code == 200
    m_data = metrics_resp.get_json()
    assert m_data["status"] == "ok"
    assert m_data["today"]["total_recognitions"] == 3
    assert m_data["today"]["unique_people"] == 1
    assert m_data["today"]["avg_confidence_pct"] > 0

    # 3. Test /api/analytics/expressions
    expr_resp = client.get("/api/analytics/expressions?range=today")
    assert expr_resp.status_code == 200
    e_data = expr_resp.get_json()
    assert e_data["status"] == "ok"
    assert e_data["total_count"] == 3
    dist = {d["raw_label"]: d for d in e_data["distribution"]}
    assert "neutral" in dist
    assert "happy" in dist
    assert dist["neutral"]["count"] == 2
    assert dist["happy"]["count"] == 1

    # 4. Test /api/analytics/latency
    lat_resp = client.get("/api/analytics/latency")
    assert lat_resp.status_code == 200
    l_data = lat_resp.get_json()
    assert l_data["status"] == "ok"
    assert len(l_data["history"]) >= 2
    assert l_data["avg_total_ms"] > 0

    # 5. Test /api/analytics/presence (Global overview)
    pres_resp = client.get("/api/analytics/presence")
    assert pres_resp.status_code == 200
    p_data = pres_resp.get_json()
    assert p_data["status"] == "ok"
    p_entry = next((p for p in p_data["persons"] if p["person_id"] == p1_id), None)
    assert p_entry is not None
    assert p_entry["is_present_today"] is True
    assert p_entry["appearances_today"] == 2

    # 6. Test /api/analytics/presence (Individual overview)
    indiv_resp = client.get(f"/api/analytics/presence?person_id={p1_id}")
    assert indiv_resp.status_code == 200
    indiv_data = indiv_resp.get_json()
    assert indiv_data["person"]["name"] == "Grace Hopper"
    assert len(indiv_data["recent_sightings"]) == 2

    # 7. Test /api/analytics/presence/export (CSV export)
    csv_resp = client.get("/api/analytics/presence/export")
    assert csv_resp.status_code == 200
    assert csv_resp.mimetype == "text/csv"
    csv_content = csv_resp.get_data(as_text=True)
    assert "Timestamp (UTC),Person ID,Person Name,Match Confidence,Expression" in csv_content
    assert "Grace Hopper" in csv_content
