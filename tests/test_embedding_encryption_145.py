"""[H9] Issue #145: face embeddings are encrypted at rest and bound to their row."""
import sqlite3

import numpy as np
import pytest

from app.db import get_db
from app.services import embedding_crypto
from app.services.embedding_crypto import (
    PLAINTEXT_LENGTH,
    is_encrypted,
    key_id_of,
    open_embedding,
    run_embedding_migration,
    seal_embedding,
)
from app.services.image_encryption_service import ImageEncryptionService, PhotoKey
from tests.biometric_helpers import enroll, gallery_centroids, make_app


def _raw_rows(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT id, person_id, facial_image_id, embedding FROM face_embeddings").fetchall()
    finally:
        conn.close()


def test_new_embedding_is_stored_encrypted_and_decrypts_to_the_same_vector(app):
    with app.app_context():
        pid, image_id, vec = enroll("Ada", seed=1)
        blob = get_db().execute("SELECT embedding FROM face_embeddings WHERE person_id = ?", (pid,)).fetchone()[0]
        assert len(blob) != PLAINTEXT_LENGTH and is_encrypted(blob)
        assert vec.tobytes() not in blob
        assert np.array_equal(open_embedding(blob, pid, image_id)[0], vec)


def test_blob_is_bound_to_its_person_and_photo(app):
    with app.app_context():
        pid, image_id, _ = enroll("Ada", seed=1)
        blob = get_db().execute("SELECT embedding FROM face_embeddings WHERE person_id = ?", (pid,)).fetchone()[0]
        with pytest.raises(ValueError):
            open_embedding(blob, pid + 1, image_id)
        with pytest.raises(ValueError):
            open_embedding(blob, pid, image_id + 1)


def test_blob_copied_onto_another_person_is_never_matched(app):
    with app.app_context():
        a, _, _ = enroll("Ada", seed=1)
        b, _, _ = enroll("Ben", seed=2)
        db = get_db()
        stolen = db.execute("SELECT embedding FROM face_embeddings WHERE person_id = ?", (a,)).fetchone()[0]
        db.execute("UPDATE face_embeddings SET embedding = ? WHERE person_id = ?", (stolen, b))
        db.commit()
        centroids = gallery_centroids()
    assert a in centroids
    assert b not in centroids  # Ben's row fails to decrypt and is skipped, not matched as Ada.


def test_plaintext_rows_are_migrated_and_matching_is_unchanged(app):
    with app.app_context():
        people = [enroll(f"Legacy {i}", seed=10 + i, plaintext=True) for i in range(3)]
        before = gallery_centroids()  # Legacy plaintext rows stay readable until migrated.
    assert len(before) == 3

    result = run_embedding_migration(app)
    assert result == {"encrypted": 3, "invalid": []}
    rows = _raw_rows(app.config["DATABASE_PATH"])
    assert rows and all(is_encrypted(blob) for *_, blob in rows)

    with app.app_context():
        after = gallery_centroids()
    assert before.keys() == after.keys()
    for pid, _, _ in people:
        assert np.array_equal(before[pid], after[pid])

    # Idempotent: a second run changes nothing.
    assert run_embedding_migration(app) == {"encrypted": 0, "invalid": []}
    assert _raw_rows(app.config["DATABASE_PATH"]) == rows


def test_migration_runs_at_startup_and_leaves_no_plaintext_in_the_file(tmp_path):
    data_dir = tmp_path / "data"
    app = make_app(data_dir)
    with app.app_context():
        _, _, vec = enroll("Legacy", seed=5, plaintext=True)
    db_file = data_dir / "test.db"
    assert vec.tobytes() in db_file.read_bytes()

    make_app(data_dir)  # Restart: the startup migration encrypts and VACUUMs.
    assert all(is_encrypted(blob) for *_, blob in _raw_rows(str(db_file)))
    assert vec.tobytes() not in db_file.read_bytes()


def test_malformed_row_is_reported_and_left_alone(app):
    with app.app_context():
        pid, _, _ = enroll("Broken", seed=3, plaintext=True)
        get_db().execute("UPDATE face_embeddings SET embedding = ? WHERE person_id = ?", (b"short", pid))
        get_db().commit()
    result = run_embedding_migration(app)
    assert result["encrypted"] == 0 and len(result["invalid"]) == 1
    with app.app_context():
        assert gallery_centroids() == {}  # Skipped, not a crash.


def test_seal_rejects_a_wrong_sized_vector(app):
    with app.app_context():
        with pytest.raises(ValueError, match="128 float32"):
            seal_embedding(np.zeros(64, dtype=np.float32), 1, 1)


def test_embedding_under_previous_key_is_readable_then_reencrypted(tmp_path):
    old_dir = tmp_path / "data"
    app = make_app(old_dir, ENCRYPTION_KEY="old-key")
    with app.app_context():
        pid, _, _ = enroll("Ada", seed=1)
        before = gallery_centroids()

    rotated = make_app(old_dir, ENCRYPTION_KEY="new-key", ENCRYPTION_KEY_PREVIOUS="old-key")
    with rotated.app_context():
        assert np.array_equal(gallery_centroids()[pid], before[pid])  # Mid-rotation: still matches.
        result = ImageEncryptionService.reencrypt_all()
        assert result["embeddings_reencrypted"] == 1 and result["failed"] == []
        blob = get_db().execute("SELECT embedding FROM face_embeddings").fetchone()[0]
        assert key_id_of(blob) == PhotoKey.from_secret(b"new-key").key_id

    # After the rotation the old key is no longer needed.
    with make_app(old_dir, ENCRYPTION_KEY="new-key").app_context():
        assert np.array_equal(gallery_centroids()[pid], before[pid])


def test_scan_classifies_every_row(app):
    with app.app_context():
        enroll("Current", seed=1)
        enroll("Legacy", seed=2, plaintext=True)
        enroll("Foreign", seed=3)
        db = get_db()
        foreign = PhotoKey.from_secret(b"someone-elses-key")
        pid, image_id = db.execute(
            "SELECT person_id, facial_image_id FROM face_embeddings ORDER BY id DESC LIMIT 1"
        ).fetchone()
        db.execute(
            "UPDATE face_embeddings SET embedding = ? WHERE person_id = ?",
            (seal_embedding(np.ones(128, dtype=np.float32), pid, image_id, key=foreign), pid),
        )
        db.commit()
        stats = embedding_crypto.scan_embeddings(db, ImageEncryptionService.get_keyring())
    assert {k: len(v) for k, v in stats.items()} == {
        "current": 1, "previous": 0, "unknown_key": 1, "plaintext": 1, "unreadable": 0,
    }
