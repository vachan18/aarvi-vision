"""Comprehensive test suite for Phase 9 Security & Privacy Enhancements (E1 - E5).

Tests:
- E1: CSP Dynamic Nonce Generation for Scripts (Issue #53)
- E2: Face Photo Encryption at Rest (AES-256-GCM) (Issue #54)
- E3: Automated Data Retention & Profile Auto-Purge Policy (Issue #55)
- E4: Biometric Consent Audit Trail & Timestamping (Issue #56)
- E5: Session-Based Access Control & Admin Passcode (Issue #57)
"""
from datetime import datetime, timedelta, timezone
import io
import os
import re
import cv2
import numpy as np
import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.auth import _active_admin_sessions, create_admin_session, revoke_admin_session
from app.config import TestingConfig
from app.db import get_db
from app.services.consent_service import ConsentService
from app.services.image_encryption_service import MAGIC_HEADER, ImageEncryptionService
from app.services.person_service import PersonService
from app.services.retention_service import RetentionService


@pytest.fixture
def dummy_face_jpeg():
    """Create a minimal 100x100 synthetic JPEG image."""
    img = np.full((100, 100, 3), 128, dtype=np.uint8)
    # Draw simple facial feature shapes
    cv2.circle(img, (50, 50), 30, (200, 200, 200), -1)
    cv2.circle(img, (40, 42), 5, (50, 50, 50), -1)
    cv2.circle(img, (60, 42), 5, (50, 50, 50), -1)
    cv2.ellipse(img, (50, 60), (12, 6), 0, 0, 180, (50, 50, 50), 2)
    success, encoded = cv2.imencode(".jpg", img)
    assert success
    return encoded.tobytes()


# ==============================================================================
# E1: CSP Dynamic Nonce Generation for Scripts (#53)
# ==============================================================================

def test_e1_csp_nonce_generated_and_unique_per_request(client):
    """Every HTTP request must generate a unique cryptographically random CSP nonce."""
    resp1 = client.get("/")
    assert resp1.status_code == 200
    csp1 = resp1.headers.get("Content-Security-Policy", "")
    assert "script-src 'self' 'nonce-" in csp1

    match1 = re.search(r"'nonce-([A-Za-z0-9_\-]+)'", csp1)
    assert match1 is not None
    nonce1 = match1.group(1)
    assert len(nonce1) >= 16

    resp2 = client.get("/")
    assert resp2.status_code == 200
    csp2 = resp2.headers.get("Content-Security-Policy", "")
    match2 = re.search(r"'nonce-([A-Za-z0-9_\-]+)'", csp2)
    assert match2 is not None
    nonce2 = match2.group(1)

    # Nonces across requests must be dynamic and different
    assert nonce1 != nonce2


def test_e1_script_tags_contain_matching_nonce(client):
    """HTML rendered templates must include nonce attribute on <script> tags matching CSP header."""
    for path in ["/", "/register", "/manage", "/history", "/diagnostics"]:
        resp = client.get(path)
        assert resp.status_code == 200
        csp = resp.headers.get("Content-Security-Policy", "")
        nonce_match = re.search(r"'nonce-([A-Za-z0-9_\-]+)'", csp)
        assert nonce_match is not None, f"CSP nonce missing on {path}"
        nonce = nonce_match.group(1)

        html = resp.get_data(as_text=True)
        # Verify script tags in body or head have nonce matching header
        script_nonces = re.findall(r'<script[^>]*nonce="([^"]+)"', html)
        assert len(script_nonces) > 0, f"No script tags with nonce found on {path}"
        for sn in script_nonces:
            assert sn == nonce, f"Script nonce {sn} does not match CSP header nonce {nonce} on {path}"


# ==============================================================================
# E2: Face Photo Encryption at Rest (AES-256-GCM) (#54)
# ==============================================================================

def test_e2_encryption_service_encrypt_and_decrypt(dummy_face_jpeg, app):
    """AES-256-GCM encryption produces magic header and decrypts back to exact plaintext."""
    with app.app_context():
        encrypted = ImageEncryptionService.encrypt_bytes(dummy_face_jpeg)
        assert encrypted.startswith(MAGIC_HEADER)
        assert len(encrypted) > len(dummy_face_jpeg)
        assert ImageEncryptionService.is_encrypted(encrypted) is True

        decrypted = ImageEncryptionService.decrypt_bytes(encrypted)
        assert decrypted == dummy_face_jpeg

        # Decrypting plaintext directly returns raw bytes (backward-compatible)
        assert ImageEncryptionService.decrypt_bytes(dummy_face_jpeg) == dummy_face_jpeg


