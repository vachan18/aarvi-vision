"""Compare SFace fp32 vs int8 and OpenCV DNN vs ONNX Runtime (benchmark only, #225).

    python scripts/eval/benchmark_models.py [--runs 50] [--sface-int8 path/to/sface_int8.onnx]

Nothing here modifies the production pipeline or adds runtime dependencies:
``onnxruntime`` and ``int8`` model files are optional. Any arm whose runtime
or model file is absent is reported as ``not available`` while the OpenCV DNN
``fp32`` baseline still runs.

Writes ``report.json`` and ``report.md`` to ``data/eval/reports/<UTC>-models/``.
"""
from __future__ import annotations

import argparse
import importlib
import json
import platform
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.services.face_detector import FaceDetector, largest_face  # noqa: E402
from app.services.face_recognizer import FaceRecognizer  # noqa: E402
from scripts.eval.benchmark_pipeline import time_stage  # noqa: E402

DEFAULT_IMAGE = ROOT / "tests" / "data" / "sample_face.jpg"


def l2_normalize(vec: np.ndarray) -> np.ndarray:
    """Return a unit-length 1-D float32 embedding."""
    flat = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(flat))
    return flat / norm if norm > 1e-6 else flat


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two embeddings."""
    ua, ub = l2_normalize(a), l2_normalize(b)
    return float(np.dot(ua, ub))


def prepare_sface_blob(aligned_bgr: np.ndarray) -> np.ndarray:
    """Convert an aligned 112x112 BGR crop into SFace's NCHW float32 input tensor."""
    return cv2.dnn.blobFromImage(
        aligned_bgr,
        scalefactor=1.0,
        size=(112, 112),
        mean=(0.0, 0.0, 0.0),
        swapRB=False,
        crop=False,
    ).astype(np.float32)


def load_ort_session(model_path: Path, *, threads: Optional[int] = None) -> Optional[Any]:
    """Return an ``onnxruntime.InferenceSession`` on CPU, or ``None`` if unavailable."""
    try:
        ort = importlib.import_module("onnxruntime")
    except ImportError:
        return None
    opts = ort.SessionOptions()
    if threads is not None and threads > 0:
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
    return ort.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])


def _measure_peak_bytes(fn) -> int:
    tracemalloc.start()
    try:
        fn()
        _, peak = tracemalloc.get_traced_memory()
        return int(peak)
    finally:
        tracemalloc.stop()


def benchmark_opencv_arm(
    model_path: Path,
    aligned_bgr: np.ndarray,
    *,
    runs: int,
    warmup: int,
    reference_embedding: Optional[np.ndarray] = None,
) -> Tuple[Dict[str, Any], np.ndarray]:
    """Benchmark SFace via OpenCV DNN on an aligned 112x112 face crop."""
    net = cv2.dnn.readNetFromONNX(str(model_path))
    blob = prepare_sface_blob(aligned_bgr)

    def _infer() -> np.ndarray:
        net.setInput(blob)
        return net.forward()

    timing = time_stage(_infer, runs=runs, warmup=warmup)
    peak_bytes = _measure_peak_bytes(_infer)
    embedding = l2_normalize(_infer())
    result: Dict[str, Any] = {
        "status": "ok",
        "runtime": "opencv_dnn",
        "model": model_path.name,
        "timing": timing,
        "peak_traced_kib": round(peak_bytes / 1024.0, 2),
    }
    if reference_embedding is not None:
        result["cosine_to_opencv_fp32"] = round(cosine_similarity(embedding, reference_embedding), 6)
    return result, embedding


