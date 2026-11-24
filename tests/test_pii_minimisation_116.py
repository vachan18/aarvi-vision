"""Personal data kept out of logs and live events, and HTTPS hardening ([N1] #116).

* Request logs carry a keyed client pseudonym by default (LOG_CLIENT_IP).
* A client-chosen correlation id is echoed only when it is a short plain token.
* Live events and the retention alert carry ids, never names.
* Visitor suggestions (face crops of people who never consented) are admin only.
"""
import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.db import get_db
from app.logging_config import pseudonymize_ip
from app.services.event_bus import get_event_bus
from app.services.retention_service import RetentionService
from tests.test_logging_single_emit_i7 import build_app


def _access_records(app, capsys, **request_kwargs):
    capsys.readouterr()
    app.test_client().get("/", errors_stream=io.StringIO(), **request_kwargs)
    records = []
    for line in capsys.readouterr().out.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if record.get("path") == "/" and "status_code" in record:
            records.append(record)
    assert len(records) == 1
    return records[0]


CLIENT = {"environ_base": {"REMOTE_ADDR": "198.51.100.23"}}


def test_default_logs_a_keyed_pseudonym_not_the_ip(tmp_path, capsys):
    app = build_app(tmp_path)
    record = _access_records(app, capsys, **CLIENT)
    assert "remote_addr" not in record
    assert "198.51.100.23" not in json.dumps(record)
    assert record["client_ip_hash"] == pseudonymize_ip("198.51.100.23", app.config["SECRET_KEY"])
    # Keyed: a different SECRET_KEY gives a different pseudonym.
    assert pseudonymize_ip("198.51.100.23", "another-secret") != record["client_ip_hash"]


def test_raw_mode_logs_the_ip_for_proxy_checks(tmp_path, capsys):
    record = _access_records(build_app(tmp_path, LOG_CLIENT_IP="raw"), capsys, **CLIENT)
    assert record["remote_addr"] == "198.51.100.23"
    assert "client_ip_hash" not in record


def test_off_mode_logs_no_client_address(tmp_path, capsys):
    record = _access_records(build_app(tmp_path, LOG_CLIENT_IP="off"), capsys, **CLIENT)
    assert "remote_addr" not in record and "client_ip_hash" not in record


def test_unknown_client_ip_mode_stops_startup(tmp_path):
    with pytest.raises(ValueError, match="LOG_CLIENT_IP"):
        build_app(tmp_path, LOG_CLIENT_IP="full")


@pytest.mark.parametrize("supplied", ["x" * 65, "evil value", "aéb", "<script>"])
def test_unsafe_correlation_id_is_replaced(tmp_path, capsys, supplied):
    app = build_app(tmp_path)
    resp = app.test_client().get("/", headers={"X-Correlation-ID": supplied})
    echoed = resp.headers["X-Correlation-ID"]
    assert echoed != supplied
    assert len(echoed) == 16 and all(c in "0123456789abcdef" for c in echoed)


def test_retention_alert_names_no_one(client, app, sample_face_bytes):
    resp = client.post(
        "/api/persons",
        data={"name": "Secret Guest", "consent": "true", "is_guest": "true",
              "image": (io.BytesIO(sample_face_bytes), "face.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    pid = resp.get_json()["person"]["id"]
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(timespec="seconds")
    with app.app_context():
        db = get_db()
        db.execute("UPDATE persons SET expires_at = ? WHERE id = ?", (past, pid))
        db.commit()

    bus = get_event_bus()
    q = bus.subscribe(max_buffer=100)
    try:
        with app.app_context():
            RetentionService.purge_expired_profiles(trigger="manual")
        published = []
        while not q.empty():
            published.append(q.get_nowait())
    finally:
        bus.unsubscribe(q)
    text = json.dumps(published, default=str)
    assert f"#{pid}" in text
    assert "Secret Guest" not in text


def test_visitor_suggestions_are_admin_only(protected_client):
    resp = protected_client.get("/api/suggestions/unknown")
    assert resp.status_code == 403


# --------------------------------------------------------------------------- #
# HSTS on HTTPS responses ([N1] #116)
# --------------------------------------------------------------------------- #
def test_hsts_is_sent_over_https_only(client):
    secure = client.get("/api/health", base_url="https://localhost")
    assert secure.headers["Strict-Transport-Security"] == "max-age=31536000"
    plain = client.get("/api/health")
    assert "Strict-Transport-Security" not in plain.headers


def test_hsts_can_be_disabled(app, client):
    app.config["HSTS_MAX_AGE"] = 0
    resp = client.get("/api/health", base_url="https://localhost")
    assert "Strict-Transport-Security" not in resp.headers
