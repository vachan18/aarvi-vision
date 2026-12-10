"""Face embeddings encrypted at rest ([H9] Issue #145).

An SFace embedding (128 float32 values) is a biometric template, so it is stored
sealed with AES-256-GCM under a subkey of the photo key
(``image_encryption_service.seal``). The AAD binds each blob to its row's
``person_id`` and ``facial_image_id``: a blob copied onto another person's row
does not decrypt.

Rows written before #145 hold the raw 512 plaintext bytes. They stay readable
until ``migrate_plaintext_embeddings`` encrypts them, which runs at startup and
after every backup restore and is safe to re-run.
"""
import logging
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from flask import Flask

from app.services.image_encryption_service import (
    KEYRING_EXTENSION,
    PhotoKey,
    PhotoKeyring,
    is_sealed,
    seal,
    sealed_key_id,
    unseal,
)

log = logging.getLogger(__name__)

EMBEDDING_MAGIC = b"AEREMB1\0"
_LABEL = b"aarvi-embedding-at-rest:v1"
EMBEDDING_DIM = 128
PLAINTEXT_LENGTH = EMBEDDING_DIM * 4


def _aad(person_id: int, facial_image_id: Optional[int]) -> bytes:
    return f"person={int(person_id)};image={int(facial_image_id or 0)}".encode("ascii")


def _as_bytes(embedding: Any) -> bytes:
    raw = np.asarray(embedding, dtype=np.float32).tobytes() if not isinstance(embedding, bytes) else embedding
    if len(raw) != PLAINTEXT_LENGTH:
        raise ValueError(f"An embedding must be {EMBEDDING_DIM} float32 values, got {len(raw)} bytes.")
    return raw


def is_encrypted(blob: bytes) -> bool:
    return is_sealed(bytes(blob), EMBEDDING_MAGIC)


def key_id_of(blob: bytes) -> Optional[bytes]:
    return sealed_key_id(bytes(blob), EMBEDDING_MAGIC)


def seal_embedding(
    embedding: Any,
    person_id: int,
    facial_image_id: Optional[int],
    key: Optional[PhotoKey] = None,
    keyring: Optional[PhotoKeyring] = None,
) -> bytes:
    """Encrypt an embedding (ndarray or its 512 raw bytes) for one database row."""
    return seal(_as_bytes(embedding), EMBEDDING_MAGIC, _LABEL, _aad(person_id, facial_image_id), key, keyring)


def open_embedding_bytes(
    blob: bytes,
    person_id: int,
    facial_image_id: Optional[int],
    keyring: Optional[PhotoKeyring] = None,
) -> bytes:
    """The 512 plaintext bytes of a stored embedding (sealed, or legacy plaintext)."""
    blob = bytes(blob)
    if is_sealed(blob, EMBEDDING_MAGIC):
        return unseal(blob, EMBEDDING_MAGIC, _LABEL, _aad(person_id, facial_image_id), keyring)
    if len(blob) == PLAINTEXT_LENGTH:
        return blob
    raise ValueError("Stored embedding is neither encrypted nor a valid plaintext embedding.")


def open_embedding(
    blob: bytes,
    person_id: int,
    facial_image_id: Optional[int],
    keyring: Optional[PhotoKeyring] = None,
) -> np.ndarray:
    """A stored embedding as a (1, 128) float32 array."""
    raw = open_embedding_bytes(blob, person_id, facial_image_id, keyring)
    return np.frombuffer(raw, dtype=np.float32).reshape(1, EMBEDDING_DIM)


def _iter_rows(conn: sqlite3.Connection, batch_size: int):
    last_id = 0
    while True:
        rows = conn.execute(
            "SELECT id, person_id, facial_image_id, embedding FROM face_embeddings "
            "WHERE id > ? ORDER BY id LIMIT ?",
            (last_id, batch_size),
        ).fetchall()
        if not rows:
            return
        yield [tuple(r) for r in rows]
        last_id = rows[-1][0]


