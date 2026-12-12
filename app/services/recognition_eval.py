"""Offline evaluation of recognition reliability (#91, #222).

Measures how often the live pipeline names the wrong person or misses the
right one, using the production code for every decision:

* the gallery is a real :class:`~app.services.identity_gallery.GallerySnapshot`,
  so each person is scored exactly as live: the best of the nearest photo and
  the photos' mean, against every enrolled person ("whole-gallery" matching);
* each decision is :func:`~app.services.match_policy.classify`;
* multi-frame confirmation is :func:`~app.services.face_track_service.vote`.

**Open-set protocol.** Some identities are enrolled with ``enroll_k`` photos;
their other photos are *genuine* probes. Other identities are never enrolled;
their photos are *impostor* probes. That matches real use: most faces a camera
sees belong to nobody in the gallery.

**Rates** (only ``recognized`` counts as naming someone; ``uncertain`` hides
the name):

* ``far``: impostor probes named as anyone (false acceptance).
* ``misid``: genuine probes named as the wrong enrolled person.
* ``frr``: genuine probes not named as themselves (false rejection; includes
  misidentifications, uncertain, unknown and failures to acquire).
* ``fta_genuine`` / ``fta_impostor``: probes where no face was detected or no
  embedding could be made (Failure-to-Acquire, #222). Such a probe is never
  named, so a genuine one also counts in ``frr``; they are reported separately
  so a detection failure is not mistaken for a matching failure.

:func:`bootstrap_rates` gives seeded confidence intervals, resampling whole
identities because one person's photos are not independent.

This module needs no Flask app and no models: the scripts in ``scripts/eval/``
extract embeddings, and the tests use synthetic ones.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

from app.services.face_track_service import vote
from app.services.identity_gallery import GallerySnapshot, mean_centroid
from app.services.match_policy import RECOGNIZED, UNCERTAIN, MatchPolicy, classify

# Harness-only status: the probe never reached the matcher (no face, no embedding).
NOT_ACQUIRED = "not_acquired"

# Roles of curated samples. "impostor" marks a person who must never be enrolled.
ENROLL, PROBE, IMPOSTOR = "enroll", "probe", "impostor"


@dataclass(frozen=True)
class Sample:
    """One face image of one identity, as an embedding."""

    label: str
    embedding: np.ndarray
    face_px: float  # shorter side of the face box
    role: Optional[str] = None  # "enroll" / "probe" / "impostor" for curated sets, None to split at random
    acquired: bool = True  # False: no face detected or no embedding (the embedding is unused)
    key: str = ""  # stable id of the image (e.g. its relative path), for slicing and perturbation


@dataclass(frozen=True)
class Probe:
    label: str  # the identity in the photo
    enrolled: bool  # True: a genuine probe; False: an impostor
    embedding: np.ndarray
    face_px: float
    acquired: bool = True
    key: str = ""


@dataclass(frozen=True)
class Scored:
    """Gallery scores of every probe, ready for any number of policy sweeps."""

    genuine: np.ndarray  # bool (n,)
    correct_top1: np.ndarray  # bool (n,): top-1 person is the true person
    top1: np.ndarray  # float (n,), -inf when not acquired
    top2: np.ndarray  # float (n,), NaN when one person is enrolled or not acquired
    face_px: np.ndarray  # float (n,)
    top1_label: Tuple[str, ...]  # "" when not acquired
    label: Tuple[str, ...]  # identity in each probe photo
    acquired: Optional[np.ndarray] = None  # bool (n,); None means every probe was acquired
    key: Optional[Tuple[str, ...]] = None  # image key of each probe, when known

    @property
    def acquired_mask(self) -> np.ndarray:
        return np.ones(len(self.top1), dtype=bool) if self.acquired is None else np.asarray(self.acquired, dtype=bool)

    def __len__(self) -> int:
        return len(self.top1)


@dataclass(frozen=True)
class Rates:
    threshold: float
    uncertain_lower: float
    min_margin: float
    min_face_px: int
    genuine: int
    impostor: int
    far: float
    misid: float
    frr: float
    genuine_uncertain: float
    impostor_uncertain: float
    fta_genuine: float = 0.0
    fta_impostor: float = 0.0

    def as_dict(self) -> Dict[str, float]:
        return asdict(self)


def split_open_set(
    samples: Sequence[Sample],
    *,
    gallery_size: int,
    enroll_k: int,
    rng: np.random.Generator,
    max_probes_per_identity: int = 10,
    max_impostor_probes: int = 3000,
) -> Tuple[List[dict], List[Probe]]:
    """Choose enrolled identities and build gallery identities and probes.

    Identities need ``enroll_k`` acquired samples plus one more to probe with;
    curated samples with roles use them as given, and a curated set only ever
    enrols people with ``enroll`` samples. Everyone not enrolled is an
    impostor. Samples that were not acquired are never enrolled but stay as
    probes, so they count as failures to acquire. Per-identity probe caps stop
    a few heavily photographed people from dominating the rates.
    """
    by_label: Dict[str, List[Sample]] = {}
    for sample in samples:
        by_label.setdefault(sample.label, []).append(sample)
    curated = any(s.role for s in samples)

    def enrol_split(items: List[Sample]) -> Optional[Tuple[List[Sample], List[Sample]]]:
        if curated:
            enroll = [s for s in items if s.role == ENROLL and s.acquired][:enroll_k]
            probe = [s for s in items if s.role == PROBE]
        else:
            order = rng.permutation(len(items))
            shuffled = [items[i] for i in order]
            chosen_ids = {id(s) for s in [s for s in shuffled if s.acquired][:enroll_k]}
            enroll = [s for s in shuffled if id(s) in chosen_ids]
            probe = [s for s in shuffled if id(s) not in chosen_ids]
        return (enroll, probe) if enroll and probe else None

    def eligible_label(items: List[Sample]) -> bool:
        if curated:
            return any(s.role == ENROLL and s.acquired for s in items)
        return len(items) > enroll_k and sum(s.acquired for s in items) >= enroll_k

    eligible = sorted(label for label, items in by_label.items() if eligible_label(items))
    if gallery_size > len(eligible):
        raise ValueError(f"Only {len(eligible)} identities can be enrolled; asked for {gallery_size}.")
    chosen = set(rng.choice(eligible, size=gallery_size, replace=False).tolist())

    identities: List[dict] = []
    probes: List[Probe] = []
    for person_id, label in enumerate(sorted(chosen), start=1):
        split = enrol_split(by_label[label])
        if split is None:
            continue
        enroll, probe = split
        embeddings = [s.embedding.reshape(1, -1) for s in enroll]
        identities.append(
            {
                "person_id": person_id,
                "name": label,
                "embeddings": embeddings,
                "centroid": mean_centroid(embeddings),
                "photos_count": len(embeddings),
            }
        )
        probes.extend(
            Probe(label, True, s.embedding, s.face_px, s.acquired, s.key) for s in probe[:max_probes_per_identity]
        )

    impostors = [
        Probe(label, False, s.embedding, s.face_px, s.acquired, s.key)
        for label in sorted(set(by_label) - chosen)
        for s in [x for x in by_label[label] if x.role != ENROLL][:2]
    ]
    if len(impostors) > max_impostor_probes:
        keep = rng.choice(len(impostors), size=max_impostor_probes, replace=False)
        impostors = [impostors[i] for i in sorted(keep)]
    return identities, probes + impostors


def score(identities: List[dict], probes: Sequence[Probe]) -> Scored:
    """Match every acquired probe against the whole gallery with the production matcher."""
    snapshot = GallerySnapshot.from_identities(
        identities, token=None, model_signature="eval", database_path="eval", next_expiry=None
    )
    acquired = np.array([p.acquired for p in probes], dtype=bool)
    n = len(probes)
    top1 = np.full(n, -np.inf)
    top2 = np.full(n, np.nan)
    top1_label = [""] * n
    rows = np.flatnonzero(acquired)
    if rows.size:
        matches = snapshot.match(np.vstack([probes[i].embedding.reshape(1, -1) for i in rows]))
        for i, m in zip(rows, matches):
            if m is None:  # empty gallery: nobody can be named
                continue
            top1[i] = m.similarity
            top2[i] = np.nan if m.runner_up_similarity is None else m.runner_up_similarity
            top1_label[i] = snapshot.names[m.index]
    return Scored(
        genuine=np.array([p.enrolled for p in probes], dtype=bool),
        correct_top1=np.array([p.enrolled and p.label == t for p, t in zip(probes, top1_label)], dtype=bool),
        top1=top1,
        top2=top2,
        face_px=np.array([p.face_px for p in probes], dtype=np.float64),
        top1_label=tuple(top1_label),
        label=tuple(p.label for p in probes),
        acquired=acquired,
        key=tuple(p.key for p in probes),
    )


def pool(parts: Sequence[Scored]) -> Scored:
    """Concatenate scores, e.g. of several random enrolments."""
    if not parts:
        raise ValueError("Nothing to pool.")
    keys = None if any(p.key is None for p in parts) else tuple(x for p in parts for x in p.key)
    return Scored(
        genuine=np.concatenate([p.genuine for p in parts]),
        correct_top1=np.concatenate([p.correct_top1 for p in parts]),
        top1=np.concatenate([p.top1 for p in parts]),
        top2=np.concatenate([p.top2 for p in parts]),
        face_px=np.concatenate([p.face_px for p in parts]),
        top1_label=tuple(x for p in parts for x in p.top1_label),
        label=tuple(x for p in parts for x in p.label),
        acquired=np.concatenate([p.acquired_mask for p in parts]),
        key=keys,
    )


def subset(scored: Scored, mask: np.ndarray) -> Scored:
    """The probes where ``mask`` is True (a slice: a yaw bin, look-alikes, ...)."""
    mask = np.asarray(mask, dtype=bool)
    if mask.shape != (len(scored),):
        raise ValueError(f"Mask has shape {mask.shape}, expected ({len(scored)},).")
    idx = np.flatnonzero(mask)
    return Scored(
        genuine=scored.genuine[idx],
        correct_top1=scored.correct_top1[idx],
        top1=scored.top1[idx],
        top2=scored.top2[idx],
        face_px=scored.face_px[idx],
        top1_label=tuple(scored.top1_label[i] for i in idx),
        label=tuple(scored.label[i] for i in idx),
        acquired=scored.acquired_mask[idx],
        key=None if scored.key is None else tuple(scored.key[i] for i in idx),
    )


def decisions(scored: Scored, policy: MatchPolicy) -> np.ndarray:
    """``classify`` for every acquired probe, ``not_acquired`` for the rest (array of status strings)."""
    return np.array(
        [
            classify(float(s), None if np.isnan(r) else float(r), float(px), policy) if ok else NOT_ACQUIRED
            for s, r, px, ok in zip(scored.top1, scored.top2, scored.face_px, scored.acquired_mask)
        ],
        dtype=object,
    )


def _outcomes(scored: Scored, policy: MatchPolicy) -> Dict[str, np.ndarray]:
    """Per-probe error indicators that every rate is a mean of."""
    status = decisions(scored, policy)
    accepted = status == RECOGNIZED
    return {
        "accepted": accepted,
        "uncertain": status == UNCERTAIN,
        "not_acquired": status == NOT_ACQUIRED,
        "named_self": accepted & scored.correct_top1,
        "misid": accepted & ~scored.correct_top1,
    }


def rates(scored: Scored, policy: MatchPolicy) -> Rates:
    o = _outcomes(scored, policy)
    gen, imp = scored.genuine, ~scored.genuine
    n_gen, n_imp = int(gen.sum()), int(imp.sum())

    def frac(mask: np.ndarray, total: int) -> float:
        return float(mask.sum()) / total if total else float("nan")

    return Rates(
        threshold=policy.threshold,
        uncertain_lower=policy.uncertain_lower,
        min_margin=policy.min_margin,
        min_face_px=policy.min_face_px,
        genuine=n_gen,
        impostor=n_imp,
        far=frac(o["accepted"] & imp, n_imp),
        misid=frac(o["misid"] & gen, n_gen),
        frr=frac(gen & ~o["named_self"], n_gen),
        genuine_uncertain=frac(o["uncertain"] & gen, n_gen),
        impostor_uncertain=frac(o["uncertain"] & imp, n_imp),
        fta_genuine=frac(o["not_acquired"] & gen, n_gen),
        fta_impostor=frac(o["not_acquired"] & imp, n_imp),
    )


def sweep(scored: Scored, thresholds: Iterable[float], base: MatchPolicy) -> List[Rates]:
    """Rates at each threshold, other policy values held. ``uncertain_lower`` is capped at the threshold."""
    out = []
    for t in thresholds:
        t = float(t)
        policy = MatchPolicy(
            threshold=t,
            uncertain_lower=min(base.uncertain_lower, t),
            min_margin=base.min_margin,
            min_face_px=base.min_face_px,
        )
        out.append(rates(scored, policy))
    return out


def margin_sweep(scored: Scored, base: MatchPolicy, margins: Iterable[float]) -> List[Rates]:
    """Rates at each ``min_margin``, other policy values held."""
    return [rates(scored, replace(base, min_margin=float(m))) for m in margins]


def equal_error_rate(curve: Sequence[Rates]) -> Tuple[float, float]:
    """(threshold, rate) where FAR and FRR are closest on a sweep."""
    best = min(curve, key=lambda r: abs(r.far - r.frr))
    return best.threshold, (best.far + best.frr) / 2


def lowest_threshold_meeting(curve: Sequence[Rates], max_far: float, max_misid: float) -> Optional[Rates]:
    """The lowest threshold (so the lowest FRR) whose FAR and misidentification meet the targets."""
    ok = [r for r in curve if r.far <= max_far and r.misid <= max_misid]
    return min(ok, key=lambda r: r.threshold) if ok else None


def _cluster_interval(
    errors: np.ndarray, labels: Sequence[str], reps: int, rng: np.random.Generator, alpha: float
) -> Dict[str, Optional[float]]:
    """Point estimate and percentile interval of a rate, resampling whole identities."""
    n = int(errors.size)
    events = int(errors.sum())
    result: Dict[str, Optional[float]] = {
        "point": events / n if n else float("nan"),
        "lo": float("nan"),
        "hi": float("nan"),
        "events": events,
        "n": n,
        # With no events the bootstrap interval collapses to [0, 0]; the rule of
        # three (3/n) is the approximate 95% upper bound for an unseen event.
        "rule_of_three_upper": (3.0 / n) if n and events == 0 else None,
    }
    if not n:
        return result
    names, cluster = np.unique(np.asarray(labels, dtype=object).astype(str), return_inverse=True)
    sums = np.bincount(cluster, weights=errors.astype(np.float64), minlength=len(names))
    counts = np.bincount(cluster, minlength=len(names)).astype(np.float64)
    draws = rng.integers(0, len(names), size=(reps, len(names)))
    boot = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    result["lo"] = float(np.quantile(boot, alpha / 2))
    result["hi"] = float(np.quantile(boot, 1 - alpha / 2))
    return result


def bootstrap_rates(
    scored: Scored,
    policy: MatchPolicy,
    *,
    rng: np.random.Generator,
    reps: int = 1000,
    alpha: float = 0.05,
) -> Dict[str, Dict[str, Optional[float]]]:
    """Seeded bootstrap confidence intervals on FAR, misidentification, FRR and FTA.

    Genuine and impostor probes are resampled separately, by **identity**
    (cluster bootstrap): one person's photos are correlated, so resampling
    single probes would give intervals that are too narrow. Decisions are made
    once; each replicate only re-weights them. Each rate carries its event
    count, sample size and, when no event was seen, the rule-of-three bound.
    """
    if reps < 1:
        raise ValueError("reps must be at least 1.")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1.")
    o = _outcomes(scored, policy)
    labels = np.asarray(scored.label, dtype=object)
    gen, imp = scored.genuine, ~scored.genuine
    return {
        "far": _cluster_interval(o["accepted"][imp], labels[imp], reps, rng, alpha),
        "misid": _cluster_interval(o["misid"][gen], labels[gen], reps, rng, alpha),
        "frr": _cluster_interval(~o["named_self"][gen], labels[gen], reps, rng, alpha),
        "fta_genuine": _cluster_interval(o["not_acquired"][gen], labels[gen], reps, rng, alpha),
        "fta_impostor": _cluster_interval(o["not_acquired"][imp], labels[imp], reps, rng, alpha),
    }


def lookalike_labels(identities: Sequence[dict], fraction: float = 0.02) -> Set[str]:
    """Enrolled people in the closest ``fraction`` of centroid pairs (at least one pair).

    A stand-in for look-alikes (twins, siblings) in sets that have none, such as
    LFW: the people the gallery finds hardest to tell apart.
    """
    if not 0 < fraction <= 1:
        raise ValueError("fraction must be in (0, 1].")
    if len(identities) < 2:
        return set()
    names = [str(i["name"]) for i in identities]
    centroids = np.vstack([np.asarray(i["centroid"], dtype=np.float64).reshape(1, -1) for i in identities])
    centroids /= np.maximum(np.linalg.norm(centroids, axis=1, keepdims=True), 1e-12)
    sims = centroids @ centroids.T
    a, b = np.triu_indices(len(names), k=1)
    pair_sims = sims[a, b]
    keep = max(1, int(round(fraction * pair_sims.size)))
    closest = np.argsort(-pair_sims, kind="stable")[:keep]
    return {names[a[i]] for i in closest} | {names[b[i]] for i in closest}


@dataclass(frozen=True)
class TrackRates:
    frames_required: int
    window: int
    tracks: int
    far: float  # impostor tracks confirmed as anyone
    misid: float  # genuine tracks confirmed as the wrong person
    frr: float  # genuine tracks never confirmed as themselves


def simulate_tracks(
    scored: Scored,
    policy: MatchPolicy,
    *,
    frames_required: int,
    window: int,
    tracks: int,
    rng: np.random.Generator,
) -> TrackRates:
    """Per-track error rates of N-of-M confirmation.

    Each simulated track is ``window`` frames of one identity, drawn with
    replacement from that identity's probes, voted with the production
    :func:`vote`. Real frames are more alike than independent draws, so this
    understates how much voting helps against random errors and is the
    conservative case for repeated errors.
    """
    status = decisions(scored, policy)
    named = [t if st == RECOGNIZED else None for st, t in zip(status, scored.top1_label)]
    genuine: Dict[str, List[int]] = {}
    impostor: Dict[str, List[int]] = {}
    for i, (gen, label) in enumerate(zip(scored.genuine, scored.label)):
        (genuine if gen else impostor).setdefault(label, []).append(i)
    genuine_labels, impostor_labels = sorted(genuine), sorted(impostor)
    if not genuine_labels or not impostor_labels:
        raise ValueError("Track simulation needs genuine and impostor probes.")

    gen_wrong = gen_missed = imp_accepted = 0
    for _ in range(tracks):
        label = genuine_labels[rng.integers(len(genuine_labels))]
        frames = rng.choice(genuine[label], size=window, replace=True)
        confirmed = vote([named[i] for i in frames], frames_required)
        if confirmed != label:
            gen_missed += 1
            gen_wrong += confirmed is not None
        # Impostors mostly have one or two photos, so their tracks repeat the
        # same frames: the hard case, as a repeated error is not voted away.
        label = impostor_labels[rng.integers(len(impostor_labels))]
        frames = rng.choice(impostor[label], size=window, replace=True)
        imp_accepted += vote([named[i] for i in frames], frames_required) is not None
    return TrackRates(
        frames_required=frames_required,
        window=window,
        tracks=tracks,
        far=imp_accepted / tracks,
        misid=gen_wrong / tracks,
        frr=gen_missed / tracks,
    )



def expression_report(
    true_labels: Sequence[str],
    predicted: Sequence[Optional[str]],
    confidence: Sequence[float],
    thresholds: Iterable[float] = (0.3, 0.45, 0.6, 0.75),
) -> dict:
    """Accuracy of expression estimates on labelled faces (#70).

    ``predicted`` is the top reported class (the candidate, before the confidence
    check), or None when the face was unusable. For each confidence threshold the
    report gives *coverage* (how often an expression would be spoken) and the
    *accuracy* of what would be spoken, which is what a user hears.
    """
    true = list(true_labels)
    pred = list(predicted)
    conf = np.asarray(confidence, dtype=float)
    labels = sorted(set(true) | {p for p in pred if p})
    confusion = {t: {p: 0 for p in labels + ["unusable"]} for t in labels}
    for t, p in zip(true, pred):
        confusion[t][p or "unusable"] += 1
    per_class = {}
    for t in labels:
        total = sum(1 for x in true if x == t)
        per_class[t] = confusion[t][t] / total if total else float("nan")
    usable = np.array([p is not None for p in pred])
    correct = np.array([p == t for t, p in zip(true, pred)])
    by_threshold = []
    for th in thresholds:
        spoken = usable & (conf >= th)
        by_threshold.append(
            {
                "threshold": float(th),
                "coverage": float(spoken.mean()) if len(true) else float("nan"),
                "accuracy": float(correct[spoken].mean()) if spoken.any() else float("nan"),
            }
        )
    return {
        "faces": len(true),
        "accuracy": float(correct[usable].mean()) if usable.any() else float("nan"),
        "per_class_recall": per_class,
        "confusion": confusion,
        "by_threshold": by_threshold,
    }
