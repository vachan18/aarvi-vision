"""Analytics & Insights Service ([G1] - [G4] Issues #64, #65, #66, #67, #68).

Aggregates recognition statistics, calculates daily metrics, tracks observed expression estimates
distributions, records rolling inference latency trends, and generates personal interaction
timelines and presence logs.
"""
from collections import deque
import csv
from datetime import datetime, timedelta, timezone
import io
import logging
import threading
import time
from typing import Any, Dict, List, Optional

from app.db import get_db

logger = logging.getLogger(__name__)

# In-memory rolling buffer for real-time latency samples (max 30 samples) ([G3] Issue #67)
_LATENCY_HISTORY: deque = deque(maxlen=30)

# In-memory cache for daily metrics to avoid heavy scans ([G1] Issue #65)
_METRICS_CACHE: Dict[str, Any] = {}
_METRICS_CACHE_EXPIRES: float = 0.0
_METRICS_CACHE_TTL: float = 15.0  # seconds
_METRICS_LOCK = threading.Lock()


class AnalyticsService:
    """Provides recognition statistics, expression estimate distributions, timing trends, and presence timelines."""

    # --------------------------------------------------------------------------
    # Cache Invalidation ([G1] Issue #65)
    # --------------------------------------------------------------------------
    @classmethod
    def invalidate_metrics_cache(cls) -> None:
        """Clear the cached daily summary metrics."""
        global _METRICS_CACHE, _METRICS_CACHE_EXPIRES
        with _METRICS_LOCK:
            _METRICS_CACHE.clear()
            _METRICS_CACHE_EXPIRES = 0.0

    # --------------------------------------------------------------------------
    # G1: Recognition Statistics & Daily Metrics Cards (#65)
    # --------------------------------------------------------------------------
    @classmethod
    def get_daily_metrics(cls, force_refresh: bool = False) -> Dict[str, Any]:
        """Calculate daily metrics with comparison to previous periods and caching."""
        global _METRICS_CACHE, _METRICS_CACHE_EXPIRES
        now_ts = time.time()

        with _METRICS_LOCK:
            if not force_refresh and _METRICS_CACHE and now_ts < _METRICS_CACHE_EXPIRES:
                return dict(_METRICS_CACHE)

        db = get_db()
        today_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yesterday_date = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")

        # Today metrics
        today_row = db.execute(
            """
            SELECT 
                COUNT(*) as total_recognitions,
                COUNT(DISTINCT person_id) as unique_people,
                COUNT(confidence) as confidence_count,
                COALESCE(AVG(confidence), 0.0) as avg_confidence
            FROM recognition_logs
            WHERE date(timestamp) = ?
            """,
            (today_date,),
        ).fetchone()

        today_total = today_row["total_recognitions"] if today_row else 0
        today_unique = today_row["unique_people"] if today_row else 0
        today_avg_conf = round(float(today_row["avg_confidence"]), 3) if today_row else 0.0

        # Yesterday metrics
        yesterday_row = db.execute(
            """
            SELECT 
                COUNT(*) as total_recognitions,
                COUNT(DISTINCT person_id) as unique_people,
                COUNT(confidence) as confidence_count,
                COALESCE(AVG(confidence), 0.0) as avg_confidence
            FROM recognition_logs
            WHERE date(timestamp) = ?
            """,
            (yesterday_date,),
        ).fetchone()

        yesterday_total = yesterday_row["total_recognitions"] if yesterday_row else 0
        yesterday_unique = yesterday_row["unique_people"] if yesterday_row else 0
        yesterday_avg_conf = round(float(yesterday_row["avg_confidence"]), 3) if yesterday_row else 0.0

        # Peak activity hour today
        peak_row = db.execute(
            """
            SELECT 
                strftime('%H', timestamp) as hr, 
                COUNT(*) as cnt 
            FROM recognition_logs 
            WHERE date(timestamp) = ? 
            GROUP BY hr 
            ORDER BY cnt DESC, hr ASC 
            LIMIT 1
            """,
            (today_date,),
        ).fetchone()

        if peak_row and peak_row["cnt"] > 0:
            hr_val = int(peak_row["hr"])
            peak_hour_str = f"{hr_val:02d}:00 - {(hr_val + 1) % 24:02d}:00"
            peak_hour_count = peak_row["cnt"]
        else:
            peak_hour_str = "N/A"
            peak_hour_count = 0

        # All-time totals for reference
        all_time_row = db.execute(
            """
            SELECT 
                COUNT(*) as total_events,
                COUNT(DISTINCT person_id) as total_unique_people
            FROM recognition_logs
            """
        ).fetchone()
        all_time_total = all_time_row["total_events"] if all_time_row else 0

        # Calculate percentage changes vs yesterday
        def _calc_pct_change(current_val: float, prev_val: float) -> Optional[float]:
            if prev_val <= 0:
                return 100.0 if current_val > 0 else 0.0
            return round(((current_val - prev_val) / prev_val) * 100.0, 1)

        change_recognitions = _calc_pct_change(today_total, yesterday_total)
        change_unique = _calc_pct_change(today_unique, yesterday_unique)
        change_confidence = _calc_pct_change(today_avg_conf, yesterday_avg_conf)

        metrics = {
            "status": "ok",
            "date": today_date,
            "today": {
                "total_recognitions": today_total,
                "unique_people": today_unique,
                "confidence_count": today_row["confidence_count"] if today_row else 0,
                "avg_confidence": today_avg_conf,
                "avg_confidence_pct": round(today_avg_conf * 100, 1),
                "peak_hour": peak_hour_str,
                "peak_hour_count": peak_hour_count,
            },
            "yesterday": {
                "total_recognitions": yesterday_total,
                "unique_people": yesterday_unique,
                "confidence_count": yesterday_row["confidence_count"] if yesterday_row else 0,
                "avg_confidence": yesterday_avg_conf,
            },
            "change_vs_yesterday": {
                "total_recognitions_pct": change_recognitions,
                "unique_people_pct": change_unique,
                "avg_confidence_pct": change_confidence,
            },
            "all_time": {
                "total_recognitions": all_time_total,
            },
            "cached": True,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

        with _METRICS_LOCK:
            _METRICS_CACHE = dict(metrics)
            _METRICS_CACHE_EXPIRES = now_ts + _METRICS_CACHE_TTL
        return metrics

    # --------------------------------------------------------------------------
    # G2: Expression Distribution Analytics Chart (#66)
    # --------------------------------------------------------------------------
    @classmethod
    def get_expression_distribution(cls, date_range: str = "7d") -> Dict[str, Any]:
        """Aggregate stored facial-expression estimate labels over a given timeframe."""
        db = get_db()
        clean_range = date_range.lower().strip()
        sql = "SELECT COALESCE(expression, 'unavailable') as expr, COUNT(*) as cnt FROM recognition_logs WHERE 1=1"
        params: List[Any] = []

        now_utc = datetime.now(timezone.utc)
        if clean_range == "today":
            sql += " AND date(timestamp) = date('now')"
        elif clean_range in ("7d", "week"):
            start_iso = (now_utc - timedelta(days=7)).isoformat(timespec="seconds")
            sql += " AND timestamp >= ?"
            params.append(start_iso)
        elif clean_range in ("30d", "month"):
            start_iso = (now_utc - timedelta(days=30)).isoformat(timespec="seconds")
            sql += " AND timestamp >= ?"
            params.append(start_iso)
        elif clean_range in ("all", "all_time"):
            pass  # no timestamp constraint
        else:
            # Default to last 7 days
            clean_range = "7d"
            start_iso = (now_utc - timedelta(days=7)).isoformat(timespec="seconds")
            sql += " AND timestamp >= ?"
            params.append(start_iso)

        sql += " GROUP BY expr ORDER BY cnt DESC"
        rows = db.execute(sql, params).fetchall()

        total_count = sum(row["cnt"] for row in rows)

        # Standard accessible color mapping
        COLOR_MAP = {
            "neutral": "#3b82f6",     # Blue
            "happy": "#10b981",       # Emerald
            "surprised": "#f59e0b",   # Amber
            "sad": "#8b5cf6",         # Purple
            "anger": "#ef4444",       # Red
            "fear": "#ec4899",        # Pink
            "disgust": "#14b8a6",     # Teal
            "unusable": "#6b7280",    # Gray
            "unavailable": "#64748b", # Slate: no estimate was stored
        }

        distribution = []
        for row in rows:
            raw_label = (row["expr"] or "neutral").strip().lower()
            cnt = row["cnt"]
            pct = round((cnt / total_count) * 100.0, 1) if total_count > 0 else 0.0
            distribution.append(
                {
                    "label": raw_label.capitalize(),
                    "raw_label": raw_label,
                    "count": cnt,
                    "percentage": pct,
                    "color": COLOR_MAP.get(raw_label, "#94a3b8"),
                }
            )

        return {
            "status": "ok",
            "range": clean_range,
            "total_count": total_count,
            "categories_count": len(distribution),
            "distribution": distribution,
        }

    # --------------------------------------------------------------------------
    # G3: Real-Time System Latency Trend Graph (#67)
    # --------------------------------------------------------------------------
    @classmethod
    def record_latency(
        cls,
        total_ms: float,
        detection_ms: float = 0.0,
        recognition_ms: float = 0.0,
        expression_ms: float = 0.0,
        faces_count: int = 1,
    ) -> None:
        """Record an inference timing measurement into the rolling circular buffer."""
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        fps = round(1000.0 / total_ms, 1) if total_ms > 0 else 0.0
        is_spike = total_ms > 200.0

        sample = {
            "timestamp": now_iso,
            "total_ms": round(float(total_ms), 1),
            "detection_ms": round(float(detection_ms), 1),
            "recognition_ms": round(float(recognition_ms), 1),
            "expression_ms": round(float(expression_ms), 1),
            "faces_count": int(faces_count),
            "fps": fps,
            "is_spike": is_spike,
        }
        _LATENCY_HISTORY.append(sample)

    @classmethod
    def get_latency_trends(cls) -> Dict[str, Any]:
        """Return rolling latency statistics and samples for sparklines and charts."""
        samples = list(_LATENCY_HISTORY)

        if samples:
            avg_total = round(sum(s["total_ms"] for s in samples) / len(samples), 1)
            avg_detect = round(sum(s["detection_ms"] for s in samples) / len(samples), 1)
            avg_rec = round(sum(s["recognition_ms"] for s in samples) / len(samples), 1)
            latest_fps = samples[-1]["fps"]
            spikes = sum(1 for s in samples if s["is_spike"])
        else:
            avg_total = 0.0
            avg_detect = 0.0
            avg_rec = 0.0
            latest_fps = 0.0
            spikes = 0

        return {
            "status": "ok",
            "samples_count": len(samples),
            "max_samples": 30,
            "avg_total_ms": avg_total,
            "avg_detection_ms": avg_detect,
            "avg_recognition_ms": avg_rec,
            "current_fps": latest_fps,
            "spike_threshold_ms": 200.0,
            "spikes_count": spikes,
            "history": samples,
        }

    @classmethod
    def reset_latency_history(cls) -> None:
        """Clear rolling latency samples (primarily for tests)."""
        _LATENCY_HISTORY.clear()

    # --------------------------------------------------------------------------
    # G4: Person Interaction Timeline & Presence Tracking (#68)
    # --------------------------------------------------------------------------
    @classmethod
    def format_relative_time(cls, timestamp_str: Optional[str]) -> str:
        """Convert ISO-8601 timestamp to human-friendly relative time."""
        if not timestamp_str:
            return "Never seen"

        try:
            # Handle timestamps with or without timezone
            clean_str = timestamp_str.replace("Z", "+00:00")
            dt = datetime.fromisoformat(clean_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            delta = datetime.now(timezone.utc) - dt
            seconds = int(delta.total_seconds())

            if seconds < 0:
                return "Just now"
            if seconds < 60:
                return "Just now"
            minutes = seconds // 60
            if minutes < 60:
                return f"{minutes} min{'s' if minutes != 1 else ''} ago"
            hours = minutes // 60
            if hours < 24:
                return f"{hours} hour{'s' if hours != 1 else ''} ago"
            days = hours // 24
            if days == 1:
                return "Yesterday"
            if days < 30:
                return f"{days} days ago"
            return dt.strftime("%b %d, %Y")
        except Exception:
            return timestamp_str[:16].replace("T", " ")

    @classmethod
    def get_presence_overview(cls, person_id: Optional[int] = None) -> Dict[str, Any]:
        """Retrieve presence summaries, interaction timelines, and hourly distributions."""
        db = get_db()
        today_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        if person_id is not None:
            # Individual person presence and interaction timeline
            person_row = db.execute(
                "SELECT id, name, created_at FROM persons WHERE id = ?", (person_id,)
            ).fetchone()
            if not person_row:
                return {"status": "error", "message": "Person not found."}

            # Sighting stats
            stats_row = db.execute(
                """
                SELECT 
                    COUNT(*) as total_sightings,
                    MAX(timestamp) as last_seen,
                    MIN(timestamp) as first_seen
                FROM recognition_logs
                WHERE person_id = ?
                """,
                (person_id,),
            ).fetchone()

            today_sightings = db.execute(
                """
                SELECT COUNT(*) as today_count
                FROM recognition_logs
                WHERE person_id = ? AND date(timestamp) = ?
                """,
                (person_id, today_date),
            ).fetchone()["today_count"]

            # Hourly distribution today (24 buckets [0..23])
            hourly_rows = db.execute(
                """
                SELECT strftime('%H', timestamp) as hr, COUNT(*) as cnt
                FROM recognition_logs
                WHERE person_id = ? AND date(timestamp) = ?
                GROUP BY hr
                """,
                (person_id, today_date),
            ).fetchall()

            hourly_buckets = [0] * 24
            for hr_row in hourly_rows:
                hr_idx = int(hr_row["hr"])
                if 0 <= hr_idx < 24:
                    hourly_buckets[hr_idx] = hr_row["cnt"]

            # Detailed recent sightings
            recent_logs = db.execute(
                """
                SELECT id, timestamp, confidence, expression,
                       (thumbnail_enc IS NOT NULL) AS has_thumbnail
                FROM recognition_logs
                WHERE person_id = ?
                ORDER BY timestamp DESC
                LIMIT 50
                """,
                (person_id,),
            ).fetchall()

            last_seen_iso = stats_row["last_seen"] if stats_row else None

            return {
                "status": "ok",
                "person": {
                    "id": person_row["id"],
                    "name": person_row["name"],
                    "created_at": person_row["created_at"],
                    "last_seen": last_seen_iso,
                    "last_seen_relative": cls.format_relative_time(last_seen_iso),
                    "appearances_today": today_sightings,
                    "total_appearances": stats_row["total_sightings"] if stats_row else 0,
                    "is_present_today": today_sightings > 0,
                    "hourly_frequency_today": hourly_buckets,
                },
                "recent_sightings": [
                    {
                        "id": log["id"],
                        "timestamp": log["timestamp"],
                        "timestamp_relative": cls.format_relative_time(log["timestamp"]),
                        "confidence": log["confidence"],
                        "expression": log["expression"],
                        "has_thumbnail": bool(log["has_thumbnail"]),
                        "thumbnail_url": (
                            f"/api/history/{log['id']}/thumbnail" if log["has_thumbnail"] else None
                        ),
                    }
                    for log in recent_logs
                ],
            }

        # Global presence overview for all registered individuals
        persons_rows = db.execute(
            """
            SELECT 
                p.id, 
                p.name, 
                p.is_guest,
                p.created_at,
                (SELECT MAX(timestamp) FROM recognition_logs WHERE person_id = p.id) as last_seen,
                (SELECT COUNT(*) FROM recognition_logs WHERE person_id = p.id) as total_sightings,
                (SELECT COUNT(*) FROM recognition_logs WHERE person_id = p.id AND date(timestamp) = ?) as today_sightings
            FROM persons p
            ORDER BY today_sightings DESC, last_seen DESC
            """,
            (today_date,),
        ).fetchall()

        # Populate the hourly chart only from actual recognition log timestamps.
        hourly_rows = db.execute(
            """
            SELECT person_id, strftime('%H', timestamp) as hr, COUNT(*) as cnt
            FROM recognition_logs
            WHERE person_id IS NOT NULL AND date(timestamp) = ?
            GROUP BY person_id, hr
            """,
            (today_date,),
        ).fetchall()
        hourly_by_person: Dict[int, List[int]] = {}
        for row in hourly_rows:
            person_key = int(row["person_id"])
            buckets = hourly_by_person.setdefault(person_key, [0] * 24)
            hour = int(row["hr"])
            if 0 <= hour < 24:
                buckets[hour] = row["cnt"]

        presence_list = []
        for p in persons_rows:
            last_seen_val = p["last_seen"]
            today_cnt = p["today_sightings"] or 0
            tot_cnt = p["total_sightings"] or 0

            if today_cnt > 0:
                status_summary = f"Seen {today_cnt} time{'s' if today_cnt != 1 else ''} today"
            elif last_seen_val:
                status_summary = f"Last seen {cls.format_relative_time(last_seen_val)}"
            else:
                status_summary = "Never seen"

            presence_list.append(
                {
                    "person_id": p["id"],
                    "name": p["name"],
                    "is_guest": bool(p["is_guest"]),
                    "created_at": p["created_at"],
                    "last_seen": last_seen_val,
                    "last_seen_relative": cls.format_relative_time(last_seen_val),
                    "appearances_today": today_cnt,
                    "total_appearances": tot_cnt,
                    "is_present_today": today_cnt > 0,
                    "status_summary": status_summary,
                    "hourly_frequency_today": hourly_by_person.get(int(p["id"]), [0] * 24),
                }
            )

        return {
            "status": "ok",
            "total_persons": len(presence_list),
            "present_today_count": sum(1 for p in presence_list if p["is_present_today"]),
            "persons": presence_list,
        }

    @classmethod
    def export_presence_csv(cls, person_id: Optional[int] = None) -> str:
        """Export presence logs to CSV format ([G4] Issue #68)."""
        db = get_db()
        sql = """
            SELECT 
                l.timestamp,
                COALESCE(p.id, 0) as person_id,
                COALESCE(p.name, 'Unknown') as person_name,
                l.confidence as confidence,
                COALESCE(l.expression, 'unavailable') as expression
            FROM recognition_logs l
            LEFT JOIN persons p ON l.person_id = p.id
        """
        params: List[Any] = []
        if person_id is not None:
            sql += " WHERE l.person_id = ?"
            params.append(person_id)

        sql += " ORDER BY l.timestamp DESC LIMIT 10000"

        rows = db.execute(sql, params).fetchall()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Timestamp (UTC)", "Person ID", "Person Name", "Match Confidence", "Expression"])

        for row in rows:
            writer.writerow(
                [
                    row["timestamp"],
                    row["person_id"] if row["person_id"] != 0 else "",
                    row["person_name"],
                    f"{float(row['confidence']):.3f}" if row["confidence"] else "",
                    row["expression"],
                ]
            )

        return output.getvalue()

