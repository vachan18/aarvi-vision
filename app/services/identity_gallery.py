"""In-memory, vectorised identity gallery with DB-driven invalidation ([I2] #85).

Recognition used to re-read and decode every embedding from SQLite on every
frame, then call ``cv2.FaceRecognizerSF.match`` once per centroid and once per
exemplar in a Python loop. The gallery is now built once into matrices and
reused until something that affects matching changes:

* **Data changes.** SQLite triggers (migration 10) set ``gallery_state.token``
  to a new random value on every insert, update or delete of an embedding, and
  on every rename, expiry change or deletion of a person. That covers every
  write path, including re-indexing, retention purges and raw SQL, and a
  backup restore brings its own token. Each frame reads that one row; there is
  no embeddings query on a cache hit.
* **Time.** A profile leaves the gallery when its ``expires_at`` passes, with
  no write ([H8] #82). The snapshot keeps the earliest future expiry and is
  rebuilt once it is reached.
* **Model or database.** A different model signature or database path never
  reuses a snapshot.

Matching gives the same decisions as the old loop: per person, the best of the
cosine similarity to the centroid and to the nearest exemplar, and the first
person (lowest id) wins a tie. Each match also carries the runner-up person's
score, so ``match_policy`` can refuse to name a face that two people fit
almost equally well (#95).
"""
from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np
from flask import current_app

from app.db import get_db
from app.services import retention_service

log = logging.getLogger(__name__)

EMBEDDING_DIM = 128


def _l2_normalise_rows(matrix: np.ndarray) -> np.ndarray:
    """Normalise each row to unit length; zero rows stay zero (as OpenCV's ``normalize`` does)."""
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms > 0)


def mean_centroid(embeddings: List[np.ndarray]) -> np.ndarray:
    """L2-normalised mean of one person's embeddings, shape (1, 128).

    Shared by the live gallery and the evaluation harness so both score a
    person the same way.
    """
    mean_vec = np.mean(np.vstack(embeddings), axis=0, keepdims=True)
    norm = np.linalg.norm(mean_vec)
    return mean_vec / norm if norm > 1e-6 else mean_vec


@dataclass(frozen=True)
class GalleryMatch:
    """Best gallery entry for one probe, and the runner-up person's score."""

    index: int
    similarity: float
    runner_up_index: Optional[int] = None  # None when only one person is enrolled
    runner_up_similarity: Optional[float] = None


@dataclass(frozen=True)
class GallerySnapshot:
    """Immutable matrices for one version of the gallery. Safe to share across threads."""

    token: Optional[str]
    model_signature: str
    database_path: str
    next_expiry: Optional[str]
    person_ids: Tuple[int, ...]
    names: Tuple[str, ...]
    photos_count: Tuple[int, ...]
    exemplars: np.ndarray  # (N, 128), unit rows, grouped by person
    offsets: np.ndarray  # (P,), first exemplar row of each person
    centroids: np.ndarray  # (P, 128), unit rows

    def __len__(self) -> int:
        return len(self.person_ids)

    @classmethod
    def from_identities(
        cls,
        identities: List[dict],
        *,
        token: Optional[str],
        model_signature: str,
        database_path: str,
        next_expiry: Optional[str],
    ) -> "GallerySnapshot":
        """Build from ``PersonService.get_registered_identities_gallery()`` output."""
        exemplar_rows: List[np.ndarray] = []
        offsets: List[int] = []
        centroids: List[np.ndarray] = []
        for identity in identities:
            offsets.append(len(exemplar_rows))
            exemplar_rows.extend(np.asarray(e, dtype=np.float32).reshape(EMBEDDING_DIM) for e in identity["embeddings"])
            centroids.append(np.asarray(identity["centroid"], dtype=np.float32).reshape(EMBEDDING_DIM))

        def stack(rows: List[np.ndarray]) -> np.ndarray:
            if not rows:
                return np.zeros((0, EMBEDDING_DIM), dtype=np.float32)
            matrix = _l2_normalise_rows(np.vstack(rows).astype(np.float32))
            matrix.setflags(write=False)
            return matrix

        offsets_array = np.asarray(offsets, dtype=np.intp)
        offsets_array.setflags(write=False)
        return cls(
            token=token,
            model_signature=model_signature,
            database_path=database_path,
            next_expiry=next_expiry,
            person_ids=tuple(int(i["person_id"]) for i in identities),
            names=tuple(i["name"] for i in identities),
            photos_count=tuple(int(i["photos_count"]) for i in identities),
            exemplars=stack(exemplar_rows),
            offsets=offsets_array,
            centroids=stack(centroids),
        )

    def match(self, probes: np.ndarray) -> List[Optional[GalleryMatch]]:
        """Best person for each probe row, or ``None`` for every probe when the gallery is empty."""
        probes = np.asarray(probes, dtype=np.float32).reshape(-1, EMBEDDING_DIM)
        if len(self) == 0 or probes.shape[0] == 0:
            return [None] * probes.shape[0]
        unit_probes = _l2_normalise_rows(probes)
        # Nearest exemplar per person: max over each person's slice of rows.
        exemplar_best = np.maximum.reduceat(unit_probes @ self.exemplars.T, self.offsets, axis=1)
        per_person = np.maximum(exemplar_best, unit_probes @ self.centroids.T)
        best = np.argmax(per_person, axis=1)  # first maximum, i.e. lowest person id, like the old loop
        rows = np.arange(per_person.shape[0])
        if per_person.shape[1] < 2:
            return [GalleryMatch(int(b), float(per_person[row, b])) for row, b in zip(rows, best)]
        others = per_person.copy()
        others[rows, best] = -np.inf
        second = np.argmax(others, axis=1)
        return [
            GalleryMatch(int(b), float(per_person[row, b]), int(s), float(per_person[row, s]))
            for row, b, s in zip(rows, best, second)
        ]


