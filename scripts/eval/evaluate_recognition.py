"""Measure recognition reliability (FAR, misidentification, FRR) with the production matcher.

    python scripts/eval/evaluate_recognition.py --lfw data/eval/lfw [--local data/eval/local]

Embeddings are extracted once with the app's YuNet + SFace models and cached
under ``data/eval/cache/`` (keyed by model signature). Every decision then goes
through the production code: ``GallerySnapshot.match`` (whole-gallery,
best-of-exemplar-and-centroid), ``match_policy.classify`` and, for tracks,
``face_track_service.vote``. See app/services/recognition_eval.py for the
protocol and docs/testing-and-evaluation.md §4 and §7 for how to read results.

Writes ``report.json`` and ``report.md`` to ``data/eval/reports/<UTC time>/``.
Nothing here leaves the machine, and nothing under data/ is committed.

Local set layout (consented people only, see docs §7):
    data/eval/local/<person_label>/enroll/*.jpg   photos like the register flow takes
    data/eval/local/<person_label>/probe/*.jpg    webcam-style frames of the same person
    data/eval/local/<person_label>/*.jpg          an impostor-only person (never enrolled)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.services import recognition_eval as ev  # noqa: E402
from app.services.face_detector import FaceDetector, largest_face  # noqa: E402
from app.services.face_recognizer import FaceRecognizer  # noqa: E402
from app.services.match_policy import MatchPolicy  # noqa: E402

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _images(folder: Path) -> List[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)


def list_dataset(root: Path) -> List[tuple]:
    """(label, role, path) for every image: LFW (<label>/*.jpg) or the local layout."""
    items = []
    for person in sorted(p for p in root.iterdir() if p.is_dir()):
        for role in ("enroll", "probe"):
            if (person / role).is_dir():
                items.extend((person.name, role, path) for path in _images(person / role))
        items.extend((person.name, None, path) for path in _images(person))
    return items


def extract(root: Path, cache_dir: Path, name: str) -> List[ev.Sample]:
    """Embeddings for every image with a detectable face, cached per model signature."""
    detector = FaceDetector(Config.YUNET_MODEL_PATH, Config.YUNET_SCORE_THRESHOLD, Config.YUNET_NMS_THRESHOLD)
    recognizer = FaceRecognizer(Config.SFACE_MODEL_PATH)
    items = list_dataset(root)
    cache = cache_dir / f"{name}-{recognizer.get_model_signature()}-{len(items)}.npz"
    if cache.exists():
        data = np.load(cache, allow_pickle=False)
        print(f"[{name}] cached embeddings: {cache}")
    else:
        embeddings, face_px, ok = [], [], []
        for n, (_, _, path) in enumerate(items, start=1):
            image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
            face = largest_face(detector.detect_faces(image)) if image is not None else None
            if face is None:
                embeddings.append(np.zeros(128, np.float32))
                face_px.append(0.0)
                ok.append(False)
            else:
                embeddings.append(recognizer.extract_feature(image, face["raw_face"]).reshape(128))
                face_px.append(float(min(face["box"]["width"], face["box"]["height"])))
                ok.append(True)
            if n % 1000 == 0:
                print(f"[{name}] {n}/{len(items)} images")
        cache_dir.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(cache, embeddings=np.array(embeddings), face_px=np.array(face_px), ok=np.array(ok))
        data = np.load(cache, allow_pickle=False)
    # Read each array once: indexing an NpzFile re-reads the whole array every time.
    embeddings, face_px, ok = data["embeddings"], data["face_px"], data["ok"]
    print(f"[{name}] {int(ok.sum())}/{len(ok)} images with a detected face")
    return [
        ev.Sample(label, embeddings[i], float(face_px[i]), role)
        for i, (label, role, _) in enumerate(items)
        if ok[i]
    ]


def pooled(samples: Sequence[ev.Sample], gallery_size: int, enroll_k: int, seeds: int) -> ev.Scored:
    """Scores pooled over several random enrolments, so one lucky draw does not decide."""
    parts = []
    for seed in range(seeds):
        identities, probes = ev.split_open_set(
            samples, gallery_size=gallery_size, enroll_k=enroll_k, rng=np.random.default_rng(seed)
        )
        parts.append(ev.score(identities, probes))
    return ev.Scored(
        genuine=np.concatenate([p.genuine for p in parts]),
        correct_top1=np.concatenate([p.correct_top1 for p in parts]),
        top1=np.concatenate([p.top1 for p in parts]),
        top2=np.concatenate([p.top2 for p in parts]),
        face_px=np.concatenate([p.face_px for p in parts]),
        top1_label=tuple(x for p in parts for x in p.top1_label),
        label=tuple(x for p in parts for x in p.label),
    )


def pair_cosines(samples: Sequence[ev.Sample], rng: np.random.Generator, n: int = 20000) -> Dict[str, float]:
    """Same-person vs different-person cosine percentiles (for the tracker's association gate)."""
    by_label: Dict[str, List[np.ndarray]] = {}
    for s in samples:
        by_label.setdefault(s.label, []).append(s.embedding / max(np.linalg.norm(s.embedding), 1e-6))
    multi = [v for v in by_label.values() if len(v) > 1]
    labels = list(by_label.values())
    same, diff = [], []
    for _ in range(n):
        group = multi[rng.integers(len(multi))]
        a, b = rng.choice(len(group), 2, replace=False)
        same.append(float(group[a] @ group[b]))
        g1, g2 = rng.choice(len(labels), 2, replace=False)
        diff.append(float(labels[g1][0] @ labels[g2][0]))
    return {
        "same_p01": float(np.percentile(same, 1)),
        "same_p05": float(np.percentile(same, 5)),
        "same_median": float(np.median(same)),
        "diff_median": float(np.median(diff)),
        "diff_p99": float(np.percentile(diff, 99)),
        "diff_p999": float(np.percentile(diff, 99.9)),
    }


def evaluate(
    name: str,
    samples: Sequence[ev.Sample],
    gallery_sizes: Sequence[int],
    enroll_ks: Sequence[int],
    seeds: int,
    target: float,
    current: MatchPolicy,
) -> dict:
    thresholds = np.round(np.arange(0.20, 0.701, 0.01), 2)
    result: dict = {"dataset": name, "pairs": pair_cosines(samples, np.random.default_rng(0)), "runs": []}
    for k in enroll_ks:
        for size in gallery_sizes:
            try:
                scored = pooled(samples, size, k, seeds)
            except ValueError as exc:
                print(f"[{name}] skip k={k} gallery={size}: {exc}")
                continue
            plain = MatchPolicy(threshold=current.threshold, uncertain_lower=current.uncertain_lower, min_margin=0, min_face_px=0)
            curve = ev.sweep(scored, thresholds, plain)
            eer_t, eer = ev.equal_error_rate(curve)
            run = {
                "enroll_k": k,
                "gallery_size": size,
                "eer": {"threshold": eer_t, "rate": eer},
                "current_policy": ev.rates(scored, current).as_dict(),
                "baseline_0363_no_margin": ev.rates(scored, MatchPolicy(0.363, 0.30, 0, 0)).as_dict(),
                "at_target": {},
                "curve": [r.as_dict() for r in curve],
            }
            for margin in (0.0, 0.03, 0.05, 0.08):
                for min_px in (0, 40):
                    base = MatchPolicy(threshold=0.5, uncertain_lower=0.30, min_margin=margin, min_face_px=min_px)
                    best = ev.lowest_threshold_meeting(ev.sweep(scored, thresholds, base), target, target)
                    run["at_target"][f"margin={margin},min_face_px={min_px}"] = best.as_dict() if best else None
            run["tracks"] = [
                vars(ev.simulate_tracks(scored, current, frames_required=n, window=m, tracks=20000, rng=np.random.default_rng(1)))
                for n, m in ((1, 1), (2, 2), (2, 3), (3, 4), (3, 5))
            ]
            result["runs"].append(run)
            c = run["current_policy"]
            print(
                f"[{name}] k={k} gallery={size}: EER {eer:.3%} @ {eer_t:.2f}; current policy "
                f"FAR {c['far']:.3%} misid {c['misid']:.3%} FRR {c['frr']:.2%}"
            )
    return result


def _pct(x: Optional[float]) -> str:
    return "n/a" if x is None or x != x else f"{x:.2%}"


def markdown(report: dict) -> str:
    lines = [
        "# Recognition evaluation",
        "",
        f"Generated {report['generated_at']} with model `{report['model_signature']}`.",
        f"Current policy: `{report['current_policy']}`. Target FAR and misidentification: {report['target']:.2%}.",
        "",
    ]
    for ds in report["datasets"]:
        p = ds["pairs"]
        lines += [
            f"## {ds['dataset']}",
            "",
            f"Pair cosines: same person median {p['same_median']:.3f} (1st pct {p['same_p01']:.3f}); "
            f"different people median {p['diff_median']:.3f} (99.9th pct {p['diff_p999']:.3f}).",
            "",
            "| k | gallery | genuine / impostor | EER (thr) | 0.363 no margin: FAR / misid / FRR | current: FAR / misid / FRR |",
            "|---|---|---|---|---|---|",
        ]
        for r in ds["runs"]:
            b, c = r["baseline_0363_no_margin"], r["current_policy"]
            lines.append(
                f"| {r['enroll_k']} | {r['gallery_size']} | {c['genuine']} / {c['impostor']} | "
                f"{r['eer']['rate']:.2%} ({r['eer']['threshold']:.2f}) | "
                f"{_pct(b['far'])} / {_pct(b['misid'])} / {_pct(b['frr'])} | "
                f"{_pct(c['far'])} / {_pct(c['misid'])} / {_pct(c['frr'])} |"
            )
        lines += ["", "Lowest threshold meeting the target (FRR is what it costs):", ""]
        lines += ["| k | gallery | policy | threshold | FAR | misid | FRR |", "|---|---|---|---|---|---|---|"]
        for r in ds["runs"]:
            for key, best in r["at_target"].items():
                if best:
                    lines.append(
                        f"| {r['enroll_k']} | {r['gallery_size']} | {key} | {best['threshold']:.2f} | "
                        f"{_pct(best['far'])} | {_pct(best['misid'])} | {_pct(best['frr'])} |"
                    )
                else:
                    lines.append(f"| {r['enroll_k']} | {r['gallery_size']} | {key} | none in 0.20–0.70 | | | |")
        lines += ["", "Multi-frame confirmation (current policy, per track):", ""]
        lines += ["| k | gallery | N of M | FAR | misid | FRR |", "|---|---|---|---|---|---|"]
        for r in ds["runs"]:
            for t in r["tracks"]:
                lines.append(
                    f"| {r['enroll_k']} | {r['gallery_size']} | {t['frames_required']} of {t['window']} | "
                    f"{_pct(t['far'])} | {_pct(t['misid'])} | {_pct(t['frr'])} |"
                )
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lfw", type=Path, help="unpacked LFW root (scripts/eval/fetch_lfw.py)")
    parser.add_argument("--local", type=Path, help="local consented set (layout in this file's docstring)")
    parser.add_argument("--cache", type=Path, default=ROOT / "data" / "eval" / "cache")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "eval" / "reports")
    parser.add_argument("--gallery-sizes", default="10,50,200")
    parser.add_argument("--enroll-k", default="1,4")
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--target", type=float, default=0.001, help="max FAR and misidentification")
    args = parser.parse_args(argv)

    datasets = [(n, p) for n, p in (("lfw", args.lfw), ("local", args.local)) if p]
    missing = [str(p) for _, p in datasets if not p.is_dir()]
    if not datasets or missing:
        parser.error(f"give --lfw and/or --local as existing folders (missing: {', '.join(missing) or 'none given'})")

    current = MatchPolicy.from_config(vars(Config))
    sizes = [int(x) for x in args.gallery_sizes.split(",")]
    ks = [int(x) for x in args.enroll_k.split(",")]
    recognizer = FaceRecognizer(Config.SFACE_MODEL_PATH)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_signature": recognizer.get_model_signature(),
        "current_policy": vars(current) if hasattr(current, "__dict__") else str(current),
        "target": args.target,
        "seeds": args.seeds,
        "datasets": [],
    }
    for name, root in datasets:
        samples = extract(root, args.cache, name)
        local_sizes = sizes if name == "lfw" else [len({s.label for s in samples if s.role})]
        report["datasets"].append(evaluate(name, samples, local_sizes, ks, args.seeds, args.target, current))

    out = args.out / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    print(f"Report: {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
