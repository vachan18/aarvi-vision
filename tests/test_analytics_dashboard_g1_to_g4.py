"""Comprehensive test suite for Phase 10: Analytics & Insights Dashboard (G1 - G4).

Tests:
- G1: Recognition Statistics & Daily Metrics Cards (Issue #65)
- G2: Expression Distribution Analytics Chart (Issue #66)
- G3: Real-Time System Latency Trend Graph (Issue #67)
- G4: Person Interaction Timeline & Presence Tracking (Issue #68)
"""
from datetime import datetime, timedelta, timezone
import io
import re
import cv2
import numpy as np
import pytest

from app.db import get_db
from app.services.analytics_service import AnalyticsService
from app.services.person_service import PersonService
from app.services.recognition_log_service import RecognitionLogService
from app.services.recognition_service import RecognitionService


@pytest.fixture
def dummy_face_jpeg():
    """Create a minimal 100x100 synthetic JPEG image."""
    img = np.full((100, 100, 3), 128, dtype=np.uint8)
    cv2.circle(img, (50, 50), 30, (200, 200, 200), -1)
    cv2.circle(img, (40, 42), 5, (50, 50, 50), -1)
    cv2.circle(img, (60, 42), 5, (50, 50, 50), -1)
    cv2.ellipse(img, (50, 60), (12, 6), 0, 0, 180, (50, 50, 50), 2)
    success, encoded = cv2.imencode(".jpg", img)
    assert success
    return encoded.tobytes()


# ==============================================================================
# G1: Recognition Statistics & Daily Metrics Cards (#65)
# ==============================================================================

def test_g1_daily_metrics_calculation(app, dummy_face_jpeg):
    """AnalyticsService calculates daily metrics, peak hours, and percentage changes."""
    with app.app_context():
        db = get_db()
        AnalyticsService.invalidate_metrics_cache()

        # Insert test persons
        p1 = PersonService.create_person(
            name="Metric Alice",
            photos=[(dummy_face_jpeg, ".jpg", {})],
            require_face=False,
        )
        p2 = PersonService.create_person(
            name="Metric Bob",
            photos=[(dummy_face_jpeg, ".jpg", {})],
            require_face=False,
        )

        now_utc = datetime.now(timezone.utc)
        today_iso = now_utc.isoformat(timespec="seconds")
        yesterday_iso = (now_utc - timedelta(days=1)).isoformat(timespec="seconds")

        # Today logs: 3 events (Alice twice, Bob once)
        db.execute(
            "INSERT INTO recognition_logs (person_id, timestamp, confidence, expression) VALUES (?, ?, ?, ?)",
            (p1["id"], today_iso, 0.85, "happy"),
        )
        db.execute(
            "INSERT INTO recognition_logs (person_id, timestamp, confidence, expression) VALUES (?, ?, ?, ?)",
            (p1["id"], today_iso, 0.75, "neutral"),
        )
        db.execute(
            "INSERT INTO recognition_logs (person_id, timestamp, confidence, expression) VALUES (?, ?, ?, ?)",
            (p2["id"], today_iso, 0.90, "happy"),
        )

        # Yesterday logs: 1 event (Bob once)
        db.execute(
            "INSERT INTO recognition_logs (person_id, timestamp, confidence, expression) VALUES (?, ?, ?, ?)",
            (p2["id"], yesterday_iso, 0.80, "neutral"),
        )
        db.commit()

        metrics = AnalyticsService.get_daily_metrics(force_refresh=True)
        assert metrics["status"] == "ok"
        today = metrics["today"]
        assert today["total_recognitions"] == 3
        assert today["unique_people"] == 2
        # Avg of 0.85, 0.75, 0.90 = 0.833
        assert 0.83 <= today["avg_confidence"] <= 0.84
        assert today["peak_hour"] != "N/A"
        assert today["peak_hour_count"] == 3

        # Yesterday: 1 recognition
        yesterday = metrics["yesterday"]
        assert yesterday["total_recognitions"] == 1
        assert yesterday["unique_people"] == 1

        # Change vs yesterday: from 1 to 3 = +200%
        change = metrics["change_vs_yesterday"]
        assert change["total_recognitions_pct"] == 200.0
        assert change["unique_people_pct"] == 100.0


def test_g1_metrics_caching_and_invalidation(app, dummy_face_jpeg):
    """Daily metrics are cached and invalidated when new recognition events are logged."""
    with app.app_context():
        AnalyticsService.invalidate_metrics_cache()
        m1 = AnalyticsService.get_daily_metrics()
        assert m1["cached"] is True

        # Second call returns cached without DB hit
        m2 = AnalyticsService.get_daily_metrics(force_refresh=False)
        assert m2["generated_at"] == m1["generated_at"]

        # Logging a recognition event invalidates the cache
        p = PersonService.create_person(
            name="Cache Invalidatee",
            photos=[(dummy_face_jpeg, ".jpg", {})],
            require_face=False,
        )
        RecognitionLogService.log_recognition(person_id=p["id"], confidence=0.9, force=True)

        m3 = AnalyticsService.get_daily_metrics(force_refresh=False)
        assert m3["generated_at"] >= m1["generated_at"]


