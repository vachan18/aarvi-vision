"""Server-Sent Events (SSE) Event Bus ([D2] Issue #43).

Thread-safe publish-subscribe event bus that pushes real-time notifications
to browser EventSource clients.
"""
from datetime import datetime, timezone
import json
import logging
import queue
import threading
from typing import Any, Dict, Generator, List, Optional

logger = logging.getLogger(__name__)


class EventBus:
    """Thread-safe event broadcaster for Server-Sent Events."""

    def __init__(self) -> None:
        self._subscribers: List[queue.Queue] = []
        self._lock = threading.Lock()

    def subscribe(self, max_buffer: int = 50) -> queue.Queue:
        """Register a new subscriber queue."""
        q: queue.Queue = queue.Queue(maxsize=max_buffer)
        with self._lock:
            self._subscribers.append(q)
        logger.debug("New SSE subscriber added. Total subscribers: %d", len(self._subscribers))
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        """Remove a subscriber queue when client disconnects."""
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)
        logger.debug("SSE subscriber removed. Remaining: %d", len(self._subscribers))

    def publish(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
        """Broadcast a named JSON event to all connected subscribers."""
        payload = {
            "type": event_type,
            "data": data or {},
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        raw_sse = f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"

        with self._lock:
            subscribers_snapshot = list(self._subscribers)

        for q in subscribers_snapshot:
            try:
                q.put_nowait(raw_sse)
            except queue.Full:
                # Discard oldest message if client is lagging
                try:
                    q.get_nowait()
                    q.put_nowait(raw_sse)
                except Exception:
                    pass

    def stream(self, client_queue: queue.Queue, timeout: float = 15.0) -> Generator[str, None, None]:
        """Generator yielding SSE frames and periodic heartbeat pings."""
        # Yield initial connected event
        init_event = {
            "type": "connected",
            "message": "SSE stream established",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        yield f"event: connected\ndata: {json.dumps(init_event)}\n\n"

        try:
            while True:
                try:
                    message = client_queue.get(timeout=timeout)
                    yield message
                except queue.Empty:
                    # Send periodic keepalive heartbeat ping
                    ping = {
                        "type": "ping",
                        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    }
                    yield f"event: ping\ndata: {json.dumps(ping)}\n\n"
        finally:
            self.unsubscribe(client_queue)


_global_event_bus: Optional[EventBus] = None
_event_bus_lock = threading.Lock()


def get_event_bus() -> EventBus:
    global _global_event_bus
    if _global_event_bus is None:
        with _event_bus_lock:
            if _global_event_bus is None:
                _global_event_bus = EventBus()
    return _global_event_bus