_snapshot: Optional[GallerySnapshot] = None
_rebuild_lock = threading.Lock()


def _read_token(db: sqlite3.Connection) -> Optional[str]:
    try:
        row = db.execute("SELECT token FROM gallery_state WHERE id = 1").fetchone()
    except sqlite3.OperationalError:
        return None  # Not migrated yet: never trust a snapshot.
    return row[0] if row else None


def _next_expiry(db: sqlite3.Connection, now_iso: str) -> Optional[str]:
    row = db.execute(
        "SELECT MIN(expires_at) FROM persons WHERE expires_at IS NOT NULL AND expires_at != '' AND expires_at > ?",
        (now_iso,),
    ).fetchone()
    return row[0] if row and row[0] else None


def _is_current(
    snapshot: Optional[GallerySnapshot], token: Optional[str], model_signature: str, database_path: str, now_iso: str
) -> bool:
    return (
        snapshot is not None
        and token is not None
        and snapshot.token == token
        and snapshot.model_signature == model_signature
        and snapshot.database_path == database_path
        and (snapshot.next_expiry is None or now_iso < snapshot.next_expiry)
    )


def get_gallery(model_signature: str) -> GallerySnapshot:
    """The current gallery snapshot, rebuilt only when the data, the model or the time requires it."""
    global _snapshot
    from app.services.person_service import PersonService

    db = get_db()
    database_path = current_app.config["DATABASE_PATH"]
    now_iso = retention_service.to_storage_iso(retention_service.utc_now())

    token = _read_token(db)
    snapshot = _snapshot
    if _is_current(snapshot, token, model_signature, database_path, now_iso):
        return snapshot

    with _rebuild_lock:  # One thread rebuilds; the others wait and reuse its result.
        token = _read_token(db)  # Read before the rows: a write during the build forces another rebuild.
        snapshot = _snapshot
        if _is_current(snapshot, token, model_signature, database_path, now_iso):
            return snapshot
        identities = PersonService.get_registered_identities_gallery(model_signature=model_signature)
        snapshot = GallerySnapshot.from_identities(
            identities,
            token=token,
            model_signature=model_signature,
            database_path=database_path,
            next_expiry=_next_expiry(db, now_iso),
        )
        _snapshot = snapshot
        log.debug("Identity gallery rebuilt: %d people, %d exemplars", len(snapshot), snapshot.exemplars.shape[0])
        return snapshot


def invalidate() -> None:
    """Drop the cached snapshot; the next frame rebuilds it."""
    global _snapshot
    with _rebuild_lock:
        _snapshot = None