def test_e2_tampered_ciphertext_fails(dummy_face_jpeg, app):
    """Tampered ciphertext must fail authenticated decryption with ValueError."""
    with app.app_context():
        encrypted = ImageEncryptionService.encrypt_bytes(dummy_face_jpeg)
        # Flip a bit in ciphertext payload
        tampered = bytearray(encrypted)
        tampered[-5] ^= 0xFF
        with pytest.raises(ValueError, match="Failed to decrypt image"):
            ImageEncryptionService.decrypt_bytes(bytes(tampered))


def test_e2_person_images_stored_encrypted_on_disk(app, dummy_face_jpeg):
    """Enrolling a person writes encrypted bytes to disk with MAGIC_HEADER."""
    with app.app_context():
        person = PersonService.create_person(
            name="Cipher Test",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
        )
        assert person["id"] > 0
        file_info = PersonService.get_person_image_file(person["id"])
        assert file_info is not None
        file_path, _ = file_info

        # Read raw disk file directly
        with open(file_path, "rb") as f:
            raw_on_disk = f.read()

        assert raw_on_disk.startswith(MAGIC_HEADER)
        assert ImageEncryptionService.is_encrypted(raw_on_disk) is True

        # Read via ImageEncryptionService reads decrypted plaintext
        plaintext = ImageEncryptionService.read_image_file(file_path)
        assert plaintext == dummy_face_jpeg


def test_e2_image_serving_endpoint_decrypts_transparently(client, dummy_face_jpeg, app):
    """GET /api/persons/<id>/image decrypts encrypted image file on the fly."""
    with app.app_context():
        person = PersonService.create_person(
            name="Decrypt Serve Test",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
        )
        pid = person["id"]

    resp = client.get(f"/api/persons/{pid}/image")
    assert resp.status_code == 200
    assert resp.mimetype == "image/jpeg"
    assert resp.data == dummy_face_jpeg


def test_e2_key_rotation(app, dummy_face_jpeg):
    """Key rotation re-encrypts all disk files under a newly generated key."""
    with app.app_context():
        upload_dir = app.config["UPLOAD_DIR"]
        os.makedirs(upload_dir, exist_ok=True)
        test_file = os.path.join(upload_dir, "rotation_test.jpg")
        old_key = ImageEncryptionService.get_keyring().primary
        ImageEncryptionService.write_encrypted_image(test_file, dummy_face_jpeg)

        result = ImageEncryptionService.rotate_key()
        assert result["reencrypted"] >= 1
        assert result["failed"] == []

        new_key = ImageEncryptionService.get_keyring().primary
        assert new_key.key_id != old_key.key_id
        with open(test_file, "rb") as f:
            enc2 = f.read()
        assert ImageEncryptionService.key_id_of(enc2) == new_key.key_id
        assert ImageEncryptionService.decrypt_bytes(enc2, key=new_key) == dummy_face_jpeg
        with pytest.raises(ValueError):
            ImageEncryptionService.decrypt_bytes(enc2, key=old_key)


# ==============================================================================
# E3: Automated Data Retention & Profile Auto-Purge Policy (#55)
# ==============================================================================

def test_e3_guest_profile_expiration_calculated(app):
    """Guest profile created with expiration defaults to 30 days or explicit days."""
    with app.app_context():
        # Default guest
        exp_default = RetentionService.calculate_expiration(is_guest=True)
        assert exp_default is not None
        exp_dt = datetime.fromisoformat(exp_default)
        diff = (exp_dt - datetime.now(timezone.utc)).total_seconds()
        assert 29 * 86400 <= diff <= 31 * 86400

        # Custom days
        exp_7 = RetentionService.calculate_expiration(is_guest=True, expires_in_days=7)
        dt_7 = datetime.fromisoformat(exp_7)
        diff_7 = (dt_7 - datetime.now(timezone.utc)).total_seconds()
        assert 6 * 86400 <= diff_7 <= 8 * 86400


