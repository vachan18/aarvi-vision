"""API Rate Limiting & DoS Protection ([D3] Issue #44).

Thread-safe in-memory sliding-window rate limiter providing DoS protection,
per-endpoint and per-client throttling, and standardized 429 Retry-After headers.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
import functools
import ipaddress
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
    """Return the caller's IP address ([H5] Issue #79).

    This is the only client-IP resolver. It never reads X-Forwarded-For itself:
    when TRUSTED_PROXY_COUNT > 0, ProxyFix (see app.security.configure_proxy)
    has already set remote_addr from the trusted hops; otherwise remote_addr
    is the socket peer, which a client cannot spoof.
    """
    return request.remote_addr or "127.0.0.1"


def client_bucket_key(ip: Optional[str] = None) -> str:
    """Key for per-client limits: the IPv4 address, or the IPv6 /64 network.

    One IPv6 host usually controls a whole /64, so keying on the full address
    would hand an attacker 2^64 fresh buckets.
    """
    ip = ip if ip is not None else get_client_identifier()
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


def too_many_requests(retry_after: int, message: Optional[str] = None):
    """Standard 429 JSON response with a Retry-After header."""
    response = jsonify(
        {
            "status": "error",
            "error": {
                "code": 429,
                "message": message
                or f"Rate limit exceeded. Try again in {retry_after} second(s).",
            },
        }
    )
    response.status_code = 429
    response.headers["Retry-After"] = str(retry_after)
    return response


@dataclass(frozen=True)
class LockoutPolicy:
    threshold: int
    base_seconds: float
    max_seconds: float
    global_limit: int
    global_window_seconds: float

    @classmethod
    def from_config(cls, config) -> "LockoutPolicy":
        return cls(
            threshold=max(1, int(config.get("LOGIN_LOCKOUT_THRESHOLD", 5))),
            base_seconds=max(1.0, float(config.get("LOGIN_LOCKOUT_BASE_SECONDS", 30))),
            max_seconds=max(1.0, float(config.get("LOGIN_LOCKOUT_MAX_SECONDS", 900))),
            global_limit=max(1, int(config.get("LOGIN_GLOBAL_FAILURE_LIMIT", 100))),
            global_window_seconds=max(
                1.0, float(config.get("LOGIN_GLOBAL_WINDOW_SECONDS", 600))
            ),
        )

    def duration(self, strikes: int) -> float:
        """Lockout length for the given strike (0 = first lockout), capped at max."""
        return min(self.max_seconds, self.base_seconds * (2 ** min(strikes, 32)))


class LoginAttemptGuard:
    """Exponential lockout after repeated failed admin logins ([H5] Issue #79).

    Per client: after `threshold` failures in a row, the client is locked out
    for base * 2^(failures - threshold) seconds (capped). Globally: when
    `global_limit` failures from all clients land within the window, every
    login is paused, doubling on repeats. Thread-safe, in-memory, per process.

    Each attempt is counted as a failure *before* the passcode is checked, in
    the same critical section as the lockout check, so concurrent requests
    cannot slip extra guesses past the threshold. A successful login then
    takes its attempt back with `record_success`.
    """

    _PRUNE_ABOVE = 1024  # only scan for stale clients once the table is this big

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clock: Callable[[], float] = time.monotonic
        # client -> [consecutive_failures, locked_until, last_failure_at]
        self._clients: Dict[str, list] = {}
        self._global_failures: deque = deque()
        self._global_locked_until = 0.0
        self._global_strikes = 0
        self._global_last_failure = 0.0

    @staticmethod
    def _is_stale(entry: list, now: float, policy: LockoutPolicy) -> bool:
        return entry[1] <= now and entry[2] < now - policy.max_seconds

    def _prune(self, now: float, policy: LockoutPolicy) -> None:
        cutoff = now - policy.global_window_seconds
        while self._global_failures and self._global_failures[0] <= cutoff:
            self._global_failures.popleft()
        if len(self._clients) > self._PRUNE_ABOVE:
            for key in [k for k, e in self._clients.items() if self._is_stale(e, now, policy)]:
                del self._clients[key]

    def begin_attempt(self, client: str, policy: LockoutPolicy) -> Tuple[int, float]:
        """Check the lockout and, if open, count this attempt as a failure.

        Returns (retry_after_seconds, attempt_time). retry_after > 0 means the
        caller is locked out and the passcode must not be checked.
        """
        with self._lock:
            now = self._clock()
            self._prune(now, policy)

            entry = self._clients.get(client)
            if entry is not None and self._is_stale(entry, now, policy):
                entry = None
                del self._clients[client]
            until = max(entry[1] if entry else 0.0, self._global_locked_until)
            if until > now:
                return max(1, math.ceil(until - now)), now

            entry = self._clients.setdefault(client, [0, 0.0, now])
            entry[0] += 1
            entry[2] = now
            if entry[0] >= policy.threshold:
                entry[1] = now + policy.duration(entry[0] - policy.threshold)

            if now - self._global_last_failure > policy.global_window_seconds:
                self._global_strikes = 0  # a quiet window resets the global backoff
            self._global_last_failure = now
            self._global_failures.append(now)
            if len(self._global_failures) >= policy.global_limit:
                self._global_locked_until = now + policy.duration(self._global_strikes)
                self._global_strikes += 1
                self._global_failures.clear()
            return 0, now

    def record_success(self, client: str, attempt_time: float) -> None:
        """Clear the client's failures and take back the attempt's global count."""
        with self._lock:
            self._clients.pop(client, None)
            try:
                self._global_failures.remove(attempt_time)
            except ValueError:
                pass  # already pruned, or the deque was cleared by a global lockout

    def reset(self) -> None:
        with self._lock:
            self._clients.clear()
            self._global_failures.clear()
            self._global_locked_until = 0.0
            self._global_strikes = 0
            self._global_last_failure = 0.0


_login_guard = LoginAttemptGuard()


def get_login_guard() -> LoginAttemptGuard:
    return _login_guard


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
            bucket_key = f"{prefix}:{client_bucket_key()}"

            allowed, retry_after = _global_limiter.is_allowed(bucket_key, actual_limit, window)
            if not allowed:
                return too_many_requests(retry_after)

            return fn(*args, **kwargs)

        return wrapper

    return decorator

