"""Comprehensive test suite for features C3 through C15 (Issues #28 to #40).

Covers:
- [C3]  #28: Live Face Count Dashboard Telemetry Widget
- [C4]  #29: Database Export & Import (Backup & Restore)
- [C5]  #30: Accessible Keyboard Shortcuts
- [C6]  #31: Camera Device Selector Dropdown
- [C7]  #32: Visual Recognition Confidence Meter (Radial Dial)
- [C8]  #33: Individual Person Profile Detail Page (/person/<id>)
- [C9]  #34: Screenshot / Snapshot Capture on Recognition
- [C10] #35: System Diagnostics & Model Telemetry Page (/diagnostics)
- [C11] #36: Progressive Web App (PWA) Offline & Install Support
- [C12] #37: Onboarding & First-Run Interactive Tutorial
- [C13] #38: Batch Identity Registration via Folder / ZIP Upload
- [C14] #39: Unknown Face Grouping & Enrollment Suggestions
- [C15] #40: Auditory Chime / Sound Feedback on Recognition
"""

import base64
import io
import json
import zipfile
import numpy as np

from app.services.unknown_face_service import get_unknown_tracker
import re


# ==============================================================================
# C3 (#28): Live Face Count Dashboard Telemetry Widget
# ==============================================================================


def test_c3_dashboard_telemetry_widget_markup(client):
    # Live people counts now sit in the Live Vision results panel.
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="result-faces-count"' in html
    assert 'id="telemetry-known-count"' in html
    assert 'id="telemetry-unknown-count"' in html


# ==============================================================================
# C4 (#29): Database Export & Import (Backup & Restore)
# ==============================================================================


