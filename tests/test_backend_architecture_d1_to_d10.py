"""Comprehensive test suite for Phase 8: Backend & Architecture Improvements (D1 - D10).

Covers Issues:
- [D1] #42: WebSocket Real-Time Video Streaming Pipeline
- [D2] #43: Server-Sent Events (SSE) for System Status Updates
- [D3] #44: API Rate Limiting & DoS Protection
- [D4] #45: Backend Request Queuing & Backpressure Throttling
- [D5] #46: Automated Database Migration System
- [D6] #47: Model Embedding Versioning & Automatic Re-indexing
- [D7] #48: Optional API Key Authentication for Remote Deployments
- [D8] #49: Configurable Cross-Origin Resource Sharing (CORS)
- [D9] #50: Structured JSON Logging & Observability
- [D10] #51: Automated Performance Benchmarking Endpoint (/api/benchmark)
"""
import base64
import io
import json
import logging
import sqlite3
import time
import pytest
from flask import Flask

from app import create_app
from app.auth import is_authenticated
from app.config import Config, TestingConfig
from app.db import get_db
from app.logging_config import BiometricRedactionFilter, JSONLogFormatter
from app.services.benchmark_service import BenchmarkService
from app.services.event_bus import EventBus, get_event_bus
from app.services.face_recognizer import get_face_recognizer
from app.services.frame_queue import FrameQueueManager, get_frame_queue
from app.services.migration_service import MigrationService
from app.services.rate_limiter import SlidingWindowRateLimiter, get_rate_limiter
from app.services.websocket_service import (
    RecognitionWebSocketHandler,
    RecognitionWebSocketServer,
)


# ==============================================================================
# D5 (#46): Automated Database Migration System
# ==============================================================================

def test_d5_database_migrations_applied_on_init(app):
    with app.app_context():
        conn = get_db()
        current_version = MigrationService.get_current_version(conn)
        assert current_version >= 3

        history = MigrationService.get_migration_history(conn)
        assert len(history) >= 3
        version_names = [m["name"] for m in history]
        assert "initial_schema_baseline" in version_names
        assert "add_model_signature_to_embeddings" in version_names
        assert "add_model_signature_index" in version_names


def test_d5_migrations_api_endpoint(client):
    resp = client.get("/api/database/migrations")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["current_version"] >= 3
    assert isinstance(data["migrations"], list)


def test_d5_migration_idempotent_execution(app):
    with app.app_context():
        conn = get_db()
        # Running migrations again should be idempotent and return no newly applied migrations
        newly_applied = MigrationService.run_migrations(conn)
        assert newly_applied == []


# ==============================================================================
# D6 (#47): Model Embedding Versioning & Automatic Re-indexing
# ==============================================================================

def test_d6_model_signature_generated(app):
    with app.app_context():
        recognizer = get_face_recognizer()
        sig = recognizer.get_model_signature()
        assert sig
        assert "sface" in sig


