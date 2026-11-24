"""Ensure local ONNX model weights exist for face detection, recognition, and expressions.

Every model is pinned to an OpenCV Zoo commit and a SHA-256 ([N1] #116). A file
whose hash does not match, already on disk or freshly downloaded, is never used:
an existing one is replaced, and a bad download stops the build (exit code 1),
because a swapped model could silently match the wrong people.
"""
import hashlib
import os
import sys
import urllib.request

# opencv/opencv_zoo commit that holds all three files (verified against models/ on 2026-11-24).
OPENCV_ZOO_COMMIT = "f12e12798e8314f7c074a6656816c048dcc95b7a"
_BASE = f"https://github.com/opencv/opencv_zoo/raw/{OPENCV_ZOO_COMMIT}/models"

# filename: (url, sha256)
MODELS = {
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
}


class ModelIntegrityError(RuntimeError):
    """A downloaded model does not match its pinned SHA-256."""


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dest: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (AARVI-model-download)"})
    # URLs are hardcoded https:// OpenCV Zoo links, so no file:// or custom schemes.
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out_f:  # nosec B310
        for chunk in iter(lambda: resp.read(64 * 1024), b""):
            out_f.write(chunk)


def ensure_models(models_dir: str = None, download=_download) -> None:
    if models_dir is None:
        models_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
    os.makedirs(models_dir, exist_ok=True)

    for filename, (url, expected) in MODELS.items():
        target_path = os.path.join(models_dir, filename)
        if os.path.isfile(target_path):
            if sha256_of(target_path) == expected:
                print(f"[OK] {filename} matches its pinned SHA-256")
                continue
            print(f"[REPLACING] {filename} does not match its pinned SHA-256", file=sys.stderr)

        print(f"[DOWNLOADING] {filename} from OpenCV Zoo @ {OPENCV_ZOO_COMMIT[:7]}...")
        partial = target_path + ".part"
        try:
            download(url, partial)
        except Exception as exc:
            # A network failure leaves no model; the app reports it as unavailable.
            print(f"[WARNING] Could not download {filename}: {exc}", file=sys.stderr)
            if os.path.exists(partial):
                os.remove(partial)
            continue

        actual = sha256_of(partial)
        if actual != expected:
            os.remove(partial)
            raise ModelIntegrityError(
                f"{filename}: downloaded SHA-256 {actual} does not match the pinned {expected}."
            )
        os.replace(partial, target_path)
        print(f"[DOWNLOADED] {filename} (SHA-256 verified)")


if __name__ == "__main__":
    try:
        ensure_models()
    except ModelIntegrityError as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        sys.exit(1)
