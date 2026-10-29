"""Tests for Multi-Photo Registration and Multi-Embedding Recognition Matching ([C2] Issue #27)."""
import base64
import io
import os
import pytest

from app.db import get_db
from app.services.person_service import PersonService
from app.services.recognition_service import RecognitionService


def test_multi_photo_registration_multipart(client, sample_face_bytes, app):
    """Enrolling a person with 3 distinct facial photos creates 3 images and 3 embeddings."""
    resp = client.post(
        "/api/persons",
        data={
            "name": "Ada Lovelace",
            "consent": "true",
            "images": [
                (io.BytesIO(sample_face_bytes), "ada_frontal.jpg"),
                (io.BytesIO(sample_face_bytes), "ada_left.jpg"),
                (io.BytesIO(sample_face_bytes), "ada_right.jpg"),
            ],
            "pose_0": "frontal",
            "pose_1": "left",
            "pose_2": "right",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["status"] == "ok"
    person = data["person"]
    assert person["name"] == "Ada Lovelace"
    assert person["images_count"] == 3
    assert person["has_multiple_photos"] is True
    assert len(person["images"]) == 3
    assert person["images"][0]["pose"] == "frontal"
    assert person["images"][1]["pose"] == "left"
    assert person["images"][2]["pose"] == "right"

    # Verify DB records
    with app.app_context():
        with get_db() as db:
            img_count = db.execute(
                "SELECT COUNT(*) as cnt FROM facial_images WHERE person_id = ?",
                (person["id"],),
            ).fetchone()["cnt"]
            emb_count = db.execute(
                "SELECT COUNT(*) as cnt FROM face_embeddings WHERE person_id = ?",
                (person["id"],),
            ).fetchone()["cnt"]
            assert img_count == 3
            assert emb_count == 3


def test_multi_photo_registration_json_base64(client, sample_face_bytes, app):
    """Enrolling via JSON base64 data URLs succeeds with multiple photos."""
    b64 = "data:image/jpeg;base64," + base64.b64encode(sample_face_bytes).decode("ascii")
    resp = client.post(
        "/api/persons",
        json={
            "name": "Alan Turing",
            "consent": "true",
            "images": [b64, b64],
            "pose_0": "frontal",
            "pose_1": "smile",
        },
    )
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["status"] == "ok"
    person = data["person"]
    assert person["name"] == "Alan Turing"
    assert person["images_count"] == 2
    assert person["has_multiple_photos"] is True


def test_multi_photo_registration_max_exceeded_rejected(client, sample_face_bytes):
    """Attempting to enroll more than 5 photos at once is rejected with HTTP 400."""
    files = [(io.BytesIO(sample_face_bytes), f"photo_{i}.jpg") for i in range(6)]
    resp = client.post(
        "/api/persons",
        data={
            "name": "Too Many Photos",
            "consent": "true",
            "images": files,
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    data = resp.get_json()
    assert data["status"] == "error"
    assert "maximum 5 photos" in data["error"]["message"].lower()


def test_multi_photo_atomic_rollback_on_detection_failure(client, sample_face_bytes, sample_image_bytes, app):
    """If one photo in a batch fails face detection, all photos are rolled back atomically."""
    upload_dir = app.config["UPLOAD_DIR"]
    initial_files = set(os.listdir(upload_dir)) if os.path.exists(upload_dir) else set()

    resp = client.post(
        "/api/persons",
        data={
            "name": "Fail Person",
            "consent": "true",
            "images": [
                (io.BytesIO(sample_face_bytes), "face1.jpg"),
                (io.BytesIO(sample_image_bytes), "blank_no_face.jpg"),  # no face
            ],
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    data = resp.get_json()
    assert "no face was detected" in data["error"]["message"].lower()

    # Verify no person created
    with app.app_context():
        with get_db() as db:
            row = db.execute("SELECT * FROM persons WHERE name = 'Fail Person'").fetchone()
            assert row is None

    # Verify no leaked files on disk
    current_files = set(os.listdir(upload_dir)) if os.path.exists(upload_dir) else set()
    assert current_files == initial_files


def test_multi_embedding_gallery_and_recognition(client, sample_face_bytes, app):
    """Multi-photo identity produces a normalized centroid and matches against live recognition."""
    # 1. Register with 3 photos
    resp = client.post(
        "/api/persons",
        data={
            "name": "Katherine Johnson",
            "consent": "true",
            "images": [
                (io.BytesIO(sample_face_bytes), "kj1.jpg"),
                (io.BytesIO(sample_face_bytes), "kj2.jpg"),
                (io.BytesIO(sample_face_bytes), "kj3.jpg"),
            ],
            "pose_0": "frontal",
            "pose_1": "left",
            "pose_2": "right",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    person_id = resp.get_json()["person"]["id"]

    # 2. Check gallery centroid structure
    with app.app_context():
        gallery = PersonService.get_registered_identities_gallery()
        assert len(gallery) >= 1
        kj_entry = next((item for item in gallery if item["person_id"] == person_id), None)
        assert kj_entry is not None
        assert kj_entry["name"] == "Katherine Johnson"
        assert len(kj_entry["embeddings"]) == 3
        assert kj_entry["centroid"] is not None
        assert kj_entry["centroid"].shape in ((128,), (1, 128))

    # 3. Call recognition API and verify identity is matched
    rec_resp = client.post(
        "/api/recognize",
        data={"image": (io.BytesIO(sample_face_bytes), "query.jpg")},
        content_type="multipart/form-data",
    )
    assert rec_resp.status_code == 200
    rec_data = rec_resp.get_json()
    assert rec_data["status"] == "ok"
    assert rec_data["faces_count"] == 1
    match = rec_data["faces"][0]
    assert match["status"] == "recognized"
    assert match["name"] == "Katherine Johnson"
    assert match["similarity"] > 0.70


def test_list_and_serve_person_images(client, sample_face_bytes):
    """Test GET /api/persons/<id>/images and GET /api/persons/<id>/images/<image_id>."""
    # 1. Create person with 2 photos
    resp = client.post(
        "/api/persons",
        data={
            "name": "Grace Hopper",
            "consent": "true",
            "images": [
                (io.BytesIO(sample_face_bytes), "grace1.jpg"),
                (io.BytesIO(sample_face_bytes), "grace2.jpg"),
            ],
            "pose_0": "frontal",
            "pose_1": "smile",
        },
        content_type="multipart/form-data",
    )
    person_id = resp.get_json()["person"]["id"]

    # 2. List images
    list_resp = client.get(f"/api/persons/{person_id}/images")
    assert list_resp.status_code == 200
    list_data = list_resp.get_json()
    assert list_data["status"] == "ok"
    assert len(list_data["images"]) == 2
    img1 = list_data["images"][0]
    img2 = list_data["images"][1]
    assert img1["is_primary"] is True
    assert img1["pose"] == "frontal"
    assert img2["pose"] == "smile"

    # 3. Serve specific image
    img_resp = client.get(f"/api/persons/{person_id}/images/{img1['id']}")
    assert img_resp.status_code == 200
    assert img_resp.mimetype == "image/jpeg"
    assert len(img_resp.data) > 0

    # 4. 404 on nonexistent image or person
    assert client.get(f"/api/persons/{person_id}/images/9999").status_code == 404
    assert client.get("/api/persons/9999/images").status_code == 404


def test_add_and_delete_person_image(client, sample_face_bytes):
    """Test adding an additional photo and deleting an individual photo."""
    # 1. Start with single photo
    resp = client.post(
        "/api/persons",
        data={
            "name": "Margaret Hamilton",
            "consent": "true",
            "image": (io.BytesIO(sample_face_bytes), "margaret.jpg"),
        },
        content_type="multipart/form-data",
    )
    person = resp.get_json()["person"]
    person_id = person["id"]
    assert person["images_count"] == 1
    assert person["has_multiple_photos"] is False

    # 2. Add a second photo
    add_resp = client.post(
        f"/api/persons/{person_id}/images",
        data={
            "image": (io.BytesIO(sample_face_bytes), "margaret_extra.jpg"),
            "pose": "smile",
        },
        content_type="multipart/form-data",
    )
    assert add_resp.status_code == 200
    updated_person = add_resp.get_json()["person"]
    assert updated_person["images_count"] == 2
    assert updated_person["has_multiple_photos"] is True

    # 3. Find image IDs
    images = client.get(f"/api/persons/{person_id}/images").get_json()["images"]
    assert len(images) == 2
    second_image_id = images[1]["id"]

    # 4. Delete the second photo
    del_resp = client.delete(f"/api/persons/{person_id}/images/{second_image_id}")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["status"] == "ok"

    # Verify count decremented back to 1
    person_after = client.get(f"/api/persons/{person_id}").get_json()["person"]
    assert person_after["images_count"] == 1
    assert person_after["has_multiple_photos"] is False

    # 5. Prevent deleting the only remaining photo
    sole_image_id = images[0]["id"]
    del_sole_resp = client.delete(f"/api/persons/{person_id}/images/{sole_image_id}")
    assert del_sole_resp.status_code == 400
    assert "only reference photo" in del_sole_resp.get_json()["error"]["message"].lower()


def test_register_page_has_wizard_ui_elements(client):
    """The /register page must render the multi-pose slots grid and webcam modal."""
    resp = client.get("/register")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Multi-slot grid and cards
    assert 'class="enrollment-slots-grid"' in html
    assert 'id="slot-card-0"' in html
    assert 'id="slot-card-1"' in html
    assert 'id="slot-card-2"' in html
    assert 'id="slot-card-3"' in html
    assert "Frontal (0°)" in html
    assert "Slight Left (~15°)" in html
    assert "Slight Right (~15°)" in html
    assert "Smile / Expression" in html

    # Progress and batch elements
    assert 'id="enrollment-progress"' in html
    assert 'id="coverage-badge"' in html
    assert 'id="batch-upload-input"' in html

    # Live studio modal
    assert 'id="camera-studio-modal"' in html
    assert 'id="studio-camera-video"' in html
    assert 'id="snap-photo-btn"' in html
