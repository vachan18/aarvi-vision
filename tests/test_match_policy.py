"""The recognition decision policy and the gallery's runner-up score (#91, #95)."""
import numpy as np
import pytest

from app.config import Config
from app.services import match_policy
from app.services.identity_gallery import GallerySnapshot, mean_centroid
from app.services.match_policy import (
    RECOGNIZED,
    UNCERTAIN,
    UNKNOWN,
    MatchPolicy,
    classify,
    face_sharpness,
    threshold_for_gallery,
)

POLICY = MatchPolicy(threshold=0.5, uncertain_lower=0.4, min_margin=0.05, min_face_px=40)


@pytest.mark.parametrize(
    "similarity, runner_up, face_px, expected",
    [
        (None, None, 100, UNKNOWN),  # empty gallery
        (0.39, None, 100, UNKNOWN),
        (0.40, None, 100, UNCERTAIN),
        (0.49, None, 100, UNCERTAIN),
        (0.50, None, 100, RECOGNIZED),  # one enrolled person: no runner-up
        (0.70, 0.40, 100, RECOGNIZED),
        (0.70, 0.66, 100, UNCERTAIN),  # look-alike: margin 0.04 < 0.05
        (0.70, 0.65, 100, RECOGNIZED),  # margin exactly 0.05
        (0.70, None, 39, UNCERTAIN),  # face too small to trust
        (0.70, None, None, RECOGNIZED),  # size unknown: no size check
    ],
)
def test_classify(similarity, runner_up, face_px, expected):
    assert classify(similarity, runner_up, face_px, POLICY) == expected


def test_failed_checks_never_drop_below_uncertain_or_name_anyone():
    # A failed margin or size check hides the name but still says "maybe someone you know".
    assert classify(0.9, 0.89, 10, POLICY) == UNCERTAIN


def test_invalid_policies_are_rejected():
    with pytest.raises(ValueError):
        MatchPolicy(threshold=0.4, uncertain_lower=0.5)
    with pytest.raises(ValueError):
        MatchPolicy(min_margin=-0.1)


def test_config_defaults_match_policy_defaults():
    """app/config.py and match_policy must not drift apart (docs §4)."""
    policy = MatchPolicy.from_config(vars(Config))
    assert policy == MatchPolicy()
    assert Config.RECOGNITION_COSINE_THRESHOLD == match_policy.DEFAULT_THRESHOLD


def test_from_config_reads_every_value():
    policy = MatchPolicy.from_config(
        {
            "RECOGNITION_COSINE_THRESHOLD": "0.6",
            "RECOGNITION_UNCERTAIN_LOWER": 0.45,
            "RECOGNITION_MIN_MARGIN": 0.1,
            "RECOGNITION_MIN_FACE_PX": "32",
        }
    )
    assert policy == MatchPolicy(0.6, 0.45, 0.1, 32)


def test_threshold_for_gallery_scales_across_measured_anchors():
    assert threshold_for_gallery(0) == match_policy.DEFAULT_THRESHOLD
    assert threshold_for_gallery(1) == 0.44
    assert threshold_for_gallery(10) == 0.44
    assert threshold_for_gallery(50) == 0.51
    assert threshold_for_gallery(200) == 0.57
    assert 0.44 < threshold_for_gallery(25) < 0.51
    assert 0.51 < threshold_for_gallery(100) < 0.57
    assert threshold_for_gallery(400) > 0.57
    assert threshold_for_gallery(10**9) == match_policy.MAX_ADAPTIVE_THRESHOLD


