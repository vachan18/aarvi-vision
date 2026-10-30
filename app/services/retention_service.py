"""Automated Data Retention & Profile Auto-Purge Policy ([E3] Issue #55).

Manages automatic expiration and secure deletion of guest/visitor identities
and enforces global data retention periods for GDPR/privacy compliance.
"""
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional

from flask import current_app

from app.db import get_db
from app.services.event_bus import get_event_bus

logger = logging.getLogger(__name__)


class RetentionService:
    @classmethod
    def calculate_expiration(cls, is_guest: bool = False, expires_in_days: Optional[int] = None, expires_at: Optional[str] = None) -> Optional[str]:
        """Compute ISO-8601 UTC expiration timestamp based on guest status or retention policy."""
        if expires_at:
            return expires_at

        now = datetime.now(timezone.utc)
        if expires_in_days is not None and expires_in_days > 0:
            return (now + timedelta(days=expires_in_days)).isoformat(timespec="seconds")

        # Default guest retention: 30 days if guest flagged without specific expiration
        if is_guest:
            default_guest_days = 30
            return (now + timedelta(days=default_guest_days)).isoformat(timespec="seconds")

        # Global retention policy if configured
        global_retention_days = current_app.config.get("DATA_RETENTION_DAYS", 0)
        if global_retention_days > 0:
            return (now + timedelta(days=global_retention_days)).isoformat(timespec="seconds")

        return None

    @classmethod
    def get_expired_candidates(cls) -> List[Dict[str, Any]]:
        """Find all persons whose expiration date has passed."""
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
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
            (now_iso,),
        )
        return [dict(row) for row in cursor.fetchall()]

    @classmethod
    def purge_expired_profiles(cls, dry_run: bool = False) -> Dict[str, Any]:
        """Securely purge all expired identities, disk face images, and embeddings."""
        from app.services.person_service import PersonService

        expired_persons = cls.get_expired_candidates()
        if dry_run:
            return {
                "status": "ok",
                "dry_run": True,
                "candidates_count": len(expired_persons),
                "candidates": [
                    {"id": p["id"], "name": p["name"], "expires_at": p.get("expires_at")}
                    for p in expired_persons
                ],
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }

        purged: List[Dict[str, Any]] = []

        bus = get_event_bus()

        for person in expired_persons:
            pid = person["id"]
            name = person["name"]
            logger.info(
                "Data retention policy auto-purging expired profile: %s (id: %d, expired: %s)",
                name,
                pid,
                person.get("expires_at"),
            )

            # Broadcast SSE notification prior to deletion
            bus.publish(
                "alert",
                {
                    "level": "warning",
                    "message": f"Profile for '{name}' was automatically purged under data retention policy.",
                },
            )

            success = PersonService.delete_person(pid)
            if success:
                purged.append({"id": pid, "name": name, "expires_at": person.get("expires_at")})

        if purged:
            bus.publish("database_updated", {"action": "auto_purge", "count": len(purged)})

        return {
            "status": "ok",
            "purged_count": len(purged),
            "purged_persons": purged,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