def test_e3_auto_purge_deletes_expired_profiles(app, dummy_face_jpeg):
    """Auto-purge deletes expired profiles, their disk images, and keeps active profiles."""
    with app.app_context():
        # 1. Create expired guest (expired yesterday)
        past_iso = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        expired_p = PersonService.create_person(
            name="Expired Visitor",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
            is_guest=True,
            expires_at=past_iso,
        )
        expired_id = expired_p["id"]
        img_info = PersonService.get_person_image_file(expired_id)
        assert img_info is not None
        expired_img_path, _ = img_info
        assert os.path.exists(expired_img_path)

        # 2. Create active guest (expires in 10 days)
        future_iso = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat(timespec="seconds")
        active_p = PersonService.create_person(
            name="Active Visitor",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
            is_guest=True,
            expires_at=future_iso,
        )
        active_id = active_p["id"]

        # Check candidates
        candidates = RetentionService.get_expired_candidates()
        candidate_ids = [c["id"] for c in candidates]
        assert expired_id in candidate_ids
        assert active_id not in candidate_ids

        # Dry run does not delete
        dry = RetentionService.purge_expired_profiles(dry_run=True)
        assert dry["dry_run"] is True
        assert dry["candidates_count"] >= 1
        assert PersonService.get_person(expired_id) is not None

        # Live purge
        res = RetentionService.purge_expired_profiles(dry_run=False)
        assert res["status"] == "ok"
        assert res["purged_count"] >= 1
        purged_ids = [p["id"] for p in res["purged_persons"]]
        assert expired_id in purged_ids

        # Verify expired person and disk image are deleted
        assert PersonService.get_person(expired_id) is None
        assert not os.path.exists(expired_img_path)

        # Verify active person remains intact
        assert PersonService.get_person(active_id) is not None


def test_e3_retention_purge_api_endpoint(client, dummy_face_jpeg, app):
    """POST /api/retention/purge triggers profile cleanup."""
    with app.app_context():
        past_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec="seconds")
        person = PersonService.create_person(
            name="Purge Via API",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
            is_guest=True,
            expires_at=past_iso,
        )
        pid = person["id"]

    resp = client.post("/api/retention/purge")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["result"]["purged_count"] >= 1

    with app.app_context():
        assert PersonService.get_person(pid) is None


# ==============================================================================
# E4: Biometric Consent Audit Trail & Timestamping (#56)
# ==============================================================================

def test_e4_registration_records_consent_audit_fields(app, dummy_face_jpeg):
    """Creating a person records consent timestamp, version, policy hash, and client IP hash."""
    with app.app_context():
        person = PersonService.create_person(
            name="Consent Auditor",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
            client_ip="192.168.1.50",
        )
        assert person["consent_given_at"] is not None
        assert person["consent_version"] == "v1.0"
        assert person["consent_policy_hash"] == ConsentService.POLICY_HASH
        assert person["client_ip_hash"] == ConsentService.hash_client_ip("192.168.1.50")
        # Ensure raw IP is not saved in cleartext
        assert "192.168.1.50" not in person["client_ip_hash"]


def test_e4_consent_certificate_endpoint(client, dummy_face_jpeg, app):
    """GET /api/persons/<id>/consent returns a verified biometric certificate."""
    with app.app_context():
        person = PersonService.create_person(
            name="Certificate Person",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
            client_ip="10.0.0.42",
        )
        pid = person["id"]

    resp = client.get(f"/api/persons/{pid}/consent")
    assert resp.status_code == 200
    cert = resp.get_json()["consent"]
    assert cert["person_id"] == pid
    assert cert["person_name"] == "Certificate Person"
    assert cert["consent_status"] == "GRANTED"
    assert cert["consent_version"] == "v1.0"
    assert cert["policy_sha256_hash"] == ConsentService.POLICY_HASH
    assert cert["verified"] is True
    assert "100% on-device local storage" in cert["storage_guarantee"]


