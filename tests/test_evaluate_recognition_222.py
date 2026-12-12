"""The recognition evaluation script's report (#222): scripts/eval/evaluate_recognition.py.

No models: datasets are synthetic embeddings, and the detector/recognizer is a fake.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "eval"))

import evaluate_recognition as er  # noqa: E402

from app.services import eval_conditions as ec  # noqa: E402
from app.services import recognition_eval as ev  # noqa: E402
from app.services.match_policy import MatchPolicy  # noqa: E402

POLICY = MatchPolicy(0.5, 0.4, 0.05, 0)


@pytest.fixture(autouse=True)
def _few_tracks(monkeypatch):
    monkeypatch.setattr(er, "TRACKS", 300)


LANDMARKS = np.array([[30.0, 40.0], [70.0, 40.0], [50.0, 60.0], [35.0, 80.0], [65.0, 80.0]])


def _dataset(tmp_path=None, identities=14, photos=6, noise=0.5, write_images=False):
    rng = np.random.default_rng(0)
    items, samples, geometry = [], [], {}
    for i in range(identities):
        centre = rng.normal(size=128)
        for j in range(photos):
            key = f"id{i:02d}/{j}.png"
            path = Path(tmp_path or ".") / key
            if write_images:
                path.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(path), np.full((100, 100, 3), 120, np.uint8))
            items.append(er.Item(f"id{i:02d}", None, path, key))
            acquired = not (j == photos - 1 and i % 4 == 0)  # a few photos with no face
            samples.append(ev.Sample(f"id{i:02d}", (centre + noise * rng.normal(size=128)).astype(np.float32), 100.0, None, acquired, key))
            if acquired:
                geometry[key] = ec.FaceGeometry((10.0, 10.0, 80.0, 80.0), LANDMARKS)
    return er.Dataset("synth", items, samples, geometry)


def test_evaluate_reports_fta_ci_scaling_lookalikes_and_yaw():
    result = er.evaluate(_dataset(), [5, 10, 99], [2], seeds=2, target=0.01, current=POLICY, yaw_run=(2, 10))
    assert [r["gallery_size"] for r in result["runs"]] == [5, 10]
    assert result["skipped"] and result["skipped"][0]["gallery_size"] == 99, "too-large galleries are reported, not dropped"
    assert result["acquired"] < result["images"]

    run = result["runs"][1]
    assert run["current_policy"]["fta_genuine"] > 0
    for name in ("far", "misid", "frr", "fta_genuine"):
        assert {"point", "lo", "hi", "events", "n"} <= set(run["ci"][name])
    look = run["lookalikes"]
    assert look["people"] >= 2 and look["genuine_probes"] > 0
    assert [s["min_margin"] for s in look["margin_sweep"]] == list(er.MARGINS)
    assert [s["min_margin"] for s in look["margin_sweep_all"]] == list(er.MARGINS)
    assert [(g["enroll_k"], g["gallery_size"]) for g in result["gallery_scaling"]] == [(2, 5), (2, 10)]
    assert result["yaw_bins"]["gallery_size"] == 10
    assert [b["bin"] for b in result["yaw_bins"]["bins"]] == ["|yaw| < 15"]  # frontal landmarks only
    json.dumps(result, default=er._json_default)


def test_markdown_separates_synthetic_states_limits_and_not_measured():
    dataset = _dataset()
    report = {
        "generated_at": "2026-12-12T00:00:00+00:00",
        "model_signature": "test",
        "current_policy": vars(POLICY),
        "target": 0.001,
        "bootstrap": {"reps": er.BOOTSTRAP_REPS, "seed": er.BOOTSTRAP_SEED},
        "limitations": list(er.LIMITATIONS),
        "datasets": [er.evaluate(dataset, [5], [2], seeds=1, target=0.01, current=POLICY, yaw_run=(2, 5))],
        "local": {"measured": False, "reason": "no --local set with manifest.csv"},
        "synthetic_slices": None,
        "synthetic_reason": "--no-slices",
    }
    md = er.markdown(report)
    assert "no demographic" in md and "demographic labels" in md
    assert "Local consented set: **not measured**" in md
    assert "SYNTHETIC slices: not measured (--no-slices)" in md
    assert md.index("# Real data") < md.index("# SYNTHETIC condition slices")
    assert "yaw ESTIMATED" in md and "Look-alikes" in md and "FAR and FRR by gallery size" in md
    assert "[" in md and "]" in md  # intervals are shown


def test_ci_text_shows_rule_of_three_when_no_event_was_seen():
    entry = {"point": 0.0, "lo": 0.0, "hi": 0.0, "events": 0, "n": 300, "rule_of_three_upper": 0.01}
    assert er._ci(entry) == "0.00% [0.00%–0.00%] (≤1.00% by rule of 3)"
    assert er._ci({"n": 0}) == "n/a" and er._ci(None) == "n/a"


class FakeModels:
    """Acquires the clean photos, never a perturbed one, and counts its calls."""

    signature = "fake"

    def __init__(self):
        self.calls = 0

    def embed(self, image):
        self.calls += 1
        return (False, np.zeros(128, np.float32), 0.0, np.zeros(4), np.zeros((5, 2)))


def test_synthetic_slices_are_labelled_cached_and_count_failures_to_acquire(tmp_path):
    dataset = _dataset(tmp_path, identities=8, photos=4, write_images=True)
    models = FakeModels()
    kwargs = dict(gallery_size=4, enroll_k=2, seed=0, conditions=["jpeg_q30", "rot_15"], cache_dir=tmp_path / "cache", models=models)
    out = er.synthetic_slices(dataset, POLICY, **kwargs)
    assert out["synthetic"] is True and all(c["synthetic"] for c in out["conditions"])
    assert [c["condition"] for c in out["conditions"]] == ["jpeg_q30", "rot_15"]
    for c in out["conditions"]:
        assert c["rates"]["fta_genuine"] == 1.0 and c["rates"]["frr"] == 1.0 and c["rates"]["far"] == 0.0
    assert out["clean"]["rates"]["fta_genuine"] < 1.0
    first = models.calls
    assert first > 0
    again = er.synthetic_slices(dataset, POLICY, **kwargs)
    assert models.calls == first, "perturbed embeddings are cached"
    assert again["conditions"] == out["conditions"]

    report = {
        "generated_at": "x", "model_signature": "fake", "current_policy": {}, "target": 0.001,
        "bootstrap": {"reps": 1, "seed": 0}, "limitations": [], "datasets": [],
        "local": {"measured": False, "reason": "r"}, "synthetic_slices": out,
    }
    md = er.markdown(report)
    assert "**SYNTHETIC.**" in md and "JPEG quality 30" in md


def test_list_manifest_and_list_dataset(tmp_path):
    (tmp_path / "ann" / "enroll").mkdir(parents=True)
    (tmp_path / "ann" / "enroll" / "a.jpg").write_bytes(b"x")
    (tmp_path / "bob").mkdir()
    (tmp_path / "bob" / "b.png").write_bytes(b"x")
    (tmp_path / "bob" / "notes.txt").write_text("x")
    items = er.list_dataset(tmp_path)
    assert [(i.label, i.role, i.key) for i in items] == [("ann", "enroll", "ann/enroll/a.jpg"), ("bob", None, "bob/b.png")]

    (tmp_path / ec.MANIFEST_NAME).write_text(
        "path,person,role,lighting,angle,distance,glasses,occlusion,age_group,consent_ref\n"
        "ann/enroll/a.jpg,Ann,enroll,dim,,,,,,C-1\n",
        encoding="utf-8",
    )
    rows = er.list_manifest(ec.load_manifest(tmp_path))
    assert rows[0].label == "Ann" and rows[0].attributes["lighting"] == "dim"


def test_main_rejects_bad_arguments_before_loading_models(tmp_path, capsys):
    with pytest.raises(SystemExit):
        er.main([])
    with pytest.raises(SystemExit):
        er.main(["--lfw", str(tmp_path / "missing")])
    with pytest.raises(SystemExit):
        er.main(["--lfw", str(tmp_path), "--conditions", "nope"])
    with pytest.raises(SystemExit):
        er.main(["--lfw", str(tmp_path), "--gallery-sizes", "0"])
    (tmp_path / ec.MANIFEST_NAME).write_text("path\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        er.main(["--local", str(tmp_path)])
    assert "missing column" in capsys.readouterr().err
