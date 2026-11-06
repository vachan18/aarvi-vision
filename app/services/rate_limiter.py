"""API Rate Limiting & DoS Protection ([D3] Issue #44).

Thread-safe in-memory sliding-window rate limiter providing DoS protection,
per-endpoint and per-client throttling, and standardized 429 Retry-After headers.
"""
from collections import defaultdict, deque
import functools
import math
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from flask import current_app, jsonify, request


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # Mapping: bucket_key -> deque of timestamps
        self._buckets: Dict[str, deque] = defaultdict(deque)

    def is_allowed(
        self, key: str, limit: int, window_seconds: float
    ) -> Tuple[bool, int]:
        """Check if request under `key` is allowed within `window_seconds`.
        
        Returns:
            (allowed: bool, retry_after_seconds: int)
        """
        now = time.time()
        with self._lock:
            # Periodic cleanup of expired bucket keys to avoid memory leaks
            if len(self._buckets) > 100:
                expired_keys = []
                for bkey, bq in self._buckets.items():
                    if not bq or bq[-1] < (now - 300.0):
                        expired_keys.append(bkey)
                for bkey in expired_keys:
                    del self._buckets[bkey]

            q = self._buckets[key]
            cutoff = now - window_seconds
            # Evict timestamps outside the sliding window
            while q and q[0] <= cutoff:
                q.popleft()

            if len(q) >= limit:
                oldest = q[0]
                retry_after = max(1, math.ceil(oldest + window_seconds - now))
                return False, retry_after

            q.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all rate limit state (useful between tests)."""
        with self._lock:
            self._buckets.clear()


# Global shared limiter
_global_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _global_limiter


def get_client_identifier() -> str:
    """Identify client by X-Forwarded-For or remote IP."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "127.0.0.1"


def rate_limit(
    limit: Optional[int] = None,
    window_seconds: float = 1.0,
    key_prefix: Optional[str] = None,
):
    """Decorator to apply sliding-window rate limiting on Flask endpoints."""

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_app.config.get("RATELIMIT_ENABLED", True):
                return fn(*args, **kwargs)

            # Determine endpoint limit and window
            actual_limit = limit
            window = window_seconds
            if actual_limit is None:
                if request.endpoint == "api.recognize":
                    actual_limit = current_app.config.get("RATELIMIT_RECOGNIZE_PER_SEC", 10)
                elif request.endpoint == "api.create_person":
                    actual_limit = current_app.config.get("RATELIMIT_PEOPLE_PER_MIN", 30)
                    window = 60.0
                else:
                    actual_limit = 60

            prefix = key_prefix or request.endpoint or "default"
            client_id = get_client_identifier()
            bucket_key = f"{prefix}:{client_id}"

            allowed, retry_after = _global_limiter.is_allowed(bucket_key, actual_limit, window)
            if not allowed:
                response = jsonify(
                    {
                        "status": "error",
                        "error": {
                            "code": 429,
                            "message": f"Rate limit exceeded. Try again in {retry_after} second(s).",
                        },
                    }
                )
                response.status_code = 429
                response.headers["Retry-After"] = str(retry_after)
                return response

            return fn(*args, **kwargs)

        return wrapper

    return decorator

