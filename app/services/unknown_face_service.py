"""Service for grouping recurrent unknown faces and recommending proactive enrollment ([C14] Issue #39)."""
import base64
import logging
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

from app.services.person_service import PersonService
from app.validators import ValidationError, validate_person_name

log = logging.getLogger(__name__)

SIMILARITY_THRESHOLD = 0.55  # Match threshold for grouping the same unknown visitor
SUGGESTION_MIN_SIGHTINGS = 3  # Suggest enrollment after 3 detections
CLUSTER_TTL_SECONDS = 900  # 15 minutes TTL


class UnknownFaceTracker:
    """In-memory sliding tracker for unrecognized faces seen by the camera.

    Frame-worker threads add faces while request threads list, dismiss, enroll
    and clear, so every access to ``_clusters`` holds ``_lock`` ([I6] #89).
    """

    def __init__(self):
        self._clusters: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.RLock()

    def cleanup_expired(self) -> None:
        """Remove clusters past their TTL. Also run by the maintenance scheduler ([H8] #82)."""
        with self._lock:
            self._cleanup_expired()

    def _cleanup_expired(self) -> None:
        """Remove clusters older than TTL. Caller holds ``_lock``."""
        now = time.time()
        expired_ids = [
            cid for cid, c in self._clusters.items()
            if now - c["last_seen_ts"] > CLUSTER_TTL_SECONDS
        ]
        for cid in expired_ids:
            del self._clusters[cid]

    def add_unknown_face(
        self,
        embedding: np.ndarray,
        crop_bytes: Optional[bytes] = None,
        crop_b64: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Add an unrecognized face embedding and optional crop image to unknown clusters."""
        if embedding is None:
            return None

        emb = np.array(embedding, dtype=np.float32).reshape(1, -1)
        norm = np.linalg.norm(emb)
        if norm > 1e-6:
            emb = emb / norm

        with self._lock:
            return self._add_normalised(emb, crop_bytes, crop_b64)

    def _add_normalised(
        self, emb: np.ndarray, crop_bytes: Optional[bytes], crop_b64: Optional[str]
    ) -> Dict[str, Any]:
        """Match ``emb`` to a cluster or start a new one. Caller holds ``_lock``."""
        self._cleanup_expired()
        now = time.time()
        best_match_id = None
        best_sim = -1.0

        for cid, cluster in self._clusters.items():
            if cluster.get("dismissed"):
                continue
            centroid = cluster["centroid"]
            sim = float(np.dot(emb, centroid.T)[0, 0])
            if sim > best_sim:
                best_sim = sim
                best_match_id = cid

        if best_match_id and best_sim >= SIMILARITY_THRESHOLD:
            cluster = self._clusters[best_match_id]
            cluster["embeddings"].append(emb)
            if len(cluster["embeddings"]) > 20:
                cluster["embeddings"] = cluster["embeddings"][-20:]
            cluster["sightings_count"] += 1
            cluster["last_seen_ts"] = now
            cluster["last_seen_str"] = time.strftime("%H:%M:%S")

            # Update centroid
            stacked = np.vstack(cluster["embeddings"])
            mean_vec = np.mean(stacked, axis=0, keepdims=True)
            c_norm = np.linalg.norm(mean_vec)
            cluster["centroid"] = mean_vec / c_norm if c_norm > 1e-6 else mean_vec

            # Update crop if provided and none existed
            if crop_b64 and not cluster.get("crop_b64"):
                cluster["crop_b64"] = crop_b64
            if crop_bytes and not cluster.get("crop_bytes"):
                cluster["crop_bytes"] = crop_bytes

            log.info(
                "Unknown cluster %s incremented to %d sightings (sim: %.3f)",
                best_match_id, cluster["sightings_count"], best_sim
            )
            return dict(cluster)

        # Create new cluster
        new_id = f"unk_{uuid.uuid4().hex[:8]}"
        new_cluster = {
            "id": new_id,
            "first_seen_ts": now,
            "first_seen_str": time.strftime("%H:%M:%S"),
            "last_seen_ts": now,
            "last_seen_str": time.strftime("%H:%M:%S"),
            "sightings_count": 1,
            "embeddings": [emb],
            "centroid": emb,
            "crop_bytes": crop_bytes,
            "crop_b64": crop_b64,
            "dismissed": False,
        }
        self._clusters[new_id] = new_cluster
        return dict(new_cluster)

    def get_suggestions(self) -> List[Dict[str, Any]]:
        """Return active unknown clusters that meet the minimum sightings threshold."""
        suggestions = []
        with self._lock:
            self._cleanup_expired()
            for cid, cluster in self._clusters.items():
                if cluster.get("dismissed"):
                    continue
                if cluster["sightings_count"] >= SUGGESTION_MIN_SIGHTINGS:
                    suggestions.append({
                        "cluster_id": cid,
                        "sightings_count": cluster["sightings_count"],
                        "first_seen": cluster["first_seen_str"],
                        "last_seen": cluster["last_seen_str"],
                        "thumbnail": cluster.get("crop_b64"),
                        "has_thumbnail": bool(cluster.get("crop_b64") or cluster.get("crop_bytes")),
                    })
        # Sort descending by sighting count
        suggestions.sort(key=lambda s: s["sightings_count"], reverse=True)
        return suggestions

    def enroll_suggestion(
        self,
        cluster_id: str,
        name: str,
        require_face: bool = True,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Convert an unknown cluster directly into a registered person profile.

        The caller must have checked consent ([H12] #162). ``client_ip`` goes into
        the new person's consent record, as in ``POST /api/persons``.

        The cluster is claimed (removed) under the lock before the slow
        registration runs outside it, so two concurrent enrolls of one cluster
        create one person, not two ([I6] #89). If registration fails, the
        cluster is put back so the user can try again.
        """
        clean_name = validate_person_name(name)

        with self._lock:
            cluster = self._clusters.pop(cluster_id, None)
        if not cluster:
            raise ValidationError("Unknown face cluster not found or expired.")

        try:
            new_person = self._register_cluster(cluster_id, cluster, clean_name, require_face, client_ip)
        except BaseException:
            with self._lock:
                self._clusters.setdefault(cluster_id, cluster)
            raise
        return new_person

    @staticmethod
    def _register_cluster(
        cluster_id: str,
        cluster: Dict[str, Any],
        clean_name: str,
        require_face: bool,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Register ``cluster`` as a person. Runs without the lock (DB, encryption, model)."""

        # Prepare photo bytes
        photo_bytes = cluster.get("crop_bytes")
        if not photo_bytes and cluster.get("crop_b64"):
            b64_str = cluster["crop_b64"]
            if "," in b64_str:
                b64_str = b64_str.split(",", 1)[1]
            try:
                photo_bytes = base64.b64decode(b64_str)
            except Exception:
                photo_bytes = None

        if not photo_bytes:
            # Generate a 160x160 neutral portrait JPEG placeholder if image crop wasn't saved
            blank = np.full((160, 160, 3), 70, dtype=np.uint8)
            cv2.circle(blank, (80, 65), 35, (160, 160, 160), -1)
            cv2.ellipse(blank, (80, 145), (55, 35), 0, 0, 180, (160, 160, 160), -1)
            _, encoded = cv2.imencode(".jpg", blank)
            photo_bytes = encoded.tobytes()
            require_face = False

        photo_list = [(
            photo_bytes,
            "jpg",
            {"source": "unknown_suggestion", "cluster_id": cluster_id, "sightings": cluster["sightings_count"]},
        )]

        return PersonService.create_person(
            name=clean_name,
            photo_list=photo_list,
            require_face=require_face,
            client_ip=client_ip,
        )

    def dismiss_suggestion(self, cluster_id: str) -> bool:
        """Dismiss a suggestion cluster so it won't be shown again."""
        with self._lock:
            if cluster_id in self._clusters:
                self._clusters[cluster_id]["dismissed"] = True
                return True
            return False

    def clear(self) -> int:
        """Clear all stored unknown clusters."""
        with self._lock:
            count = len(self._clusters)
            self._clusters.clear()
            return count


# Singleton instance
_unknown_tracker = UnknownFaceTracker()


def get_unknown_tracker() -> UnknownFaceTracker:
    return _unknown_tracker

