"""Conditions for the recognition evaluation (#222): perturbations, yaw, local manifest.

Three things the harness (``app/services/recognition_eval.py``) slices results by:

* **Synthetic conditions.** Deterministic, seeded image perturbations applied
  to *probe* photos only (enrolment stays clean): lighting, blur, distance
  (low resolution), in-plane rotation, occlusion and JPEG noise. Results on them
  are labelled SYNTHETIC: they model a webcam's conditions, they do not measure
  them.
* **Yaw bins.** Real photos grouped by head yaw *estimated* from the five
  detector landmarks. It is an estimate, not ground truth.
* **Local consented set.** :func:`load_manifest` reads
  ``data/eval/local/manifest.csv``, whose columns label each photo's lighting,
  angle, distance, glasses, occlusion and age group (see
  ``docs/testing-and-evaluation.md`` §7 for the capture and consent protocol).

No models and no Flask app are needed here.
"""
from __future__ import annotations

import csv
import math
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np


@dataclass(frozen=True)
class FaceGeometry:
    """Where the face is in the clean photo: box (x, y, w, h) and 5 landmarks.

    Landmarks are YuNet's order: right eye, left eye, nose tip, right and left
    mouth corners, as (x, y) pixels.
    """

    box: Tuple[float, float, float, float]
    landmarks: np.ndarray  # (5, 2)

    @property
    def short_side(self) -> float:
        return float(min(self.box[2], self.box[3]))


Perturb = Callable[[np.ndarray, FaceGeometry, np.random.Generator], np.ndarray]


@dataclass(frozen=True)
class Condition:
    name: str
    family: str  # lighting, blur, distance, rotation, occlusion, noise
    description: str
    apply: Perturb


def stable_seed(*parts: object) -> int:
    """A seed that is the same in every process and Python version (unlike ``hash``)."""
    return zlib.crc32("|".join(str(p) for p in parts).encode("utf-8"))


