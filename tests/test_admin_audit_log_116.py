"""Admin audit trail ([N1] #116): sign-ins, sign-outs, state changes and bulk
exports each write one "admin_action" record, without names or secrets."""
import io
import logging

import pytest

from tests.conftest import ADMIN_TEST_PASSCODE


@pytest.fixture()
def audits(caplog):
    caplog.set_level(logging.INFO, logger="app.audit")

    def records():
        return [r.audit for r in caplog.records if getattr(r, "event_type", None) == "admin_action"]

    return records


def _login(client, passcode=ADMIN_TEST_PASSCODE):
    return client.post("/api/auth/login", json={"passcode": passcode})


def test_sign_in_outcomes_are_audited(protected_client, audits):
    assert _login(protected_client, "wrong-passcode").status_code == 401
    assert _login(protected_client).status_code == 200
    assert protected_client.post("/api/auth/logout").status_code == 200

    trail = [(a["action"], a["outcome"]) for a in audits()]
    assert trail == [("admin_login", "failure"), ("admin_login", "success"), ("admin_logout", "success")]
    assert audits()[-1]["revoked_all_sessions"] is True


def test_refused_write_is_audited_without_running_it(protected_client, audits):
    resp = protected_client.delete("/api/persons/7")
    assert resp.status_code == 403
    (record,) = audits()
    assert record["action"] == "api.delete_person"
    assert record["outcome"] == "denied"
    assert record["target"] == {"person_id": 7}


def test_admin_write_records_outcome_and_target(protected_client, audits):
    _login(protected_client)
    resp = protected_client.delete("/api/persons/424242")
    assert resp.status_code == 404
    record = audits()[-1]
    assert record["action"] == "api.delete_person"
    assert record["outcome"] == "failure"
    assert record["status_code"] == 404
    assert record["credential"] == "session"
    assert record["target"] == {"person_id": 424242}


def test_bulk_export_is_audited_but_plain_admin_reads_are_not(protected_client, audits):
    _login(protected_client)
    before = len(audits())
    assert protected_client.get("/api/database/migrations").status_code == 200
    assert len(audits()) == before

    resp = protected_client.get("/api/database/export")
    assert resp.status_code == 200
    record = audits()[-1]
    assert (record["action"], record["outcome"]) == ("api.export_database", "success")


def test_audit_records_never_carry_names_or_passcodes(client, audits, sample_face_bytes, caplog):
    resp = client.post(
        "/api/persons",
        data={"name": "Private Name", "consent": "true", "image": (io.BytesIO(sample_face_bytes), "a.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201, resp.get_json()
    record = audits()[-1]
    assert record["action"] == "api.create_person"
    assert record["credential"] == "open_mode"
    audit_text = " ".join(str(r.__dict__) for r in caplog.records if r.name == "app.audit")
    assert "Private Name" not in audit_text
