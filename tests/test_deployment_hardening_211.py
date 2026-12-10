"""[I6] #211: model integrity at startup, readiness probe, storage warning,
pre-migration snapshots and the deployment files."""
import logging
import os
import re
import runpy
import shutil
import sqlite3
from pathlib import Path

import pytest

from app import create_app
from app.model_integrity import MODELS
from app.services.migration_service import SNAPSHOT_PREFIX, MigrationService
from app.startup_checks import InsecureConfigError
from scripts import download_models as dm
from tests.test_production_mode import make_config, prod_config

ROOT = Path(__file__).resolve().parent.parent
SFACE = "face_recognition_sface_2021dec.onnx"


def _model_copy(tmp_path, tamper=None, drop=None):
    """A copy of models/ where one file may be altered or removed."""
    models = tmp_path / "models"
    models.mkdir()
    for name in MODELS:
        if name != drop:
            shutil.copy(ROOT / "models" / name, models / name)
    if tamper:
        with open(models / tamper, "ab") as f:
            f.write(b"\0")
    return {
        "YUNET_MODEL_PATH": str(models / "face_detection_yunet_2023mar.onnx"),
        "SFACE_MODEL_PATH": str(models / SFACE),
        "FER_MODEL_PATH": str(models / "facial_expression_recognition_mobilefacenet_2022july.onnx"),
    }


# ---- Model integrity at startup -----------------------------------------------------


def test_production_refuses_to_start_with_a_tampered_model(tmp_path):
    paths = _model_copy(tmp_path, tamper=SFACE)
    with pytest.raises(InsecureConfigError, match="does not match its pinned SHA-256"):
        create_app(prod_config(tmp_path, **paths))
    assert not (tmp_path / "data").exists()  # Refused before any data is touched.


def test_development_does_not_check_model_hashes(tmp_path):
    paths = _model_copy(tmp_path, tamper=SFACE)
    create_app(make_config(tmp_path, **paths))


def test_a_missing_model_is_logged_and_readiness_fails(tmp_path, caplog):
    paths = _model_copy(tmp_path, drop=SFACE)
    with caplog.at_level(logging.ERROR):
        app = create_app(prod_config(tmp_path, **paths))
    assert "Model unavailable" in caplog.text
    import app.services.face_recognizer as fr

    fr._recognizer_instance = None  # Make the probe load the (missing) model again.
    try:
        resp = app.test_client().get("/api/health/ready")
    finally:
        fr._recognizer_instance = None
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "not_ready"}


def test_ephemeral_storage_warns_on_every_production_start(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        create_app(prod_config(tmp_path, PERSISTENT_STORAGE=False))
    assert "PERSISTENT_STORAGE is off" in caplog.text
    assert "NOT production-ready" in caplog.text


# ---- Readiness probe --------------------------------------------------------------------


def test_readiness_needs_no_api_key_and_reveals_nothing(tmp_path):
    app = create_app(make_config(tmp_path, API_KEY="k" * 40))
    client = app.test_client()
    resp = client.get("/api/health/ready")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ready"}
    assert client.get("/api/history/stats").status_code == 401  # The key still guards the rest.


def test_readiness_fails_when_the_database_is_unreachable(tmp_path, monkeypatch):
    app = create_app(make_config(tmp_path))

    def broken():
        raise sqlite3.OperationalError("unable to open database file")

    monkeypatch.setattr("app.db.get_db", broken)
    resp = app.test_client().get("/api/health/ready")
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "not_ready"}


# ---- Pre-migration snapshots ----------------------------------------------------------


def test_pending_migrations_snapshot_an_existing_database_and_keep_two(tmp_path):
    create_app(make_config(tmp_path))  # A fresh database: nothing to protect yet.
    data = tmp_path / "data"
    assert list(data.glob(f"{SNAPSHOT_PREFIX}*")) == []
    conn = sqlite3.connect(data / "test.db")

    for _ in range(3):
        # Pretend the newest migration has not run, as after an upgrade.
        newest = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        conn.execute("DELETE FROM schema_version WHERE version = ?", (newest,))
        conn.commit()
        MigrationService.run_migrations(conn)
    conn.close()
    snapshots = list(data.glob(f"{SNAPSHOT_PREFIX}*.db"))
    assert len(snapshots) == 2
    copy = sqlite3.connect(snapshots[0])
    try:
        assert copy.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] > 0
    finally:
        copy.close()


