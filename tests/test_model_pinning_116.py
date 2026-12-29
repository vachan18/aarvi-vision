"""ONNX models are pinned to immutable upstream revisions and SHA-256 digests ([N1] #116)."""
import os

import pytest

from scripts import download_models as dm

REPO_MODELS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")


def test_urls_are_pinned_to_a_commit_not_a_branch():
    for url, digest in dm.MODELS.values():
        assert (
            f"/raw/{dm.OPENCV_ZOO_COMMIT}/" in url
            or "/releases/download/v1.0.0/" in url
        )
        assert "/raw/main/" not in url
        assert len(digest) == 64


def test_pad_model_uses_the_verified_versioned_release():
    url, digest = dm.MODELS["face_antispoofing_minifasnet_v2se.onnx"]
    assert url == (
        "https://github.com/facenox/face-antispoof-onnx/releases/download/"
        "v1.0.0/best_model.onnx"
    )
    assert digest == "af2381b88f38769222ed93379e12444e2a50814575de1c46170de570c55a42b6"


@pytest.mark.parametrize("filename", sorted(dm.MODELS))
def test_committed_models_match_their_pins(filename):
    path = os.path.join(REPO_MODELS, filename)
    assert dm.sha256_of(path) == dm.MODELS[filename][1]


def _writer(content: bytes):
    def download(url, dest):
        with open(dest, "wb") as f:
            f.write(content)
    return download


def test_tampered_download_is_rejected_and_not_kept(tmp_path, monkeypatch):
    name = "face_detection_yunet_2023mar.onnx"
    monkeypatch.setattr(dm, "MODELS", {name: dm.MODELS[name]})
    with pytest.raises(dm.ModelIntegrityError, match="does not match the pinned"):
        dm.ensure_models(str(tmp_path), download=_writer(b"not the real model"))
    assert os.listdir(tmp_path) == []


def test_existing_file_with_wrong_hash_is_replaced(tmp_path, monkeypatch):
    name = "face_detection_yunet_2023mar.onnx"
    monkeypatch.setattr(dm, "MODELS", {name: dm.MODELS[name]})
    with open(os.path.join(REPO_MODELS, name), "rb") as f:
        genuine = f.read()
    (tmp_path / name).write_bytes(b"swapped")
    dm.ensure_models(str(tmp_path), download=_writer(genuine))
    assert (tmp_path / name).read_bytes() == genuine


def test_matching_file_is_not_downloaded_again(tmp_path, monkeypatch):
    name = "face_detection_yunet_2023mar.onnx"
    monkeypatch.setattr(dm, "MODELS", {name: dm.MODELS[name]})
    with open(os.path.join(REPO_MODELS, name), "rb") as f:
        (tmp_path / name).write_bytes(f.read())

    def fail(url, dest):
        raise AssertionError("should not download")

    dm.ensure_models(str(tmp_path), download=fail)
