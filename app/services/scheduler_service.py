"""In-process maintenance scheduler with a single-runner database lease ([H8] Issue #82).

Each app process runs one daemon thread. On every tick it:

1. clears expired unknown-face clusters. They live in this process's memory, so
   every process cleans its own; and
2. runs the retention purge, but only if it holds the ``retention_purge`` lease.

The lease is a row in ``scheduler_leases`` in the same SQLite database the purge
deletes from, so exactly one process per database purges. It is claimed with one
atomic upsert that succeeds only if the row is free, expired, or already ours.
The holder renews it every tick. If the holder dies, the lease expires after its
TTL and another process takes over. Unlike an OS file lock, it works the same on
Windows and Linux, needs no dependency, and cannot be left stuck by a crash.
"""
import atexit
import logging
import os
import socket
import sqlite3
import threading
import uuid
from typing import Optional

from flask import Flask

from app.db import get_db
from app.services import retention_service

logger = logging.getLogger(__name__)

RETENTION_LEASE = "retention_purge"
MIN_INTERVAL_SECONDS = 60
LEASE_GRACE_SECONDS = 60
EXTENSION_KEY = "aarvi_maintenance_scheduler"


def _now_epoch() -> float:
    return retention_service.utc_now().timestamp()


def try_acquire_lease(conn: sqlite3.Connection, name: str, owner: str, ttl_seconds: float) -> bool:
    """Claim or renew ``name`` for ``owner``. True only if this call holds the lease."""
    now = _now_epoch()
    try:
        cursor = conn.execute(
            """
            INSERT INTO scheduler_leases (name, owner, expires_at) VALUES (?, ?, ?)
            ON CONFLICT(name) DO UPDATE
               SET owner = excluded.owner, expires_at = excluded.expires_at
             WHERE scheduler_leases.owner = excluded.owner
                OR scheduler_leases.expires_at <= ?
            """,
            (name, owner, now + ttl_seconds, now),
        )
        conn.commit()
    except sqlite3.OperationalError as exc:
        # Another process holds the write lock right now: treat as not acquired.
        conn.rollback()
        logger.warning("Could not claim scheduler lease %s: %s", name, exc)
        return False
    return cursor.rowcount == 1


def release_lease(conn: sqlite3.Connection, name: str, owner: str) -> None:
    """Give the lease up so another process can take over without waiting for the TTL."""
    conn.execute("DELETE FROM scheduler_leases WHERE name = ? AND owner = ?", (name, owner))
    conn.commit()


def record_lease_run(conn: sqlite3.Connection, name: str, owner: str) -> None:
    conn.execute(
        "UPDATE scheduler_leases SET last_run_at = ? WHERE name = ? AND owner = ?",
        (retention_service.to_storage_iso(retention_service.utc_now()), name, owner),
    )
    conn.commit()


def get_last_run_at(conn: sqlite3.Connection, name: str = RETENTION_LEASE) -> Optional[str]:
    row = conn.execute("SELECT last_run_at FROM scheduler_leases WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def purge_interval_seconds(app: Flask) -> int:
    return max(MIN_INTERVAL_SECONDS, int(app.config.get("RETENTION_PURGE_INTERVAL_SECONDS", 3600)))


class MaintenanceScheduler:
    """Daemon thread that runs maintenance once per interval in this process."""

    def __init__(self, app: Flask) -> None:
        self.app = app
        self.interval = purge_interval_seconds(app)
        self.initial_delay = max(0, int(app.config.get("RETENTION_SCHEDULER_INITIAL_DELAY_SECONDS", 30)))
        self.lease_ttl = self.interval + LEASE_GRACE_SECONDS
        self.owner = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def run_once(self) -> bool:
        """One maintenance tick. Returns True if this process ran the retention purge."""
        from app.services.unknown_face_service import get_unknown_tracker

        with self.app.app_context():
            try:
                get_unknown_tracker().cleanup_expired()
            except Exception:
                logger.exception("Unknown-face cluster cleanup failed.")

            try:
                conn = get_db()
                if not try_acquire_lease(conn, RETENTION_LEASE, self.owner, self.lease_ttl):
                    return False
                retention_service.RetentionService.purge_expired_profiles(trigger="scheduled")
                record_lease_run(conn, RETENTION_LEASE, self.owner)
                return True
            except Exception:
                logger.exception("Scheduled retention purge failed; will retry next interval.")
                return False

    def _loop(self) -> None:
        if self._stop.wait(self.initial_delay):
            return
        while not self._stop.is_set():
            self.run_once()
            if self._stop.wait(self.interval):
                return

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="aarvi-maintenance", daemon=True)
        self._thread.start()
        logger.info(
            "Maintenance scheduler started (purge every %ss, first run in %ss).",
            self.interval,
            self.initial_delay,
        )

    def stop(self, timeout: Optional[float] = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
        try:
            with self.app.app_context():
                release_lease(get_db(), RETENTION_LEASE, self.owner)
        except Exception:
            logger.debug("Lease release on shutdown failed.", exc_info=True)

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())


def start_maintenance_scheduler(app: Flask) -> Optional[MaintenanceScheduler]:
    """Start this process's scheduler unless disabled or under test."""
    if app.config.get("TESTING") or not app.config.get("RETENTION_SCHEDULER_ENABLED", True):
        return None
    scheduler = MaintenanceScheduler(app)
    app.extensions[EXTENSION_KEY] = scheduler
    scheduler.start()
    atexit.register(scheduler.stop, 1.0)
    return scheduler
