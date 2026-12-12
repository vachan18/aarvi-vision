"""Measure recognition reliability (FAR, misidentification, FRR, FTA) with the production matcher.

    python scripts/eval/evaluate_recognition.py --lfw data/eval/lfw [--local data/eval/local]

Embeddings are extracted once with the app's YuNet + SFace models and cached
under ``data/eval/cache/`` (keyed by model signature and image list). Every
decision then goes through the production code: ``GallerySnapshot.match``
(whole-gallery, best-of-exemplar-and-centroid), ``match_policy.classify`` and,
for tracks, ``face_track_service.vote``. See app/services/recognition_eval.py
for the protocol and docs/testing-and-evaluation.md §4 and §7 for how to read
results.

The report covers (#222): Failure-to-Acquire, seeded bootstrap confidence
intervals, gallery scaling, a look-alike slice with a margin sweep, yaw bins
(landmark estimate) on real photos, SYNTHETIC condition slices
(app/services/eval_conditions.py) and the local consented set, sliced by the
conditions in its manifest, or "not measured" when there is none.

Writes ``report.json`` and ``report.md`` to ``data/eval/reports/<UTC time>/``.
Nothing here leaves the machine, and nothing under data/ is committed.

Local set (consented people only, see docs §7): ``data/eval/local/manifest.csv``
with columns ``path,person,role,lighting,angle,distance,glasses,occlusion,
age_group,consent_ref``; ``role`` is enroll, probe or impostor. Without a
manifest the older folder layout still works, without condition slices:
    data/eval/local/<person_label>/enroll/*.jpg   photos like the register flow takes
    data/eval/local/<person_label>/probe/*.jpg    webcam-style frames of the same person
    data/eval/local/<person_label>/*.jpg          an impostor-only person (never enrolled)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.services import eval_conditions as ec  # noqa: E402
from app.services import recognition_eval as ev  # noqa: E402
from app.services.match_policy import MatchPolicy  # noqa: E402

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
MARGINS = (0.0, 0.02, 0.03, 0.05, 0.08, 0.10)
LOOKALIKE_FRACTION = 0.02
BOOTSTRAP_SEED = 20261212
BOOTSTRAP_REPS = 1000
TRACKS = 20000  # simulated tracks per N-of-M setting
EMBEDDING_DIM = 128

LIMITATIONS = (
    "LFW has no demographic labels, so no demographic (age, sex, skin tone) results are reported.",
    "LFW photos are press photos: mostly frontal, well lit and large. They are not webcam frames.",
    "Condition slices are SYNTHETIC perturbations of LFW probes. They model webcam conditions; they do not measure them.",
    "Yaw bins use yaw estimated from 5 detector landmarks: an estimate, not ground truth.",
    "LFW has no twins or siblings; the look-alike slice is the closest 2% of enrolled centroid pairs, a proxy.",
    "Confidence intervals are 95% percentile intervals of a seeded bootstrap over identities. "
    "Where no error was seen the interval is [0, 0]; the rule-of-three bound (3/n) is given instead.",
)


@dataclass(frozen=True)
class Item:
    label: str
    role: Optional[str]
    path: Path
    key: str  # path relative to the dataset root, posix separators
    attributes: Dict[str, str] = field(default_factory=dict)


@dataclass
class Dataset:
    name: str
    items: List[Item]
    samples: List[ev.Sample]
    geometry: Dict[str, ec.FaceGeometry]  # clean face box + landmarks by image key


def _images(folder: Path) -> List[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)


def list_dataset(root: Path) -> List[Item]:
    """Every image of LFW (<label>/*.jpg) or the local folder layout."""
    items = []
    for person in sorted(p for p in root.iterdir() if p.is_dir()):
        for role in ("enroll", "probe"):
            if (person / role).is_dir():
                items.extend(
                    Item(person.name, role, path, path.relative_to(root).as_posix()) for path in _images(person / role)
                )
        items.extend(Item(person.name, None, path, path.relative_to(root).as_posix()) for path in _images(person))
    return items


def list_manifest(rows: Sequence[ec.ManifestRow]) -> List[Item]:
    return [Item(r.person, r.role, r.path, r.relative, dict(r.attributes)) for r in rows]


def read_image(path: Path) -> Optional[np.ndarray]:
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


class Models:
    """The app's detector and recognizer, loaded once."""

    def __init__(self) -> None:
        from app.services.face_detector import FaceDetector, largest_face
        from app.services.face_recognizer import FaceRecognizer

        self.detector = FaceDetector(Config.YUNET_MODEL_PATH, Config.YUNET_SCORE_THRESHOLD, Config.YUNET_NMS_THRESHOLD)
        self.recognizer = FaceRecognizer(Config.SFACE_MODEL_PATH)
        self.signature = self.recognizer.get_model_signature()
        self._largest = largest_face

    def embed(self, image: Optional[np.ndarray]) -> Tuple[bool, np.ndarray, float, np.ndarray, np.ndarray]:
        """(acquired, embedding, face_px, box[4], landmarks[5, 2]) for the largest face."""
        empty = (False, np.zeros(EMBEDDING_DIM, np.float32), 0.0, np.zeros(4), np.zeros((5, 2)))
        if image is None:
            return empty
        face = self._largest(self.detector.detect_faces(image))
        if face is None:
            return empty
        try:
            embedding = self.recognizer.extract_feature(image, face["raw_face"]).reshape(EMBEDDING_DIM)
        except Exception as exc:  # an embedding failure is a failure to acquire, reported as such
            print(f"  embedding failed: {exc}")
            return empty
        b = face["box"]
        return (
            True,
            embedding.astype(np.float32),
            float(min(b["width"], b["height"])),
            np.array([b["x"], b["y"], b["width"], b["height"]], dtype=np.float64),
            np.asarray(face["landmarks"], dtype=np.float64).reshape(5, 2),
        )


def _digest(keys: Sequence[str]) -> str:
    return hashlib.sha1("\n".join(keys).encode("utf-8"), usedforsecurity=False).hexdigest()[:12]


def extract(items: Sequence[Item], cache_dir: Path, name: str, models: Models) -> Dataset:
    """Embeddings, face boxes and landmarks for every image, cached per model and image list.

    Images where no face is found stay in the set as not acquired, so they count
    as failures to acquire instead of disappearing.
    """
    cache = cache_dir / f"{name}-{models.signature}-{len(items)}-{_digest([i.key for i in items])}-v2.npz"
    if cache.exists():
        print(f"[{name}] cached embeddings: {cache}")
    else:
        rows = []
        for n, item in enumerate(items, start=1):
            rows.append(models.embed(read_image(item.path)))
            if n % 1000 == 0:
                print(f"[{name}] {n}/{len(items)} images")
        cache_dir.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            cache,
            ok=np.array([r[0] for r in rows], dtype=bool).reshape(-1),
            embeddings=np.array([r[1] for r in rows], dtype=np.float32).reshape(-1, EMBEDDING_DIM),
            face_px=np.array([r[2] for r in rows], dtype=np.float64).reshape(-1),
            boxes=np.array([r[3] for r in rows], dtype=np.float64).reshape(-1, 4),
            landmarks=np.array([r[4] for r in rows], dtype=np.float64).reshape(-1, 5, 2),
        )
    data = np.load(cache, allow_pickle=False)
    # Read each array once: indexing an NpzFile re-reads the whole array every time.
    ok, embeddings, face_px = data["ok"], data["embeddings"], data["face_px"]
    boxes, landmarks = data["boxes"], data["landmarks"]
    print(f"[{name}] {int(ok.sum())}/{len(ok)} images with a detected face")
    samples = [
        ev.Sample(item.label, embeddings[i], float(face_px[i]), item.role, bool(ok[i]), item.key)
        for i, item in enumerate(items)
    ]
    geometry = {
        item.key: ec.FaceGeometry(tuple(float(v) for v in boxes[i]), landmarks[i])  # type: ignore[arg-type]
        for i, item in enumerate(items)
        if ok[i]
    }
    return Dataset(name, list(items), samples, geometry)


def perturbed_probes(
    dataset: Dataset,
    probes: Sequence[ev.Probe],
    condition: str,
    seed: int,
    cache_dir: Path,
    models: Models,
) -> List[ev.Probe]:
    """The probes re-detected and re-embedded after a SYNTHETIC perturbation (cached).

    A probe whose clean photo had no face cannot be placed and stays not acquired.
    """
    keys = [p.key for p in probes]
    cache = cache_dir / "slices" / f"{dataset.name}-{models.signature}-{condition}-s{seed}-{_digest(keys)}.npz"
    if not cache.exists():
        paths = {item.key: item.path for item in dataset.items}
        rows = []
        for p in probes:
            face = dataset.geometry.get(p.key)
            image = read_image(paths[p.key]) if face is not None else None
            if image is None or face is None:
                rows.append((False, np.zeros(EMBEDDING_DIM, np.float32), 0.0))
                continue
            acquired, embedding, px, _, _ = models.embed(ec.apply_condition(condition, image, face, seed=seed, image_key=p.key))
            rows.append((acquired, embedding, px))
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            cache,
            ok=np.array([r[0] for r in rows], dtype=bool).reshape(-1),
            embeddings=np.array([r[1] for r in rows], dtype=np.float32).reshape(-1, EMBEDDING_DIM),
            face_px=np.array([r[2] for r in rows], dtype=np.float64).reshape(-1),
        )
    data = np.load(cache, allow_pickle=False)
    ok, embeddings, face_px = data["ok"], data["embeddings"], data["face_px"]
    return [
        ev.Probe(p.label, p.enrolled, embeddings[i], float(face_px[i]), bool(ok[i]), p.key) for i, p in enumerate(probes)
    ]


def pooled_runs(
    samples: Sequence[ev.Sample], gallery_size: int, enroll_k: int, seeds: int
) -> Tuple[ev.Scored, np.ndarray]:
    """Scores pooled over several random enrolments, and the look-alike probe mask.

    The look-alike mask marks genuine probes of people in each enrolment's
    closest 2% of centroid pairs.
    """
    parts, lookalike = [], []
    for seed in range(seeds):
        identities, probes = ev.split_open_set(
            samples, gallery_size=gallery_size, enroll_k=enroll_k, rng=np.random.default_rng(seed)
        )
        names = ev.lookalike_labels(identities, LOOKALIKE_FRACTION)
        parts.append(ev.score(identities, probes))
        lookalike.append(np.array([p.enrolled and p.label in names for p in probes], dtype=bool))
    return ev.pool(parts), np.concatenate(lookalike)


def pair_cosines(samples: Sequence[ev.Sample], rng: np.random.Generator, n: int = 20000) -> Dict[str, float]:
    """Same-person vs different-person cosine percentiles (for the tracker's association gate)."""
    by_label: Dict[str, List[np.ndarray]] = {}
    for s in samples:
        if s.acquired:
            by_label.setdefault(s.label, []).append(s.embedding / max(np.linalg.norm(s.embedding), 1e-6))
    multi = [v for v in by_label.values() if len(v) > 1]
    labels = list(by_label.values())
    if not multi or len(labels) < 2:
        return {}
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


def measured(scored: ev.Scored, policy: MatchPolicy, seed_label: str) -> Dict[str, Any]:
    """Rates plus bootstrap intervals for one set of probes."""
    rng = np.random.default_rng(ec.stable_seed(BOOTSTRAP_SEED, seed_label))
    return {
        "rates": ev.rates(scored, policy).as_dict(),
        "ci": ev.bootstrap_rates(scored, policy, rng=rng, reps=BOOTSTRAP_REPS),
    }


def yaw_slices(dataset: Dataset, scored: ev.Scored, policy: MatchPolicy) -> List[Dict[str, Any]]:
    """Real probes binned by landmark-estimated yaw (an estimate)."""
    if scored.key is None:
        return []
    bins = []
    for key in scored.key:
        face = dataset.geometry.get(key)
        bins.append(ec.yaw_bin(ec.estimate_yaw(face.landmarks)) if face is not None else None)
    out = []
    for label, _, _ in ec.YAW_BINS:
        mask = np.array([b == label for b in bins], dtype=bool)
        if mask.any():
            out.append({"bin": label, **measured(ev.subset(scored, mask), policy, f"yaw-{label}")})
    return out


def attribute_slices(dataset: Dataset, scored: ev.Scored, policy: MatchPolicy) -> List[Dict[str, Any]]:
    """Local probes sliced by each manifest condition column."""
    attrs = {item.key: item.attributes for item in dataset.items}
    if scored.key is None or not any(attrs.values()):
        return []
    out = []
    for column in ec.SLICE_COLUMNS:
        values = [attrs.get(k, {}).get(column, ec.UNSPECIFIED) for k in scored.key]
        for value in sorted(set(values)):
            mask = np.array([v == value for v in values], dtype=bool)
            out.append({"column": column, "value": value, **measured(ev.subset(scored, mask), policy, f"{column}-{value}")})
    return out


def evaluate(
    dataset: Dataset,
    gallery_sizes: Sequence[int],
    enroll_ks: Sequence[int],
    seeds: int,
    target: float,
    current: MatchPolicy,
    yaw_run: Tuple[int, int],
) -> dict:
    samples = dataset.samples
    thresholds = np.round(np.arange(0.20, 0.701, 0.01), 2)
    result: dict = {
        "dataset": dataset.name,
        "images": len(samples),
        "acquired": int(sum(s.acquired for s in samples)),
        "pairs": pair_cosines(samples, np.random.default_rng(0)),
        "runs": [],
        "skipped": [],
    }
    for k in enroll_ks:
        for size in gallery_sizes:
            try:
                scored, lookalike = pooled_runs(samples, size, k, seeds)
            except ValueError as exc:
                print(f"[{dataset.name}] skip k={k} gallery={size}: {exc}")
                result["skipped"].append({"enroll_k": k, "gallery_size": size, "reason": str(exc)})
                continue
            plain = MatchPolicy(threshold=current.threshold, uncertain_lower=current.uncertain_lower, min_margin=0, min_face_px=0)
            curve = ev.sweep(scored, thresholds, plain)
            eer_t, eer = ev.equal_error_rate(curve)
            look = ev.subset(scored, lookalike)
            run = {
                "enroll_k": k,
                "gallery_size": size,
                "eer": {"threshold": eer_t, "rate": eer},
                "current_policy": ev.rates(scored, current).as_dict(),
                "ci": measured(scored, current, f"{dataset.name}-k{k}-g{size}")["ci"],
                "baseline_0363_no_margin": ev.rates(scored, MatchPolicy(0.363, 0.30, 0, 0)).as_dict(),
                "at_target": {},
                "lookalikes": {
                    "fraction_of_pairs": LOOKALIKE_FRACTION,
                    "people": len(set(np.asarray(scored.label)[lookalike])),
                    "genuine_probes": int(lookalike.sum()),
                    "current_policy": measured(look, current, f"{dataset.name}-k{k}-g{size}-look") if lookalike.any() else None,
                    "margin_sweep": [r.as_dict() for r in ev.margin_sweep(look, current, MARGINS)] if lookalike.any() else [],
                    "margin_sweep_all": [r.as_dict() for r in ev.margin_sweep(scored, current, MARGINS)],
                },
                "curve": [r.as_dict() for r in curve],
            }
            for margin in (0.0, 0.03, 0.05, 0.08):
                for min_px in (0, 40):
                    base = MatchPolicy(threshold=0.5, uncertain_lower=0.30, min_margin=margin, min_face_px=min_px)
                    best = ev.lowest_threshold_meeting(ev.sweep(scored, thresholds, base), target, target)
                    run["at_target"][f"margin={margin},min_face_px={min_px}"] = best.as_dict() if best else None
            run["tracks"] = [
                vars(ev.simulate_tracks(scored, current, frames_required=n, window=m, tracks=TRACKS, rng=np.random.default_rng(1)))
                for n, m in ((1, 1), (2, 2), (2, 3), (3, 4), (3, 5))
            ]
            if (k, size) == yaw_run:
                result["yaw_bins"] = {"enroll_k": k, "gallery_size": size, "bins": yaw_slices(dataset, scored, current)}
            if any(item.attributes for item in dataset.items):
                run["condition_slices"] = attribute_slices(dataset, scored, current)
            result["runs"].append(run)
            c, ci = run["current_policy"], run["ci"]
            print(
                f"[{dataset.name}] k={k} gallery={size}: EER {eer:.3%} @ {eer_t:.2f}; current policy "
                f"FAR {c['far']:.3%} [{ci['far']['lo']:.3%}-{ci['far']['hi']:.3%}] misid {c['misid']:.3%} "
                f"FRR {c['frr']:.2%} FTA {c['fta_genuine']:.2%}"
            )
    result["gallery_scaling"] = [
        {"enroll_k": r["enroll_k"], "gallery_size": r["gallery_size"], "far": r["ci"]["far"], "frr": r["ci"]["frr"]}
        for r in result["runs"]
    ]
    return result


def synthetic_slices(
    dataset: Dataset,
    current: MatchPolicy,
    *,
    gallery_size: int,
    enroll_k: int,
    seed: int,
    conditions: Sequence[str],
    cache_dir: Path,
    models: Models,
) -> dict:
    """SYNTHETIC condition slices: one clean enrolment, its probes perturbed per condition."""
    identities, probes = ev.split_open_set(
        dataset.samples, gallery_size=gallery_size, enroll_k=enroll_k, rng=np.random.default_rng(seed)
    )
    clean = ev.score(identities, probes)
    out = {
        "synthetic": True,
        "dataset": dataset.name,
        "enroll_k": enroll_k,
        "gallery_size": gallery_size,
        "seed": seed,
        "clean": measured(clean, current, "synthetic-clean"),
        "conditions": [],
    }
    for name in conditions:
        condition = ec.CONDITIONS_BY_NAME[name]
        print(f"[{dataset.name}] SYNTHETIC slice {name} ({len(probes)} probes)")
        scored = ev.score(identities, perturbed_probes(dataset, probes, name, seed, cache_dir, models))
        out["conditions"].append(
            {
                "condition": name,
                "family": condition.family,
                "description": condition.description,
                "synthetic": True,
                **measured(scored, current, f"synthetic-{name}"),
            }
        )
    return out


# --- Report ---------------------------------------------------------------


def _pct(x: Optional[float]) -> str:
    return "n/a" if x is None or x != x else f"{x:.2%}"


def _ci(entry: Optional[Dict[str, Any]]) -> str:
    """'0.07% [0.02–0.15%]', or with the rule-of-three bound when no event was seen."""
    if not entry or not entry.get("n"):
        return "n/a"
    text = f"{_pct(entry['point'])} [{_pct(entry['lo'])}–{_pct(entry['hi'])}]"
    if entry.get("rule_of_three_upper") is not None:
        text += f" (≤{_pct(entry['rule_of_three_upper'])} by rule of 3)"
    return text


def _ci_row(m: Dict[str, Any]) -> str:
    r, ci = m["rates"], m["ci"]
    return f"{r['genuine']} / {r['impostor']} | {_ci(ci['far'])} | {_ci(ci['misid'])} | {_ci(ci['frr'])} | {_pct(r['fta_genuine'])} / {_pct(r['fta_impostor'])}"


CI_HEADER = "genuine / impostor | FAR [95% CI] | misid [95% CI] | FRR [95% CI] | FTA genuine / impostor"


def markdown(report: dict) -> str:
    lines = [
        "# Recognition evaluation",
        "",
        f"Generated {report['generated_at']} with model `{report['model_signature']}`.",
        f"Current policy: `{report['current_policy']}`. Target FAR and misidentification: {report['target']:.2%}.",
        f"Bootstrap: {report['bootstrap']['reps']} replicates over identities, seed {report['bootstrap']['seed']}.",
        "",
        "## Limitations",
        "",
        *[f"- {text}" for text in report["limitations"]],
        "",
        "# Real data",
        "",
    ]
    for ds in report["datasets"]:
        p = ds["pairs"]
        lines += [
            f"## {ds['dataset']}",
            "",
            f"{ds['acquired']} of {ds['images']} images had a detected face "
            f"(Failure-to-Acquire on the clean set: {_pct(1 - ds['acquired'] / ds['images']) if ds['images'] else 'n/a'}).",
            "",
        ]
        if p:
            lines += [
                f"Pair cosines: same person median {p['same_median']:.3f} (1st pct {p['same_p01']:.3f}); "
                f"different people median {p['diff_median']:.3f} (99.9th pct {p['diff_p999']:.3f}).",
                "",
            ]
        lines += [
            "| k | gallery | genuine / impostor | EER (thr) | 0.363 no margin: FAR / misid / FRR | current: FAR / misid / FRR / FTA |",
            "|---|---|---|---|---|---|",
        ]
        for r in ds["runs"]:
            b, c = r["baseline_0363_no_margin"], r["current_policy"]
            lines.append(
                f"| {r['enroll_k']} | {r['gallery_size']} | {c['genuine']} / {c['impostor']} | "
                f"{r['eer']['rate']:.2%} ({r['eer']['threshold']:.2f}) | "
                f"{_pct(b['far'])} / {_pct(b['misid'])} / {_pct(b['frr'])} | "
                f"{_pct(c['far'])} / {_pct(c['misid'])} / {_pct(c['frr'])} / {_pct(c['fta_genuine'])} |"
            )
        for s in ds.get("skipped", []):
            lines.append(f"| {s['enroll_k']} | {s['gallery_size']} | not measured: {s['reason']} | | | |")
        lines += ["", "### FAR and FRR by gallery size (current policy, 95% CI)", ""]
        lines += ["| k | gallery | FAR [95% CI] | FRR [95% CI] |", "|---|---|---|---|"]
        for g in sorted(ds["gallery_scaling"], key=lambda g: (g["enroll_k"], g["gallery_size"])):
            lines.append(f"| {g['enroll_k']} | {g['gallery_size']} | {_ci(g['far'])} | {_ci(g['frr'])} |")
        lines += ["", "### Lowest threshold meeting the target (FRR is what it costs)", ""]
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
        lines += [
            "",
            "### Look-alikes (closest 2% of enrolled centroid pairs; a proxy, LFW has no twins)",
            "",
            "Genuine probes of those people, current policy, then `min_margin` swept with everything else held.",
            "",
            "| k | gallery | people / probes | misid [95% CI] | FRR [95% CI] | " + " | ".join(f"margin {m:.2f}: misid / FRR / uncertain" for m in MARGINS) + " |",
            "|---|---|---|---|---|" + "---|" * len(MARGINS),
        ]
        for r in ds["runs"]:
            lk = r["lookalikes"]
            if not lk["current_policy"]:
                lines.append(f"| {r['enroll_k']} | {r['gallery_size']} | none | | |" + " |" * len(MARGINS))
                continue
            cells = [f"{_pct(s['misid'])} / {_pct(s['frr'])} / {_pct(s['genuine_uncertain'])}" for s in lk["margin_sweep"]]
            ci = lk["current_policy"]["ci"]
            lines.append(
                f"| {r['enroll_k']} | {r['gallery_size']} | {lk['people']} / {lk['genuine_probes']} | "
                f"{_ci(ci['misid'])} | {_ci(ci['frr'])} | " + " | ".join(cells) + " |"
            )
        lines += ["", "The same sweep on all probes, for contrast:", ""]
        lines += ["| k | gallery | " + " | ".join(f"margin {m:.2f}: FAR / FRR" for m in MARGINS) + " |", "|---|---|" + "---|" * len(MARGINS)]
        for r in ds["runs"]:
            cells = [f"{_pct(s['far'])} / {_pct(s['frr'])}" for s in r["lookalikes"]["margin_sweep_all"]]
            lines.append(f"| {r['enroll_k']} | {r['gallery_size']} | " + " | ".join(cells) + " |")
        lines += ["", "### Multi-frame confirmation (current policy, per track)", ""]
        lines += ["| k | gallery | N of M | FAR | misid | FRR |", "|---|---|---|---|---|---|"]
        for r in ds["runs"]:
            for t in r["tracks"]:
                lines.append(
                    f"| {r['enroll_k']} | {r['gallery_size']} | {t['frames_required']} of {t['window']} | "
                    f"{_pct(t['far'])} | {_pct(t['misid'])} | {_pct(t['frr'])} |"
                )
        yaw = ds.get("yaw_bins")
        if yaw:
            lines += [
                "",
                f"### Yaw bins (k={yaw['enroll_k']}, gallery {yaw['gallery_size']}; yaw ESTIMATED from landmarks)",
                "",
                f"| estimated yaw | {CI_HEADER} |",
                "|---|---|---|---|---|---|",
            ]
            lines += [f"| {b['bin']} | {_ci_row(b)} |" for b in yaw["bins"]]
        for r in ds["runs"]:
            if r.get("condition_slices"):
                lines += [
                    "",
                    f"### Conditions from the manifest (real photos; k={r['enroll_k']}, gallery {r['gallery_size']})",
                    "",
                    f"| condition | value | {CI_HEADER} |",
                    "|---|---|---|---|---|---|---|",
                ]
                lines += [f"| {s['column']} | {s['value']} | {_ci_row(s)} |" for s in r["condition_slices"]]
        lines.append("")
    lines += ["# Local consented set", ""]
    local = report["local"]
    lines += [f"Local consented set: **{'measured' if local['measured'] else ec.NOT_MEASURED}** ({local['reason']}).", ""]
    lines += ["# SYNTHETIC condition slices", ""]
    syn = report.get("synthetic_slices")
    if not syn:
        lines += [f"SYNTHETIC slices: {ec.NOT_MEASURED} ({report.get('synthetic_reason', 'not run')}).", ""]
    else:
        lines += [
            "**SYNTHETIC.** These are perturbed LFW probes, not real webcam frames. Enrolment is clean; "
            f"dataset {syn['dataset']}, k={syn['enroll_k']}, gallery {syn['gallery_size']}, seed {syn['seed']}.",
            "",
            f"| family | condition | {CI_HEADER} |",
            "|---|---|---|---|---|---|---|",
            f"| none | clean (same probes) | {_ci_row(syn['clean'])} |",
        ]
        lines += [f"| {c['family']} | {c['description']} | {_ci_row(c)} |" for c in syn["conditions"]]
        lines.append("")
    return "\n".join(lines)


def _sizes(text: str) -> List[int]:
    values = [int(x) for x in text.split(",") if x.strip()]
    if not values or any(v < 1 for v in values):
        raise argparse.ArgumentTypeError(f"expected positive integers, got {text!r}")
    return values


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lfw", type=Path, help="unpacked LFW root (scripts/eval/fetch_lfw.py)")
    parser.add_argument("--local", type=Path, help="local consented set (manifest.csv, or the folder layout above)")
    parser.add_argument("--cache", type=Path, default=ROOT / "data" / "eval" / "cache")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "eval" / "reports")
    parser.add_argument("--gallery-sizes", type=_sizes, default=[10, 50, 200, 400])
    parser.add_argument("--enroll-k", type=_sizes, default=[1, 4])
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--target", type=float, default=0.001, help="max FAR and misidentification")
    parser.add_argument("--slices", action=argparse.BooleanOptionalAction, default=True, help="SYNTHETIC condition slices on LFW")
    parser.add_argument("--slice-gallery", type=int, default=50)
    parser.add_argument("--slice-k", type=int, default=4)
    parser.add_argument("--slice-seed", type=int, default=0)
    parser.add_argument("--conditions", default=",".join(c.name for c in ec.CONDITIONS))
    args = parser.parse_args(argv)

    if not args.lfw and not args.local:
        parser.error("give --lfw and/or --local")
    missing = [str(p) for p in (args.lfw, args.local) if p and not p.is_dir()]
    if missing:
        parser.error(f"not a folder: {', '.join(missing)}")
    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    unknown = [c for c in conditions if c not in ec.CONDITIONS_BY_NAME]
    if unknown:
        parser.error(f"unknown condition(s): {', '.join(unknown)}")
    manifest: Optional[List[ec.ManifestRow]] = None
    if args.local:
        try:
            manifest = ec.load_manifest(args.local)
        except ec.ManifestError as exc:
            parser.error(str(exc))

    current = MatchPolicy.from_config(vars(Config))
    models = Models()
    report: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_signature": models.signature,
        "current_policy": vars(current) if hasattr(current, "__dict__") else str(current),
        "target": args.target,
        "seeds": args.seeds,
        "bootstrap": {"reps": BOOTSTRAP_REPS, "seed": BOOTSTRAP_SEED, "unit": "identity", "interval": "95% percentile"},
        "limitations": list(LIMITATIONS),
        "datasets": [],
        "synthetic_slices": None,
    }
    if args.lfw:
        lfw = extract(list_dataset(args.lfw), args.cache, "lfw", models)
        report["datasets"].append(
            evaluate(lfw, args.gallery_sizes, args.enroll_k, args.seeds, args.target, current, (args.slice_k, args.slice_gallery))
        )
        if args.slices:
            report["synthetic_slices"] = synthetic_slices(
                lfw,
                current,
                gallery_size=args.slice_gallery,
                enroll_k=args.slice_k,
                seed=args.slice_seed,
                conditions=conditions,
                cache_dir=args.cache,
                models=models,
            )
        else:
            report["synthetic_reason"] = "--no-slices"
    else:
        report["synthetic_reason"] = "no --lfw given"

    if args.local and manifest is not None:
        local = extract(list_manifest(manifest), args.cache, "local", models)
        enrolled = len({s.label for s in local.samples if s.role == ev.ENROLL and s.acquired})
        report["datasets"].append(evaluate(local, [enrolled], args.enroll_k, args.seeds, args.target, current, (0, 0)))
        report["local"] = {"measured": True, "reason": f"{len(manifest)} photos from {args.local / ec.MANIFEST_NAME}"}
    elif args.local:
        local = extract(list_dataset(args.local), args.cache, "local", models)
        enrolled = len({s.label for s in local.samples if s.role})
        report["datasets"].append(evaluate(local, [enrolled], args.enroll_k, args.seeds, args.target, current, (0, 0)))
        report["local"] = {
            "measured": True,
            "reason": f"folder layout without {ec.MANIFEST_NAME}: overall rates only, conditions {ec.NOT_MEASURED}",
        }
    else:
        report["local"] = {"measured": False, "reason": f"no --local set with {ec.MANIFEST_NAME}"}

    out = args.out / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=_json_default), encoding="utf-8")
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    print(f"Report: {out / 'report.md'}")
    return 0


def _json_default(value: Any) -> Any:
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, np.bool_):
        return bool(value)
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


if __name__ == "__main__":
    raise SystemExit(main())
