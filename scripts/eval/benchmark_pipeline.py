"""Measure where time, CPU and memory go in the recognition pipeline (#221).

    python scripts/eval/benchmark_pipeline.py [--runs 50] [--image path/to/frame.jpg]

Every stage runs the production classes (YuNet ``FaceDetector``, SFace
``FaceRecognizer``, ``ExpressionClassifier``, ``GallerySnapshot`` and the full
``RecognitionService.recognize_faces``), so the numbers describe the code that
serves ``/api/recognize``. Nothing here changes the pipeline.

Frames are synthetic compositions: the probe photo (``tests/data/sample_face.jpg``
by default) scaled to half the frame height and centred on a grey frame of each
size. Pass ``--image`` to time a real camera frame as well.

Writes ``report.json`` and ``report.md`` to ``data/eval/reports/<UTC time>-pipeline/``.
Read the results with docs/recognition-pipeline.md.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import platform
import sys
import tempfile
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.services.expressions import ExpressionClassifier  # noqa: E402
from app.services.face_detector import FaceDetector, largest_face  # noqa: E402
from app.services.face_recognizer import FaceRecognizer  # noqa: E402

DEFAULT_IMAGE = ROOT / "tests" / "data" / "sample_face.jpg"
DEFAULT_SIZES = "640x480,1280x720,1920x1080"
DETECT_CAPS = (640, 480)
# Identities x 5 photos: 10, 100, 1 000 and 10 000 exemplars.
GALLERY_IDENTITIES = (2, 20, 200, 2000)
JPEG_QUALITY = 85  # what the browser sends (frontend/src/features/live-vision/frames.ts)


# ---------------------------------------------------------------- measurement helpers

def summarize(samples_ms: Sequence[float]) -> Dict[str, float]:
    """Latency summary in milliseconds. Percentiles use linear interpolation."""
    if not samples_ms:
        raise ValueError("summarize needs at least one sample")
    arr = np.asarray(samples_ms, dtype=np.float64)
    return {
        "n": int(arr.size),
        "mean_ms": round(float(arr.mean()), 3),
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "p99_ms": round(float(np.percentile(arr, 99)), 3),
        "min_ms": round(float(arr.min()), 3),
        "max_ms": round(float(arr.max()), 3),
    }


def time_stage(fn: Callable[[], Any], runs: int, warmup: int) -> Dict[str, Any]:
    """Wall latency per call, CPU time per call, and CPU/wall ratio.

    A ratio above 1 means the stage used more than one core (OpenCV's own
    threads); ``process_time`` counts every thread of the process.
    """
    for _ in range(warmup):
        fn()
    samples: List[float] = []
    cpu_start, wall_start = time.process_time(), time.perf_counter()
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    cpu_s, wall_s = time.process_time() - cpu_start, time.perf_counter() - wall_start
    out = summarize(samples)
    out["cpu_ms_per_call"] = round(cpu_s * 1000.0 / runs, 3)
    out["cpu_per_wall"] = round(cpu_s / wall_s, 2) if wall_s > 0 else None
    return out


def memory_bytes() -> Dict[str, Optional[int]]:
    """Current and peak resident memory of this process, from the standard library.

    Linux and macOS report only the peak (``getrusage``); Windows reports both
    (``GetProcessMemoryInfo``). Values are None where the OS gives nothing.
    """
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return {"rss": int(counters.WorkingSetSize), "peak_rss": int(counters.PeakWorkingSetSize)}
        return {"rss": None, "peak_rss": None}
    try:
        import resource
    except ImportError:
        return {"rss": None, "peak_rss": None}
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # ru_maxrss is KiB on Linux and bytes on macOS.
    return {"rss": None, "peak_rss": int(peak if sys.platform == "darwin" else peak * 1024)}


def compose_frame(face: np.ndarray, width: int, height: int, face_frac: float = 0.5) -> np.ndarray:
    """A grey ``width`` x ``height`` BGR frame with ``face`` scaled to ``face_frac`` of its height."""
    if width < 20 or height < 20:
        raise ValueError("frame must be at least 20x20")
    frame = np.full((height, width, 3), 128, dtype=np.uint8)
    side = max(1, min(int(height * face_frac), width, height))
    scale = side / max(face.shape[:2])
    fw, fh = max(1, round(face.shape[1] * scale)), max(1, round(face.shape[0] * scale))
    resized = cv2.resize(face, (fw, fh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    y, x = (height - fh) // 2, (width - fw) // 2
    frame[y:y + fh, x:x + fw] = resized
    return frame


def cap_long_side(image: np.ndarray, max_side: int) -> Tuple[np.ndarray, float]:
    """Downscale so the longer side is at most ``max_side``; returns (image, scale)."""
    h, w = image.shape[:2]
    longest = max(h, w)
    if longest <= max_side:
        return image, 1.0
    scale = max_side / longest
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    return cv2.resize(image, size, interpolation=cv2.INTER_AREA), scale


def frame_payload(frame: np.ndarray) -> str:
    """The base64 JPEG a browser sends for this frame (without the data-URL prefix)."""
    ok, enc = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return base64.b64encode(enc.tobytes()).decode("ascii")


def decode_payload(payload: str) -> np.ndarray:
    raw = np.frombuffer(base64.b64decode(payload), dtype=np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("payload is not a decodable image")
    return image


def sha256_prefix(path: str) -> Optional[str]:
    if not os.path.isfile(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- stages

class Models:
    """One instance of each production model, built straight from Config."""

    def __init__(self) -> None:
        self.detector = FaceDetector(Config.YUNET_MODEL_PATH, Config.YUNET_SCORE_THRESHOLD, Config.YUNET_NMS_THRESHOLD)
        self.recognizer = FaceRecognizer(Config.SFACE_MODEL_PATH)
        self.expressions = ExpressionClassifier(
            model_path=Config.FER_MODEL_PATH,
            confidence_threshold=getattr(Config, "FER_CONFIDENCE_THRESHOLD", 0.45),
            min_face_size=getattr(Config, "FER_MIN_FACE_SIZE", 24),
        )


def bench_frame(models: Models, name: str, frame: np.ndarray, runs: int, warmup: int) -> Dict[str, Any]:
    """Every per-frame stage on one frame. ``faces`` records what each stage found."""
    h, w = frame.shape[:2]
    payload = frame_payload(frame)
    faces = models.detector.detect_faces(frame)
    face = largest_face(faces)
    result: Dict[str, Any] = {
        "frame": name,
        "width": w,
        "height": h,
        "payload_kib": round(len(payload) / 1024, 1),
        "faces_native": len(faces),
        "face_px": None if face is None else int(min(face["box"]["width"], face["box"]["height"])),
        "stages": {},
    }
    stages = result["stages"]
    stages["decode (base64 + JPEG)"] = time_stage(lambda: decode_payload(payload), runs, warmup)
    stages["yunet native"] = time_stage(lambda: models.detector.detect_faces(frame), runs, warmup)
    for cap in DETECT_CAPS:
        if max(h, w) <= cap:
            continue
        small, _ = cap_long_side(frame, cap)
        found = len(models.detector.detect_faces(small))
        timing = time_stage(lambda s=cap: models.detector.detect_faces(cap_long_side(frame, s)[0]), runs, warmup)
        timing["faces_found"] = found
        stages[f"yunet capped at {cap} px (incl. resize)"] = timing
    if face is not None:
        raw = face["raw_face"]
        stages["sface align + embed"] = time_stage(lambda: models.recognizer.extract_feature(frame, raw), runs, warmup)
        stages["expression net"] = time_stage(
            lambda: models.expressions.classify_face(frame, landmarks=face["landmarks"], box=face["box"]), runs, warmup
        )
    return result


def bench_matching(runs: int) -> List[Dict[str, Any]]:
    """Gallery matching for one probe; reuses the /api/benchmark matcher benchmark."""
    from app.services.benchmark_service import BenchmarkService

    return BenchmarkService.benchmark_matching(sizes=GALLERY_IDENTITIES, photos_per_identity=5, runs=runs)["galleries"]


def bench_concurrency(
    models: Models, frame: np.ndarray, threads: Sequence[int], frames_per_thread: int
) -> List[Dict[str, Any]]:
    """Throughput of detect + embed with N threads, shared vs per-thread model instances.

    Production shares one locked instance of each model (``get_face_detector`` and
    ``get_face_recognizer``), so "shared" is what the server does today and
    "per-thread" shows what the locks cost.
    """
    rows = []
    for n in threads:
        for mode in ("shared", "per-thread"):
            if mode == "shared":
                pool_models = [models] * n
            else:
                pool_models = [models] + [Models() for _ in range(n - 1)]

            def work(m: Models) -> int:
                done = 0
                for _ in range(frames_per_thread):
                    face = largest_face(m.detector.detect_faces(frame))
                    if face is not None:
                        m.recognizer.extract_feature(frame, face["raw_face"])
                    done += 1
                return done

            start = time.perf_counter()
            with ThreadPoolExecutor(max_workers=n) as pool:
                total = sum(pool.map(work, pool_models))
            wall = time.perf_counter() - start
            rows.append({"threads": n, "models": mode, "frames": total, "frames_per_s": round(total / wall, 2)})
    return rows


def bench_cv_threads(models: Models, frame: np.ndarray, runs: int, warmup: int) -> List[Dict[str, Any]]:
    """Detect + embed latency with OpenCV limited to 1 thread vs its default."""
    default = cv2.getNumThreads()
    rows = []
    try:
        for n in sorted({1, default}):
            cv2.setNumThreads(n)

            def step() -> None:
                face = largest_face(models.detector.detect_faces(frame))
                if face is not None:
                    models.recognizer.extract_feature(frame, face["raw_face"])

            timing = time_stage(step, runs, warmup)
            timing["cv_threads"] = n
            rows.append(timing)
    finally:
        cv2.setNumThreads(default)
    return rows


def bench_full_call(frame: np.ndarray, face_photo: bytes, runs: int, warmup: int) -> Dict[str, Any]:
    """``RecognitionService.recognize_faces`` end to end, in a throwaway app and database.

    "stranger" runs with an empty gallery (the unknown-face path, including the
    unknown-face clusterer); "enrolled" runs after the probe photo is enrolled
    (the known-face path). Both pass a stream key, as Live Vision does.
    """
    from app import create_app
    from app.config import TestingConfig
    from app.services.person_service import PersonService
    from app.services.recognition_service import RecognitionService

    out: Dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="aarvi-bench-") as tmp:
        class BenchConfig(TestingConfig):
            DATA_DIR = str(Path(tmp) / "data")
            DATABASE_PATH = str(Path(tmp) / "data" / "bench.db")
            UPLOAD_DIR = str(Path(tmp) / "data" / "faces")

        app = create_app(BenchConfig)
        with app.app_context():
            def call() -> Dict[str, Any]:
                return RecognitionService.recognize_faces(
                    frame,
                    stream_key=("bench", "stream"),
                    require_liveness=False,
                )

            out["stranger"] = time_stage(call, runs, warmup)
            out["stranger"]["face_status"] = [f["status"] for f in call()["faces"]]
            PersonService.create_person("Benchmark Person", image_bytes=face_photo, extension="jpg")
            out["enrolled"] = time_stage(call, runs, warmup)
            out["enrolled"]["face_status"] = [f["status"] for f in call()["faces"]]
    return out


def system_info() -> Dict[str, Any]:
    try:
        opencl = bool(cv2.ocl.haveOpenCL())
    except Exception:
        opencl = False
    try:
        cuda = cv2.cuda.getCudaEnabledDeviceCount() > 0
    except Exception:
        cuda = False
    return {
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "processor": platform.processor() or None,
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "opencv": cv2.__version__,
        "numpy": np.__version__,
        "cv_threads_default": cv2.getNumThreads(),
        "opencl_available": opencl,
        "cuda_devices": cuda,
        "models": {
            Path(p).name: {"sha256_16": sha256_prefix(p), "bytes": os.path.getsize(p) if os.path.isfile(p) else None}
            for p in (Config.YUNET_MODEL_PATH, Config.SFACE_MODEL_PATH, Config.FER_MODEL_PATH)
        },
    }


# ---------------------------------------------------------------- report

def _mib(n: Optional[int]) -> str:
    return "n/a" if n is None else f"{n / 2**20:.1f} MiB"


def markdown(report: Dict[str, Any]) -> str:
    s = report["system"]
    lines = [
        "# Recognition pipeline benchmark",
        "",
        f"Generated {report['generated_at']} by `{report['command']}`.",
        f"Host: {s['os']}, {s['machine']}, {s['cpu_count']} logical CPUs ({s['processor'] or 'unknown CPU'}); "
        f"Python {s['python']}, OpenCV {s['opencv']}, NumPy {s['numpy']}, "
        f"OpenCV threads {s['cv_threads_default']}, OpenCL {s['opencl_available']}, CUDA {s['cuda_devices']}.",
        f"Runs per stage: {report['runs']} after {report['warmup']} warm-up calls. Frames: {report['frames_note']}",
        "",
        "## Per-frame stages",
        "",
        "| frame | stage | p50 ms | p95 ms | p99 ms | CPU ms/call | CPU/wall | note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for fr in report["frames"]:
        for stage, t in fr["stages"].items():
            note = f"faces found {t['faces_found']}" if "faces_found" in t else ""
            lines.append(
                f"| {fr['frame']} | {stage} | {t['p50_ms']} | {t['p95_ms']} | {t['p99_ms']} | "
                f"{t['cpu_ms_per_call']} | {t['cpu_per_wall']} | {note} |"
            )
    lines += [
        "",
        "Frames: " + "; ".join(
            f"{fr['frame']} payload {fr['payload_kib']} KiB, {fr['faces_native']} face(s), face {fr['face_px']} px"
            for fr in report["frames"]
        ),
        "",
        "## Gallery matching (one probe, synthetic gallery)",
        "",
        "| identities | exemplars | p50 ms | p95 ms |",
        "|---|---|---|---|",
    ]
    lines += [f"| {g['identities']} | {g['embeddings']} | {g['p50_ms']} | {g['p95_ms']} |" for g in report["matching"]]
    lines += [
        "",
        f"## Concurrency (detect + embed, {report['concurrency_frame']})",
        "",
        "| threads | models | frames/s |",
        "|---|---|---|",
    ]
    lines += [f"| {r['threads']} | {r['models']} | {r['frames_per_s']} |" for r in report["concurrency"]]
    lines += ["", "## OpenCV thread count (detect + embed)", "", "| cv threads | p50 ms | p95 ms | CPU/wall |", "|---|---|---|---|"]
    lines += [f"| {r['cv_threads']} | {r['p50_ms']} | {r['p95_ms']} | {r['cpu_per_wall']} |" for r in report["cv_threads"]]
    if report.get("full_call"):
        lines += [
            "",
            f"## Full `recognize_faces` call ({report['concurrency_frame']}, with stream key)",
            "",
            "| path | p50 ms | p95 ms | p99 ms | face status |",
            "|---|---|---|---|---|",
        ]
        for path, t in report["full_call"].items():
            lines.append(f"| {path} | {t['p50_ms']} | {t['p95_ms']} | {t['p99_ms']} | {', '.join(t['face_status'])} |")
    m = report["memory"]
    lines += [
        "",
        "## Memory",
        "",
        f"Resident memory after loading the models: {_mib(m['after_models']['rss'])}; "
        f"peak for the whole run: {_mib(m['end']['peak_rss'])}. "
        f"Peak Python allocations during the per-frame stages: {m['python_peak_kib']} KiB "
        "(tracemalloc; OpenCV's native buffers are not included).",
        "",
        "Models: " + "; ".join(
            f"`{name}` {_mib(v['bytes'])} (sha256 {v['sha256_16']}...)" for name, v in s["models"].items()
        ),
        "",
    ]
    return "\n".join(lines)


def parse_sizes(text: str) -> List[Tuple[int, int]]:
    sizes = []
    for part in text.split(","):
        w, _, h = part.strip().lower().partition("x")
        if not (w.isdigit() and h.isdigit()):
            raise ValueError(f"size must look like 1280x720, got {part!r}")
        sizes.append((int(w), int(h)))
    return sizes


def run(args: argparse.Namespace) -> Dict[str, Any]:
    photo_bytes = Path(args.face).read_bytes()
    face = cv2.imdecode(np.frombuffer(photo_bytes, np.uint8), cv2.IMREAD_COLOR)
    if face is None:
        raise SystemExit(f"cannot read {args.face}")
    frames = [(f"{w}x{h}", compose_frame(face, w, h)) for w, h in parse_sizes(args.sizes)]
    if args.image:
        real = cv2.imdecode(np.fromfile(str(args.image), np.uint8), cv2.IMREAD_COLOR)
        if real is None:
            raise SystemExit(f"cannot read {args.image}")
        frames.append((f"camera {real.shape[1]}x{real.shape[0]}", real))

    models = Models()
    memory = {"after_models": memory_bytes()}
    tracemalloc.start()
    frame_results = [bench_frame(models, name, frame, args.runs, args.warmup) for name, frame in frames]
    memory["python_peak_kib"] = round(tracemalloc.get_traced_memory()[1] / 1024, 1)
    tracemalloc.stop()

    # Concurrency, thread count and the full call use the middle (most webcam-like) frame.
    mid_name, mid_frame = frames[min(1, len(frames) - 1)]
    report: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": "python scripts/eval/benchmark_pipeline.py " + " ".join(args.argv),
        "runs": args.runs,
        "warmup": args.warmup,
        "frames_note": f"synthetic: {Path(args.face).name} at half the frame height on grey"
        + (f", plus camera frame {Path(args.image).name}" if args.image else ""),
        "system": system_info(),
        "frames": frame_results,
        "matching": bench_matching(args.runs),
        "concurrency_frame": mid_name,
        "concurrency": bench_concurrency(models, mid_frame, [int(t) for t in args.threads.split(",")], args.runs),
        "cv_threads": bench_cv_threads(models, mid_frame, args.runs, args.warmup),
        "full_call": None if args.skip_full else bench_full_call(mid_frame, photo_bytes, args.runs, args.warmup),
    }
    memory["end"] = memory_bytes()
    report["memory"] = memory
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=50, help="timed calls per stage")
    parser.add_argument("--warmup", type=int, default=5, help="untimed calls before each stage")
    parser.add_argument("--face", type=Path, default=DEFAULT_IMAGE, help="photo composed into the synthetic frames")
    parser.add_argument("--sizes", default=DEFAULT_SIZES, help="synthetic frame sizes, e.g. 640x480,1280x720")
    parser.add_argument("--image", type=Path, help="a real camera frame to time as well")
    parser.add_argument("--threads", default="1,2,4", help="thread counts for the concurrency test")
    parser.add_argument("--skip-full", action="store_true", help="skip the full recognize_faces call (no app/DB)")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "eval" / "reports")
    args = parser.parse_args(argv)
    args.argv = list(sys.argv[1:] if argv is None else argv)
    if args.runs < 1 or args.warmup < 0:
        parser.error("--runs must be >= 1 and --warmup >= 0")
    try:
        parse_sizes(args.sizes)
    except ValueError as exc:
        parser.error(str(exc))

    report = run(args)
    out = args.out / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-pipeline")
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    print(markdown(report))
    print(f"Report: {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
