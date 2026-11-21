"""SSE thread-starvation fixes ([I1] Issue #84).

Covers the subscriber cap (503 + Retry-After), the stream lifetime limit,
subscriber cleanup on disconnect, and a real threaded server where open SSE
streams must not block /api/health.
"""
import socket
import threading
import time
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from app import create_app
from app.config import TestingConfig
from app.services.event_bus import EventBus, SubscriberLimitReached, get_event_bus

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "app" / "templates"
STATIC_JS = ROOT / "app" / "static" / "js"


def _wait_for(predicate, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


@pytest.fixture(autouse=True)
def _clean_global_bus():
    """Each test starts and ends with no subscribers on the shared bus."""
    bus = get_event_bus()
    for q in list(bus._subscribers):
        bus.unsubscribe(q)
    yield
    for q in list(bus._subscribers):
        bus.unsubscribe(q)


def _make_app(tmp_path, **overrides):
    attrs = {
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "test.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
        **overrides,
    }
    return create_app(type("SSETestConfig", (TestingConfig,), attrs))


# ------------------------------------------------------------------ EventBus


def test_bus_enforces_subscriber_cap_and_frees_slots():
    bus = EventBus(max_subscribers=2)
    a = bus.subscribe()
    bus.subscribe()
    with pytest.raises(SubscriberLimitReached):
        bus.subscribe()
    assert bus.subscriber_count == 2

    bus.unsubscribe(a)
    bus.unsubscribe(a)  # idempotent
    assert bus.subscriber_count == 1
    bus.subscribe()  # slot is free again
    assert bus.subscriber_count == 2


def test_bus_cap_is_safe_under_concurrent_subscribes():
    bus = EventBus(max_subscribers=3)
    results = []
    barrier = threading.Barrier(20)

    def worker():
        barrier.wait()
        try:
            bus.subscribe()
            results.append(True)
        except SubscriberLimitReached:
            results.append(False)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 3
    assert bus.subscriber_count == 3


def test_stream_ends_after_lifetime_and_unsubscribes():
    bus = EventBus()
    q = bus.subscribe()
    frames = list(bus.stream(q, heartbeat=0.05, max_lifetime=0.3, retry_ms=2500))

    assert frames[0].startswith("retry: 2500\n")
    assert "event: connected" in frames[0]
    assert any("event: ping" in f for f in frames)
    assert "event: reconnect" in frames[-1]
    assert bus.subscriber_count == 0


def test_stream_delivers_published_events():
    bus = EventBus()
    q = bus.subscribe()
    gen = bus.stream(q, heartbeat=5, max_lifetime=5)
    next(gen)  # connected frame
    bus.publish("person_created", {"person_id": 7, "name": "Ada"})
    frame = next(gen)
    assert "event: person_created" in frame
    assert '"person_id": 7' in frame
    gen.close()  # what the server does when the client disconnects
    assert bus.subscriber_count == 0


# ------------------------------------------------------------------ Route


def test_route_returns_503_with_retry_after_when_full(tmp_path):
    app = _make_app(tmp_path, SSE_MAX_SUBSCRIBERS=1, SSE_RETRY_MS=7000)
    client = app.test_client()

    first = client.get("/api/events")
    assert first.status_code == 200
    second = client.get("/api/events")
    assert second.status_code == 503
    assert second.headers["Retry-After"] == "7"
    assert second.get_json()["status"] == "error"

    first.close()
    assert get_event_bus().subscriber_count == 0
    third = client.get("/api/events")
    assert third.status_code == 200
    third.close()


def test_route_releases_subscriber_when_stream_never_started(tmp_path):
    app = _make_app(tmp_path)
    resp = app.test_client().get("/api/events")
    assert get_event_bus().subscriber_count == 1
    resp.close()  # client left before the first chunk was read
    assert get_event_bus().subscriber_count == 0


def test_route_stream_sends_retry_hint(tmp_path):
    app = _make_app(tmp_path, SSE_RETRY_MS=4000)
    resp = app.test_client().get("/api/events")
    first = next(resp.response).decode("utf-8")
    assert first.startswith("retry: 4000\n")
    resp.close()


# ------------------------------------------------------------------ Real server


@pytest.fixture()
def live_server(tmp_path):
    app = _make_app(
        tmp_path,
        SSE_MAX_SUBSCRIBERS=2,
        SSE_HEARTBEAT_SECONDS=0.2,
        SSE_STREAM_MAX_SECONDS=30,
    )
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _open_sse(port):
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"GET /api/events HTTP/1.1\r\nHost: localhost\r\nAccept: text/event-stream\r\n\r\n")
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    status = int(data.split(b" ", 2)[1])
    return sock, status


def _get(port, path):
    start = time.monotonic()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode())
        data = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
    return int(data.split(b" ", 2)[1]), time.monotonic() - start


def test_closed_tab_frees_subscriber_within_heartbeat(live_server):
    bus = get_event_bus()
    sock, status = _open_sse(live_server)
    assert status == 200
    assert _wait_for(lambda: bus.subscriber_count == 1, 2)

    sock.close()
    # Disconnect is noticed on the next write (heartbeat = 0.2 s); allow slack.
    assert _wait_for(lambda: bus.subscriber_count == 0, 1.0)


def test_open_streams_do_not_block_other_requests(live_server):
    socks = []
    try:
        statuses = []
        for _ in range(5):
            sock, status = _open_sse(live_server)
            socks.append(sock)
            statuses.append(status)
        assert statuses.count(200) == 2
        assert statuses.count(503) == 3

        status, elapsed = _get(live_server, "/api/health")
        assert status == 200
        assert elapsed < 0.2
    finally:
        for s in socks:
            s.close()


# ------------------------------------------------------------------ Frontend


def test_events_js_only_loaded_where_used():
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    manage = (TEMPLATES / "manage.html").read_text(encoding="utf-8")
    assert "js/events.js" not in base
    assert "js/events.js" in manage
    assert manage.index("js/events.js") < manage.index("js/manage.js")


def test_events_js_shares_one_connection_per_browser():
    js = (STATIC_JS / "events.js").read_text(encoding="utf-8")
    assert "navigator.locks.request" in js
    assert "BroadcastChannel" in js
    assert "refreshPersonsTable" not in js


def test_manage_page_refreshes_on_live_events():
    js = (STATIC_JS / "manage.js").read_text(encoding="utf-8")
    assert "sse:person_created" in js
    assert "sse:database_updated" in js