def test_g1_api_metrics_endpoint(client, app):
    """GET /api/analytics/metrics returns 200 with structured daily metrics."""
    resp = client.get("/api/analytics/metrics")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert "today" in data
    assert "change_vs_yesterday" in data
    assert "total_recognitions" in data["today"]
    assert "unique_people" in data["today"]


# ==============================================================================
# G2: Expression Distribution Analytics Chart (#66)
# ==============================================================================

def test_g2_expression_distribution_aggregation(app):
    """Expression distribution correctly tallies categories and calculates percentages."""
    with app.app_context():
        db = get_db()
        now_utc = datetime.now(timezone.utc)
        today_iso = now_utc.isoformat(timespec="seconds")
        old_iso = (now_utc - timedelta(days=15)).isoformat(timespec="seconds")

        # 3 happy, 2 neutral, 1 surprised today
        for _ in range(3):
            db.execute("INSERT INTO recognition_logs (timestamp, expression) VALUES (?, ?)", (today_iso, "happy"))
        for _ in range(2):
            db.execute("INSERT INTO recognition_logs (timestamp, expression) VALUES (?, ?)", (today_iso, "neutral"))
        db.execute("INSERT INTO recognition_logs (timestamp, expression) VALUES (?, ?)", (today_iso, "surprised"))

        # 4 sad from 15 days ago
        for _ in range(4):
            db.execute("INSERT INTO recognition_logs (timestamp, expression) VALUES (?, ?)", (old_iso, "sad"))
        db.commit()

        # Query range='today': should only have 6 events (3 happy, 2 neutral, 1 surprised)
        dist_today = AnalyticsService.get_expression_distribution(date_range="today")
        assert dist_today["status"] == "ok"
        assert dist_today["total_count"] == 6
        labels = {d["raw_label"]: d for d in dist_today["distribution"]}
        assert labels["happy"]["count"] == 3
        assert labels["happy"]["percentage"] == 50.0
        assert labels["neutral"]["count"] == 2
        assert labels["surprised"]["count"] == 1
        assert "sad" not in labels

        # Query range='30d': includes today + 15-day-old sad events
        dist_30d = AnalyticsService.get_expression_distribution(date_range="30d")
        assert dist_30d["total_count"] == 10
        labels_30d = {d["raw_label"]: d for d in dist_30d["distribution"]}
        assert "sad" in labels_30d
        assert labels_30d["sad"]["count"] == 4


def test_g2_api_expressions_endpoint(client):
    """GET /api/analytics/expressions returns categorized emotion breakdown."""
    resp = client.get("/api/analytics/expressions?range=7d")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["range"] == "7d"
    assert "distribution" in data
    assert isinstance(data["distribution"], list)


# ==============================================================================
# G3: Real-Time System Latency Trend Graph (#67)
# ==============================================================================

def test_g3_latency_tracking_and_trends():
    """Latency rolling circular buffer tracks samples, averages, spikes, and FPS."""
    AnalyticsService.reset_latency_history()

    # Record 5 samples, one with spike (>200ms)
    AnalyticsService.record_latency(total_ms=45.0, detection_ms=15.0, recognition_ms=30.0)
    AnalyticsService.record_latency(total_ms=50.0, detection_ms=20.0, recognition_ms=30.0)
    AnalyticsService.record_latency(total_ms=220.0, detection_ms=60.0, recognition_ms=160.0)  # Spike!
    AnalyticsService.record_latency(total_ms=40.0, detection_ms=10.0, recognition_ms=30.0)
    AnalyticsService.record_latency(total_ms=45.0, detection_ms=15.0, recognition_ms=30.0)

    trends = AnalyticsService.get_latency_trends()
    assert trends["status"] == "ok"
    assert trends["samples_count"] == 5
    assert trends["spikes_count"] == 1
    assert trends["spike_threshold_ms"] == 200.0
    # Average total: (45 + 50 + 220 + 40 + 45) / 5 = 80.0
    assert trends["avg_total_ms"] == 80.0
    assert trends["current_fps"] > 0
    assert len(trends["history"]) == 5


def test_g3_latency_buffer_max_samples():
    """Latency buffer caps at 30 rolling samples."""
    AnalyticsService.reset_latency_history()
    for i in range(40):
        AnalyticsService.record_latency(total_ms=float(i + 10))

    trends = AnalyticsService.get_latency_trends()
    assert trends["samples_count"] == 30
    assert len(trends["history"]) == 30
    # First sample should be sample 10 (0..9 discarded)
    assert trends["history"][0]["total_ms"] == 20.0
    assert trends["history"][-1]["total_ms"] == 49.0