def migrate_plaintext_embeddings(
    conn: sqlite3.Connection, key: PhotoKey, batch_size: int = 500
) -> Dict[str, Any]:
    """Encrypt every plaintext embedding row in batches, then VACUUM away the old pages.

    Idempotent: encrypted rows are skipped, and the UPDATE only applies to a row
    that still holds its plaintext. A malformed row is reported, never rewritten.
    """
    result: Dict[str, Any] = {"encrypted": 0, "invalid": []}
    for rows in _iter_rows(conn, batch_size):
        for emb_id, person_id, image_id, blob in rows:
            blob = bytes(blob)
            if is_sealed(blob, EMBEDDING_MAGIC):
                continue
            if len(blob) != PLAINTEXT_LENGTH:
                result["invalid"].append(emb_id)
                continue
            conn.execute(
                "UPDATE face_embeddings SET embedding = ? WHERE id = ? AND embedding = ?",
                (seal_embedding(blob, person_id, image_id, key=key), emb_id, blob),
            )
            result["encrypted"] += 1
        conn.commit()

    if result["invalid"]:
        log.error("%d face embedding row(s) are malformed and were left untouched: ids %s",
                  len(result["invalid"]), result["invalid"][:20])
    if result["encrypted"]:
        log.info("Encrypted %d plaintext face embedding(s) at rest (#145).", result["encrypted"])
        try:
            # Rewrite the file so freed pages that held the plaintext templates are gone.
            conn.execute("VACUUM")
        except sqlite3.OperationalError as exc:
            log.warning("VACUUM after the embedding migration failed (%s); run VACUUM manually.", exc)
    return result


def run_embedding_migration(app: Flask, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Run ``migrate_plaintext_embeddings`` on the app database with the primary key."""
    from app.db import connect

    keyring = app.extensions[KEYRING_EXTENSION]
    conn = connect(db_path or app.config["DATABASE_PATH"])
    try:
        return migrate_plaintext_embeddings(conn, keyring.primary)
    finally:
        conn.close()


def reencrypt_embeddings(
    conn: sqlite3.Connection, keyring: PhotoKeyring, batch_size: int = 500
) -> Tuple[int, List[str]]:
    """Re-encrypt every embedding not under the primary key (rotation, legacy plaintext).

    Returns (re-encrypted count, labels of rows that could not be decrypted).
    """
    reencrypted = 0
    failed: List[str] = []
    for rows in _iter_rows(conn, batch_size):
        for emb_id, person_id, image_id, blob in rows:
            blob = bytes(blob)
            if key_id_of(blob) == keyring.primary.key_id:
                continue
            try:
                raw = open_embedding_bytes(blob, person_id, image_id, keyring)
            except ValueError as exc:
                log.warning("Could not re-encrypt face embedding %s: %s", emb_id, exc)
                failed.append(f"face embedding {emb_id}")
                continue
            conn.execute(
                "UPDATE face_embeddings SET embedding = ? WHERE id = ?",
                (seal_embedding(raw, person_id, image_id, key=keyring.primary), emb_id),
            )
            reencrypted += 1
        conn.commit()
    return reencrypted, failed


def scan_embeddings(conn: sqlite3.Connection, keyring: PhotoKeyring) -> Dict[str, List[int]]:
    """Classify embedding rows by key, decrypting each to prove it is readable."""
    stats: Dict[str, List[int]] = {
        "current": [], "previous": [], "unknown_key": [], "plaintext": [], "unreadable": [],
    }
    for rows in _iter_rows(conn, 500):
        for emb_id, person_id, image_id, blob in rows:
            blob = bytes(blob)
            kid = key_id_of(blob)
            if kid is None:
                stats["plaintext" if len(blob) == PLAINTEXT_LENGTH else "unreadable"].append(emb_id)
                continue
            if keyring.find(kid) is None:
                stats["unknown_key"].append(emb_id)
                continue
            try:
                open_embedding_bytes(blob, person_id, image_id, keyring)
            except ValueError:
                stats["unreadable"].append(emb_id)
                continue
            stats["current" if kid == keyring.primary.key_id else "previous"].append(emb_id)
    return stats