def test_in_memory_databases_are_not_snapshotted():
    conn = sqlite3.connect(":memory:")
    assert MigrationService.snapshot_before_migrating(conn, 1) is None
    conn.close()


# ---- Model download script -------------------------------------------------------------


def test_verify_only_passes_on_the_committed_models_and_fails_on_a_bad_one(tmp_path, monkeypatch, capsys):
    assert dm.main(["--verify-only"]) == 0
    _model_copy(tmp_path, tamper=SFACE)
    monkeypatch.setattr(dm, "_ROOT", str(tmp_path))
    assert dm.main(["--verify-only"]) == 1
    assert "does not match its pinned SHA-256" in capsys.readouterr().err


def test_strict_mode_fails_when_a_download_fails(tmp_path, monkeypatch):
    name = "face_detection_yunet_2023mar.onnx"
    monkeypatch.setattr(dm, "MODELS", {name: dm.MODELS[name]})

    def offline(url, dest):
        raise OSError("network unreachable")

    dm.ensure_models(str(tmp_path), download=offline)  # Lenient: a warning only.
    with pytest.raises(dm.ModelIntegrityError, match="download failed"):
        dm.ensure_models(str(tmp_path), download=offline, strict=True)
    assert os.listdir(tmp_path) == []


# ---- Deployment files ------------------------------------------------------------------


def test_dockerfile_verifies_models_runs_gunicorn_as_pid_1_and_has_a_healthcheck():
    text = (ROOT / "Dockerfile").read_text()
    assert "RUN python scripts/download_models.py --verify-only" in text
    assert 'CMD ["gunicorn", "--config", "gunicorn.conf.py", "run:app"]' in text
    assert re.search(r"^HEALTHCHECK .*\n\s+CMD .*/api/health/ready", text, re.M)
    assert "COPY --from=frontend /frontend/dist ./frontend/dist" in text
    assert "chown -R appuser:appuser /app" not in text  # Code is not writable by the app user.
    assert "chown -R appuser:appuser data" in text


def test_dockerignore_keeps_local_environments_and_keys_out_of_the_image():
    lines = set((ROOT / ".dockerignore").read_text().split())
    for entry in (".venv/", ".env", "data/.encryption_key*", "data/*.db", ".claude/", "coverage.json"):
        assert entry in lines, entry


def test_gunicorn_config_is_single_worker_with_a_graceful_stop(monkeypatch):
    monkeypatch.setenv("PORT", "6123")
    conf = runpy.run_path(str(ROOT / "gunicorn.conf.py"))
    assert conf["bind"] == "0.0.0.0:6123"
    assert conf["workers"] == 1
    assert 0 < conf["graceful_timeout"] < 30
    assert conf["control_socket_disable"] is True  # /app is read-only in the image.


def test_worker_exit_stops_the_scheduler_of_the_loaded_app_only():
    from types import SimpleNamespace

    from app.services.scheduler_service import EXTENSION_KEY

    conf = runpy.run_path(str(ROOT / "gunicorn.conf.py"))
    stopped = []
    scheduler = SimpleNamespace(stop=lambda timeout: stopped.append(timeout))
    server = SimpleNamespace(log=logging.getLogger("test"))
    app = SimpleNamespace(extensions={EXTENSION_KEY: scheduler})
    conf["worker_exit"](server, SimpleNamespace(wsgi=app))
    assert stopped == [5.0]
    # A worker that failed to boot has no app; the hook must not load one.
    conf["worker_exit"](server, SimpleNamespace())
    assert stopped == [5.0]


def test_render_blueprint_uses_the_docker_image_and_the_readiness_probe():
    text = (ROOT / "render.yaml").read_text()
    assert re.search(r"^\s+runtime: docker$", text, re.M)
    assert "env: python" not in text and "buildCommand" not in text
    assert re.search(r"^\s+healthCheckPath: /api/health/ready$", text, re.M)
    # The owner keeps the free plan (#188), so the app is told its storage is ephemeral.
    assert re.search(r"^\s+plan: free$", text, re.M)
    assert re.search(r'- key: PERSISTENT_STORAGE\s+value: "false"', text)


def test_procfile_uses_the_gunicorn_config():
    assert "gunicorn --config gunicorn.conf.py run:app" in (ROOT / "Procfile").read_text()
