"""Ensure local ONNX model weights exist for face detection, recognition, and expressions.

Every model is pinned to an OpenCV Zoo commit and a SHA-256 ([N1] #116). A file
whose hash does not match, already on disk or freshly downloaded, is never used:
an existing one is replaced, and a bad download stops the build (exit code 1),
because a swapped model could silently match the wrong people.
"""
import argparse
import os
import sys
import urllib.request

# Run as a script, the repo root is not on sys.path yet; the pins live in the app.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app.model_integrity import MODELS, OPENCV_ZOO_COMMIT, sha256_of  # noqa: E402

__all__ = ["MODELS", "OPENCV_ZOO_COMMIT", "ModelIntegrityError", "ensure_models", "sha256_of", "verify_models"]


class ModelIntegrityError(RuntimeError):
    """A downloaded model does not match its pinned SHA-256."""


def _download(url: str, dest: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (AARVI-model-download)"})
    # URLs are hardcoded https:// OpenCV Zoo links, so no file:// or custom schemes.
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out_f:  # nosec B310
        for chunk in iter(lambda: resp.read(64 * 1024), b""):
            out_f.write(chunk)


def verify_models(models_dir: str = None) -> list:
    """Problems with the models already on disk, without downloading anything."""
    models_dir = models_dir or os.path.join(_ROOT, "models")
    problems = []
    for filename, (_url, expected) in MODELS.items():
        path = os.path.join(models_dir, filename)
        if not os.path.isfile(path):
            problems.append(f"{filename} is missing")
        elif sha256_of(path) != expected:
            problems.append(f"{filename} does not match its pinned SHA-256")
    return problems


def ensure_models(models_dir: str = None, download=_download, strict: bool = False) -> None:
    """Download any missing or mismatching model. With ``strict``, a failed download is an error."""
    if models_dir is None:
        models_dir = os.path.join(_ROOT, "models")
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
            if os.path.exists(partial):
                os.remove(partial)
            if strict:
                raise ModelIntegrityError(f"{filename}: download failed ({exc}).") from exc
            # A network failure leaves no model; the app reports it as unavailable.
            print(f"[WARNING] Could not download {filename}: {exc}", file=sys.stderr)
            continue

        actual = sha256_of(partial)
        if actual != expected:
            os.remove(partial)
            raise ModelIntegrityError(
                f"{filename}: downloaded SHA-256 {actual} does not match the pinned {expected}."
            )
        os.replace(partial, target_path)
        print(f"[DOWNLOADED] {filename} (SHA-256 verified)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--strict", action="store_true", help="fail (exit 1) when a model cannot be downloaded"
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="download nothing; fail (exit 1) unless every model is present and matches its pin",
    )
    args = parser.parse_args(argv)
    if args.verify_only:
        problems = verify_models()
        for problem in problems:
            print(f"[ERROR] {problem}", file=sys.stderr)
        if problems:
            return 1
        print(f"[OK] All {len(MODELS)} models match their pinned SHA-256")
        return 0
    try:
        ensure_models(strict=args.strict)
    except ModelIntegrityError as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
