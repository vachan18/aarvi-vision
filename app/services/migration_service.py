"""Automated Database Migration System ([D5] Issue #46).

Tracks applied migrations in a `schema_version` table and automatically applies
pending schema upgrades on startup.
"""
import glob
import logging
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

logger = logging.getLogger(__name__)

SNAPSHOT_PREFIX = "pre-migration-"
SNAPSHOTS_KEPT = 2


def _normalize_persons_expires_at(conn: sqlite3.Connection) -> None:
    """Rewrite stored expiries to canonical UTC ISO so string comparison is chronological ([H8] #82).

    A value that cannot be parsed is logged and left unchanged rather than guessed at.
    """
    from app.services.retention_service import normalize_expires_at
    from app.validators import ValidationError

    rows = conn.execute(
        "SELECT id, expires_at FROM persons WHERE expires_at IS NOT NULL AND expires_at != ''"
    ).fetchall()
    for person_id, raw in rows:
        try:
            canonical = normalize_expires_at(raw)
        except ValidationError:
            logger.warning("Person %s has an unparseable expires_at; left unchanged.", person_id)
            continue
        if canonical != raw:
            conn.execute("UPDATE persons SET expires_at = ? WHERE id = ?", (canonical, person_id))


def _add_recognition_log_thumbnail_enc(conn: sqlite3.Connection) -> None:
    """Add the encrypted thumbnail column ([H7] #81).

    Schema only: the photo key is not loaded yet when migrations run, so the existing
    plaintext thumbnails are encrypted afterwards by ``init_history_thumbnails``.
    """
    cols = {row[1] for row in conn.execute("PRAGMA table_info(recognition_logs)").fetchall()}
    if "thumbnail_enc" not in cols:
        conn.execute("ALTER TABLE recognition_logs ADD COLUMN thumbnail_enc BLOB")


# Registry of migrations: list of (version_int, name_str, migration_fn_or_sql)
MIGRATIONS: List[Tuple[int, str, Any]] = [
    (
        1,
        "initial_schema_baseline",
        """
        -- Baseline tracked in migration system
        SELECT 1;
        """,
    ),
    (
        2,
        "add_model_signature_to_embeddings",
        """
        ALTER TABLE face_embeddings ADD COLUMN model_signature TEXT DEFAULT '';
        """,
    ),
    (
        3,
        "add_model_signature_index",
        """
        CREATE INDEX IF NOT EXISTS idx_face_embeddings_model_sig 
        ON face_embeddings (model_signature);
        """,
    ),
    (
        4,
        "add_retention_and_guest_fields",
        """
        ALTER TABLE persons ADD COLUMN is_guest INTEGER DEFAULT 0;
        ALTER TABLE persons ADD COLUMN expires_at TEXT;
        CREATE INDEX IF NOT EXISTS idx_persons_expires_at ON persons (expires_at);
        """,
    ),
    (
        5,
        "add_consent_audit_fields",
        """
        ALTER TABLE persons ADD COLUMN consent_given_at TEXT;
        ALTER TABLE persons ADD COLUMN consent_version TEXT DEFAULT 'v1.0';
        ALTER TABLE persons ADD COLUMN consent_policy_hash TEXT;
        ALTER TABLE persons ADD COLUMN client_ip_hash TEXT;
        """,
    ),
    (
        6,
        "normalize_persons_expires_at",
        _normalize_persons_expires_at,
    ),
    (
        7,
        "add_scheduler_leases",
        """
        CREATE TABLE IF NOT EXISTS scheduler_leases (
            name TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            expires_at REAL NOT NULL,
            last_run_at TEXT
        );
        """,
    ),
    (
        # Session revocation epochs ([H6] #80): logout bumps a scope's epoch,
        # which invalidates every signed session and token of that scope.
        8,
        "add_auth_state",
        """
        CREATE TABLE IF NOT EXISTS auth_state (
            scope TEXT PRIMARY KEY,
            epoch INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT
        );
        INSERT OR IGNORE INTO auth_state (scope, epoch) VALUES ('admin', 0);
        INSERT OR IGNORE INTO auth_state (scope, epoch) VALUES ('api', 0);
        """,
    ),
    (
        # Encrypted history thumbnails ([H7] #81).
        9,
        "add_recognition_log_thumbnail_enc",
        _add_recognition_log_thumbnail_enc,
    ),
    (
        # Identity gallery cache invalidation ([I2] #85): any change that affects
        # matching gives gallery_state a new random token. A random token, not a
        # counter, so a restored backup can never collide with the cached value.
        10,
        "add_gallery_state",
        """
        CREATE TABLE IF NOT EXISTS gallery_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            token TEXT NOT NULL
        );
        INSERT OR IGNORE INTO gallery_state (id, token) VALUES (1, lower(hex(randomblob(8))));
        CREATE TRIGGER IF NOT EXISTS gallery_on_embedding_insert AFTER INSERT ON face_embeddings
        BEGIN UPDATE gallery_state SET token = lower(hex(randomblob(8))) WHERE id = 1; END;
        CREATE TRIGGER IF NOT EXISTS gallery_on_embedding_update AFTER UPDATE ON face_embeddings
        BEGIN UPDATE gallery_state SET token = lower(hex(randomblob(8))) WHERE id = 1; END;
        CREATE TRIGGER IF NOT EXISTS gallery_on_embedding_delete AFTER DELETE ON face_embeddings
        BEGIN UPDATE gallery_state SET token = lower(hex(randomblob(8))) WHERE id = 1; END;
        CREATE TRIGGER IF NOT EXISTS gallery_on_person_update AFTER UPDATE OF name, expires_at ON persons
        BEGIN UPDATE gallery_state SET token = lower(hex(randomblob(8))) WHERE id = 1; END;
        CREATE TRIGGER IF NOT EXISTS gallery_on_person_delete AFTER DELETE ON persons
        BEGIN UPDATE gallery_state SET token = lower(hex(randomblob(8))) WHERE id = 1; END;
        """,
    ),
    (
        # Erasure tombstones ([H15] #207): one row per erased person, with no
        # personal data, so a backup restore can re-erase them.
        11,
        "add_erasure_ledger",
        """
        CREATE TABLE IF NOT EXISTS erasure_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_fingerprint TEXT NOT NULL UNIQUE,
            erased_at TEXT NOT NULL,
            reason TEXT NOT NULL
        );
        """,
    ),
]


