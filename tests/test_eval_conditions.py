"""SYNTHETIC conditions, yaw estimate and the local manifest of the evaluation harness (#222)."""
import numpy as np
import pytest

from app.services import eval_conditions as ec

# A 200x200 frame with a 100 px face box and frontal landmarks.
FACE = ec.FaceGeometry(
    box=(50.0, 50.0, 100.0, 100.0),
    landmarks=np.array([[80.0, 90.0], [120.0, 90.0], [100.0, 110.0], [85.0, 130.0], [115.0, 130.0]]),
)


def _image(seed=0):
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 256, size=(200, 200, 3), dtype=np.uint8)
    img[60:140, 60:140] = 200  # a brighter "face" so blurs and boxes have something to change
    return img


@pytest.mark.parametrize("name", [c.name for c in ec.CONDITIONS])
def test_every_condition_is_deterministic_and_keeps_shape(name):
    img = _image()
    a = ec.apply_condition(name, img, FACE, seed=0, image_key="Ann/1.jpg")
    b = ec.apply_condition(name, img.copy(), FACE, seed=0, image_key="Ann/1.jpg")
    assert a.shape == img.shape and a.dtype == np.uint8
    assert np.array_equal(a, b), "same seed, condition and image must give identical bytes"
    assert not np.array_equal(a, img), f"{name} must change the image"
    assert np.array_equal(img, _image()), "the input must not be modified"


def test_random_conditions_depend_on_seed_and_image():
    img = _image()
    for name in ("rot_15", "motion_9px"):
        outputs = {ec.apply_condition(name, img, FACE, seed=s, image_key="k").tobytes() for s in range(8)}
        assert len(outputs) > 1, f"{name} should vary with the seed"
    assert ec.stable_seed(0, "rot_15", "a") == ec.stable_seed(0, "rot_15", "a")
    assert ec.stable_seed(0, "rot_15", "a") != ec.stable_seed(0, "rot_15", "b")


def test_registry_covers_every_family_in_the_issue():
    assert {c.family for c in ec.CONDITIONS} == {"lighting", "blur", "distance", "rotation", "occlusion", "noise"}
    assert len(ec.CONDITIONS_BY_NAME) == len(ec.CONDITIONS)
    with pytest.raises(KeyError):
        ec.apply_condition("nope", _image(), FACE, seed=0, image_key="k")


def test_distance_downscales_the_face_to_the_given_size():
    img = _image()
    out24 = ec.apply_condition("face_24", img, FACE, seed=0, image_key="k")
    out96 = ec.apply_condition("face_96", img, FACE, seed=0, image_key="k")
    # Less detail survives a 24 px face than a 96 px one.
    def detail(x):
        return float(np.abs(np.diff(x.astype(np.float32), axis=1)).mean())

    assert detail(out24) < detail(out96) < detail(img)
    small = ec.FaceGeometry((0.0, 0.0, 20.0, 20.0), FACE.landmarks)
    assert np.array_equal(ec.apply_condition("face_24", img, small, seed=0, image_key="k"), img), "already small: unchanged"


def test_occlusions_cover_the_eyes_or_the_lower_face():
    img = _image()
    glasses = ec.apply_condition("glasses_band", img, FACE, seed=0, image_key="k")
    assert (glasses[90, 80:121] == 25).all(), "the band covers both eyes"
    assert np.array_equal(glasses[130], img[130]), "the mouth is not covered"
    lower = ec.apply_condition("lower_face_box", img, FACE, seed=0, image_key="k")
    assert (lower[130, 50:150] == 128).all(), "the box covers the mouth"
    assert np.array_equal(lower[90], img[90]), "the eyes are not covered"


def test_lighting_moves_brightness_the_expected_way():
    img = _image()
    assert ec.apply_condition("gamma_2.0", img, FACE, seed=0, image_key="k").mean() < img.mean()
    assert ec.apply_condition("gamma_0.5", img, FACE, seed=0, image_key="k").mean() > img.mean()
    low = ec.apply_condition("low_contrast_0.4", img, FACE, seed=0, image_key="k")
    assert low.std() < 0.5 * img.std()