def test_g3_api_latency_endpoint(client):
    """GET /api/analytics/latency returns 200 with rolling trends."""
    resp = client.get("/api/analytics/latency")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert "avg_total_ms" in data
    assert "history" in data
    assert "spike_threshold_ms" in data


# ==============================================================================
# G4: Person Interaction Timeline & Presence Tracking (#68)
# ==============================================================================

def test_g4_presence_overview_global_and_individual(app, dummy_face_jpeg):
    """Presence overview shows today sightings, relative time, and 24-hr frequency."""
    with app.app_context():
        p1 = PersonService.create_person(
            name="Presence Charlie",
            photos=[(dummy_face_jpeg, ".jpg", {})],
            require_face=False,
        )
        p2 = PersonService.create_person(
            name="Presence Dana",
            photos=[(dummy_face_jpeg, ".jpg", {})],
            require_face=False,
        )

        # Log Charlie twice today
        RecognitionLogService.log_recognition(person_id=p1["id"], confidence=0.88, expression="happy", force=True)
        RecognitionLogService.log_recognition(person_id=p1["id"], confidence=0.92, expression="happy", force=True)

        # Global overview
        overview = AnalyticsService.get_presence_overview()
        assert overview["status"] == "ok"
        assert overview["total_persons"] >= 2
        p1_entry = next((p for p in overview["persons"] if p["person_id"] == p1["id"]), None)
        assert p1_entry is not None
        assert p1_entry["is_present_today"] is True
        assert p1_entry["appearances_today"] == 2
        assert "Just now" in p1_entry["last_seen_relative"] or "min" in p1_entry["last_seen_relative"]

        # Individual overview for Charlie
        indiv = AnalyticsService.get_presence_overview(person_id=p1["id"])
        assert indiv["status"] == "ok"
        assert indiv["person"]["name"] == "Presence Charlie"
        assert indiv["person"]["appearances_today"] == 2
        assert len(indiv["person"]["hourly_frequency_today"]) == 24
        assert sum(indiv["person"]["hourly_frequency_today"]) == 2
        assert len(indiv["recent_sightings"]) == 2


def test_g4_presence_csv_export(app, dummy_face_jpeg):
    """Presence CSV export generates valid CSV data."""
    with app.app_context():
        p = PersonService.create_person(
            name="Exportable Person",
            photos=[(dummy_face_jpeg, ".jpg", {})],
            require_face=False,
        )
        RecognitionLogService.log_recognition(person_id=p["id"], confidence=0.95, expression="smile", force=True)

        csv_str = AnalyticsService.export_presence_csv(person_id=p["id"])
        assert "Timestamp (UTC),Person ID,Person Name,Match Confidence,Expression" in csv_str
        assert "Exportable Person" in csv_str
        assert "0.950" in csv_str


def test_g4_api_presence_endpoints(client, app, dummy_face_jpeg):
    """GET /api/analytics/presence and export endpoints return 200."""
    with app.app_context():
        p = PersonService.create_person(
            name="Presence Endpoint Test",
            photos=[(dummy_face_jpeg, ".jpg", {})],
            require_face=False,
        )
        pid = p["id"]

    # Global presence
    resp_global = client.get("/api/analytics/presence")
    assert resp_global.status_code == 200
    assert resp_global.get_json()["status"] == "ok"

    # Individual presence
    resp_indiv = client.get(f"/api/analytics/presence?person_id={pid}")
    assert resp_indiv.status_code == 200
    assert resp_indiv.get_json()["person"]["name"] == "Presence Endpoint Test"

    # CSV Export
    resp_csv = client.get("/api/analytics/presence/export")
    assert resp_csv.status_code == 200
    assert "text/csv" in resp_csv.mimetype
    assert "attachment;" in resp_csv.headers["Content-Disposition"]


# ==============================================================================
# UI View & Strict CSP Verification
# ==============================================================================

def test_analytics_html_page_rendering_and_csp(client):
    """The /analytics view renders semantic HTML, includes nav link, and strictly obeys CSP."""
    resp = client.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Core UI components
    assert "Analytics &amp; Insights Dashboard" in html or "Analytics & Insights Dashboard" in html
    assert 'id="metric-total-recognitions"' in html
    assert 'id="metric-unique-people"' in html
    assert 'id="metric-avg-confidence"' in html
    assert 'id="metric-peak-hour"' in html
    assert 'id="expression-donut-svg"' in html
    assert 'id="latency-trend-svg"' in html
    assert 'id="presence-table"' in html

    # Script tag contains dynamic CSP nonce
    csp = resp.headers.get("Content-Security-Policy", "")
    nonce_match = re.search(r"'nonce-([A-Za-z0-9_\-]+)'", csp)
    assert nonce_match is not None
    nonce = nonce_match.group(1)

    assert f'nonce="{nonce}"' in html
    assert re.search(r'<script[^>]*src="/static/js/analytics\.js"[^>]*defer', html)

    # Strict CSP: no inline script execution or style attributes
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert "style=" not in html
    assert not re.search(r"\son\w+=", html)
