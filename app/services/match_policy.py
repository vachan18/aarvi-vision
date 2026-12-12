"""The one place that turns a gallery score into a recognition decision.

Live recognition (``recognition_service``) and the offline evaluation harness
(``recognition_eval``) both call :func:`classify`, so the error rates the harness
measures are the error rates of the code that runs in production.

A face is ``recognized`` only when every check passes:

* the best person's score reaches ``threshold`` (which scales with gallery size
  when adaptive thresholding is enabled, #223);
* it beats the runner-up person by at least ``min_margin`` (a look-alike in
  the gallery makes the name unsafe to say, #95, #223);
* the face is at least ``min_face_px`` on its shorter side (tiny faces give
  unreliable embeddings, #223);
* when enabled, the face crop's Laplacian sharpness meets ``min_sharpness``
  (blurry frames are held as ``uncertain``, #223).

A face that fails a check but still scores at least ``uncertain_lower`` is
``uncertain``: its name is never shown or spoken. Anything lower is ``unknown``.
The values come from ``docs/testing-and-evaluation.md`` §4, where the harness
results that chose them are recorded.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple, Union

import cv2
import numpy as np

RECOGNIZED = "recognized"
UNCERTAIN = "uncertain"
UNKNOWN = "unknown"

# Defaults when a config value is missing. app/config.py holds the same numbers;
# keep them equal (tests/test_match_policy.py checks it).
DEFAULT_THRESHOLD = 0.51
DEFAULT_UNCERTAIN_LOWER = 0.40
DEFAULT_MIN_MARGIN = 0.05
DEFAULT_MIN_FACE_PX = 48
DEFAULT_MIN_SHARPNESS = 0.0
DEFAULT_ADAPTIVE_THRESHOLD = True

# Calibrated (gallery_size, threshold) anchors from docs/testing-and-evaluation.md §4.3:
# lowest threshold meeting FAR and misidentification <= 0.1% at k=4.
GALLERY_THRESHOLD_ANCHORS: Tuple[Tuple[int, float], ...] = (
    (10, 0.44),
    (50, 0.51),
    (200, 0.57),
)
MAX_ADAPTIVE_THRESHOLD = 0.85


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def threshold_for_gallery(
    gallery_size: int,
    *,
    base_threshold: float = DEFAULT_THRESHOLD,
) -> float:
    """Return the calibrated cosine threshold for a gallery of ``gallery_size`` people.

    Interpolates linearly in ``log10(gallery_size)`` across the measured §4.3
    anchors (10 -> 0.44, 50 -> 0.51, 200 -> 0.57) and extrapolates conservatively
    above 200 (capped at :data:`MAX_ADAPTIVE_THRESHOLD`). Empty galleries fall back
    to ``base_threshold``.
    """
    if gallery_size <= 0:
        return float(base_threshold)
    first_g, first_t = GALLERY_THRESHOLD_ANCHORS[0]
    if gallery_size <= first_g:
        return first_t
    log_g = math.log10(gallery_size)
    for (g0, t0), (g1, t1) in zip(GALLERY_THRESHOLD_ANCHORS, GALLERY_THRESHOLD_ANCHORS[1:]):
        if gallery_size <= g1:
            frac = (log_g - math.log10(g0)) / (math.log10(g1) - math.log10(g0))
            return round(t0 + frac * (t1 - t0), 4)
    (g0, t0), (g1, t1) = GALLERY_THRESHOLD_ANCHORS[-2], GALLERY_THRESHOLD_ANCHORS[-1]
    slope = (t1 - t0) / (math.log10(g1) - math.log10(g0))
    extrapolated = t1 + slope * (log_g - math.log10(g1))
    return round(min(MAX_ADAPTIVE_THRESHOLD, extrapolated), 4)


def face_sharpness(
    image_bgr: np.ndarray,
    box: Union[Mapping[str, Any], Tuple[float, float, float, float]],
) -> Optional[float]:
    """Compute Laplacian variance on the face crop as a lightweight blur/quality signal.

    Returns ``None`` if the crop is empty or invalid.
    """
    if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
        return None
    if isinstance(box, Mapping):
        bx = int(box.get("x", 0))
        by = int(box.get("y", 0))
        bw = int(box.get("width", 0))
        bh = int(box.get("height", 0))
    else:
        bx, by, bw, bh = (int(v) for v in box[:4])
    ih, iw = image_bgr.shape[:2]
    x1, y1 = max(0, bx), max(0, by)
    x2, y2 = min(iw, bx + bw), min(ih, by + bh)
    if x2 <= x1 or y2 <= y1:
        return None
    crop = image_bgr[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


@dataclass(frozen=True)
class MatchPolicy:
    """Thresholds for one recognition decision."""

    threshold: float = DEFAULT_THRESHOLD
    uncertain_lower: float = DEFAULT_UNCERTAIN_LOWER
    min_margin: float = DEFAULT_MIN_MARGIN
    min_face_px: int = DEFAULT_MIN_FACE_PX
    min_sharpness: float = DEFAULT_MIN_SHARPNESS

    def __post_init__(self) -> None:
        if not -1.0 <= self.uncertain_lower <= self.threshold <= 1.0:
            raise ValueError(
                "Match policy needs -1 <= uncertain_lower <= threshold <= 1, "
                f"got uncertain_lower={self.uncertain_lower}, threshold={self.threshold}."
            )
        if self.min_margin < 0 or self.min_face_px < 0 or self.min_sharpness < 0:
            raise ValueError("min_margin, min_face_px, and min_sharpness must not be negative.")

    @classmethod
    def from_config(
        cls,
        config: Mapping[str, Any],
        *,
        gallery_size: Optional[int] = None,
    ) -> "MatchPolicy":
        configured_threshold = float(config.get("RECOGNITION_COSINE_THRESHOLD", DEFAULT_THRESHOLD))
        uncertain_lower = float(config.get("RECOGNITION_UNCERTAIN_LOWER", DEFAULT_UNCERTAIN_LOWER))
        adaptive = _as_bool(config.get("RECOGNITION_ADAPTIVE_THRESHOLD", DEFAULT_ADAPTIVE_THRESHOLD))
        if (
            gallery_size is not None
            and adaptive
            and abs(configured_threshold - DEFAULT_THRESHOLD) < 1e-9
        ):
            threshold = max(
                uncertain_lower,
                threshold_for_gallery(gallery_size, base_threshold=configured_threshold),
            )
        else:
            threshold = configured_threshold
        return cls(
            threshold=threshold,
            uncertain_lower=uncertain_lower,
            min_margin=float(config.get("RECOGNITION_MIN_MARGIN", DEFAULT_MIN_MARGIN)),
            min_face_px=int(config.get("RECOGNITION_MIN_FACE_PX", DEFAULT_MIN_FACE_PX)),
            min_sharpness=float(config.get("RECOGNITION_MIN_SHARPNESS", DEFAULT_MIN_SHARPNESS)),
        )


def classify(
    similarity: Optional[float],
    runner_up_similarity: Optional[float],
    face_px: Optional[float],
    policy: MatchPolicy,
    *,
    sharpness: Optional[float] = None,
) -> str:
    """Decide ``recognized``, ``uncertain`` or ``unknown`` for one face.

    ``similarity`` is None when the gallery is empty. ``runner_up_similarity`` is
    None when only one person is enrolled. ``face_px`` is the shorter side of
    the face box; None skips the size check. ``sharpness`` is the Laplacian
    variance of the face crop; None skips the sharpness check.
    """
    if similarity is None or similarity < policy.uncertain_lower:
        return UNKNOWN
    if similarity < policy.threshold:
        return UNCERTAIN
    # The tolerance lets a margin exactly at the limit pass despite float rounding.
    if runner_up_similarity is not None and similarity - runner_up_similarity < policy.min_margin - 1e-9:
        return UNCERTAIN
    if face_px is not None and face_px < policy.min_face_px:
        return UNCERTAIN
    if sharpness is not None and sharpness < policy.min_sharpness:
        return UNCERTAIN
    return RECOGNIZED
