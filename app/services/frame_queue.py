"""Backend Request Queuing & Backpressure Throttling ([D4] Issue #45).

Implements bounded worker queue with latest-frame priority (conflation)
that drops unstarted stale frames to keep recognition latency bounded.
"""
from concurrent.futures import ThreadPoolExecutor
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

DEFAULT_MAX_QUEUE_SIZE = 16


class FrameQueueFullError(RuntimeError):
    """Raised when the queue is saturated; the API answers 503 with Retry-After (#148)."""


class FrameQueueManager:
    """Bounded worker queue that throttles incoming frames and drops stale tasks."""

    def __init__(self, max_queue_size: int = DEFAULT_MAX_QUEUE_SIZE, num_workers: int = 2) -> None:
        self.max_queue_size = max_queue_size
        self._executor = ThreadPoolExecutor(max_workers=num_workers, thread_name_prefix="frame-worker")
        self._lock = threading.Lock()
        
        # client_id -> (task_id, cancel_flag, future)
        self._pending_tasks: Dict[str, Dict[str, Any]] = {}
        
        # Telemetry metrics
        self._total_submitted = 0
        self._processed_frames = 0
        self._dropped_frames = 0
        self._recent_latencies = []
        self._max_history = 100

    def submit_frame(
        self, client_id: str, fn: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> Any:
        """Submit a recognition frame task for processing with backpressure conflation.
        
        If a previous frame from the same `client_id` is still queued and has not
        started execution, it is discarded in favor of this newer frame.
        """
        task_id = time.time_ns()
        cancel_event = threading.Event()

        with self._lock:
            self._total_submitted += 1
            # Check if previous task from this client is queued
            if client_id in self._pending_tasks:
                prev_task = self._pending_tasks[client_id]
                # If it hasn't started yet, mark it cancelled/dropped
                if not prev_task["started"].is_set():
                    prev_task["cancel_event"].set()
                    self._dropped_frames += 1
                    logger.debug("Dropped stale frame from client %s in favor of new frame %s", client_id, task_id)

            # Check bounded capacity
            active_queued = sum(1 for t in self._pending_tasks.values() if not t["started"].is_set())
            if active_queued >= self.max_queue_size:
                self._dropped_frames += 1
                logger.warning("Frame queue full (%d items); dropping frame from %s", active_queued, client_id)
                raise FrameQueueFullError("Frame queue full. Server is experiencing high load.")

            started_event = threading.Event()
            self._pending_tasks[client_id] = {
                "task_id": task_id,
                "cancel_event": cancel_event,
                "started": started_event,
            }

        def worker_wrapper():
            if cancel_event.is_set():
                return None

            started_event.set()
            start_t = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
                return result
            finally:
                duration_ms = (time.perf_counter() - start_t) * 1000.0
                with self._lock:
                    self._processed_frames += 1
                    self._recent_latencies.append(duration_ms)
                    if len(self._recent_latencies) > self._max_history:
                        self._recent_latencies.pop(0)
                    if client_id in self._pending_tasks and self._pending_tasks[client_id]["task_id"] == task_id:
                        del self._pending_tasks[client_id]

        future = self._executor.submit(worker_wrapper)
        return future.result()

    def get_telemetry(self) -> Dict[str, Any]:
        """Return frame queue backpressure and performance telemetry."""
        with self._lock:
            active_pending = len(self._pending_tasks)
            avg_lat = (
                round(sum(self._recent_latencies) / len(self._recent_latencies), 2)
                if self._recent_latencies
                else 0.0
            )
            total = self._total_submitted
            drop_rate = (
                round((self._dropped_frames / total) * 100.0, 2)
                if total > 0
                else 0.0
            )
            return {
                "total_submitted": self._total_submitted,
                "processed_frames": self._processed_frames,
                "dropped_frames": self._dropped_frames,
                "drop_rate_percent": drop_rate,
                "active_queue_depth": active_pending,
                "max_queue_size": self.max_queue_size,
                "avg_processing_latency_ms": avg_lat,
            }

    def reset_telemetry(self) -> None:
        """Reset counters for testing."""
        with self._lock:
            self._total_submitted = 0
            self._processed_frames = 0
            self._dropped_frames = 0
            self._recent_latencies.clear()
            self._pending_tasks.clear()


_frame_queue_instance: Optional[FrameQueueManager] = None
_frame_queue_lock = threading.Lock()


def _configured_max_queue_size() -> int:
    """``FRAME_QUEUE_MAX_SIZE`` from the app config, or the default outside an app context."""
    try:
        from flask import current_app

        value = int(current_app.config.get("FRAME_QUEUE_MAX_SIZE", DEFAULT_MAX_QUEUE_SIZE))
    except (RuntimeError, TypeError, ValueError):
        return DEFAULT_MAX_QUEUE_SIZE
    return max(1, value)


def get_frame_queue() -> FrameQueueManager:
    global _frame_queue_instance
    if _frame_queue_instance is None:
        with _frame_queue_lock:
            if _frame_queue_instance is None:
                _frame_queue_instance = FrameQueueManager(max_queue_size=_configured_max_queue_size())
    return _frame_queue_instance


def reset_frame_queue() -> None:
    """Drop the shared queue so the next call re-reads the config (tests only)."""
    global _frame_queue_instance
    with _frame_queue_lock:
        old, _frame_queue_instance = _frame_queue_instance, None
    if old is not None:
        old._executor.shutdown(wait=False)