def benchmark_ort_arm(
    session: Any,
    model_path: Path,
    aligned_bgr: np.ndarray,
    *,
    runs: int,
    warmup: int,
    reference_embedding: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Benchmark SFace via ONNX Runtime on an aligned 112x112 face crop."""
    input_name = session.get_inputs()[0].name
    blob = prepare_sface_blob(aligned_bgr)

    def _infer() -> np.ndarray:
        return session.run(None, {input_name: blob})[0]

    timing = time_stage(_infer, runs=runs, warmup=warmup)
    peak_bytes = _measure_peak_bytes(_infer)
    embedding = l2_normalize(_infer())
    result: Dict[str, Any] = {
        "status": "ok",
        "runtime": "onnxruntime",
        "model": model_path.name,
        "timing": timing,
        "peak_traced_kib": round(peak_bytes / 1024.0, 2),
    }
    if reference_embedding is not None:
        result["cosine_to_opencv_fp32"] = round(cosine_similarity(embedding, reference_embedding), 6)
    return result


def unavailable(reason: str) -> Dict[str, Any]:
    return {"status": "not available", "reason": reason}


def run_comparison(
    *,
    image_path: Path = DEFAULT_IMAGE,
    sface_fp32_path: Optional[Path] = None,
    sface_int8_path: Optional[Path] = None,
    runs: int = 50,
    warmup: int = 5,
    threads: Optional[int] = None,
    ort_loader=load_ort_session,
) -> Dict[str, Any]:
    """Run all available runtime/precision arms and return the structured report."""
    fp32_path = sface_fp32_path or Path(Config.SFACE_MODEL_PATH)
    if not fp32_path.is_file():
        raise FileNotFoundError(f"SFace fp32 model not found: {fp32_path}")

    image_bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise ValueError(f"Could not read benchmark image: {image_path}")

    detector = FaceDetector(Config.YUNET_MODEL_PATH)
    faces = detector.detect_faces(image_bgr)
    face = largest_face(faces)
    if face is None:
        raise ValueError(f"No face detected in benchmark image: {image_path}")

    recognizer = FaceRecognizer(str(fp32_path))
    with recognizer._lock:  # noqa: SLF001 - benchmark extracts the shared 112x112 aligned crop once
        aligned = recognizer._recognizer.alignCrop(image_bgr, face["raw_face"])
    if aligned is None or aligned.size == 0:
        raise ValueError("Face alignment produced an empty crop.")

    arms: Dict[str, Dict[str, Any]] = {}
    fp32_cv, ref_emb = benchmark_opencv_arm(fp32_path, aligned, runs=runs, warmup=warmup)
    fp32_cv["cosine_to_opencv_fp32"] = 1.0
    arms["opencv_dnn_fp32"] = fp32_cv

    if sface_int8_path is not None and sface_int8_path.is_file():
        int8_cv, _ = benchmark_opencv_arm(
            sface_int8_path, aligned, runs=runs, warmup=warmup, reference_embedding=ref_emb
        )
        arms["opencv_dnn_int8"] = int8_cv
    else:
        arms["opencv_dnn_int8"] = unavailable("no --sface-int8 model provided")

    ort_fp32_sess = ort_loader(fp32_path, threads=threads)
    if ort_fp32_sess is not None:
        arms["onnxruntime_fp32"] = benchmark_ort_arm(
            ort_fp32_sess, fp32_path, aligned, runs=runs, warmup=warmup, reference_embedding=ref_emb
        )
    else:
        arms["onnxruntime_fp32"] = unavailable("onnxruntime is not installed")

    if sface_int8_path is not None and sface_int8_path.is_file():
        ort_int8_sess = ort_loader(sface_int8_path, threads=threads)
        if ort_int8_sess is not None:
            arms["onnxruntime_int8"] = benchmark_ort_arm(
                ort_int8_sess, sface_int8_path, aligned, runs=runs, warmup=warmup, reference_embedding=ref_emb
            )
        else:
            arms["onnxruntime_int8"] = unavailable("onnxruntime is not installed")
    else:
        arms["onnxruntime_int8"] = unavailable("no --sface-int8 model provided")

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "opencv": cv2.__version__,
            "platform": platform.platform(),
            "threads": threads,
        },
        "runs": runs,
        "warmup": warmup,
        "image": str(image_path),
        "arms": arms,
    }


def format_markdown(report: Dict[str, Any]) -> str:
    lines = [
        "# Model Comparison Report (Benchmark Only, #225)",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **OpenCV:** {report['environment']['opencv']} | **Python:** {report['environment']['python']}",
        f"- **Runs:** {report['runs']} (warmup {report['warmup']})",
        "",
        "| Arm | Status | Mean (ms) | p50 (ms) | p95 (ms) | CPU/call (ms) | Peak Traced (KiB) | Cosine vs OpenCV fp32 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, arm in report["arms"].items():
        if arm.get("status") != "ok":
            lines.append(f"| `{name}` | not available ({arm.get('reason', '')}) | — | — | — | — | — | — |")
            continue
        t = arm["timing"]
        cos = arm.get("cosine_to_opencv_fp32", "—")
        lines.append(
            f"| `{name}` | ok | {t['mean_ms']} | {t['p50_ms']} | {t['p95_ms']} | "
            f"{t['cpu_ms_per_call']} | {arm['peak_traced_kib']} | {cos} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark SFace fp32 vs int8 and OpenCV DNN vs ONNX Runtime.")
    parser.add_argument("--image", type=Path, default=DEFAULT_IMAGE, help="Input image containing a face.")
    parser.add_argument("--sface-fp32", type=Path, default=None, help="Override SFace fp32 ONNX path.")
    parser.add_argument("--sface-int8", type=Path, default=None, help="Optional SFace int8 ONNX path.")
    parser.add_argument("--runs", type=int, default=50, help="Measured iterations per arm.")
    parser.add_argument("--warmup", type=int, default=5, help="Warmup iterations per arm.")
    parser.add_argument("--threads", type=int, default=None, help="Optional ONNX Runtime thread cap.")
    parser.add_argument("--out", type=Path, default=None, help="Output directory for report.json and report.md.")
    args = parser.parse_args(argv)

    if args.runs < 1 or args.warmup < 0:
        parser.error("--runs must be >= 1 and --warmup >= 0")

    report = run_comparison(
        image_path=args.image,
        sface_fp32_path=args.sface_fp32,
        sface_int8_path=args.sface_int8,
        runs=args.runs,
        warmup=args.warmup,
        threads=args.threads,
    )
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out_dir = args.out or (ROOT / "data" / "eval" / "reports" / f"{stamp}-models")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    md = format_markdown(report)
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"Wrote {out_dir / 'report.json'} and {out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
