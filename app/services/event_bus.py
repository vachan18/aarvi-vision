"""Server-Sent Events (SSE) Event Bus ([D2] Issue #43, hardened in [I1] Issue #84).

Thread-safe publish-subscribe event bus that pushes real-time notifications
to browser EventSource clients.

Each open stream occupies one Gunicorn worker thread for as long as it lives,
so streams are bounded in two ways (#84):

* a subscriber cap: ``subscribe()`` raises ``SubscriberLimitReached`` when the
  cap is hit, and the route answers 503 + ``Retry-After``;
* a lifetime limit: ``stream()`` returns after ``max_lifetime`` seconds, which
  frees the thread. The ``retry:`` field it sends first tells the browser how
  long to wait before reconnecting.
"""
import json
import logging
import queue
import threading
import time
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)


class SubscriberLimitReached(Exception):
    """Raised by ``EventBus.subscribe`` when the subscriber cap is reached."""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _frame(event_type: str, payload: dict[str, Any]) -> str:
    return f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"


class EventBus:
    """Thread-safe event broadcaster for Server-Sent Events."""

    def __init__(self, max_subscribers: int | None = None) -> None:
        self._subscribers: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._max_subscribers = max_subscribers

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def subscribe(self, max_buffer: int = 50, max_subscribers: int | None = None) -> queue.Queue:
        """Register a new subscriber queue.

        ``max_subscribers`` overrides the cap given to the constructor. ``None``
        (or a value <= 0) means no cap. The check and the insert happen under
        one lock, so concurrent connects cannot overshoot the cap.
        """
        cap = max_subscribers if max_subscribers is not None else self._max_subscribers
        q: queue.Queue = queue.Queue(maxsize=max_buffer)
        with self._lock:
            if cap is not None and cap > 0 and len(self._subscribers) >= cap:
                raise SubscriberLimitReached(f"SSE subscriber limit of {cap} reached")
            self._subscribers.append(q)
            total = len(self._subscribers)
        logger.info("SSE subscriber added. Total subscribers: %d", total)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        """Remove a subscriber queue. Safe to call more than once."""
        with self._lock:
            if q not in self._subscribers:
                return
            self._subscribers.remove(q)
            remaining = len(self._subscribers)
        logger.info("SSE subscriber removed. Remaining: %d", remaining)

    def publish(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        """Broadcast a named JSON event to all connected subscribers."""
        payload = {"type": event_type, "data": data or {}, "timestamp": _now_iso()}
        raw_sse = _frame(event_type, payload)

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
                except (queue.Empty, queue.Full):
                    # Another thread changed the queue in between; this lagging
                    # client misses one event, which is acceptable.
                    logger.debug("Dropped an SSE event for a lagging subscriber.")

    def stream(
        self,
        client_queue: queue.Queue,
        heartbeat: float = 15.0,
        max_lifetime: float | None = 300.0,
        retry_ms: int = 5000,
    ) -> Generator[str, None, None]:
        """Yield SSE frames and heartbeats until ``max_lifetime`` seconds pass.

        A closed browser tab is noticed when the next write fails, so its
        subscriber is released within one ``heartbeat``. The ``finally`` block
        runs on normal exit, on ``GeneratorExit`` and on write errors.
        """
        deadline = None if not max_lifetime or max_lifetime <= 0 else time.monotonic() + max_lifetime
        try:
            init_event = {"type": "connected", "message": "SSE stream established", "timestamp": _now_iso()}
            yield f"retry: {int(retry_ms)}\n" + _frame("connected", init_event)

            while True:
                wait = heartbeat
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    wait = min(heartbeat, remaining)
                try:
                    yield client_queue.get(timeout=wait)
                except queue.Empty:
                    if deadline is not None and time.monotonic() >= deadline:
                        break
                    yield _frame("ping", {"type": "ping", "timestamp": _now_iso()})

            # Lifetime reached: tell the client, then end the response so the
            # worker thread is freed. EventSource reconnects after `retry`.
            yield _frame("reconnect", {"type": "reconnect", "timestamp": _now_iso()})
        finally:
            self.unsubscribe(client_queue)


_global_event_bus: EventBus | None = None
_event_bus_lock = threading.Lock()


def get_event_bus() -> EventBus:
    global _global_event_bus
    if _global_event_bus is None:
        with _event_bus_lock:
            if _global_event_bus is None:
                _global_event_bus = EventBus()
    return _global_event_bus