def test_c4_database_export_and_import(client, sample_face_bytes):
    # Register a person first
    create_resp = client.post(
        "/api/persons",
        data={
            "name": "Backup Subject",
            "consent": "true",
            "image": (io.BytesIO(sample_face_bytes), "backup.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert create_resp.status_code == 201

    # Export backup
    export_resp = client.get("/api/database/export")
    assert export_resp.status_code == 200
    assert export_resp.mimetype == "application/zip"
    assert "attachment" in export_resp.headers.get("Content-Disposition", "")

    backup_bytes = export_resp.data
    zf = zipfile.ZipFile(io.BytesIO(backup_bytes), "r")
    names = zf.namelist()
    assert "manifest.json" in names
    # The database travels encrypted inside payload.enc ([H13] #205).
    assert "payload.enc" in names and "people.db" not in names

    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    assert manifest["format_version"] == 3
    assert manifest["mac"]["alg"] == "HMAC-SHA256"
    assert manifest["persons_count"] >= 1
    assert "people_db_sha256" in manifest

    # Test restoring the backup
    import_resp = client.post(
        "/api/database/import",
        data={"backup": (io.BytesIO(backup_bytes), "backup.zip")},
        content_type="multipart/form-data",
    )
    assert import_resp.status_code == 200
    import_data = import_resp.get_json()
    assert import_data["status"] == "ok"
    assert import_data["persons_restored"] >= 1


def test_c4_database_import_rejects_invalid_zip(client):
    corrupt_bytes = b"not a valid zip file content"
    resp = client.post(
        "/api/database/import",
        data={"backup": (io.BytesIO(corrupt_bytes), "bad.zip")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400


# ==============================================================================
# C5 (#30): Accessible Keyboard Shortcuts
# ==============================================================================


def test_c5_keyboard_shortcuts_modal_markup(client):
    resp = client.get("/classic")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="shortcuts-modal"' in html
    assert 'id="shortcuts-announcer"' in html
    assert 'id="open-shortcuts-btn"' in html
    assert 'id="toggle-shortcuts-enabled"' in html


# ==============================================================================
# C6 (#31): Camera Device Selector Dropdown
# ==============================================================================


def test_c6_camera_device_selector_markup(client):
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="camera-device-select"' in html
    assert '<label for="camera-device-select"' in html
    assert "Default camera" in html


# ==============================================================================
# C7 (#32): Visual Recognition Confidence Meter (Radial Dial)
# ==============================================================================


def test_c7_confidence_radial_meter_markup(client):
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="confidence-dial-container"' in html
    assert 'id="confidence-dial-ring"' in html
    assert 'id="confidence-dial-text"' in html
    assert "confidence-dial-threshold" in html


# ==============================================================================
# C8 (#33): Individual Person Profile Detail Page (/person/<id>)
# ==============================================================================


def test_c8_person_detail_page(client, sample_face_bytes):
    # Register a person
    create_resp = client.post(
        "/api/persons",
        data={
            "name": "Ada Lovelace",
            "consent": "true",
            "image": (io.BytesIO(sample_face_bytes), "ada.jpg"),
        },
        content_type="multipart/form-data",
    )
    person_id = create_resp.get_json()["person"]["id"]

    # View profile page
    resp = client.get(f"/person/{person_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Ada Lovelace" in html
    assert 'id="edit-profile-btn"' in html
    assert 'id="delete-profile-btn"' in html
    assert "profile-photos-grid" in html


def _register_profile_person(client, sample_face_bytes, name):
    resp = client.post(
        "/api/persons",
        data={
            "name": name,
            "consent": "true",
            "image": (io.BytesIO(sample_face_bytes), "face.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["person"]["id"]


def test_c8_person_detail_page_renders_recognition_history(app, client, sample_face_bytes):
    """#167: the profile must render once the person has recognition history."""
    from app.services.recognition_log_service import RecognitionLogService

    person_id = _register_profile_person(client, sample_face_bytes, "Grace Hopper")
    thumb = "data:image/jpeg;base64," + base64.b64encode(sample_face_bytes).decode("ascii")
    with app.app_context():
        entry = RecognitionLogService.log_recognition(
            person_id=person_id,
            confidence=0.87,
            expression="happy",
            thumbnail_data=thumb,
            force=True,
        )

    resp = client.get(f"/person/{person_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "87% match" in html
    # Served by URL from the encrypted store, never inlined ([H7] #81).
    assert 'src="/api/history/%d/thumbnail"' % entry["id"] in html
    assert "data:image" not in html
    assert "Expression: Happy" in html


def test_c8_person_detail_page_handles_null_confidence(app, client, sample_face_bytes):
    """#167: a log row with NULL confidence renders without a match badge."""
    from app.services.recognition_log_service import RecognitionLogService

    person_id = _register_profile_person(client, sample_face_bytes, "Alan Turing")
    with app.app_context():
        RecognitionLogService.log_recognition(person_id=person_id, confidence=None, force=True)

    resp = client.get(f"/person/{person_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "profile-timeline__item" in html
    assert "% match" not in html


def test_c8_person_detail_page_404_for_unknown(client):
    resp = client.get("/person/999999")
    assert resp.status_code == 404


# ==============================================================================
# C9 (#34): Screenshot / Snapshot Capture on Recognition
# ==============================================================================


def test_c9_snapshot_controls_markup(client):
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="snapshot-btn"' in html
    assert 'id="auto-snapshot-toggle"' in html


# ==============================================================================
# C10 (#35): System Diagnostics & Model Telemetry Page (/diagnostics)
# ==============================================================================


def test_c10_diagnostics_page_and_api(client):
    page_resp = client.get("/diagnostics")
    assert page_resp.status_code == 200
    html = page_resp.get_data(as_text=True)
    assert re.search(r'<h1 id="page-title"[^>]*>System health</h1>', html)
    assert 'id="recompute-embeddings-btn"' in html
    assert 'id="clear-cache-btn"' in html

    api_resp = client.get("/api/diagnostics")
    assert api_resp.status_code == 200
    data = api_resp.get_json()
    assert data["status"] == "ok"
    assert "environment" in data
    assert "models" in data
    assert "database" in data
    assert "memory" in data

    recompute_resp = client.post("/api/diagnostics/recompute")
    assert recompute_resp.status_code == 200
    assert recompute_resp.get_json()["status"] == "ok"

    clear_resp = client.post("/api/diagnostics/clear-cache")
    assert clear_resp.status_code == 200
    assert clear_resp.get_json()["status"] == "ok"


# ==============================================================================
# C11 (#36): Progressive Web App (PWA) Offline & Install Support
# ==============================================================================


def test_c11_pwa_manifest_and_offline(client):
    manifest_resp = client.get("/static/manifest.json")
    assert manifest_resp.status_code == 200
    manifest = json.loads(manifest_resp.data.decode("utf-8"))
    assert manifest["short_name"] == "AARVI"
    assert manifest["display"] == "standalone"
    assert len(manifest["icons"]) >= 2

    offline_resp = client.get("/offline")
    assert offline_resp.status_code == 200
    html = offline_resp.get_data(as_text=True)
    assert "You’re offline" in html
    assert 'id="offline-retry-btn"' in html

    base_resp = client.get("/classic")
    assert 'id="pwa-install-banner"' in base_resp.get_data(as_text=True)


# ==============================================================================
# C12 (#37): Onboarding & First-Run Interactive Tutorial
# ==============================================================================


def test_c12_onboarding_tutorial_markup(client):
    resp = client.get("/classic")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="onboarding-modal"' in html
    assert 'id="onboarding-step-title"' in html
    assert 'id="start-tutorial-btn"' in html
    assert 'id="onboarding-next-btn"' in html
    assert 'id="onboarding-skip-btn"' in html


# ==============================================================================
# C13 (#38): Batch Identity Registration via Folder / ZIP Upload
# ==============================================================================


def test_c13_batch_identity_registration_from_zip(client, sample_face_bytes):
    # Construct an in-memory ZIP archive with folder structure:
    # "Grace Hopper/photo1.jpg"
    # "Katherine Johnson/photo1.jpg"
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Grace Hopper/photo1.jpg", sample_face_bytes)
        zf.writestr("Katherine Johnson/photo1.jpg", sample_face_bytes)
    zip_buffer.seek(0)

    resp = client.post(
        "/api/people/batch",
        data={"batch": (zip_buffer, "identities.zip"), "consent": "true"},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    summary = data["summary"]
    assert summary["persons_created"] >= 1
    assert summary["images_enrolled"] >= 1


def test_c13_batch_requires_consent_and_records_it(client, sample_face_bytes):
    """[N1] #116: batch enrolment stores biometric data, so it needs consent too."""
    def archive():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("Ada Consent/photo1.jpg", sample_face_bytes)
        buf.seek(0)
        return buf

    refused = client.post(
        "/api/people/batch", data={"batch": (archive(), "a.zip")}, content_type="multipart/form-data"
    )
    assert refused.status_code == 400
    assert "consented" in refused.get_json()["error"]["message"]
    assert client.get("/api/persons").get_json()["persons"] == []

    accepted = client.post(
        "/api/people/batch",
        data={"batch": (archive(), "a.zip"), "consent": "true"},
        content_type="multipart/form-data",
        environ_base={"REMOTE_ADDR": "203.0.113.7"},
    )
    assert accepted.status_code == 200
    pid = accepted.get_json()["results"][0]["person_id"]
    from app.services.consent_service import ConsentService
    with client.application.test_request_context():
        expected_hash = ConsentService.hash_client_ip("203.0.113.7")
    person = client.get(f"/api/persons/{pid}").get_json()["person"]
    assert person["consent_version"] == ConsentService.POLICY_VERSION
    assert person["client_ip_hash"] == expected_hash


def test_c13_batch_modal_markup_in_manage(client):
    resp = client.get("/manage")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="open-batch-modal-btn"' in html
    assert 'id="batch-modal"' in html
    assert 'id="batch-file-input"' in html
    assert 'id="start-batch-btn"' in html


# ==============================================================================
# C14 (#39): Unknown Face Grouping & Enrollment Suggestions
# ==============================================================================


def test_c14_unknown_face_grouping_and_suggestions(client):
    tracker = get_unknown_tracker()
    tracker.clear()

    # Generate repeated unknown synthetic embeddings (normalized 128-d vectors)
    base_emb = np.random.randn(1, 128).astype(np.float32)
    base_emb = base_emb / np.linalg.norm(base_emb)

    # Sightings 1, 2: should not produce suggestion yet
    tracker.add_unknown_face(base_emb + np.random.randn(1, 128) * 0.01)
    tracker.add_unknown_face(base_emb + np.random.randn(1, 128) * 0.01)

    resp1 = client.get("/api/suggestions/unknown")
    assert resp1.status_code == 200
    assert len(resp1.get_json()["suggestions"]) == 0

    # Sighting 3: should now trigger suggestion threshold
    tracker.add_unknown_face(base_emb + np.random.randn(1, 128) * 0.01)

    resp2 = client.get("/api/suggestions/unknown")
    assert resp2.status_code == 200
    suggestions = resp2.get_json()["suggestions"]
    assert len(suggestions) >= 1
    cid = suggestions[0]["cluster_id"]
    assert suggestions[0]["sightings_count"] >= 3

    # Quick enrollment from suggestion
    enroll_resp = client.post(
        f"/api/suggestions/unknown/{cid}/enroll?require_face=false",
        json={"name": "Unknown VIP Visitor", "consent": True},
    )
    assert enroll_resp.status_code == 201
    person = enroll_resp.get_json()["person"]
    assert person["name"] == "Unknown VIP Visitor"

    # Cluster should be cleared after enrollment
    resp3 = client.get("/api/suggestions/unknown")
    assert len(resp3.get_json()["suggestions"]) == 0


def test_c14_unknown_suggestion_banner_markup(client):
    resp = client.get("/live")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="unknown-suggestion-banner"' in html
    assert 'id="unknown-quick-name"' in html
    assert 'id="unknown-quick-enroll-btn"' in html
    assert 'id="unknown-dismiss-btn"' in html


# ==============================================================================
# C15 (#40): Auditory Chime / Sound Feedback on Recognition
# ==============================================================================


def test_c15_audio_feedback_controls_markup(client):
    # Chime settings live on the Voice & accessibility page; the chime engine loads on every page.
    html = client.get("/accessibility").get_data(as_text=True)
    assert 'id="toggle-chimes-enabled"' in html
    assert 'id="chime-volume-slider"' in html
    assert "audio_feedback.js" in html
    assert "audio_feedback.js" in client.get("/live").get_data(as_text=True)


def test_c15_audio_feedback_script_integrity(app):
    from pathlib import Path

    static_dir = Path(app.root_path) / "static" / "js"
    audio_js = static_dir / "audio_feedback.js"
    assert audio_js.exists()
    content = audio_js.read_text(encoding="utf-8")
    assert "AIAudioFeedback" in content
    assert "playMatch" in content
    assert "playUnknown" in content
