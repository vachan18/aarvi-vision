"""The offline recognition evaluation harness, on synthetic embeddings (#91).

No face images are needed: each identity is a random direction, and its
"photos" are noisy copies of it.
"""
import numpy as np
import pytest

from app.services import recognition_eval as ev
from app.services.match_policy import MatchPolicy


def _samples(n_identities=30, photos=6, noise=0.6, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n_identities):
        centre = rng.normal(size=128)
        for _ in range(photos):
            out.append(ev.Sample(f"id{i:02d}", (centre + noise * rng.normal(size=128)).astype(np.float32), 100.0))
    return out


def test_split_is_deterministic_and_open_set():
    samples = _samples()
    a = ev.split_open_set(samples, gallery_size=10, enroll_k=2, rng=np.random.default_rng(1))
    b = ev.split_open_set(samples, gallery_size=10, enroll_k=2, rng=np.random.default_rng(1))
    assert [i["name"] for i in a[0]] == [i["name"] for i in b[0]]
    assert [p.label for p in a[1]] == [p.label for p in b[1]]

    identities, probes = a
    enrolled = {i["name"] for i in identities}
    assert len(identities) == 10 and all(i["photos_count"] == 2 for i in identities)
    genuine = [p for p in probes if p.enrolled]
    impostors = [p for p in probes if not p.enrolled]
    assert {p.label for p in genuine} <= enrolled
    assert not ({p.label for p in impostors} & enrolled), "an impostor must never be enrolled"
    assert len(genuine) == 10 * 4  # 6 photos - 2 enrolled
    assert len(impostors) == 20 * 2  # 2 photos per non-enrolled identity


def test_split_rejects_too_large_gallery():
    with pytest.raises(ValueError):
        ev.split_open_set(_samples(n_identities=5), gallery_size=6, enroll_k=2, rng=np.random.default_rng(0))


def test_curated_roles_are_respected():
    rng = np.random.default_rng(0)
    emb = lambda: rng.normal(size=128).astype(np.float32)  # noqa: E731
    samples = [
        ev.Sample("me", emb(), 90, "enroll"),
        ev.Sample("me", emb(), 90, "probe"),
        ev.Sample("me", emb(), 90, "probe"),
        ev.Sample("visitor", emb(), 90, None),
    ]
    identities, probes = ev.split_open_set(samples, gallery_size=1, enroll_k=4, rng=rng)
    assert [i["name"] for i in identities] == ["me"] and identities[0]["photos_count"] == 1
    assert sorted((p.label, p.enrolled) for p in probes) == [("me", True), ("me", True), ("visitor", False)]


def _scored(top1, top2, genuine, correct):
    n = len(top1)
    return ev.Scored(
        genuine=np.array(genuine),
        correct_top1=np.array(correct),
        top1=np.array(top1, dtype=float),
        top2=np.array(top2, dtype=float),
        face_px=np.full(n, 100.0),
        top1_label=tuple("x" for _ in range(n)),
        label=tuple(f"l{i}" for i in range(n)),
    )


def test_rates_count_each_outcome():
    scored = _scored(
        top1=[0.9, 0.9, 0.45, 0.2, 0.9, 0.45, 0.2],
        top2=[0.1] * 7,
        genuine=[True, True, True, True, False, False, False],
        correct=[True, False, True, True, False, False, False],
    )
    r = ev.rates(scored, MatchPolicy(threshold=0.5, uncertain_lower=0.4, min_margin=0.0, min_face_px=0))
    assert (r.genuine, r.impostor) == (4, 3)
    assert r.far == pytest.approx(1 / 3)  # the impostor at 0.9
    assert r.misid == pytest.approx(1 / 4)  # genuine named as the wrong person
    assert r.frr == pytest.approx(3 / 4)  # wrong person, uncertain, unknown
    assert r.genuine_uncertain == pytest.approx(1 / 4)
    assert r.impostor_uncertain == pytest.approx(1 / 3)


def test_margin_turns_near_ties_into_uncertain():
    scored = _scored([0.8], [0.78], [False], [False])
    assert ev.rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0)).far == 1.0
    assert ev.rates(scored, MatchPolicy(0.5, 0.4, 0.05, 0)).far == 0.0


def test_sweep_eer_and_target_selection():
    identities, probes = ev.split_open_set(_samples(), gallery_size=10, enroll_k=2, rng=np.random.default_rng(2))
    scored = ev.score(identities, probes)
    thresholds = np.round(np.arange(0.0, 1.0, 0.02), 2)
    curve = ev.sweep(scored, thresholds, MatchPolicy(0.5, 0.4, 0.0, 0))
    fars = [r.far for r in curve]
    frrs = [r.frr for r in curve]
    assert fars == sorted(fars, reverse=True), "FAR falls as the threshold rises"
    assert frrs == sorted(frrs), "FRR rises as the threshold rises"
    eer_t, eer = ev.equal_error_rate(curve)
    assert 0.0 <= eer <= 0.5 and 0.0 <= eer_t < 1.0
    best = ev.lowest_threshold_meeting(curve, max_far=0.01, max_misid=0.01)
    assert best is not None and best.far <= 0.01 and best.misid <= 0.01
    assert all(r.far > 0.01 or r.misid > 0.01 for r in curve if r.threshold < best.threshold)


def test_score_uses_the_whole_gallery():
    identities, probes = ev.split_open_set(_samples(noise=0.3), gallery_size=10, enroll_k=2, rng=np.random.default_rng(3))
    scored = ev.score(identities, probes)
    # With little noise every genuine probe's best person is itself.
    assert scored.correct_top1[scored.genuine].all()
    assert (scored.top1 >= np.nan_to_num(scored.top2, nan=-1)).all()


def test_track_simulation_voting_helps_against_random_errors():
    identities, probes = ev.split_open_set(_samples(noise=1.0), gallery_size=10, enroll_k=2, rng=np.random.default_rng(4))
    scored = ev.score(identities, probes)
    policy = MatchPolicy(0.3, 0.2, 0.0, 0)
    single = ev.simulate_tracks(scored, policy, frames_required=1, window=1, tracks=3000, rng=np.random.default_rng(5))
    voted = ev.simulate_tracks(scored, policy, frames_required=2, window=3, tracks=3000, rng=np.random.default_rng(5))
    assert voted.misid <= single.misid
    assert 0.0 <= voted.far <= 1.0 and 0.0 <= voted.frr <= 1.0


def test_expression_report():
    report = ev.expression_report(
        true_labels=["happy", "happy", "sad", "sad", "neutral"],
        predicted=["happy", "sad", "sad", None, "neutral"],
        confidence=[0.9, 0.5, 0.4, 0.0, 0.8],
        thresholds=(0.45, 0.85),
    )
    assert report["faces"] == 5
    assert report["accuracy"] == pytest.approx(3 / 4)  # unusable faces are not scored
    assert report["per_class_recall"] == {"happy": 0.5, "neutral": 1.0, "sad": 0.5}
    assert report["confusion"]["sad"]["unusable"] == 1
    low, high = report["by_threshold"]
    assert (low["coverage"], low["accuracy"]) == (pytest.approx(3 / 5), pytest.approx(2 / 3))
    assert (high["coverage"], high["accuracy"]) == (pytest.approx(1 / 5), 1.0)
