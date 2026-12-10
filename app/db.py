"""SQLite database layer with foreign key enforcement and safe initialization."""
import os
import sqlite3
from typing import Optional
from flask import Flask, current_app, g

from app.services.migration_service import MigrationService


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS persons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    is_guest INTEGER DEFAULT 0,
    expires_at TEXT,
    consent_given_at TEXT,
    consent_version TEXT DEFAULT 'v1.0',
    consent_policy_hash TEXT,
    client_ip_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS facial_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    file_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata TEXT,
    FOREIGN KEY (person_id) REFERENCES persons (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS face_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    facial_image_id INTEGER,
    embedding BLOB NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    model_signature TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (person_id) REFERENCES persons (id) ON DELETE CASCADE,
    FOREIGN KEY (facial_image_id) REFERENCES facial_images (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS recognition_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER,
    timestamp TEXT NOT NULL,
    confidence REAL,
    expression TEXT,
    thumbnail_enc BLOB,
    FOREIGN KEY (person_id) REFERENCES persons (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_facial_images_person_id ON facial_images (person_id);
CREATE INDEX IF NOT EXISTS idx_persons_name ON persons (name);
CREATE INDEX IF NOT EXISTS idx_face_embeddings_person_id ON face_embeddings (person_id);
CREATE INDEX IF NOT EXISTS idx_recognition_logs_timestamp ON recognition_logs (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_logs_person_id ON recognition_logs (person_id);
"""


def connect(db_path: str, **kwargs) -> sqlite3.Connection:
    """Open the database with the pragmas every connection needs.

    ``secure_delete`` overwrites deleted rows with zeros, so an erased person's
    name, consent record or embedding does not linger in free pages ([H15] #207).
    Every connection sets it, including migrations and restores ([I6] #211).
    """
    conn = sqlite3.connect(db_path, **kwargs)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA secure_delete = ON;")
    return conn


def get_db() -> sqlite3.Connection:
    """Return a database connection for the current request context."""
    if "db" not in g:
        db_path = current_app.config["DATABASE_PATH"]
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        conn = connect(db_path, detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


def close_db(e: Optional[BaseException] = None) -> None:
    """Close the database connection at the end of the request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app: Flask) -> None:
    """Initialize database directories and create tables safely on startup."""
    data_dir = app.config.get("DATA_DIR")
    if data_dir:
        os.makedirs(data_dir, exist_ok=True)

    upload_dir = app.config.get("UPLOAD_DIR")
    if upload_dir:
        os.makedirs(upload_dir, exist_ok=True)

    db_path = app.config["DATABASE_PATH"]
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)

    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        # Run automated database migrations ([D5] Issue #46)
        MigrationService.run_migrations(conn)
    finally:
        conn.close()


def init_app(app: Flask) -> None:
    """Register database teardown and run safe schema initialization."""
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db(app)