def test_d6_model_signature_stored_in_embeddings(client, sample_face_bytes):
    resp = client.post(
        "/api/persons",
        data={
            "name": "Alan Turing",
            "consent": "yes",
            "image": (io.BytesIO(sample_face_bytes), "alan.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201

    with client.application.app_context():
        conn = get_db()
        row = conn.execute(
            "SELECT model_signature, model_name FROM face_embeddings ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        assert row["model_signature"] != ""
        assert row["model_name"] == "SFace"


def test_d6_reindex_embeddings_endpoint(client, sample_face_bytes):
    # Register person
    client.post(
        "/api/persons",
        data={
            "name": "Grace Hopper",
            "consent": "yes",
            "image": (io.BytesIO(sample_face_bytes), "grace.jpg"),
        },
        content_type="multipart/form-data",
    )

    # Set model_signature to an older legacy signature
    with client.application.app_context():
        conn = get_db()
        conn.execute("UPDATE face_embeddings SET model_signature = 'legacy-v1'")
        conn.commit()

        # Telemetry should now flag legacy embeddings
        from app.services.diagnostics_service import DiagnosticsService
        telem = DiagnosticsService.get_system_telemetry()
        rec_info = telem["models"]["face_recognizer"]
        assert rec_info["legacy_embeddings_count"] > 0
        assert rec_info["needs_reindexing"] is True

    # Call re-indexing endpoint
    resp = client.post("/api/diagnostics/reindex-embeddings")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["recomputed"] >= 1

    # Verify signature updated
    with client.application.app_context():
        telem_after = DiagnosticsService.get_system_telemetry()
        assert telem_after["models"]["face_recognizer"]["needs_reindexing"] is False


# ==============================================================================
# D9 (#50): Structured JSON Logging & Observability
# ==============================================================================

def test_d9_json_formatter_outputs_valid_json():
    formatter = JSONLogFormatter()
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Test message with correlation",
        args=(),
        exc_info=None,
    )
    record.correlation_id = "corr-1234"
    record.duration_ms = 45.2

    output = formatter.format(record)
    parsed = json.loads(output)
    assert parsed["level"] == "INFO"
    assert parsed["message"] == "Test message with correlation"
    assert parsed["correlation_id"] == "corr-1234"
    assert parsed["duration_ms"] == 45.2
    assert "timestamp" in parsed


def test_d9_biometric_redaction_filter():
    redaction_filter = BiometricRedactionFilter()
    # Log record containing a base64 image data URL
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=20,
        msg="Processing frame data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////",
        args=(),
        exc_info=None,
    )
    redaction_filter.filter(record)
    assert "[REDACTED_IMAGE_DATA]" in record.msg
    assert "base64" not in record.msg

    # Log record containing float array embedding
    record_vec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=25,
        msg="Embedding: [0.1234, -0.5678, 0.9999, -0.0012, 0.4432, 0.1111]",
        args=(),
        exc_info=None,
    )
    redaction_filter.filter(record_vec)
    assert "[REDACTED_BIOMETRIC_VECTOR]" in record_vec.msg


def test_d9_request_correlation_id_header(client):
    resp = client.get("/api/health", headers={"X-Correlation-ID": "custom-trace-999"})
    assert resp.status_code == 200
    assert resp.headers.get("X-Correlation-ID") == "custom-trace-999"


# ==============================================================================
# D8 (#49): Configurable Cross-Origin Resource Sharing (CORS)
# ==============================================================================

@pytest.fixture()
def cors_client(tmp_path):
    """Client for an app with an explicit CORS allow-list (CORS is off by default, #77)."""
    class CorsConfig(TestingConfig):
        ALLOWED_ORIGINS = "http://localhost:3000"
        DATA_DIR = str(tmp_path / "data")
        DATABASE_PATH = str(tmp_path / "data" / "test.db")
        UPLOAD_DIR = str(tmp_path / "data" / "faces")

    return create_app(CorsConfig).test_client()


def test_d8_cors_headers_on_api_responses(cors_client):
    client = cors_client
    resp = client.get(
        "/api/health",
        headers={"Origin": "http://localhost:3000"},
    )
    assert resp.status_code == 200
    assert "Access-Control-Allow-Origin" in resp.headers


def test_d8_cors_options_preflight(cors_client):
    resp = cors_client.options(
        "/api/recognize",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-API-Key",
        },
    )
    assert resp.status_code == 200
    assert "Access-Control-Allow-Origin" in resp.headers
    assert "Access-Control-Max-Age" in resp.headers


# ==============================================================================
# D7 (#48): Optional API Key Authentication
# ==============================================================================

def test_d7_api_key_open_mode_by_default(client):
    # By default, API_KEY is None, so requests pass through
    resp = client.get("/api/persons")
    assert resp.status_code == 200


def test_d7_api_key_enforcement():
    class ProtectedConfig(TestingConfig):
        API_KEY = "secret-super-key-42"

    app = create_app(ProtectedConfig)
    client = app.test_client()

    # Request without API key should be rejected
    unauth_resp = client.get("/api/persons")
    assert unauth_resp.status_code == 401
    assert "Unauthorized" in unauth_resp.get_json()["error"]["message"]

    # Health check is public
    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200

    # Request with X-API-Key header should succeed
    auth_resp = client.get(
        "/api/persons", headers={"X-API-Key": "secret-super-key-42"}
    )
    assert auth_resp.status_code == 200

    # Request with Authorization: Bearer should succeed
    bearer_resp = client.get(
        "/api/persons", headers={"Authorization": "Bearer secret-super-key-42"}
    )
    assert bearer_resp.status_code == 200

    # Test /api/auth/verify endpoint
    verify_resp = client.get(
        "/api/auth/verify", headers={"X-API-Key": "secret-super-key-42"}
    )
    assert verify_resp.status_code == 200
    assert verify_resp.get_json()["authenticated"] is True
    assert verify_resp.get_json()["auth_enabled"] is True


# ==============================================================================
# D3 (#44): API Rate Limiting & DoS Protection
# ==============================================================================

def test_d3_sliding_window_rate_limiter_logic():
    limiter = SlidingWindowRateLimiter()
    key = "test_client_ip"

    # Allow 3 requests in 1.0 second
    assert limiter.is_allowed(key, limit=3, window_seconds=1.0)[0] is True
    assert limiter.is_allowed(key, limit=3, window_seconds=1.0)[0] is True
    assert limiter.is_allowed(key, limit=3, window_seconds=1.0)[0] is True

    # 4th request must be rejected
    allowed, retry_after = limiter.is_allowed(key, limit=3, window_seconds=1.0)
    assert allowed is False
    assert retry_after >= 1