def _gamma(gamma: float) -> Perturb:
    table = np.clip(((np.arange(256) / 255.0) ** gamma) * 255.0 + 0.5, 0, 255).astype(np.uint8)

    def apply(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
        return cv2.LUT(image, table)

    return apply


def _low_contrast(factor: float) -> Perturb:
    def apply(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
        mean = image.reshape(-1, image.shape[-1]).mean(axis=0) if image.ndim == 3 else image.mean()
        out = mean + factor * (image.astype(np.float32) - mean)
        return np.clip(out + 0.5, 0, 255).astype(np.uint8)

    return apply


def _gaussian_blur(sigma: float) -> Perturb:
    def apply(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
        return cv2.GaussianBlur(image, (0, 0), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REFLECT)

    return apply


def _motion_blur(length: int) -> Perturb:
    """A straight blur of ``length`` pixels in a seeded random direction."""

    def apply(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
        kernel = np.zeros((length, length), np.float32)
        kernel[length // 2, :] = 1.0
        angle = float(rng.uniform(0.0, 180.0))
        centre = ((length - 1) / 2.0, (length - 1) / 2.0)
        kernel = cv2.warpAffine(kernel, cv2.getRotationMatrix2D(centre, angle, 1.0), (length, length))
        kernel /= max(float(kernel.sum()), 1e-6)
        return cv2.filter2D(image, -1, kernel, borderType=cv2.BORDER_REFLECT)

    return apply


def _face_resolution(face_px: int) -> Perturb:
    """Downscale so the face's shorter side is ``face_px``, then upscale back.

    Models a face seen from further away: the detail is gone but the frame size
    the detector sees is unchanged. A face already that small is left as is.
    """

    def apply(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
        scale = face_px / max(face.short_side, 1.0)
        if scale >= 1.0:
            return image.copy()
        h, w = image.shape[:2]
        small = cv2.resize(image, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
        return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)

    return apply


def _rotation(degrees: float) -> Perturb:
    """In-plane rotation by ``degrees`` about the face centre, in a seeded random direction."""

    def apply(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
        x, y, w, h = face.box
        sign = 1.0 if rng.random() < 0.5 else -1.0
        matrix = cv2.getRotationMatrix2D((x + w / 2.0, y + h / 2.0), sign * degrees, 1.0)
        return cv2.warpAffine(
            image, matrix, (image.shape[1], image.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        )

    return apply


def _eye_distance(face: FaceGeometry) -> float:
    return float(max(np.linalg.norm(face.landmarks[1] - face.landmarks[0]), 1.0))


def _glasses_band(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
    """A dark band across both eyes, like sunglasses."""
    eyes = face.landmarks[:2]
    d = _eye_distance(face)
    cy = float(eyes[:, 1].mean())
    x0, x1 = float(eyes[:, 0].min()) - 0.5 * d, float(eyes[:, 0].max()) + 0.5 * d
    y0, y1 = cy - 0.25 * d, cy + 0.25 * d
    return _fill(image, x0, y0, x1, y1, 25)


def _lower_face_box(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
    """A grey box from just below the nose tip to the chin, like a mask or a hand."""
    x, y, w, h = face.box
    nose_y = float(face.landmarks[2, 1])
    return _fill(image, x, nose_y + 0.1 * _eye_distance(face), x + w, y + h, 128)


def _fill(image: np.ndarray, x0: float, y0: float, x1: float, y1: float, value: int) -> np.ndarray:
    out = image.copy()
    h, w = out.shape[:2]
    c0, c1 = int(np.clip(round(x0), 0, w)), int(np.clip(round(x1), 0, w))
    r0, r1 = int(np.clip(round(y0), 0, h)), int(np.clip(round(y1), 0, h))
    out[r0:r1, c0:c1] = value
    return out


def _jpeg(quality: int) -> Perturb:
    def apply(image: np.ndarray, face: FaceGeometry, rng: np.random.Generator) -> np.ndarray:
        ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise RuntimeError("JPEG encoding failed.")
        return cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)

    return apply


CONDITIONS: Tuple[Condition, ...] = (
    Condition("gamma_0.5", "lighting", "gamma 0.5 (over-exposed)", _gamma(0.5)),
    Condition("gamma_2.0", "lighting", "gamma 2.0 (dim)", _gamma(2.0)),
    Condition("low_contrast_0.4", "lighting", "contrast scaled to 40%", _low_contrast(0.4)),
    Condition("gauss_s2", "blur", "Gaussian blur, sigma 2 px", _gaussian_blur(2.0)),
    Condition("motion_9px", "blur", "motion blur, 9 px, random direction", _motion_blur(9)),
    Condition("face_96", "distance", "face downscaled to 96 px", _face_resolution(96)),
    Condition("face_48", "distance", "face downscaled to 48 px", _face_resolution(48)),
    Condition("face_24", "distance", "face downscaled to 24 px", _face_resolution(24)),
    Condition("rot_15", "rotation", "in-plane rotation of 15 degrees, random direction", _rotation(15.0)),
    Condition("rot_30", "rotation", "in-plane rotation of 30 degrees, random direction", _rotation(30.0)),
    Condition("glasses_band", "occlusion", "dark band across the eyes", _glasses_band),
    Condition("lower_face_box", "occlusion", "box over the face below the nose", _lower_face_box),
    Condition("jpeg_q30", "noise", "JPEG quality 30", _jpeg(30)),
)
CONDITIONS_BY_NAME: Dict[str, Condition] = {c.name: c for c in CONDITIONS}


def apply_condition(name: str, image: np.ndarray, face: FaceGeometry, *, seed: int, image_key: str) -> np.ndarray:
    """Perturb one probe photo. The same (name, seed, image_key) always gives the same bytes."""
    condition = CONDITIONS_BY_NAME.get(name)
    if condition is None:
        raise KeyError(f"Unknown condition {name!r}; known: {', '.join(CONDITIONS_BY_NAME)}.")
    rng = np.random.default_rng(stable_seed(seed, name, image_key))
    return condition.apply(image, face, rng)


# --- Yaw ------------------------------------------------------------------

YAW_BINS: Tuple[Tuple[str, float, float], ...] = (
    ("|yaw| < 15", 0.0, 15.0),
    ("15-30", 15.0, 30.0),
    ("30-45", 30.0, 45.0),
    (">= 45", 45.0, math.inf),
)


def estimate_yaw(landmarks: Sequence[Sequence[float]]) -> float:
    """Head yaw in degrees, *estimated* from the 5 detector landmarks.

    The nose tip's offset from the eye midpoint, along the eye line (so in-plane
    roll does not count as yaw), divided by half the eye distance, is taken as
    sin(yaw). It is a coarse geometric estimate: 0 for a frontal face, its sign
    says which way the head turned. Returns NaN when the eyes coincide.
    """
    lm = np.asarray(landmarks, dtype=np.float64).reshape(5, 2)
    right_eye, left_eye, nose = lm[0], lm[1], lm[2]
    axis = left_eye - right_eye
    dist = float(np.linalg.norm(axis))
    if dist < 1e-6:
        return float("nan")
    offset = float(np.dot(nose - (right_eye + left_eye) / 2.0, axis / dist))
    return math.degrees(math.asin(float(np.clip(offset / (dist / 2.0), -1.0, 1.0))))


def yaw_bin(yaw: float) -> Optional[str]:
    """The label of the bin ``|yaw|`` falls in, or None for NaN."""
    if yaw != yaw:
        return None
    a = abs(yaw)
    for label, lo, hi in YAW_BINS:
        if lo <= a < hi:
            return label
    return YAW_BINS[-1][0]


# --- Local consented manifest --------------------------------------------

MANIFEST_NAME = "manifest.csv"
SLICE_COLUMNS: Tuple[str, ...] = ("lighting", "angle", "distance", "glasses", "occlusion", "age_group")
MANIFEST_COLUMNS: Tuple[str, ...] = ("path", "person", "role", *SLICE_COLUMNS, "consent_ref")
MANIFEST_ROLES = ("enroll", "probe", "impostor")
UNSPECIFIED = "unspecified"
NOT_MEASURED = "not measured"


class ManifestError(ValueError):
    """The manifest exists but cannot be used. Every problem is listed with its line."""


@dataclass(frozen=True)
class ManifestRow:
    path: Path  # absolute, inside the local set's folder
    relative: str  # as written in the manifest (posix separators)
    person: str
    role: str  # enroll / probe / impostor
    attributes: Dict[str, str]  # one value per SLICE_COLUMNS entry
    consent_ref: str


def _unsafe_path(text: str) -> bool:
    return (
        PurePosixPath(text).is_absolute()
        or PureWindowsPath(text).is_absolute()
        or bool(PureWindowsPath(text).drive)
        or ".." in PurePosixPath(text.replace("\\", "/")).parts
    )


def load_manifest(root: Path) -> Optional[List[ManifestRow]]:
    """Rows of ``<root>/manifest.csv``, or None when there is no manifest.

    Paths must be relative and stay inside ``root``; every photo must exist;
    every row needs a person, a role (enroll, probe or impostor) and a consent
    reference. Empty condition values become ``unspecified``. A manifest with
    any bad row is rejected as a whole (:class:`ManifestError`), so results are
    never computed from a silently partial set.
    """
    manifest = Path(root) / MANIFEST_NAME
    if not manifest.is_file():
        return None
    base = Path(root).resolve()
    with manifest.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in MANIFEST_COLUMNS if c not in header]
        if missing:
            raise ManifestError(f"{manifest}: missing column(s): {', '.join(missing)}.")
        rows: List[ManifestRow] = []
        errors: List[str] = []
        for line, raw in enumerate(reader, start=2):
            row = {(k or "").strip(): (v or "").strip() for k, v in raw.items() if k is not None}
            problems = []
            rel = row.get("path", "")
            full: Optional[Path] = None
            if not rel:
                problems.append("empty path")
            elif _unsafe_path(rel):
                problems.append(f"path {rel!r} must be relative and stay inside the folder")
            else:
                full = (base / rel.replace("\\", "/")).resolve()
                if base != full and base not in full.parents:
                    problems.append(f"path {rel!r} leaves the folder")
                elif not full.is_file():
                    problems.append(f"photo {rel!r} not found")
            role = row.get("role", "").lower()
            if role not in MANIFEST_ROLES:
                problems.append(f"role {row.get('role', '')!r} is not one of {', '.join(MANIFEST_ROLES)}")
            if not row.get("person"):
                problems.append("empty person")
            if not row.get("consent_ref"):
                problems.append("empty consent_ref (every photo needs recorded consent)")
            if problems:
                errors.append(f"line {line}: " + "; ".join(problems))
                continue
            rows.append(
                ManifestRow(
                    path=full,  # type: ignore[arg-type]  # set whenever there is no problem
                    relative=rel.replace("\\", "/"),
                    person=row["person"],
                    role=role,
                    attributes={c: (row.get(c) or UNSPECIFIED) for c in SLICE_COLUMNS},
                    consent_ref=row["consent_ref"],
                )
            )
    if errors:
        raise ManifestError(f"{manifest}: {len(errors)} bad row(s):\n" + "\n".join(errors))
    if not rows:
        raise ManifestError(f"{manifest}: no rows.")
    return rows
