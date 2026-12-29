"""Pinned ONNX model weights and their integrity check ([N1] #116, [I6] #211).

The single source of the pins: ``scripts/download_models.py`` downloads and
verifies against this table at build time, and production startup verifies the
files the app is configured to load, so a model swapped on disk after the build
(which could silently match the wrong people) stops the app instead.

Keep this module free of heavy imports: the build script loads it before the
application's dependencies matter.
"""
import hashlib
import os
from typing import Dict, List, Mapping, Tuple

# opencv/opencv_zoo commit holding the YuNet, SFace, and FER files.
OPENCV_ZOO_COMMIT = "f12e12798e8314f7c074a6656816c048dcc95b7a"
_BASE = f"https://github.com/opencv/opencv_zoo/raw/{OPENCV_ZOO_COMMIT}/models"

# filename: (url, sha256)
MODELS: Dict[str, Tuple[str, str]] = {
    "face_detection_yunet_2023mar.onnx": (
        f"{_BASE}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "face_recognition_sface_2021dec.onnx": (
        f"{_BASE}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
    "facial_expression_recognition_mobilefacenet_2022july.onnx": (
        f"{_BASE}/facial_expression_recognition/facial_expression_recognition_mobilefacenet_2022july.onnx",
        "4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9",
    ),
    "face_antispoofing_minifasnet_v2se.onnx": (
        "https://github.com/facenox/face-antispoof-onnx/releases/download/"
        "v1.0.0/best_model.onnx",
        "af2381b88f38769222ed93379e12444e2a50814575de1c46170de570c55a42b6",
    ),
}

MODEL_PATH_SETTINGS = (
    "YUNET_MODEL_PATH",
    "SFACE_MODEL_PATH",
    "FER_MODEL_PATH",
    "PAD_MODEL_PATH",
)

# (path, size, mtime) -> sha256, so repeated app starts in one process hash once.
_HASH_CACHE: Dict[Tuple[str, int, float], str] = {}


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cached_sha256(path: str) -> str:
    stat = os.stat(path)
    key = (os.path.abspath(path), stat.st_size, stat.st_mtime)
    if key not in _HASH_CACHE:
        _HASH_CACHE[key] = sha256_of(path)
    return _HASH_CACHE[key]


def check_configured_models(config: Mapping) -> Tuple[List[str], List[str]]:
    """Return (tampered, missing) messages for the model files the app will load.

    A file whose name is not in the pin table (a deliberately configured custom
    model) is not checked.
    """
    tampered: List[str] = []
    missing: List[str] = []
    for setting in MODEL_PATH_SETTINGS:
        path = config.get(setting)
        if not path:
            continue
        name = os.path.basename(path)
        if name not in MODELS:
            continue
        if not os.path.isfile(path):
            missing.append(f"{setting}: {name} is missing")
            continue
        if _cached_sha256(path) != MODELS[name][1]:
            tampered.append(f"{setting}: {name} does not match its pinned SHA-256")
    return tampered, missing
