"""Recognition History & Activity Log Service ([C1] Issue #26).

Manages recording, debouncing, querying, filtering, and exporting of historical
recognition events. All data is persisted locally in the SQLite recognition_logs table.

Face thumbnails are stored AES-256-GCM encrypted in ``recognition_logs.thumbnail_enc``
with the photo key ([H7] Issue #81) and served by ``GET /api/history/<id>/thumbnail``.
``HISTORY_THUMBNAILS`` decides which events keep one. Databases from before #81 held
plaintext ``data:`` URLs in a ``thumbnail`` column; ``migrate_plaintext_thumbnails``
encrypts them, drops the column and vacuums the file.
"""
import base64
import binascii
import csv
import io
import logging
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from flask import Flask, current_app

from app.db import get_db

log = logging.getLogger(__name__)

# In-memory debounce cache: key -> float timestamp of last log
_LAST_LOGGED: Dict[str, float] = {}
# Request threads log in parallel; check-and-record must be one step or two
# threads both pass the debounce and log the same person twice ([I6] #89).
_DEBOUNCE_LOCK = threading.Lock()
_DEBOUNCE_MAX_KEYS = 200
_DEBOUNCE_EVICT_AFTER_S = 3600


def _debounce_key(person_id: Optional[int]) -> str:
    return f"person:{person_id}" if person_id is not None else "person:unknown"


def _claim_debounce(key: str, debounce_seconds: float, force: bool) -> tuple:
    """Atomically check the debounce window and record this event's time.

    Returns ``(claimed, previous, claimed_at)``; release with ``_release_debounce``
    if the event is not stored after all.
    """
    with _DEBOUNCE_LOCK:
        now = time.time()
        previous = _LAST_LOGGED.get(key)
        if not force and previous is not None and (now - previous) < debounce_seconds:
            return False, previous, now
        _LAST_LOGGED[key] = now
        if len(_LAST_LOGGED) > _DEBOUNCE_MAX_KEYS:
            for stale in [k for k, t in _LAST_LOGGED.items() if (now - t) > _DEBOUNCE_EVICT_AFTER_S]:
                del _LAST_LOGGED[stale]
        return True, previous, now


def _release_debounce(key: str, previous: Optional[float], claimed_at: float) -> None:
    """Undo a claim whose event was not stored, unless a newer claim replaced it."""
    with _DEBOUNCE_LOCK:
        if _LAST_LOGGED.get(key) != claimed_at:
            return
        if previous is None:
            del _LAST_LOGGED[key]
        else:
            _LAST_LOGGED[key] = previous

THUMBNAIL_POLICIES = ("all", "known_only", "off")
_JPEG_MAGIC = b"\xff\xd8\xff"
_DATA_URL_PREFIX = "data:image/jpeg;base64,"
# SQLite gained ALTER TABLE ... DROP COLUMN in 3.35.0.
_SQLITE_DROP_COLUMN = tuple(int(p) for p in sqlite3.sqlite_version.split(".")[:3]) >= (3, 35, 0)


def thumbnail_policy(config) -> str:
    """Return the validated ``HISTORY_THUMBNAILS`` policy; raise on an unknown value."""
    policy = str(config.get("HISTORY_THUMBNAILS") or "known_only").strip().lower()
    if policy not in THUMBNAIL_POLICIES:
        raise ValueError(
            f"HISTORY_THUMBNAILS must be one of {', '.join(THUMBNAIL_POLICIES)} (got {policy!r})."
        )
    return policy


def keeps_thumbnail(policy: str, is_known: bool) -> bool:
    """Whether an event for a known (registered) or unknown face keeps a thumbnail."""
    if policy == "all":
        return True
    if policy == "known_only":
        return is_known
    return False


def thumbnail_url(log_id: int) -> str:
    return f"/api/history/{log_id}/thumbnail"


