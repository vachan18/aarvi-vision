"""Tests for the fp32 vs int8 / OpenCV DNN vs ONNX Runtime benchmark (#225)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from app.config import Config
from scripts.eval import benchmark_models as bm


def test_l2_normalize_and_cosine_similarity():
    a = np.array([3.0, 4.0], dtype=np.float32)
    b = np.array([3.0, 4.0], dtype=np.float32)
    ua = bm.l2_normalize(a)
    assert np.linalg.norm(ua) == pytest.approx(1.0, abs=1e-6)
    assert bm.cosine_similarity(a, b) == pytest.approx(1.0, abs=1e-6)
    assert bm.cosine_similarity(a, -b) == pytest.approx(-1.0, abs=1e-6)


def test_run_comparison_runs_opencv_fp32_and_reports_missing_arms():
    report = bm.run_comparison(runs=2, warmup=1, ort_loader=lambda *_a, **_kw: None)
    assert report["runs"] == 2
    arms = report["arms"]
    assert arms["opencv_dnn_fp32"]["status"] == "ok"
    assert arms["opencv_dnn_fp32"]["cosine_to_opencv_fp32"] == 1.0
    assert arms["opencv_dnn_fp32"]["timing"]["n"] == 2
    assert arms["opencv_dnn_int8"]["status"] == "not available"
    assert arms["onnxruntime_fp32"]["status"] == "not available"
    assert arms["onnxruntime_int8"]["status"] == "not available"


def test_run_comparison_with_ort_and_int8_arms(tmp_path):
    # Copy the fp32 model to stand in for an int8 file in this unit test.
    fake_int8 = tmp_path / "sface_int8.onnx"
    shutil.copyfile(Config.SFACE_MODEL_PATH, fake_int8)

    class FakeInput:
        name = "input"

    class FakeSession:
        def __init__(self, scale: float):
            self._scale = scale

        def get_inputs(self):
            return [FakeInput()]

        def run(self, _outputs, feed):
            assert feed["input"].shape == (1, 3, 112, 112)
            vec = np.ones((1, 128), dtype=np.float32) * self._scale
            return [vec]

    report = bm.run_comparison(
        sface_int8_path=fake_int8,
        runs=2,
        warmup=1,
        ort_loader=lambda path, **_kw: FakeSession(1.0 if path != fake_int8 else 0.5),
    )
    arms = report["arms"]
    for key in ("opencv_dnn_fp32", "opencv_dnn_int8", "onnxruntime_fp32", "onnxruntime_int8"):
        assert arms[key]["status"] == "ok"
        assert "cosine_to_opencv_fp32" in arms[key]
        assert -1.0 <= arms[key]["cosine_to_opencv_fp32"] <= 1.0


def test_main_writes_report_and_rejects_invalid_args(tmp_path):
    out_dir = tmp_path / "out"
    rc = bm.main(["--runs", "2", "--warmup", "1", "--out", str(out_dir)])
    assert rc == 0
    report_json = out_dir / "report.json"
    report_md = out_dir / "report.md"
    assert report_json.is_file()
    assert report_md.is_file()
    data = json.loads(report_json.read_text(encoding="utf-8"))
    assert data["arms"]["opencv_dnn_fp32"]["status"] == "ok"
    assert "Model Comparison Report" in report_md.read_text(encoding="utf-8")

    with pytest.raises(SystemExit):
        bm.main(["--runs", "0"])
    with pytest.raises(SystemExit):
        bm.main(["--warmup", "-1"])


def test_missing_image_raises(tmp_path):
    with pytest.raises(ValueError, match="Could not read benchmark image"):
        bm.run_comparison(image_path=Path(tmp_path / "missing.jpg"), runs=1, warmup=0)
