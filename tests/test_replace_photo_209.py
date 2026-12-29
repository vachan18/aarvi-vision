"""Replacing one photo keeps the person's other photos matchable (#209)."""
import io

import numpy as np

from app.db import get_db
from app.services.face_detector import largest_face


def _create_three_photo_person(client, sample_face_bytes):
    resp = client.post(
        "/api/persons",
        data={
            "name": "Ada Lovelace",
            "consent": "true",
            "images": [(io.BytesIO(sample_face_bytes), f"ada{i}.jpg") for i in range(3)],
            "pose_0": "frontal",
            "pose_1": "left",
            "pose_2": "right",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    return resp.get_json()["person"]["id"]


def _embedding_rows(app, person_id):
    with app.app_context():
        rows = get_db().execute(
            "SELECT facial_image_id, embedding FROM face_embeddings WHERE person_id = ? ORDER BY facial_image_id",
            (person_id,),
        ).fetchall()
        return {r["facial_image_id"]: bytes(r["embedding"]) for r in rows}


def _replace(client, person_id, sample_face_bytes, image_id=None):
    data = {"image": (io.BytesIO(sample_face_bytes), "new.jpg")}
    if image_id is not None:
        data["image_id"] = str(image_id)
    return client.post(f"/api/persons/{person_id}/image", data=data, content_type="multipart/form-data")


def test_replace_without_image_id_keeps_other_photos_embeddings(client, sample_face_bytes, app):
    person_id = _create_three_photo_person(client, sample_face_bytes)
    before = _embedding_rows(app, person_id)
    assert len(before) == 3
    first_id = min(before)

    resp = _replace(client, person_id, sample_face_bytes)
    assert resp.status_code == 200

    after = _embedding_rows(app, person_id)
    assert set(after) == set(before), "every photo must keep exactly one embedding"
    # The first photo was re-embedded (new ciphertext); the others are untouched.
    assert after[first_id] != before[first_id]
    for image_id in set(before) - {first_id}:
        assert after[image_id] == before[image_id]


def test_replace_with_image_id_replaces_only_that_photo(client, sample_face_bytes, app, verified_liveness):
    person_id = _create_three_photo_person(client, sample_face_bytes)
    before = _embedding_rows(app, person_id)
    target = sorted(before)[1]

    resp = _replace(client, person_id, sample_face_bytes, image_id=target)
    assert resp.status_code == 200
    assert resp.get_json()["person"]["images_count"] == 3

    after = _embedding_rows(app, person_id)
    assert set(after) == set(before)
    assert after[target] != before[target]
    for image_id in set(before) - {target}:
        assert after[image_id] == before[image_id]

    # The person is still recognized after the replacement.
    rec = client.post(
        "/api/recognize",
        data={
            "image": (io.BytesIO(sample_face_bytes), "probe.jpg"),
            "stream_id": "replace-photo-01",
        },
        content_type="multipart/form-data",
    ).get_json()
    assert rec["faces"][0]["status"] == "recognized"
    assert rec["faces"][0]["person_id"] == person_id


def test_replace_rejects_photo_of_another_person(client, sample_face_bytes, app):
    owner = _create_three_photo_person(client, sample_face_bytes)
    other = _create_three_photo_person(client, sample_face_bytes)
    foreign_image = min(_embedding_rows(app, owner))
    before = _embedding_rows(app, other)

    resp = _replace(client, other, sample_face_bytes, image_id=foreign_image)
    assert resp.status_code == 404
    assert _embedding_rows(app, other) == before
    assert len(_embedding_rows(app, owner)) == 3


def test_replace_rejects_malformed_image_id(client, sample_face_bytes):
    person_id = _create_three_photo_person(client, sample_face_bytes)
    assert _replace(client, person_id, sample_face_bytes, image_id="abc").status_code == 400
    assert _replace(client, person_id, sample_face_bytes, image_id="0").status_code == 400


def _face(x, y, w, h):
    return {"box": {"x": x, "y": y, "width": w, "height": h}, "raw_face": np.zeros(15)}


def test_largest_face_picks_biggest_box_not_first():
    small, big = _face(0, 0, 20, 20), _face(50, 50, 120, 140)
    assert largest_face([small, big]) is big
    assert largest_face([big, small]) is big
    assert largest_face([]) is None
