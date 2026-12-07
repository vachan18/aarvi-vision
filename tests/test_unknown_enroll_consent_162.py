"""[H12] Issue #162: enrolling a frequent unknown visitor requires and records consent.

``POST /api/suggestions/unknown/<cluster_id>/enroll`` must refuse a request
without ``consent: true``, leave the cluster in place, and give the new person
the same consent record as ``POST /api/persons`` (time, version, policy hash and
the hashed address of the client that gave consent).
"""
import numpy as np
import pytest

from app.services.consent_service import ConsentService
from app.services.unknown_face_service import get_unknown_tracker

CLIENT_IP = "203.0.113.7"


@pytest.fixture()
def cluster_id(client):
    """One unknown-face cluster seen often enough to be suggested."""
    tracker = get_unknown_tracker()
    tracker.clear()
    base = np.random.randn(1, 128).astype(np.float32)
    base /= np.linalg.norm(base)
    for _ in range(3):
        tracker.add_unknown_face(base + np.random.randn(1, 128) * 0.01)
    suggestions = client.get("/api/suggestions/unknown").get_json()["suggestions"]
    assert len(suggestions) == 1
    yield suggestions[0]["cluster_id"]
    tracker.clear()


def _enroll(client, cid, **body):
    return client.post(
        f"/api/suggestions/unknown/{cid}/enroll?require_face=false",
        json=body,
        environ_base={"REMOTE_ADDR": CLIENT_IP},
    )


def _suggested_ids(client):
    return [s["cluster_id"] for s in client.get("/api/suggestions/unknown").get_json()["suggestions"]]


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Visitor"},
        {"name": "Visitor", "consent": False},
        {"name": "Visitor", "consent": "no"},
        {"name": "Visitor", "consent": None},
    ],
)
def test_enroll_without_consent_is_refused_and_creates_nobody(client, cluster_id, body):
    resp = _enroll(client, cluster_id, **body)

    assert resp.status_code == 400
    assert "consent" in resp.get_json()["error"]["message"].lower()
    assert client.get("/api/persons").get_json()["persons"] == []
    # The suggestion is untouched, so the user can tick consent and try again.
    assert cluster_id in _suggested_ids(client)


def test_enroll_with_consent_records_the_same_consent_as_registration(client, cluster_id):
    resp = _enroll(client, cluster_id, name="Visitor", consent=True)

    assert resp.status_code == 201, resp.get_json()
    pid = resp.get_json()["person"]["id"]
    assert cluster_id not in _suggested_ids(client)

    person = client.get(f"/api/persons/{pid}").get_json()["person"]
    with client.application.test_request_context():
        expected_ip_hash = ConsentService.hash_client_ip(CLIENT_IP)
    assert person["consent_given_at"]
    assert person["consent_version"] == ConsentService.POLICY_VERSION
    assert person["consent_policy_hash"] == ConsentService.POLICY_HASH
    assert person["client_ip_hash"] == expected_ip_hash

    certificate = client.get(f"/api/persons/{pid}/consent").get_json()["consent"]
    assert certificate["person_id"] == pid


def test_enroll_accepts_form_encoded_consent(client, cluster_id):
    resp = client.post(
        f"/api/suggestions/unknown/{cluster_id}/enroll?require_face=false",
        data={"name": "Visitor", "consent": "true"},
    )
    assert resp.status_code == 201, resp.get_json()


def test_enroll_without_name_is_still_refused(client, cluster_id):
    resp = _enroll(client, cluster_id, consent=True)
    assert resp.status_code == 400
    assert cluster_id in _suggested_ids(client)


def test_classic_live_banner_asks_for_consent(client):
    html = client.get("/live").get_data(as_text=True)
    assert 'id="unknown-quick-consent"' in html
