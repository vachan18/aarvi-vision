"""Offline evaluation of recognition reliability (#91).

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
  misidentifications, uncertain and unknown).

This module needs no Flask app and no models: the scripts in ``scripts/eval/``
extract embeddings, and the tests use synthetic ones.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from app.services.face_track_service import vote
from app.services.identity_gallery import GallerySnapshot, mean_centroid
from app.services.match_policy import RECOGNIZED, MatchPolicy, classify


@dataclass(frozen=True)
class Sample:
    """One face image of one identity, as an embedding."""

    label: str
    embedding: np.ndarray
    face_px: float  # shorter side of the face box
    role: Optional[str] = None  # "enroll" / "probe" for curated sets, None to split at random


@dataclass(frozen=True)
class Probe:
    label: str  # the identity in the photo
    enrolled: bool  # True: a genuine probe; False: an impostor
    embedding: np.ndarray
    face_px: float


@dataclass(frozen=True)
class Scored:
    """Gallery scores of every probe, ready for any number of policy sweeps."""

    genuine: np.ndarray  # bool (n,)
    correct_top1: np.ndarray  # bool (n,): top-1 person is the true person
    top1: np.ndarray  # float (n,)
    top2: np.ndarray  # float (n,), NaN when one person is enrolled
    face_px: np.ndarray  # float (n,)
    top1_label: Tuple[str, ...]
    label: Tuple[str, ...]  # identity in each probe photo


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

    Identities need ``enroll_k + 1`` samples to be enrolled (one left to probe
    with); curated samples with roles use them as given. Everyone not enrolled
    is an impostor. Per-identity probe caps stop a few heavily photographed
    people from dominating the rates.
    """
    by_label: Dict[str, List[Sample]] = {}
    for sample in samples:
        by_label.setdefault(sample.label, []).append(sample)

    def enrol_split(items: List[Sample]) -> Optional[Tuple[List[Sample], List[Sample]]]:
        if any(s.role for s in items):
            enroll = [s for s in items if s.role == "enroll"][:enroll_k]
            probe = [s for s in items if s.role == "probe"]
        else:
            order = rng.permutation(len(items))
            shuffled = [items[i] for i in order]
            enroll, probe = shuffled[:enroll_k], shuffled[enroll_k:]
        return (enroll, probe) if enroll and probe else None

    eligible = sorted(label for label, items in by_label.items() if len(items) > enroll_k or any(s.role for s in items))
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
        probes.extend(Probe(label, True, s.embedding, s.face_px) for s in probe[:max_probes_per_identity])

    impostors = [
        Probe(label, False, s.embedding, s.face_px)
        for label in sorted(set(by_label) - chosen)
        for s in by_label[label][:2]
    ]
    if len(impostors) > max_impostor_probes:
        keep = rng.choice(len(impostors), size=max_impostor_probes, replace=False)
        impostors = [impostors[i] for i in sorted(keep)]
    return identities, probes + impostors


def score(identities: List[dict], probes: Sequence[Probe]) -> Scored:
    """Match every probe against the whole gallery with the production matcher."""
    snapshot = GallerySnapshot.from_identities(
        identities, token=None, model_signature="eval", database_path="eval", next_expiry=None
    )
    matches = snapshot.match(np.vstack([p.embedding.reshape(1, -1) for p in probes]))
    top1_label = tuple(snapshot.names[m.index] for m in matches)
    return Scored(
        genuine=np.array([p.enrolled for p in probes]),
        correct_top1=np.array([p.enrolled and p.label == t for p, t in zip(probes, top1_label)]),
        top1=np.array([m.similarity for m in matches], dtype=np.float64),
        top2=np.array(
            [np.nan if m.runner_up_similarity is None else m.runner_up_similarity for m in matches],
            dtype=np.float64,
        ),
        face_px=np.array([p.face_px for p in probes], dtype=np.float64),
        top1_label=top1_label,
        label=tuple(p.label for p in probes),
    )


def decisions(scored: Scored, policy: MatchPolicy) -> np.ndarray:
    """``classify`` for every probe (array of status strings)."""
    return np.array(
        [
            classify(float(s), None if np.isnan(r) else float(r), float(px), policy)
            for s, r, px in zip(scored.top1, scored.top2, scored.face_px)
        ]
    )


def rates(scored: Scored, policy: MatchPolicy) -> Rates:
    status = decisions(scored, policy)
    accepted = status == RECOGNIZED
    uncertain = status == "uncertain"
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
        far=frac(accepted & imp, n_imp),
        misid=frac(accepted & gen & ~scored.correct_top1, n_gen),
        frr=frac(gen & ~(accepted & scored.correct_top1), n_gen),
        genuine_uncertain=frac(uncertain & gen, n_gen),
        impostor_uncertain=frac(uncertain & imp, n_imp),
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


def equal_error_rate(curve: Sequence[Rates]) -> Tuple[float, float]:
    """(threshold, rate) where FAR and FRR are closest on a sweep."""
    best = min(curve, key=lambda r: abs(r.far - r.frr))
    return best.threshold, (best.far + best.frr) / 2


def lowest_threshold_meeting(curve: Sequence[Rates], max_far: float, max_misid: float) -> Optional[Rates]:
    """The lowest threshold (so the lowest FRR) whose FAR and misidentification meet the targets."""
    ok = [r for r in curve if r.far <= max_far and r.misid <= max_misid]
    return min(ok, key=lambda r: r.threshold) if ok else None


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
