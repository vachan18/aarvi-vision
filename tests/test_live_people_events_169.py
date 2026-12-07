"""Live people refresh: every successful people change publishes an SSE event (#169).

React ``useLivePeopleRefresh`` and classic ``manage.js`` refetch on
``person_created`` and ``database_updated``. These tests subscribe to the real
event bus and check that each route publishes exactly once on success and
never on a failed request.
"""
import io
import json
import queue
import zipfile

import numpy as np
import pytest

from app.services.event_bus import get_event_bus
from app.services.unknown_face_service import get_unknown_tracker


@pytest.fixture()
def events():
    """Subscribe to the shared bus; ``events()`` drains and parses what arrived."""
    bus = get_event_bus()
    for q in list(bus._subscribers):
        bus.unsubscribe(q)
    q = bus.subscribe(max_buffer=100)

    def drain():
        received = []
        while True:
            try:
                frame = q.get_nowait()
            except queue.Empty:
                return received
            lines = dict(line.split(": ", 1) for line in frame.strip().splitlines())
            received.append((lines["event"], json.loads(lines["data"])["data"]))

    yield drain
    bus.unsubscribe(q)


def _create_person(client, face_bytes, name="Ada Lovelace"):
    resp = client.post(
        "/api/persons",
        data={"name": name, "consent": "true", "image": (io.BytesIO(face_bytes), "ada.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    return resp.get_json()["person"]["id"]


def _add_photo(client, person_id, face_bytes):
    resp = client.post(
        f"/api/persons/{person_id}/images",
        data={"image": (io.BytesIO(face_bytes), "extra.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    buf.seek(0)
    return buf


# ------------------------------------------------------------- success paths


def test_rename_publishes_person_updated(client, sample_face_bytes, events):
    pid = _create_person(client, sample_face_bytes)
    assert events() == [("person_created", {"person_id": pid})]

    assert client.put(f"/api/persons/{pid}", json={"name": "Ada King"}).status_code == 200
    assert events() == [("database_updated", {"action": "person_updated", "person_id": pid})]


def test_delete_publishes_person_deleted(client, sample_face_bytes, events):
    pid = _create_person(client, sample_face_bytes)
    events()

    assert client.delete(f"/api/persons/{pid}").status_code == 200
    assert events() == [("database_updated", {"action": "person_deleted", "person_id": pid})]


def test_replace_image_publishes_photo_replaced(client, sample_face_bytes, events):
    pid = _create_person(client, sample_face_bytes)
    events()

    resp = client.post(
        f"/api/persons/{pid}/image",
        data={"image": (io.BytesIO(sample_face_bytes), "new.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    assert events() == [("database_updated", {"action": "photo_replaced", "person_id": pid})]


def test_add_and_delete_photo_publish_events(client, sample_face_bytes, events):
    pid = _create_person(client, sample_face_bytes)
    events()

    _add_photo(client, pid, sample_face_bytes)
    assert events() == [("database_updated", {"action": "photo_added", "person_id": pid})]

    image_id = client.get(f"/api/persons/{pid}/images").get_json()["images"][1]["id"]
    assert client.delete(f"/api/persons/{pid}/images/{image_id}").status_code == 200
    assert events() == [
        ("database_updated", {"action": "photo_deleted", "person_id": pid, "image_id": image_id})
    ]


def test_backup_restore_publishes_backup_restored(client, sample_face_bytes, events):
    _create_person(client, sample_face_bytes)
    backup = client.get("/api/database/export").data
    events()

    resp = client.post(
        "/api/database/import",
        data={"backup": (io.BytesIO(backup), "backup.zip")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    assert events() == [("database_updated", {"action": "backup_restored", "count": 1})]


@pytest.mark.parametrize("path", ["/api/people/batch", "/api/persons/batch"])
def test_batch_publishes_one_batch_registered(client, sample_face_bytes, events, path):
    _create_person(client, sample_face_bytes, name="Grace Hopper")
    events()

    archive = _zip({
        "Grace Hopper/photo2.jpg": sample_face_bytes,
        "Katherine Johnson/photo1.jpg": sample_face_bytes,
    })
    resp = client.post(
        path, data={"batch": (archive, "people.zip"), "consent": "true"}, content_type="multipart/form-data"
    )
    assert resp.status_code == 200
    assert events() == [
        ("database_updated", {"action": "batch_registered", "created": 1, "updated": 1})
    ]


def test_enroll_unknown_suggestion_publishes_person_created(client, events):
    tracker = get_unknown_tracker()
    tracker.clear()
    base = np.random.randn(1, 128).astype(np.float32)
    base /= np.linalg.norm(base)
    for _ in range(3):
        tracker.add_unknown_face(base + np.random.randn(1, 128) * 0.01)
    cid = client.get("/api/suggestions/unknown").get_json()["suggestions"][0]["cluster_id"]
    events()

    resp = client.post(
        f"/api/suggestions/unknown/{cid}/enroll?require_face=false", json={"name": "Visitor One", "consent": True}
    )
    assert resp.status_code == 201
    pid = resp.get_json()["person"]["id"]
    assert events() == [("person_created", {"person_id": pid})]
    tracker.clear()


# ------------------------------------------------------------- failure paths


def test_failed_changes_publish_nothing(client, sample_face_bytes, sample_image_bytes, events):
    pid = _create_person(client, sample_face_bytes)
    only_image = client.get(f"/api/persons/{pid}/images").get_json()["images"][0]["id"]
    events()

    assert client.put(f"/api/persons/{pid}", json={"name": "  "}).status_code == 400
    assert client.put("/api/persons/9999", json={"name": "Nobody"}).status_code == 404
    assert client.delete("/api/persons/9999").status_code == 404
    assert client.delete("/api/persons/9999/images/1").status_code in (400, 404)
    # Deleting the only reference photo is refused.
    assert client.delete(f"/api/persons/{pid}/images/{only_image}").status_code == 400
    # A photo with no face is rejected.
    resp = client.post(
        f"/api/persons/{pid}/images",
        data={"image": (io.BytesIO(sample_image_bytes), "blank.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    resp = client.post(
        "/api/database/import",
        data={"backup": (io.BytesIO(b"not a zip"), "bad.zip")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400

    assert events() == []


def test_batch_that_changes_nothing_publishes_nothing(client, sample_image_bytes, events):
    # Every photo is skipped (no face), so the request succeeds but changes nothing.
    archive = _zip({"Nobody Here/blank.jpg": sample_image_bytes})
    resp = client.post(
        "/api/people/batch",
        data={"batch": (archive, "empty.zip"), "consent": "true"},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    assert resp.get_json()["summary"]["persons_created"] == 0
    assert events() == []
