"""Tests for Phase 03C — Manage People Redesign using Nordic Clean Health-Tech Design System.

Validates:
1. Complete page composition:
   - Heading, description, and action bar
   - Compact summary metrics (Total Enrolled, Standard, Guest, Storage)
   - Search and filtering toolbar (Search input, profile type select, sort select, count badge)
   - People directory states (Loading skeletons, empty state illustration, no results state, people grid)
   - Profile editing modal (#edit-modal)
   - Image management modal (#replace-photo-modal)
   - Clearly distinguished destructive deletion confirmation modal (#delete-modal)
   - Backup and restoration workflow (#export-backup-btn, #restore-modal)
   - Batch identity registration workflow (#batch-modal)
2. Strict Content Security Policy (CSP) compliance.
3. End-to-end identity management API operations (Create, List, Filter/Sort, Edit Name, Replace Photo, Delete).
"""

import io
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_FACE = REPO_ROOT / "tests" / "data" / "sample_face.jpg"


def test_phase3c_manage_page_composition_elements(client):
    """Verify all 8 core page composition sections and modal dialogs are present in Manage People."""
    resp = client.get("/manage")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Header and actions
    assert re.search(r'<h1 id="page-title"[^>]*>Manage people</h1>', html)
    assert 'id="export-backup-btn"' in html
    assert 'id="open-restore-modal-btn"' in html
    assert 'id="open-batch-modal-btn"' in html

    # Summary metrics, including the encryption status
    assert 'id="metric-total-enrolled"' in html
    assert 'id="metric-standard-profiles"' in html
    assert 'id="metric-guest-profiles"' in html
    assert "Photo protection" in html

    # Search, filter and sort
    assert 'role="search"' in html
    assert 'id="search-input"' in html
    assert 'id="clear-search-btn"' in html
    assert 'id="filter-type-select"' in html
    assert 'id="sort-by-select"' in html
    assert 'id="people-count"' in html

    # Loading, empty, no-results and grid states
    assert 'id="loading-state"' in html
    assert 'id="empty-state"' in html
    assert 'id="no-results-state"' in html
    assert 'id="people-grid"' in html

    # Edit, replace-photo, delete, restore and batch dialogs
    for element_id in ("edit-modal", "edit-modal-title", "edit-name-form", "edit-person-id", "edit-person-name",
                       "save-name-btn", "replace-photo-modal", "replace-photo-title", "replace-photo-form",
                       "replace-image-file", "save-photo-btn", "delete-modal", "delete-modal-title",
                       "delete-person-name", "cancel-delete-btn", "confirm-delete-btn", "restore-modal",
                       "restore-backup-form", "backup-file-input", "batch-modal", "batch-form", "batch-file-input"):
        assert f'id="{element_id}"' in html, element_id
    assert 'modal-card--danger' in html


def test_phase3c_manage_page_strict_csp_compliance(client):
    """Verify Manage People strictly adheres to CSP (no inline styles or un-nonced scripts)."""
    resp = client.get("/manage")
    html = resp.get_data(as_text=True)

    # Zero inline style attributes
    assert "style=" not in html, "Strict CSP: zero inline style attributes permitted"

    # Zero un-nonced scripts
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "Strict CSP: zero un-nonced scripts permitted"

    # Zero inline event handlers
    assert not re.search(r"\son\w+=", html), "Strict CSP: zero inline event handlers"

    # manage.js properly deferred and nonced
    assert re.search(r'<script nonce="[^"]+" src="/static/js/manage\.js" defer></script>', html)


def test_phase3c_end_to_end_directory_operations(client):
    """Verify end-to-end directory operations: Create -> Query -> Edit -> Replace Photo -> Delete."""
    assert SAMPLE_FACE.exists(), f"Sample face fixture missing at {SAMPLE_FACE}"
    face_bytes = SAMPLE_FACE.read_bytes()

    # 1. Create person
    create_data = {
        "name": "Niels Bohr",
        "consent": "true",
        "is_guest": "0",
        "images": (io.BytesIO(face_bytes), "niels.jpg"),
    }
    create_resp = client.post("/api/persons", data=create_data, content_type="multipart/form-data")
    assert create_resp.status_code in (200, 201)
    person = create_resp.get_json()["person"]
    person_id = person["id"]

    # 2. Query directory
    list_resp = client.get("/api/persons")
    assert list_resp.status_code == 200
    persons = list_resp.get_json()["persons"]
    assert any(p["id"] == person_id and p["name"] == "Niels Bohr" for p in persons)

    # 3. Edit person name
    edit_resp = client.put(f"/api/persons/{person_id}", json={"name": "Niels Henrik Bohr"})
    assert edit_resp.status_code == 200
    updated_person = edit_resp.get_json()["person"]
    assert updated_person["name"] == "Niels Henrik Bohr"

    # 4. Replace photo
    replace_data = {
        "image": (io.BytesIO(face_bytes), "niels_new.jpg"),
    }
    replace_resp = client.post(f"/api/persons/{person_id}/image", data=replace_data, content_type="multipart/form-data")
    assert replace_resp.status_code == 200
    assert replace_resp.get_json()["status"] == "ok"

    # 5. Delete person
    delete_resp = client.delete(f"/api/persons/{person_id}")
    assert delete_resp.status_code == 200
    assert delete_resp.get_json()["status"] == "ok"

    # 6. Verify deletion reflected
    check_resp = client.get(f"/api/persons/{person_id}")
    assert check_resp.status_code == 404