def test_d3_rate_limiting_endpoint_integration(client, sample_face_bytes):
    get_rate_limiter().reset()
    client.application.config["RATELIMIT_ENABLED"] = True
    client.application.config["RATELIMIT_RECOGNIZE_PER_SEC"] = 2

    # Encode sample face
    b64_img = base64.b64encode(sample_face_bytes).decode("utf-8")
    payload = {"image": f"data:image/jpeg;base64,{b64_img}"}

    # First 2 requests succeed (or return status 200)
    r1 = client.post("/api/recognize", json=payload)
    assert r1.status_code == 200

    r2 = client.post("/api/recognize", json=payload)
    assert r2.status_code == 200

    # 3rd request in same second should trigger 429
    r3 = client.post("/api/recognize", json=payload)
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers
    assert r3.get_json()["error"]["code"] == 429

    get_rate_limiter().reset()


# ==============================================================================
# D4 (#45): Backend Request Queuing & Backpressure Throttling
# ==============================================================================

def test_d4_frame_queue_conflation():
    queue_mgr = FrameQueueManager(max_queue_size=4, num_workers=1)
    queue_mgr.reset_telemetry()

    def slow_task():
        time.sleep(0.05)
        return "completed"

    res = queue_mgr.submit_frame("client_1", slow_task)
    assert res == "completed"

    telemetry = queue_mgr.get_telemetry()
    assert telemetry["total_submitted"] == 1
    assert telemetry["processed_frames"] == 1
    assert telemetry["dropped_frames"] == 0


def test_d4_queue_telemetry_in_diagnostics(client):
    resp = client.get("/api/diagnostics")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "request_queue" in data
    rq = data["request_queue"]
    assert "total_submitted" in rq
    assert "processed_frames" in rq
    assert "dropped_frames" in rq


# ==============================================================================
# D2 (#43): Server-Sent Events (SSE) for System Status Updates
# ==============================================================================

def test_d2_event_bus_pub_sub():
    bus = EventBus()
    q = bus.subscribe()

    bus.publish("test_event", {"hello": "world"})
    msg = q.get(timeout=1.0)
    assert "event: test_event" in msg
    assert '"hello": "world"' in msg

    bus.unsubscribe(q)


def test_d2_sse_endpoint_stream(client):
    # Connect to /api/events and verify response headers and initial connected event
    resp = client.get("/api/events")
    assert resp.status_code == 200
    assert resp.mimetype == "text/event-stream"
    assert "Cache-Control" in resp.headers

    # Read first chunk from generator
    first_chunk = next(resp.response).decode("utf-8")
    assert "event: connected" in first_chunk


# ==============================================================================
# D1 (#42): WebSocket Real-Time Video Streaming Pipeline
# ==============================================================================

def test_d1_websocket_handler_ping():
    handler = RecognitionWebSocketHandler()
    res = handler.process_message(json.dumps({"action": "ping"}))
    data = json.loads(res)
    assert data["status"] == "pong"


def test_d1_websocket_handler_frame(app, sample_face_bytes):
    handler = RecognitionWebSocketHandler(app_context_provider=app.app_context)
    raw_bytes = sample_face_bytes

    # Test processing raw binary frame
    res_raw = handler.process_message(raw_bytes)
    data = json.loads(res_raw)
    assert data["status"] == "ok"
    assert "faces" in data
    assert "latency_ms" in data


def test_d1_websocket_server_lifecycle(app):
    server = RecognitionWebSocketServer(host="127.0.0.1", port=5999, app=app)
    assert server.is_running is False
    server.start()
    assert server.is_running is True
    server.stop()


# ==============================================================================
# D10 (#51): Automated Performance Benchmarking Endpoint
# ==============================================================================

def test_d10_benchmark_service_execution(app):
    with app.app_context():
        report = BenchmarkService.run_benchmark(iterations=2)
        assert report["status"] == "ok"
        assert report["iterations"] == 2
        assert "fps" in report
        assert "stages" in report
        assert "detection" in report["stages"]
        assert "face_embedding" in report["stages"]
        assert "expression_classification" in report["stages"]
        assert "recommendations" in report
        assert len(report["recommendations"]) > 0


def test_d10_benchmark_api_endpoint(client):
    resp = client.get("/api/benchmark?iterations=2")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["iterations"] == 2
    assert "fps" in data
    assert "total_latency" in data