def decode_thumbnail_data_url(value: Any) -> Optional[bytes]:
    """JPEG bytes from a ``data:image/jpeg;base64,`` URL, or None if it is not one."""
    if not isinstance(value, str) or not value.startswith(_DATA_URL_PREFIX):
        return None
    try:
        raw = base64.b64decode(value[len(_DATA_URL_PREFIX):], validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if raw.startswith(_JPEG_MAGIC) else None


def _has_plaintext_column(conn: sqlite3.Connection) -> bool:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(recognition_logs)").fetchall()}
    return "thumbnail" in cols


def migrate_plaintext_thumbnails(
    conn: sqlite3.Connection, key, policy: str, batch_size: int = 500
) -> Dict[str, Any]:
    """Encrypt pre-#81 plaintext thumbnails in batches, then drop the column and VACUUM.

    Rows whose event the policy does not keep a thumbnail for (unknown faces under
    ``known_only``, every row under ``off``) lose their image; the log row stays.
    A value that is not a JPEG data URL is discarded, never kept in plaintext.
    Idempotent and safe to re-run, or to run from several processes at once.
    """
    from app.services.image_encryption_service import ImageEncryptionService, thumbnail_context

    result: Dict[str, Any] = {"encrypted": 0, "discarded": 0, "column_dropped": False}
    if not _has_plaintext_column(conn):
        return result

    while True:
        rows = conn.execute(
            "SELECT id, person_id, thumbnail FROM recognition_logs "
            "WHERE thumbnail IS NOT NULL ORDER BY id LIMIT ?",
            (batch_size,),
        ).fetchall()
        if not rows:
            break
        for log_id, person_id, value in rows:
            jpeg = decode_thumbnail_data_url(value)
            if jpeg is not None and keeps_thumbnail(policy, person_id is not None):
                conn.execute(
                    "UPDATE recognition_logs SET thumbnail_enc = ?, thumbnail = NULL "
                    "WHERE id = ? AND thumbnail IS NOT NULL",
                    (ImageEncryptionService.encrypt_bytes(jpeg, key=key, context=thumbnail_context(log_id)), log_id),
                )
                result["encrypted"] += 1
            else:
                conn.execute(
                    "UPDATE recognition_logs SET thumbnail = NULL "
                    "WHERE id = ? AND thumbnail IS NOT NULL",
                    (log_id,),
                )
                result["discarded"] += 1
        conn.commit()

    if result["encrypted"] or result["discarded"]:
        log.info(
            "History thumbnails migrated: %d encrypted, %d discarded (HISTORY_THUMBNAILS=%s).",
            result["encrypted"], result["discarded"], policy,
        )

    if not _SQLITE_DROP_COLUMN:
        log.warning(
            "SQLite %s cannot drop columns; recognition_logs.thumbnail is left empty. "
            "Run VACUUM to wipe the freed pages.",
            sqlite3.sqlite_version,
        )
        return result
    try:
        conn.execute("ALTER TABLE recognition_logs DROP COLUMN thumbnail")
        conn.commit()
        result["column_dropped"] = True
    except sqlite3.OperationalError as exc:
        conn.rollback()
        if _has_plaintext_column(conn):  # Not just another process finishing first.
            log.warning("Could not drop recognition_logs.thumbnail yet: %s", exc)
        return result
    try:
        # Rewrite the file so freed pages that held the old base64 images are gone.
        conn.execute("VACUUM")
    except sqlite3.OperationalError as exc:
        log.warning("VACUUM after the thumbnail migration failed (%s); run VACUUM manually.", exc)
    return result


def run_thumbnail_migration(app: Flask, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Run ``migrate_plaintext_thumbnails`` on the app database with the primary photo key."""
    from app.services.image_encryption_service import KEYRING_EXTENSION

    keyring = app.extensions[KEYRING_EXTENSION]
    from app.db import connect

    policy = thumbnail_policy(app.config)
    conn = connect(db_path or app.config["DATABASE_PATH"])
    try:
        return migrate_plaintext_thumbnails(conn, keyring.primary, policy)
    finally:
        conn.close()


def init_history_thumbnails(app: Flask) -> None:
    """Validate ``HISTORY_THUMBNAILS`` and encrypt plaintext thumbnails left from before #81."""
    thumbnail_policy(app.config)  # Fails fast on a bad value.
    run_thumbnail_migration(app)


class RecognitionLogService:
    """Provides methods for logging, filtering, querying, and exporting recognition history."""

    @classmethod
    def reset_debounce_tracker(cls) -> None:
        """Clear the in-memory debounce cache (primarily for tests)."""
        with _DEBOUNCE_LOCK:
            _LAST_LOGGED.clear()

    @classmethod
    def encode_thumbnail(
        cls,
        image_bgr: np.ndarray,
        box: Optional[List[int]] = None,
        max_dim: int = 96,
        quality: int = 80,
    ) -> Optional[bytes]:
        """Crop and encode a face thumbnail as compact JPEG bytes.

        Args:
            image_bgr: Source OpenCV BGR image array.
            box: Bounding box [x, y, w, h]. If None, the whole image is resized.
            max_dim: Maximum width or height of the resulting thumbnail.
            quality: JPEG compression quality (1-100).

        Returns:
            JPEG bytes, or None on failure.
        """
        if image_bgr is None or image_bgr.size == 0:
            return None

        img_h, img_w = image_bgr.shape[:2]

        if box:
            if isinstance(box, dict):
                x = int(box.get("x", 0))
                y = int(box.get("y", 0))
                w = int(box.get("width", 0))
                h = int(box.get("height", 0))
            elif isinstance(box, (list, tuple)) and len(box) >= 4:
                x = int(box[0])
                y = int(box[1])
                w = int(box[2])
                h = int(box[3])
            else:
                x, y, w, h = 0, 0, 0, 0

            if w > 0 and h > 0:
                # Add 15% margin around the face bounding box for visual context
                pad_x = int(w * 0.15)
                pad_y = int(h * 0.15)
                x1 = max(0, x - pad_x)
                y1 = max(0, y - pad_y)
                x2 = min(img_w, x + w + pad_x)
                y2 = min(img_h, y + h + pad_y)

                crop = image_bgr[y1:y2, x1:x2]
                if crop.size == 0:
                    crop = image_bgr
            else:
                crop = image_bgr
        else:
            crop = image_bgr

        # Resize maintaining aspect ratio
        crop_h, crop_w = crop.shape[:2]
        if crop_h > max_dim or crop_w > max_dim:
            scaling = min(max_dim / float(crop_w), max_dim / float(crop_h))
            new_w = max(1, int(crop_w * scaling))
            new_h = max(1, int(crop_h * scaling))
            crop_resized = cv2.resize(crop, (new_w, new_h), interpolation=cv2.INTER_AREA)
        else:
            crop_resized = crop

        success, encoded = cv2.imencode(
            ".jpg", crop_resized, [cv2.IMWRITE_JPEG_QUALITY, quality]
        )
        if not success:
            return None

        return encoded.tobytes()

    @classmethod
    def should_log(
        cls,
        person_id: Optional[int],
        debounce_seconds: Optional[int] = None,
    ) -> bool:
        """Evaluate whether a recognition occurrence for this identity should be logged,
        enforcing the configured debounce interval.

        Args:
            person_id: Registered person ID, or None for an unknown/uncertain face.
            debounce_seconds: Custom debounce seconds. If None, reads config.

        Returns:
            True if debounce window has passed and event should be recorded; False otherwise.
        """
        if debounce_seconds is None:
            debounce_seconds = current_app.config.get("RECOGNITION_LOG_DEBOUNCE_SECONDS", 60)

        key = _debounce_key(person_id)
        now = time.time()
        with _DEBOUNCE_LOCK:
            last_time = _LAST_LOGGED.get(key, 0.0)

        if (now - last_time) < debounce_seconds:
            return False

        return True

    @classmethod
    def log_recognition(
        cls,
        person_id: Optional[int],
        confidence: Optional[float] = None,
        expression: Optional[str] = None,
        image_bgr: Optional[np.ndarray] = None,
        box: Optional[List[int]] = None,
        thumbnail_data: Optional[str] = None,
        force: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Record a recognition occurrence into SQLite recognition_logs with debounce checking.

        Args:
            person_id: Person ID if recognized, or None for unknown.
            confidence: Similarity score or detection confidence float.
            expression: Dominant visible expression label (e.g. 'happy', 'neutral').
            image_bgr: Optional source image frame to extract thumbnail from.
            box: Optional bounding box [x, y, w, h] to crop face from image_bgr.
            thumbnail_data: Pre-computed JPEG data URL. If None, generated from image_bgr.
            force: If True, bypasses the debounce threshold.

        Returns:
            A dictionary of the inserted log record, or None if skipped by debounce.
        """
        debounce_seconds = current_app.config.get("RECOGNITION_LOG_DEBOUNCE_SECONDS", 60)

        key = _debounce_key(person_id)
        claimed, previous, claimed_at = _claim_debounce(key, debounce_seconds, force)
        if not claimed:
            return None
        try:
            log_id = cls._insert_log(person_id, confidence, expression, image_bgr, box, thumbnail_data)
        except BaseException:
            _release_debounce(key, previous, claimed_at)
            raise
        return cls.get_log(log_id)

    @classmethod
    def _insert_log(
        cls,
        person_id: Optional[int],
        confidence: Optional[float],
        expression: Optional[str],
        image_bgr: Optional[np.ndarray],
        box: Optional[List[int]],
        thumbnail_data: Optional[str],
    ) -> int:
        """Store one recognition event and return its row id."""
        iso_timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conf_rounded = round(float(confidence), 4) if confidence is not None else None
        expr_clean = str(expression).strip() if expression else "unavailable"

        db = get_db()
        # Verify person_id exists in persons table to prevent foreign key violations
        valid_person_id = None
        if person_id is not None:
            p_row = db.execute("SELECT id FROM persons WHERE id = ?", (person_id,)).fetchone()
            if p_row:
                valid_person_id = person_id

        # Only events the HISTORY_THUMBNAILS policy keeps get a thumbnail ([H7] #81).
        jpeg = None
        if keeps_thumbnail(thumbnail_policy(current_app.config), valid_person_id is not None):
            if thumbnail_data is not None:
                jpeg = decode_thumbnail_data_url(thumbnail_data)
                if jpeg is None:
                    log.warning("Ignoring a recognition-log thumbnail that is not a JPEG data URL.")
            elif image_bgr is not None:
                try:
                    jpeg = cls.encode_thumbnail(image_bgr, box=box)
                except Exception as exc:
                    log.warning("Could not generate thumbnail for recognition log: %s", exc)

        cursor = db.execute(
            """
            INSERT INTO recognition_logs (person_id, timestamp, confidence, expression)
            VALUES (?, ?, ?, ?)
            """,
            (valid_person_id, iso_timestamp, conf_rounded, expr_clean),
        )
        if jpeg:
            from app.services.image_encryption_service import ImageEncryptionService, thumbnail_context

            # Bound to its row ([I6] #211): written in the same transaction, once the id is known.
            db.execute(
                "UPDATE recognition_logs SET thumbnail_enc = ? WHERE id = ?",
                (
                    ImageEncryptionService.encrypt_bytes(jpeg, context=thumbnail_context(cursor.lastrowid)),
                    cursor.lastrowid,
                ),
            )
        db.commit()

        try:
            from app.services.analytics_service import AnalyticsService
            AnalyticsService.invalidate_metrics_cache()
        except Exception:
            pass

        return cursor.lastrowid

    @staticmethod
    def _public_row(row) -> Dict[str, Any]:
        """API shape of a log row: the image itself is fetched from ``thumbnail_url``."""
        item = dict(row)
        has_thumbnail = bool(item.pop("has_thumbnail", 0))
        item["thumbnail_url"] = thumbnail_url(item["id"]) if has_thumbnail else None
        return item

    @classmethod
    def get_thumbnail(cls, log_id: int) -> Optional[bytes]:
        """Decrypted JPEG thumbnail of a log entry, or None if it has none.

        Raises ValueError when the stored blob cannot be decrypted with the configured keys.
        """
        from app.services.image_encryption_service import ImageEncryptionService, thumbnail_context

        row = get_db().execute(
            "SELECT thumbnail_enc FROM recognition_logs WHERE id = ?", (log_id,)
        ).fetchone()
        if not row or not row["thumbnail_enc"]:
            return None
        return ImageEncryptionService.decrypt_bytes(
            bytes(row["thumbnail_enc"]), context=thumbnail_context(log_id)
        )

    @classmethod
    def get_log(cls, log_id: int) -> Optional[Dict[str, Any]]:
        """Retrieve a single recognition log entry by ID."""
        db = get_db()
        row = db.execute(
            """
            SELECT
                l.id,
                l.person_id,
                COALESCE(p.name, 'Unknown Person') AS person_name,
                l.timestamp,
                l.confidence,
                l.expression,
                (l.thumbnail_enc IS NOT NULL) AS has_thumbnail,
                CASE 
                    WHEN l.person_id IS NOT NULL THEN 'recognized' 
                    ELSE 'unknown' 
                END AS status
            FROM recognition_logs l
            LEFT JOIN persons p ON l.person_id = p.id
            WHERE l.id = ?
            """,
            (log_id,),
        ).fetchone()

        if not row:
            return None

        return cls._public_row(row)

    @classmethod
    def list_logs(
        cls,
        query: Optional[str] = None,
        person_id: Optional[int] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        expression: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """List recognition history logs with search, person, expression, and date range filters."""
        db = get_db()

        where_clauses = ["1=1"]
        params: List[Any] = []

        if person_id is not None:
            if person_id == -1:  # Sentinel value for unknown faces
                where_clauses.append("l.person_id IS NULL")
            elif person_id == -2:  # Sentinel value for recognized faces
                where_clauses.append("l.person_id IS NOT NULL")
            else:
                where_clauses.append("l.person_id = ?")
                params.append(person_id)

        if query:
            where_clauses.append("(p.name LIKE ? OR l.expression LIKE ?)")
            pattern = f"%{query.strip()}%"
            params.extend([pattern, pattern])

        if expression:
            where_clauses.append("l.expression = ?")
            params.append(expression.strip().lower())

        if start_date:
            where_clauses.append("l.timestamp >= ?")
            params.append(start_date.strip())

        if end_date:
            cleaned_end = end_date.strip()
            # If user entered date YYYY-MM-DD, expand to cover full day
            if len(cleaned_end) == 10 and "T" not in cleaned_end:
                cleaned_end = f"{cleaned_end}T23:59:59Z"
            where_clauses.append("l.timestamp <= ?")
            params.append(cleaned_end)

        where_sql = " AND ".join(where_clauses)

        from_sql = """
            FROM recognition_logs l
            LEFT JOIN persons p ON l.person_id = p.id
        """
        select_cols = """
            SELECT
                l.id,
                l.person_id,
                COALESCE(p.name, 'Unknown Person') AS person_name,
                l.timestamp,
                l.confidence,
                l.expression,
                (l.thumbnail_enc IS NOT NULL) AS has_thumbnail,
                CASE
                    WHEN l.person_id IS NOT NULL THEN 'recognized'
                    ELSE 'unknown'
                END AS status
        """
        # where_sql only joins the fixed clause strings above; all user values are bound via ? params.
        count_sql = f"SELECT COUNT(*) {from_sql} WHERE {where_sql}"  # nosec B608
        total = db.execute(count_sql, params).fetchone()[0]

        query_sql = f"{select_cols} {from_sql} WHERE {where_sql} ORDER BY l.id DESC LIMIT ? OFFSET ?"  # nosec B608
        page_params = params + [max(1, limit), max(0, offset)]
        rows = db.execute(query_sql, page_params).fetchall()

        logs = [cls._public_row(row) for row in rows]
        return {
            "total": total,
            "logs": logs,
            "limit": limit,
            "offset": offset,
        }

    @classmethod
    def delete_log(cls, log_id: int) -> bool:
        """Delete a single log entry."""
        db = get_db()
        cursor = db.execute("DELETE FROM recognition_logs WHERE id = ?", (log_id,))
        db.commit()
        return cursor.rowcount > 0

    @classmethod
    def clear_logs(cls) -> int:
        """Clear all recognition logs."""
        db = get_db()
        cursor = db.execute("DELETE FROM recognition_logs")
        db.commit()
        cls.reset_debounce_tracker()
        return cursor.rowcount

    @classmethod
    def export_csv(
        cls,
        query: Optional[str] = None,
        person_id: Optional[int] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        expression: Optional[str] = None,
    ) -> str:
        """Export matching recognition history records as a CSV formatted string."""
        # Retrieve all matching rows (up to 5000)
        result = cls.list_logs(
            query=query,
            person_id=person_id,
            start_date=start_date,
            end_date=end_date,
            expression=expression,
            limit=5000,
            offset=0,
        )

        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\n")

        # Standard CSV header
        writer.writerow(
            [
                "Log ID",
                "Timestamp (UTC)",
                "Person ID",
                "Person Name",
                "Status",
                "Confidence / Similarity",
                "Visible Expression",
            ]
        )

        for item in result["logs"]:
            conf_str = f"{item['confidence']:.4f}" if item["confidence"] is not None else "N/A"
            writer.writerow(
                [
                    item["id"],
                    item["timestamp"],
                    item["person_id"] if item["person_id"] is not None else "",
                    item["person_name"],
                    item["status"],
                    conf_str,
                    item["expression"] or "neutral",
                ]
            )

        return output.getvalue()

    @classmethod
    def get_stats(cls) -> Dict[str, Any]:
        """Aggregate high-level telemetry metrics for the history dashboard."""
        db = get_db()

        total = db.execute("SELECT COUNT(*) FROM recognition_logs").fetchone()[0]
        recognized = db.execute(
            "SELECT COUNT(*) FROM recognition_logs WHERE person_id IS NOT NULL"
        ).fetchone()[0]
        unknown = total - recognized

        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        today_count = db.execute(
            "SELECT COUNT(*) FROM recognition_logs WHERE timestamp LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()[0]

        unique_persons = db.execute(
            "SELECT COUNT(DISTINCT person_id) FROM recognition_logs WHERE person_id IS NOT NULL"
        ).fetchone()[0]

        top_expr_row = db.execute(
            """
            SELECT expression, COUNT(*) as cnt 
            FROM recognition_logs 
            WHERE expression IS NOT NULL AND expression != '' 
            GROUP BY expression 
            ORDER BY cnt DESC 
            LIMIT 1
            """
        ).fetchone()

        top_expression = top_expr_row["expression"] if top_expr_row else "none"

        return {
            "total_logs": total,
            "recognized_count": recognized,
            "unknown_count": unknown,
            "today_count": today_count,
            "unique_persons": unique_persons,
            "top_expression": top_expression,
        }