def test_from_config_adapts_to_gallery_size_unless_overridden():
    adaptive_small = MatchPolicy.from_config(vars(Config), gallery_size=10)
    assert adaptive_small.threshold == 0.44

    adaptive_large = MatchPolicy.from_config(vars(Config), gallery_size=200)
    assert adaptive_large.threshold == 0.57

    disabled = MatchPolicy.from_config(
        {**vars(Config), "RECOGNITION_ADAPTIVE_THRESHOLD": False},
        gallery_size=200,
    )
    assert disabled.threshold == match_policy.DEFAULT_THRESHOLD

    explicit = MatchPolicy.from_config(
        {**vars(Config), "RECOGNITION_COSINE_THRESHOLD": 0.62},
        gallery_size=10,
    )
    assert explicit.threshold == 0.62

    clamped = MatchPolicy.from_config(
        {**vars(Config), "RECOGNITION_UNCERTAIN_LOWER": 0.46},
        gallery_size=10,
    )
    assert clamped.threshold == 0.46


def test_face_sharpness_and_quality_gate():
    flat = np.full((80, 80, 3), 128, dtype=np.uint8)
    sharp = flat.copy()
    sharp[20:60:2, 20:60] = 255
    box = {"x": 10, "y": 10, "width": 60, "height": 60}

    assert face_sharpness(flat, box) == pytest.approx(0.0)
    assert face_sharpness(sharp, box) > 100.0
    assert face_sharpness(flat, {"x": 200, "y": 200, "width": 10, "height": 10}) is None

    quality_policy = MatchPolicy(threshold=0.5, uncertain_lower=0.4, min_margin=0.05, min_face_px=48, min_sharpness=20.0)
    assert classify(0.8, 0.3, 60, quality_policy, sharpness=5.0) == UNCERTAIN
    assert classify(0.8, 0.3, 60, quality_policy, sharpness=50.0) == RECOGNIZED
    assert classify(0.8, 0.3, 30, quality_policy, sharpness=50.0) == UNCERTAIN


def _unit(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.linalg.norm(v)


def _snapshot(people):
    identities = []
    for pid, embeddings in enumerate(people, start=1):
        embs = [e.reshape(1, -1) for e in embeddings]
        identities.append(
            {"person_id": pid, "name": f"p{pid}", "embeddings": embs, "centroid": mean_centroid(embs), "photos_count": len(embs)}
        )
    return GallerySnapshot.from_identities(identities, token=None, model_signature="m", database_path="d", next_expiry=None)


def test_gallery_match_reports_the_runner_up_person():
    rng = np.random.default_rng(3)
    a, b, c = (_unit(rng.normal(size=128)) for _ in range(3))
    snapshot = _snapshot([[a], [b, _unit(b + 0.1 * a)], [c]])
    probe = _unit(0.8 * a + 0.6 * b)
    (match,) = snapshot.match(probe)
    per_person = sorted(
        (max(float(probe @ e) for e in embs + [mean_centroid([x.reshape(1, -1) for x in embs]).reshape(-1)]), i)
        for i, embs in enumerate([[a], [b, _unit(b + 0.1 * a)], [c]])
    )
    assert match.index == per_person[-1][1]
    assert match.runner_up_index == per_person[-2][1]
    assert match.similarity == pytest.approx(per_person[-1][0], abs=1e-5)
    assert match.runner_up_similarity == pytest.approx(per_person[-2][0], abs=1e-5)
    assert match.runner_up_similarity <= match.similarity


def test_gallery_match_with_one_person_has_no_runner_up():
    rng = np.random.default_rng(4)
    a = _unit(rng.normal(size=128))
    (match,) = _snapshot([[a]]).match(a)
    assert match.index == 0
    assert match.runner_up_index is None and match.runner_up_similarity is None


def test_mean_centroid_is_unit_length_mean():
    rng = np.random.default_rng(5)
    embs = [rng.normal(size=(1, 128)).astype(np.float32) for _ in range(3)]
    centroid = mean_centroid(embs)
    assert centroid.shape == (1, 128)
    assert np.linalg.norm(centroid) == pytest.approx(1.0, abs=1e-5)
    expected = np.mean(np.vstack(embs), axis=0)
    assert np.allclose(centroid.reshape(-1), expected / np.linalg.norm(expected), atol=1e-6)