def test_estimate_yaw_frontal_turned_and_rolled():
    assert ec.estimate_yaw(FACE.landmarks) == pytest.approx(0.0)
    turned = FACE.landmarks.copy()
    turned[2, 0] += 10  # nose 10 px towards the left eye: half of half the eye distance
    assert ec.estimate_yaw(turned) == pytest.approx(30.0)
    turned[2, 0] -= 20
    assert ec.estimate_yaw(turned) == pytest.approx(-30.0)
    # In-plane roll alone is not yaw.
    theta = np.radians(25)
    rot = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    assert ec.estimate_yaw(FACE.landmarks @ rot.T) == pytest.approx(0.0, abs=1e-9)
    assert np.isnan(ec.estimate_yaw(np.zeros((5, 2))))


@pytest.mark.parametrize(
    "yaw, label",
    [(0.0, "|yaw| < 15"), (-14.9, "|yaw| < 15"), (15.0, "15-30"), (-31.0, "30-45"), (60.0, ">= 45"), (90.0, ">= 45")],
)
def test_yaw_bins(yaw, label):
    assert ec.yaw_bin(yaw) == label


def test_yaw_bin_of_nan_is_none():
    assert ec.yaw_bin(float("nan")) is None


HEADER = "path,person,role,lighting,angle,distance,glasses,occlusion,age_group,consent_ref\n"


def _local(tmp_path, body, header=HEADER, files=("ann/e1.jpg", "ann/p1.jpg", "bob/x.jpg")):
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"jpg")
    (tmp_path / ec.MANIFEST_NAME).write_text(header + body, encoding="utf-8")
    return tmp_path


def test_missing_manifest_means_not_measured(tmp_path):
    assert ec.load_manifest(tmp_path) is None
    assert ec.load_manifest(tmp_path / "does-not-exist") is None
    assert ec.NOT_MEASURED == "not measured"


def test_valid_manifest_parses_and_fills_unspecified(tmp_path):
    root = _local(
        tmp_path,
        "ann/e1.jpg,Ann,enroll,bright,frontal,1m,no,none,30-44,C-001\n"
        "ann/p1.jpg,Ann,Probe,dim,,2m,yes,,30-44,C-001\n"
        "bob/x.jpg,Bob,impostor,,,,,,,C-002\n",
    )
    rows = ec.load_manifest(root)
    assert [(r.person, r.role, r.relative) for r in rows] == [
        ("Ann", "enroll", "ann/e1.jpg"),
        ("Ann", "probe", "ann/p1.jpg"),
        ("Bob", "impostor", "bob/x.jpg"),
    ]
    assert rows[1].attributes["angle"] == ec.UNSPECIFIED and rows[1].attributes["lighting"] == "dim"
    assert set(rows[2].attributes) == set(ec.SLICE_COLUMNS)
    assert all(r.path.is_file() and root.resolve() in r.path.parents for r in rows)


@pytest.mark.parametrize(
    "line, message",
    [
        ("../outside.jpg,Ann,probe,,,,,,,C-1", "must be relative"),
        ("/etc/passwd,Ann,probe,,,,,,,C-1", "must be relative"),
        ("C:/Windows/x.jpg,Ann,probe,,,,,,,C-1", "must be relative"),
        ("ann\\..\\..\\x.jpg,Ann,probe,,,,,,,C-1", "must be relative"),
        ("ann/missing.jpg,Ann,probe,,,,,,,C-1", "not found"),
        ("ann/p1.jpg,Ann,visitor,,,,,,,C-1", "role"),
        ("ann/p1.jpg,,probe,,,,,,,C-1", "empty person"),
        ("ann/p1.jpg,Ann,probe,,,,,,,", "consent_ref"),
        (",Ann,probe,,,,,,,C-1", "empty path"),
    ],
)
def test_bad_rows_reject_the_whole_manifest(tmp_path, line, message):
    root = _local(tmp_path, "ann/e1.jpg,Ann,enroll,,,,,,,C-1\n" + line + "\n")
    with pytest.raises(ec.ManifestError) as err:
        ec.load_manifest(root)
    assert message in str(err.value) and "line 3" in str(err.value)


def test_missing_columns_and_empty_manifest_are_rejected(tmp_path):
    with pytest.raises(ec.ManifestError, match="missing column"):
        ec.load_manifest(_local(tmp_path, "ann/e1.jpg,Ann,enroll\n", header="path,person,role\n"))
    with pytest.raises(ec.ManifestError, match="no rows"):
        ec.load_manifest(_local(tmp_path, ""))