class MigrationService:
    @classmethod
    def init_version_table(cls, conn: sqlite3.Connection) -> None:
        """Create schema_version table if it does not already exist."""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            );
            """
        )
        conn.commit()

    @classmethod
    def get_applied_versions(cls, conn: sqlite3.Connection) -> Dict[int, str]:
        """Return a mapping of version -> applied_at."""
        cls.init_version_table(conn)
        cursor = conn.execute("SELECT version, applied_at FROM schema_version ORDER BY version ASC")
        return {row[0]: row[1] for row in cursor.fetchall()}

    @classmethod
    def get_current_version(cls, conn: sqlite3.Connection) -> int:
        """Return the highest applied migration version, or 0 if none."""
        cls.init_version_table(conn)
        cursor = conn.execute("SELECT MAX(version) FROM schema_version")
        val = cursor.fetchone()[0]
        return val if val is not None else 0

    @classmethod
    def run_migrations(cls, conn: sqlite3.Connection) -> List[int]:
        """Apply all pending migrations in order within transactions.
        
        Returns the list of newly applied version numbers.
        """
        cls.init_version_table(conn)
        applied = cls.get_applied_versions(conn)
        newly_applied: List[int] = []
        pending = [version for version, _name, _action in MIGRATIONS if version not in applied]
        if pending and applied:
            # An existing database is about to change shape: keep a copy to roll back to.
            cls.snapshot_before_migrating(conn, max(applied))

        for version, name, action in MIGRATIONS:
            if version in applied:
                continue

            logger.info("Applying database migration %d: %s", version, name)
            now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

            try:
                if callable(action):
                    action(conn)
                elif isinstance(action, str):
                    conn.executescript(action)
                else:
                    raise ValueError(f"Unsupported migration action type: {type(action)}")

                conn.execute(
                    "INSERT INTO schema_version (version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, now_iso),
                )
                conn.commit()
                newly_applied.append(version)
                logger.info("Successfully applied migration %d: %s", version, name)
            except Exception as exc:
                # Check if failure is due to duplicate column already added manually
                if "duplicate column name" in str(exc).lower():
                    logger.warning(
                        "Column already exists for migration %d (%s), marking as applied: %s",
                        version,
                        name,
                        exc,
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO schema_version (version, name, applied_at) VALUES (?, ?, ?)",
                        (version, name, now_iso),
                    )
                    conn.commit()
                    newly_applied.append(version)
                else:
                    conn.rollback()
                    logger.error("Failed to apply migration %d (%s): %s", version, name, exc)
                    raise

        return newly_applied

    @staticmethod
    def snapshot_before_migrating(conn: sqlite3.Connection, current_version: int):
        """Copy the database next to itself before pending migrations run ([I6] #211).

        Returns the snapshot path, or None for an in-memory database or when the copy
        fails (logged; migrating still goes ahead). Only the newest
        ``SNAPSHOTS_KEPT`` snapshots are kept; older ones are overwritten and removed.
        The copy holds the same data as the database, so it lives in the same
        protected directory and is covered by the same backups and erasure rules.
        """
        row = conn.execute("PRAGMA database_list").fetchone()
        db_path = row[2] if row else ""
        if not db_path:
            return None
        directory = os.path.dirname(os.path.abspath(db_path))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        target = os.path.join(directory, f"{SNAPSHOT_PREFIX}v{current_version}-{stamp}.db")
        try:
            dest = sqlite3.connect(target)
            try:
                conn.backup(dest)
            finally:
                dest.close()
        except sqlite3.Error as exc:
            logger.warning("Could not snapshot the database before migrating: %s", exc)
            return None
        logger.info("Saved a pre-migration copy of the database (schema v%d) as %s", current_version, target)
        from app.secure_files import secure_remove

        snapshots = sorted(glob.glob(os.path.join(directory, f"{SNAPSHOT_PREFIX}v*.db")), key=os.path.getmtime)
        for old in snapshots[:-SNAPSHOTS_KEPT]:
            secure_remove(old)
        return target

    @classmethod
    def get_migration_history(cls, conn: sqlite3.Connection) -> List[Dict[str, Any]]:
        """Return all applied migrations with their details."""
        cls.init_version_table(conn)
        cursor = conn.execute("SELECT version, name, applied_at FROM schema_version ORDER BY version ASC")
        return [
            {"version": row[0], "name": row[1], "applied_at": row[2]}
            for row in cursor.fetchall()
        ]