def test_e4_profile_page_displays_privacy_governance(client, dummy_face_jpeg, app):
    """Person detail HTML view contains privacy & consent governance section."""
    with app.app_context():
        person = PersonService.create_person(
            name="Governance Dossier",
            photos=[(dummy_face_jpeg, ".jpg", {"pose": "frontal"})],
            require_face=False,
            is_guest=True,
            expires_in_days=30,
        )
        pid = person["id"]

    resp = client.get(f"/person/{pid}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Privacy &amp; Data Governance" in html or "Privacy & Data Governance" in html
    assert "Biometric Consent" in html
    assert "Guest / Visitor" in html
    assert "Export Consent Certificate" in html


# ==============================================================================
# E5: Session-Based Access Control & Admin Passcode (#57)
# ==============================================================================

class ProtectedTestingConfig(TestingConfig):
    ADMIN_PASSCODE = "supersecretadmin123"


@pytest.fixture
def protected_client(tmp_path):
    """Create Flask test client with ADMIN_PASSCODE enabled."""
    class ProtectedTestingConfig(TestingConfig):
        ADMIN_PASSCODE = "supersecretadmin123"
        DATA_DIR = str(tmp_path / "data_prot")
        DATABASE_PATH = str(tmp_path / "data_prot" / "test_prot.db")
        UPLOAD_DIR = str(tmp_path / "data_prot" / "faces")

    app = create_app(ProtectedTestingConfig)
    with app.test_client() as c:
        with app.app_context():
            get_db()
        yield c


def test_e5_open_mode_allows_actions_without_auth(client, dummy_face_jpeg):
    """When ADMIN_PASSCODE is None (default open mode), destructive actions work without auth."""
    data = {
        "name": "Open Mode Person",
        "consent": "true",
        "image": (io.BytesIO(dummy_face_jpeg), "face.jpg"),
    }
    resp = client.post("/api/persons", data=data, content_type="multipart/form-data")
    assert resp.status_code in (201, 400)  # Allowed through auth (400 if face validation)


def test_e5_protected_mode_rejects_unauthorized_destructive_actions(protected_client, dummy_face_jpeg):
    """When ADMIN_PASSCODE is set, destructive operations without admin session return 403."""
    # 1. Create person blocked
    data = {
        "name": "Blocked Person",
        "consent": "true",
        "image": (io.BytesIO(dummy_face_jpeg), "face.jpg"),
    }
    resp_create = protected_client.post("/api/persons", data=data, content_type="multipart/form-data")
    assert resp_create.status_code == 403
    assert "Admin authorization required" in resp_create.get_json()["error"]["message"]

    # 2. Update person blocked
    resp_update = protected_client.put("/api/persons/1", json={"name": "New Name"})
    assert resp_update.status_code == 403

    # 3. Delete person blocked
    resp_del = protected_client.delete("/api/persons/1")
    assert resp_del.status_code == 403

    # 4. Retention purge blocked
    resp_purge = protected_client.post("/api/retention/purge")
    assert resp_purge.status_code == 403

    # 5. But view-only dashboard endpoints remain open!
    resp_list = protected_client.get("/api/persons")
    assert resp_list.status_code == 200

    resp_auth_status = protected_client.get("/api/auth/status")
    assert resp_auth_status.status_code == 200
    status_body = resp_auth_status.get_json()
    assert status_body["admin_protection_enabled"] is True
    assert status_body["is_admin"] is False


def test_e5_admin_login_logout_flow(protected_client, dummy_face_jpeg):
    """Admin logs in with passcode, receives session cookie, and can perform destructive actions."""
    # Login with wrong passcode
    bad_login = protected_client.post("/api/auth/login", json={"passcode": "wrong_pin"})
    assert bad_login.status_code == 401

    # Login with correct passcode
    good_login = protected_client.post("/api/auth/login", json={"passcode": "supersecretadmin123"})
    assert good_login.status_code == 200
    login_data = good_login.get_json()
    assert login_data["status"] == "ok"
    token = login_data["token"]
    assert len(token) == 64

    # Check status is now authenticated
    status_resp = protected_client.get("/api/auth/status")
    assert status_resp.get_json()["is_admin"] is True

    # Purge retention succeeds under admin session
    purge_resp = protected_client.post("/api/retention/purge")
    assert purge_resp.status_code == 200

    # Logout
    logout_resp = protected_client.post("/api/auth/logout")
    assert logout_resp.status_code == 200

    # Status reverts to unauthenticated
    status_after = protected_client.get("/api/auth/status")
    assert status_after.get_json()["is_admin"] is False

    # Purge is blocked again
    blocked_again = protected_client.post("/api/retention/purge")
    assert blocked_again.status_code == 403


def test_e5_hashed_passcode_support(tmp_path):
    """ADMIN_PASSCODE supports hashed passcodes (e.g. Werkzeug pbkdf2/scrypt)."""
    hashed = generate_password_hash("securepass99")

    class HashedTestingConfig(TestingConfig):
        ADMIN_PASSCODE = hashed
        DATA_DIR = str(tmp_path / "data_hash")
        DATABASE_PATH = str(tmp_path / "data_hash" / "test_hash.db")
        UPLOAD_DIR = str(tmp_path / "data_hash" / "faces")

    app = create_app(HashedTestingConfig)

    with app.app_context():
        # Valid passcode matching hash
        token = create_admin_session("securepass99")
        assert token is not None
        revoke_admin_session(token)

        # Invalid passcode
        bad = create_admin_session("wrongpass")
        assert bad is None
