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


# --- #222: Failure-to-Acquire, pooling, slices, bootstrap, look-alikes ------


def _with_fta(samples, every=3):
    """Mark every ``every``-th sample of each identity after the first two as not acquired."""
    out, seen = [], {}
    for s in samples:
        n = seen.get(s.label, 0)
        seen[s.label] = n + 1
        lost = n >= 2 and n % every == 0
        out.append(ev.Sample(s.label, s.embedding, s.face_px, s.role, not lost, f"{s.label}/{n}"))
    return out


def test_split_is_unchanged_when_everything_is_acquired():
    """Adding FTA support must not change the open-set split of fully acquired data."""
    samples = _samples()
    keyed = [ev.Sample(s.label, s.embedding, s.face_px, None, True, f"k{i}") for i, s in enumerate(samples)]
    a = ev.split_open_set(samples, gallery_size=10, enroll_k=2, rng=np.random.default_rng(7))
    b = ev.split_open_set(keyed, gallery_size=10, enroll_k=2, rng=np.random.default_rng(7))
    assert [i["name"] for i in a[0]] == [i["name"] for i in b[0]]
    assert [p.label for p in a[1]] == [p.label for p in b[1]]
    for x, y in zip(a[1], b[1]):
        assert np.array_equal(x.embedding, y.embedding)


def test_unacquired_samples_are_never_enrolled_but_stay_as_probes():
    samples = _with_fta(_samples(photos=8))
    identities, probes = ev.split_open_set(samples, gallery_size=10, enroll_k=3, rng=np.random.default_rng(0))
    lost = [s.embedding for s in samples if not s.acquired]
    assert lost
    for identity in identities:
        assert identity["photos_count"] == 3
        for e in identity["embeddings"]:
            assert not any(np.array_equal(e.reshape(-1), x) for x in lost), "a lost photo was enrolled"
    assert any(not p.acquired and p.enrolled for p in probes)


def test_fta_is_reported_and_counted_in_frr_never_in_far():
    rng = np.random.default_rng(0)
    centre = rng.normal(size=128)
    identities = [
        {"person_id": 1, "name": "a", "embeddings": [centre.reshape(1, -1)], "centroid": (centre / np.linalg.norm(centre)).reshape(1, -1), "photos_count": 1}
    ]
    zero = np.zeros(128, np.float32)
    probes = [
        ev.Probe("a", True, centre.astype(np.float32), 100.0, True, "a/1"),  # named
        ev.Probe("a", True, zero, 0.0, False, "a/2"),  # genuine, no face
        ev.Probe("z", False, centre.astype(np.float32), 100.0, True, "z/1"),  # impostor named: a false accept
        ev.Probe("z", False, zero, 0.0, False, "z/2"),  # impostor, no face
    ]
    scored = ev.score(identities, probes)
    assert list(scored.acquired_mask) == [True, False, True, False]
    assert scored.top1[1] == -np.inf and scored.top1_label[1] == ""
    status = ev.decisions(scored, MatchPolicy(0.5, 0.4, 0.0, 0))
    assert list(status) == ["recognized", ev.NOT_ACQUIRED, "recognized", ev.NOT_ACQUIRED]

    r = ev.rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0))
    assert r.fta_genuine == pytest.approx(1 / 2)
    assert r.fta_impostor == pytest.approx(1 / 2)
    assert r.frr == pytest.approx(1 / 2), "the genuine probe that was not acquired is a false rejection"
    assert r.far == pytest.approx(1 / 2), "an impostor that was not acquired is never a false accept"
    assert r.misid == 0.0


def test_score_handles_no_acquired_probe():
    identities, probes = ev.split_open_set(_samples(), gallery_size=5, enroll_k=2, rng=np.random.default_rng(0))
    lost = [ev.Probe(p.label, p.enrolled, p.embedding, p.face_px, False, p.key) for p in probes]
    r = ev.rates(ev.score(identities, lost), MatchPolicy(0.5, 0.4, 0.0, 0))
    assert (r.far, r.frr, r.fta_genuine, r.fta_impostor) == (0.0, 1.0, 1.0, 1.0)


def test_pool_and_subset_keep_probes_aligned():
    samples = _with_fta(_samples(photos=8))
    parts = []
    for seed in (0, 1):
        identities, probes = ev.split_open_set(samples, gallery_size=8, enroll_k=2, rng=np.random.default_rng(seed))
        parts.append(ev.score(identities, probes))
    pooled = ev.pool(parts)
    assert len(pooled) == len(parts[0]) + len(parts[1])
    assert pooled.key == parts[0].key + parts[1].key
    assert list(pooled.acquired_mask) == list(parts[0].acquired_mask) + list(parts[1].acquired_mask)

    mask = np.zeros(len(pooled), dtype=bool)
    mask[[0, 3, len(pooled) - 1]] = True
    part = ev.subset(pooled, mask)
    assert part.key == (pooled.key[0], pooled.key[3], pooled.key[-1])
    assert list(part.top1) == [pooled.top1[0], pooled.top1[3], pooled.top1[-1]]
    with pytest.raises(ValueError):
        ev.subset(pooled, mask[:-1])
    with pytest.raises(ValueError):
        ev.pool([])


def test_scored_without_acquired_array_means_all_acquired():
    scored = _scored([0.9], [0.1], [True], [True])
    assert scored.acquired is None and scored.acquired_mask.all()
    assert ev.rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0)).fta_genuine == 0.0


