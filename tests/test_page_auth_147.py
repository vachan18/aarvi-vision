"""[H11] Issue #147: with API_KEY set, no page route shows person data without it.

``GET /person/<id>`` renders a person's profile and recognition history on the
server, so it must apply the same ``API_KEY`` check as ``GET /api/persons/<id>``.
"""
import io

import pytest

from app import create_app
from app.config import TestingConfig
from app.services.recognition_log_service import RecognitionLogService

API_KEY = "k3y-" + "x" * 40
NAME = "Ada Lovelace"


def _make_app(tmp_path, api_key):
    class Cfg(TestingConfig):
        API_KEY = api_key
        DATA_DIR = str(tmp_path / "data")
        DATABASE_PATH = str(tmp_path / "data" / "test.db")
        UPLOAD_DIR = str(tmp_path / "data" / "faces")

    return create_app(Cfg)


def _create_person(client, sample_face_bytes, headers):
    resp = client.post(
        "/api/persons",
        data={"name": NAME, "consent": "true", "image": (io.BytesIO(sample_face_bytes), "ada.jpg")},
        content_type="multipart/form-data",
        headers=headers,
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["person"]["id"]


@pytest.fixture()
def keyed(tmp_path, sample_face_bytes):
    """An app with API_KEY set, one person and one recognition-log entry."""
    app = _make_app(tmp_path, API_KEY)
    client = app.test_client()
    pid = _create_person(client, sample_face_bytes, {"X-API-Key": API_KEY})
    with app.app_context():
        RecognitionLogService.log_recognition(person_id=pid, confidence=0.87, expression="happy", force=True)
    return client, pid


def test_person_page_requires_the_api_key(keyed):
    client, pid = keyed

    resp = client.get(f"/person/{pid}")

    assert resp.status_code == 401
    html = resp.get_data(as_text=True)
    assert NAME not in html
    assert "87% match" not in html
    # Same answer as the API it mirrors.
    assert client.get(f"/api/persons/{pid}").status_code == 401


def test_person_page_does_not_reveal_which_ids_exist(keyed):
    client, pid = keyed
    assert client.get(f"/person/{pid + 999}").status_code == 401


def test_person_page_works_after_api_key_sign_in(keyed):
    client, pid = keyed
    assert client.post("/api/auth/key", json={"api_key": API_KEY}).status_code == 200

    resp = client.get(f"/person/{pid}")

    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert NAME in html
    assert "87% match" in html
    assert client.get(f"/person/{pid + 999}").status_code == 404


def test_person_page_accepts_the_api_key_header(keyed):
    client, pid = keyed
    resp = client.get(f"/person/{pid}", headers={"X-API-Key": API_KEY})
    assert resp.status_code == 200
    assert NAME in resp.get_data(as_text=True)


def test_person_page_stays_open_without_api_key(tmp_path, sample_face_bytes):
    client = _make_app(tmp_path, None).test_client()
    pid = _create_person(client, sample_face_bytes, {})
    resp = client.get(f"/person/{pid}")
    assert resp.status_code == 200
    assert NAME in resp.get_data(as_text=True)


@pytest.mark.parametrize(
    "path",
    ["/classic", "/live", "/accessibility", "/register", "/manage", "/history", "/diagnostics", "/analytics"],
)
def test_other_pages_render_no_person_data_without_the_key(keyed, path):
    """Audit: the remaining pages are shells that load data through the protected API."""
    client, _pid = keyed
    resp = client.get(path)
    assert resp.status_code == 200
    assert NAME not in resp.get_data(as_text=True)
