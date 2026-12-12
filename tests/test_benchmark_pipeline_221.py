"""Tests for the recognition pipeline benchmark (#221): scripts/eval/benchmark_pipeline.py."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "eval"))

import benchmark_pipeline as bp  # noqa: E402


def test_summarize_percentiles_and_bounds():
    s = bp.summarize([1.0, 2.0, 3.0, 4.0, 100.0])
    assert s["n"] == 5
    assert s["p50_ms"] == 3.0
    assert s["min_ms"] == 1.0 and s["max_ms"] == 100.0
    assert s["p50_ms"] <= s["p95_ms"] <= s["p99_ms"] <= s["max_ms"]
    assert s["mean_ms"] == 22.0


def test_summarize_rejects_empty():
    with pytest.raises(ValueError):
        bp.summarize([])


def test_time_stage_counts_runs_and_skips_warmup():
    calls = []
    out = bp.time_stage(lambda: calls.append(1), runs=4, warmup=2)
    assert len(calls) == 6  # warm-up calls run but are not timed
    assert out["n"] == 4
    assert out["cpu_ms_per_call"] >= 0


def test_compose_frame_centres_scaled_face():
    face = np.full((100, 50, 3), 255, dtype=np.uint8)
    frame = bp.compose_frame(face, 400, 200, face_frac=0.5)
    assert frame.shape == (200, 400, 3)
    ys, xs = np.nonzero(frame[:, :, 0] == 255)
    assert ys.max() - ys.min() + 1 == 100  # half the frame height
    assert xs.max() - xs.min() + 1 == 50  # aspect ratio kept
    assert abs((xs.min() + xs.max()) / 2 - 200) <= 1  # centred


def test_compose_frame_rejects_tiny_frames():
    with pytest.raises(ValueError):
        bp.compose_frame(np.zeros((10, 10, 3), np.uint8), 10, 10)


@pytest.mark.parametrize(
    "shape, cap, expected, scale",
    [
        ((720, 1280, 3), 640, (360, 640), 0.5),
        ((1080, 1920, 3), 480, (270, 480), 0.25),
        ((480, 640, 3), 640, (480, 640), 1.0),  # already small enough: untouched
        ((1280, 720, 3), 640, (640, 360), 0.5),  # portrait
    ],
)
def test_cap_long_side(shape, cap, expected, scale):
    img = np.zeros(shape, np.uint8)
    out, s = bp.cap_long_side(img, cap)
    assert out.shape[:2] == expected
    assert s == pytest.approx(scale)
    if scale == 1.0:
        assert out is img


def test_payload_round_trip():
    frame = np.random.default_rng(0).integers(0, 255, (60, 80, 3), dtype=np.uint8)
    decoded = bp.decode_payload(bp.frame_payload(frame))
    assert decoded.shape == frame.shape


def test_decode_payload_rejects_non_images():
    import base64

    with pytest.raises(ValueError):
        bp.decode_payload(base64.b64encode(b"not an image").decode())


def test_parse_sizes():
    assert bp.parse_sizes("640x480, 1280X720") == [(640, 480), (1280, 720)]
    with pytest.raises(ValueError):
        bp.parse_sizes("640by480")


def test_memory_bytes_reports_peak():
    mem = bp.memory_bytes()
    assert set(mem) == {"rss", "peak_rss"}
    if mem["peak_rss"] is not None:
        assert mem["peak_rss"] > 10 * 2**20  # a Python process with NumPy and OpenCV loaded
    if mem["rss"] is not None and mem["peak_rss"] is not None:
        assert mem["rss"] <= mem["peak_rss"]


def test_sha256_prefix(tmp_path):
    f = tmp_path / "m.onnx"
    f.write_bytes(b"abc")
    assert bp.sha256_prefix(str(f)) == "ba7816bf8f01cfea"
    assert bp.sha256_prefix(str(tmp_path / "missing")) is None


def test_main_rejects_bad_arguments(capsys):
    with pytest.raises(SystemExit):
        bp.main(["--runs", "0"])
    with pytest.raises(SystemExit):
        bp.main(["--sizes", "big"])


def test_full_call_times_stranger_then_enrolled_paths():
    """The full-call stage really runs the unknown path, then the known-person path."""
    photo = (REPO_ROOT / "tests" / "data" / "sample_face.jpg").read_bytes()
    face = cv2.imdecode(np.frombuffer(photo, np.uint8), cv2.IMREAD_COLOR)
    out = bp.bench_full_call(bp.compose_frame(face, 640, 480, face_frac=0.9), photo, runs=1, warmup=0)
    assert out["stranger"]["face_status"] == ["unknown"]
    assert out["enrolled"]["face_status"] == ["recognized"]
    assert out["enrolled"]["n"] == 1


def test_end_to_end_smoke_writes_reports(tmp_path):
    """One quick run with the real models, a small frame and no app: the report is complete."""
    assert bp.main([
        "--runs", "1", "--warmup", "0", "--sizes", "320x240,640x480", "--threads", "1",
        "--skip-full", "--out", str(tmp_path),
    ]) == 0
    (out,) = tmp_path.iterdir()
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert [f["frame"] for f in report["frames"]] == ["320x240", "640x480"]
    stages = report["frames"][1]["stages"]
    assert {"decode (base64 + JPEG)", "yunet native", "yunet capped at 480 px (incl. resize)",
            "sface align + embed", "expression net"} <= set(stages)
    assert report["frames"][1]["faces_native"] == 1
    assert [g["embeddings"] for g in report["matching"]] == [10, 100, 1000, 10000]
    assert report["full_call"] is None
    assert report["system"]["opencv"] == cv2.__version__
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "# Recognition pipeline benchmark" in md and "## Memory" in md
