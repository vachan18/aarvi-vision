"""The one place that turns a gallery score into a recognition decision.

Live recognition (``recognition_service``) and the offline evaluation harness
(``recognition_eval``) both call :func:`classify`, so the error rates the harness
measures are the error rates of the code that runs in production.

A face is ``recognized`` only when every check passes:

* the best person's score reaches ``threshold``;
* it beats the runner-up person by at least ``min_margin`` (a look-alike in
  the gallery makes the name unsafe to say, #95);
* the face is at least ``min_face_px`` on its shorter side (tiny faces give
  unreliable embeddings).

A face that fails a check but still scores at least ``uncertain_lower`` is
``uncertain``: its name is never shown or spoken. Anything lower is ``unknown``.
The values come from ``docs/testing-and-evaluation.md`` §4, where the harness
results that chose them are recorded.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional

RECOGNIZED = "recognized"
UNCERTAIN = "uncertain"
UNKNOWN = "unknown"

# Defaults when a config value is missing. app/config.py holds the same numbers;
# keep them equal (tests/test_match_policy.py checks it).
DEFAULT_THRESHOLD = 0.51
DEFAULT_UNCERTAIN_LOWER = 0.40
DEFAULT_MIN_MARGIN = 0.05
DEFAULT_MIN_FACE_PX = 0  # off: the evaluation could not measure it (docs §4)


@dataclass(frozen=True)
class MatchPolicy:
    """Thresholds for one recognition decision."""

    threshold: float = DEFAULT_THRESHOLD
    uncertain_lower: float = DEFAULT_UNCERTAIN_LOWER
    min_margin: float = DEFAULT_MIN_MARGIN
    min_face_px: int = DEFAULT_MIN_FACE_PX

    def __post_init__(self) -> None:
        if not -1.0 <= self.uncertain_lower <= self.threshold <= 1.0:
            raise ValueError(
                "Match policy needs -1 <= uncertain_lower <= threshold <= 1, "
                f"got uncertain_lower={self.uncertain_lower}, threshold={self.threshold}."
            )
        if self.min_margin < 0 or self.min_face_px < 0:
            raise ValueError("min_margin and min_face_px must not be negative.")

    @classmethod
    def from_config(cls, config: Mapping[str, Any]) -> "MatchPolicy":
        return cls(
            threshold=float(config.get("RECOGNITION_COSINE_THRESHOLD", DEFAULT_THRESHOLD)),
            uncertain_lower=float(config.get("RECOGNITION_UNCERTAIN_LOWER", DEFAULT_UNCERTAIN_LOWER)),
            min_margin=float(config.get("RECOGNITION_MIN_MARGIN", DEFAULT_MIN_MARGIN)),
            min_face_px=int(config.get("RECOGNITION_MIN_FACE_PX", DEFAULT_MIN_FACE_PX)),
        )


def classify(
    similarity: Optional[float],
    runner_up_similarity: Optional[float],
    face_px: Optional[float],
    policy: MatchPolicy,
) -> str:
    """Decide ``recognized``, ``uncertain`` or ``unknown`` for one face.

    ``similarity`` is None when the gallery is empty. ``runner_up_similarity`` is
    None when only one person is enrolled. ``face_px`` is the shorter side of
    the face box; None skips the size check.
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
    return RECOGNIZED
