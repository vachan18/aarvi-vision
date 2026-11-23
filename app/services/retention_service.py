"""Automated Data Retention & Profile Auto-Purge Policy ([E3] Issue #55, [H8] Issue #82).

Manages automatic expiration and secure deletion of guest/visitor identities
and enforces global data retention periods for GDPR/privacy compliance.

Every ``expires_at`` value is stored as a UTC ISO-8601 string with second
precision (``2026-12-01T10:00:00+00:00``) so that SQL string comparison against
``utc_now()`` in the same format is a correct chronological comparison.
"""
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional

from flask import current_app

from app.db import get_db
from app.services.event_bus import get_event_bus
from app.validators import ValidationError

logger = logging.getLogger(__name__)
# A child of the Flask "app" logger, so events reach its structured JSON handler.
audit_logger = logging.getLogger("app.audit")

DEFAULT_GUEST_RETENTION_DAYS = 30


def utc_now() -> datetime:
    """Current UTC time. The single clock for retention decisions (tests freeze it)."""
    return datetime.now(timezone.utc)


def to_storage_iso(moment: datetime) -> str:
    """Format a datetime in the canonical stored form (UTC, second precision)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def normalize_expires_at(value: Any) -> str:
    """Parse a caller-supplied expiry and return it in the canonical stored form.

    Accepts ISO-8601 with ``T`` or space separator, an optional ``Z`` or offset,
    and a bare date. A value without a timezone is taken as UTC.
    Raises ValidationError for anything else.
    """
    text = str(value).strip() if value is not None else ""
    if not text:
        raise ValidationError("expires_at must be an ISO-8601 date or date-time.")
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError("expires_at must be an ISO-8601 date or date-time.") from exc
    return to_storage_iso(parsed)


class RetentionService:
    @classmethod
    def calculate_expiration(cls, is_guest: bool = False, expires_in_days: Optional[int] = None, expires_at: Optional[str] = None) -> Optional[str]:
        """Compute the canonical UTC expiration timestamp from guest status or retention policy."""
        if expires_at:
            return normalize_expires_at(expires_at)

        now = utc_now()
        if expires_in_days is not None and expires_in_days > 0:
            return to_storage_iso(now + timedelta(days=expires_in_days))

        if is_guest:
            return to_storage_iso(now + timedelta(days=DEFAULT_GUEST_RETENTION_DAYS))

        # Global retention policy if configured
        global_retention_days = current_app.config.get("DATA_RETENTION_DAYS", 0)
        if global_retention_days > 0:
            return to_storage_iso(now + timedelta(days=global_retention_days))

        return None

    @classmethod
    def get_expired_candidates(cls) -> List[Dict[str, Any]]:
        """Find all persons whose expiration instant has been reached."""
        db = get_db()
        cursor = db.execute(
            """
            SELECT id, name, is_guest, expires_at, created_at
            FROM persons
            WHERE expires_at IS NOT NULL
              AND expires_at != ''
              AND expires_at <= ?
            ORDER BY expires_at ASC
            """,
            (to_storage_iso(utc_now()),),
        )
        return [dict(row) for row in cursor.fetchall()]

    @classmethod
    def _history_cutoff(cls) -> Optional[str]:
        """Recognition history older than this is deleted, or None to keep it forever."""
        days = current_app.config.get("DATA_RETENTION_DAYS", 0)
        if not days or days <= 0:
            return None
        return to_storage_iso(utc_now() - timedelta(days=days))

    @classmethod
    def count_expired_history(cls) -> int:
        cutoff = cls._history_cutoff()
        if cutoff is None:
            return 0
        row = get_db().execute(
            "SELECT COUNT(*) FROM recognition_logs WHERE timestamp < ?", (cutoff,)
        ).fetchone()
        return int(row[0])

    @classmethod
    def purge_expired_profiles(cls, dry_run: bool = False, trigger: str = "manual") -> Dict[str, Any]:
        """Purge expired identities (person, photos, embeddings, their history) and old history.

        Idempotent: a profile already removed by a concurrent run is skipped, and a
        second run with nothing new to delete changes nothing.
        """
        from app.services.person_service import PersonService

        expired_persons = cls.get_expired_candidates()
        if dry_run:
            result = {
                "status": "ok",
                "dry_run": True,
                "trigger": trigger,
                "candidates_count": len(expired_persons),
                "candidates": [
                    {"id": p["id"], "name": p["name"], "expires_at": p.get("expires_at")}
                    for p in expired_persons
                ],
                "history_candidates_count": cls.count_expired_history(),
                "timestamp": to_storage_iso(utc_now()),
            }
            cls._audit(trigger, dry_run=True, person_ids=[p["id"] for p in expired_persons],
                       history_count=result["history_candidates_count"])
            return result

        db = get_db()
        bus = get_event_bus()
        purged: List[Dict[str, Any]] = []

        for person in expired_persons:
            pid = person["id"]
            # Their history rows hold face thumbnails; consent has lapsed, so they go too.
            db.execute("DELETE FROM recognition_logs WHERE person_id = ?", (pid,))
            # delete_person commits the history delete with the person row (cascade to
            # images and embeddings) and then removes the photo files.
            if PersonService.delete_person(pid):
                purged.append({"id": pid, "name": person["name"], "expires_at": person.get("expires_at")})
                bus.publish(
                    "alert",
                    {
                        "level": "warning",
                        # Every live client receives this: id only, never the name (#116).
                        "message": f"Profile #{pid} was automatically purged under the data retention policy.",
                    },
                )
            else:
                db.commit()

        history_deleted = 0
        cutoff = cls._history_cutoff()
        if cutoff is not None:
            cursor = db.execute("DELETE FROM recognition_logs WHERE timestamp < ?", (cutoff,))
            history_deleted = cursor.rowcount if cursor.rowcount and cursor.rowcount > 0 else 0
            db.commit()

        if purged or history_deleted:
            from app.services.analytics_service import AnalyticsService

            AnalyticsService.invalidate_metrics_cache()
            bus.publish(
                "database_updated",
                {"action": "auto_purge", "count": len(purged), "history_deleted": history_deleted},
            )

        cls._audit(trigger, dry_run=False, person_ids=[p["id"] for p in purged],
                   history_count=history_deleted)

        return {
            "status": "ok",
            "dry_run": False,
            "trigger": trigger,
            "purged_count": len(purged),
            "purged_persons": purged,
            "history_purged_count": history_deleted,
            "timestamp": to_storage_iso(utc_now()),
        }

    @staticmethod
    def _audit(trigger: str, *, dry_run: bool, person_ids: List[int], history_count: int) -> None:
        """One structured audit event per purge run. IDs only: names are personal data."""
        audit_logger.info(
            "retention purge %s: %d profile(s), %d history row(s)",
            "dry run" if dry_run else "completed",
            len(person_ids),
            history_count,
            extra={
                "event_type": "retention_purge",
                "audit": {
                    "trigger": trigger,
                    "dry_run": dry_run,
                    "purged_count": 0 if dry_run else len(person_ids),
                    "person_ids": person_ids,
                    "history_count": history_count,
                },
            },
        )