def test_bootstrap_is_seeded_brackets_the_rate_and_resamples_identities():
    identities, probes = ev.split_open_set(_samples(noise=1.0), gallery_size=10, enroll_k=2, rng=np.random.default_rng(4))
    scored = ev.score(identities, probes)
    policy = MatchPolicy(0.3, 0.2, 0.0, 0)
    a = ev.bootstrap_rates(scored, policy, rng=np.random.default_rng(9), reps=300)
    b = ev.bootstrap_rates(scored, policy, rng=np.random.default_rng(9), reps=300)
    assert a == b, "the same seed must give the same intervals"
    point = ev.rates(scored, policy)
    for name, value in (("far", point.far), ("frr", point.frr), ("misid", point.misid)):
        ci = a[name]
        assert ci["point"] == pytest.approx(value)
        assert ci["lo"] <= ci["point"] <= ci["hi"]
    assert a["far"]["n"] == point.impostor and a["frr"]["n"] == point.genuine


def test_bootstrap_resamples_whole_identities():
    """All of one person's probes fail and the other's pass: a cluster bootstrap can only give 0, 1/2 or 1."""
    scored = _scored(
        top1=[0.9, 0.9, 0.9, 0.1, 0.1, 0.1],
        top2=[0.0] * 6,
        genuine=[True] * 6,
        correct=[True] * 6,
    )
    scored = ev.Scored(**{**scored.__dict__, "label": ("a", "a", "a", "b", "b", "b")})
    ci = ev.bootstrap_rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0), rng=np.random.default_rng(0), reps=500)["frr"]
    assert ci["point"] == pytest.approx(0.5)
    assert {ci["lo"], ci["hi"]} <= {0.0, 0.5, 1.0}
    assert (ci["lo"], ci["hi"]) == (0.0, 1.0)


def test_bootstrap_zero_events_gives_rule_of_three_bound():
    scored = _scored([0.1] * 4, [0.0] * 4, [False] * 4, [False] * 4)
    far = ev.bootstrap_rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0), rng=np.random.default_rng(0), reps=50)["far"]
    assert (far["point"], far["lo"], far["hi"], far["events"]) == (0.0, 0.0, 0.0, 0)
    assert far["rule_of_three_upper"] == pytest.approx(3 / 4)
    frr = ev.bootstrap_rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0), rng=np.random.default_rng(0), reps=50)["frr"]
    assert frr["n"] == 0 and frr["point"] != frr["point"]  # no genuine probes: NaN, not 0
    with pytest.raises(ValueError):
        ev.bootstrap_rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0), rng=np.random.default_rng(0), reps=0)
    with pytest.raises(ValueError):
        ev.bootstrap_rates(scored, MatchPolicy(0.5, 0.4, 0.0, 0), rng=np.random.default_rng(0), alpha=1.5)


def _identity(pid, name, vector):
    v = np.asarray(vector, dtype=np.float64)
    return {"person_id": pid, "name": name, "embeddings": [v.reshape(1, -1)], "centroid": (v / np.linalg.norm(v)).reshape(1, -1), "photos_count": 1}


def test_lookalike_labels_pick_the_closest_centroid_pairs():
    rng = np.random.default_rng(0)
    base = rng.normal(size=128)
    identities = [_identity(i + 1, f"p{i}", rng.normal(size=128)) for i in range(20)]
    identities.append(_identity(21, "twin_a", base))
    identities.append(_identity(22, "twin_b", base + 0.05 * rng.normal(size=128)))
    # 231 pairs: 2% rounds to 5 pairs, and the planted twins must be among them.
    assert {"twin_a", "twin_b"} <= ev.lookalike_labels(identities, 0.02)
    assert ev.lookalike_labels(identities, 1 / 231) == {"twin_a", "twin_b"}, "at least one pair: the closest"
    assert ev.lookalike_labels(identities[:1]) == set()
    with pytest.raises(ValueError):
        ev.lookalike_labels(identities, 0)


def test_margin_sweep_moves_lookalike_errors_to_uncertain():
    scored = _scored(
        top1=[0.80, 0.80, 0.80],
        top2=[0.79, 0.76, 0.60],
        genuine=[True, True, True],
        correct=[False, True, True],
    )
    base = MatchPolicy(0.5, 0.4, 0.0, 0)
    sweep = ev.margin_sweep(scored, base, (0.0, 0.03, 0.05, 0.10))
    assert [r.min_margin for r in sweep] == [0.0, 0.03, 0.05, 0.10]
    assert [r.misid for r in sweep] == [pytest.approx(1 / 3), 0.0, 0.0, 0.0]
    assert [r.genuine_uncertain for r in sweep] == [0.0, pytest.approx(1 / 3), pytest.approx(2 / 3), pytest.approx(2 / 3)]
    assert all(r.threshold == base.threshold for r in sweep)


def test_curated_impostors_are_never_enrolled():
    rng = np.random.default_rng(0)
    emb = lambda: rng.normal(size=128).astype(np.float32)  # noqa: E731
    samples = [ev.Sample("me", emb(), 90, "enroll"), ev.Sample("me", emb(), 90, "probe")]
    # A stranger with many photos must not be enrollable in a curated set.
    samples += [ev.Sample("stranger", emb(), 90, "impostor") for _ in range(6)]
    with pytest.raises(ValueError):
        ev.split_open_set(samples, gallery_size=2, enroll_k=1, rng=rng)
    identities, probes = ev.split_open_set(samples, gallery_size=1, enroll_k=1, rng=rng)
    assert [i["name"] for i in identities] == ["me"]
    assert sum(not p.enrolled for p in probes) == 2  # at most 2 impostor photos per person
