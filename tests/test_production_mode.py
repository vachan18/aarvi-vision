"""[H4] Issue #78: secure-by-default production mode."""
import logging
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.config import TestingConfig, _resolve_app_env, is_loopback_host
from app.startup_checks import InsecureConfigError, is_password_hash

ROOT = Path(__file__).resolve().parent.parent
PASSCODE = "correct horse battery staple"


def make_config(tmp_path, **overrides):
    attrs = {
        "DATA_DIR": str(tmp_path / "data"),
        "DATABASE_PATH": str(tmp_path / "data" / "test.db"),
        "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
    }
    attrs.update(overrides)
    return type("Cfg", (TestingConfig,), attrs)


def prod_config(tmp_path, **overrides):
    """A complete, valid production configuration; override fields to break it."""
    attrs = {
        "APP_ENV": "production",
        "APP_ENV_SOURCE": "explicit",
        "HOST": "0.0.0.0",
        "SECRET_KEY": secrets.token_hex(32),
        "ENCRYPTION_KEY": secrets.token_urlsafe(32),
        "ADMIN_PASSCODE": generate_password_hash(PASSCODE),
    }
    attrs.update(overrides)
    return make_config(tmp_path, **attrs)


# ---- APP_ENV resolution ----------------------------------------------------

@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.5", "::1", "[::1]", "localhost", "LOCALHOST"])
def test_loopback_hosts(host):
    assert is_loopback_host(host) is True


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "", "10.0.0.1", "192.168.1.20", "example.com", "garbage"])
def test_non_loopback_hosts_count_as_public(host):
    assert is_loopback_host(host) is False


@pytest.mark.parametrize(
    "raw, host, expected",
    [
        ("", "127.0.0.1", "development"),
        ("", "0.0.0.0", "production"),
        ("  ", "", "production"),
        ("production", "127.0.0.1", "production"),
        ("development", "0.0.0.0", "development"),
        (" Production ", "127.0.0.1", "production"),
        ("prod", "127.0.0.1", "prod"),  # kept as-is so startup rejects it
    ],
)
def test_app_env_resolution(raw, host, expected):
    assert _resolve_app_env(raw, host) == expected


def test_invalid_app_env_refuses_to_start(tmp_path):
    with pytest.raises(InsecureConfigError, match="APP_ENV='prod' is not valid"):
        create_app(make_config(tmp_path, APP_ENV="prod"))


# ---- Production refuses insecure configuration -----------------------------

def test_production_with_nothing_set_names_every_missing_secret(tmp_path):
    cfg = prod_config(
        tmp_path,
        APP_ENV_SOURCE="auto",
        SECRET_KEY=None,
        ENCRYPTION_KEY=None,
        ADMIN_PASSCODE=None,
    )
    with pytest.raises(InsecureConfigError) as exc:
        create_app(cfg)
    message = str(exc.value)
    for name in ("SECRET_KEY is not set", "ENCRYPTION_KEY is not set", "ADMIN_PASSCODE is not set"):
        assert name in message
    assert "HOST='0.0.0.0' is not a loopback address" in message
    # Refused before any data directory, database or key file is created.
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"SECRET_KEY": "short-secret"}, "SECRET_KEY is shorter than 32 characters"),
        ({"ENCRYPTION_KEY": "short-key"}, "ENCRYPTION_KEY is shorter than 32 characters"),
        ({"ADMIN_PASSCODE": "plaintext-passcode"}, "ADMIN_PASSCODE must be a Werkzeug password hash"),
        ({"DEBUG": True}, "FLASK_DEBUG is on"),
    ],
)
def test_each_insecure_setting_is_rejected_without_echoing_it(tmp_path, overrides, expected):
    with pytest.raises(InsecureConfigError) as exc:
        create_app(prod_config(tmp_path, **overrides))
    message = str(exc.value)
    assert expected in message
    assert message.count("\n  - ") == 1  # only the broken setting is listed
    for value in overrides.values():
        if isinstance(value, str):
            assert value not in message


def test_refusal_is_logged_as_critical(tmp_path, caplog):
    with caplog.at_level(logging.CRITICAL):
        with pytest.raises(InsecureConfigError):
            create_app(prod_config(tmp_path, ADMIN_PASSCODE=None))
    assert any(
        r.levelno == logging.CRITICAL and "ADMIN_PASSCODE is not set" in r.getMessage()
        for r in caplog.records
    )


def test_fully_configured_production_starts_without_open_mode_banner(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        app = create_app(prod_config(tmp_path, TESTING=False))
    assert app.config["APP_ENV"] == "production"
    assert "DEVELOPMENT MODE" not in caplog.text
    assert app.test_client().get("/api/health").status_code == 200


@pytest.mark.parametrize(
    "value, expected",
    [
        (generate_password_hash("x"), True),
        (generate_password_hash("x", method="pbkdf2:sha256"), True),
        ("plaintext", False),
        ("scrypt:32768:8:1$$", False),
        ("md5$salt$hash", False),
        (None, False),
    ],
)
def test_is_password_hash(value, expected):
    assert is_password_hash(value) is expected


# ---- Development keeps working, loudly -------------------------------------

def test_development_open_mode_logs_banner(tmp_path, caplog):
    cfg = make_config(tmp_path, TESTING=False, API_KEY=None, ADMIN_PASSCODE=None)
    with caplog.at_level(logging.WARNING):
        create_app(cfg)
    assert "DEVELOPMENT MODE" in caplog.text
    assert "ADMIN_PASSCODE is unset" in caplog.text
    assert "is not loopback" not in caplog.text


def test_development_on_public_host_warns_about_exposure(tmp_path, caplog):
    cfg = make_config(
        tmp_path, TESTING=False, HOST="0.0.0.0", API_KEY="k" * 40, ADMIN_PASSCODE="local-passcode"
    )
    with caplog.at_level(logging.WARNING):
        create_app(cfg)
    assert "HOST='0.0.0.0' is not loopback" in caplog.text


def test_testing_config_is_unaffected(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        app = create_app(make_config(tmp_path))
    assert app.config["APP_ENV"] == "development"
    assert "DEVELOPMENT MODE" not in caplog.text


# ---- Hashed passcode login ---------------------------------------------------

def test_hashed_passcode_logs_in_but_the_hash_itself_does_not(tmp_path):
    passcode_hash = generate_password_hash(PASSCODE)
    client = create_app(make_config(tmp_path, ADMIN_PASSCODE=passcode_hash)).test_client()
    assert client.post("/api/auth/login", json={"passcode": passcode_hash}).status_code == 401
    assert client.post("/api/auth/login", json={"passcode": PASSCODE}).status_code == 200


def test_plaintext_passcode_still_works_in_development(tmp_path):
    client = create_app(make_config(tmp_path, ADMIN_PASSCODE="local-passcode")).test_client()
    assert client.post("/api/auth/login", json={"passcode": "local-passcode"}).status_code == 200
    assert client.post("/api/auth/login", json={"passcode": "wrong"}).status_code == 401


# ---- Real process start (python run.py / gunicorn import run:app) -----------

def _start_env(tmp_path, **overrides):
    env = dict(os.environ)
    # Explicit empty values win over a developer's .env (load_dotenv never overrides).
    env.update(
        {
            "APP_ENV": "",
            "SECRET_KEY": "",
            "ENCRYPTION_KEY": "",
            "ADMIN_PASSCODE": "",
            "API_KEY": "",
            "ALLOWED_ORIGINS": "",
            "FLASK_DEBUG": "0",
            "LOG_LEVEL": "INFO",
            "DATA_DIR": str(tmp_path / "data"),
            "DATABASE_PATH": str(tmp_path / "data" / "app.db"),
            "UPLOAD_DIR": str(tmp_path / "data" / "faces"),
        }
    )
    env.update(overrides)
    return env


def _import_run(env):
    return subprocess.run(
        [sys.executable, "-c", "import run"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_public_host_without_secrets_exits_non_zero(tmp_path):
    result = _import_run(_start_env(tmp_path, HOST="0.0.0.0"))
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "InsecureConfigError" in result.stderr
    for name in ("SECRET_KEY", "ENCRYPTION_KEY", "ADMIN_PASSCODE"):
        assert f"{name} is not set" in output
    assert not (tmp_path / "data").exists()


def test_loopback_host_without_secrets_starts_with_warning(tmp_path):
    result = _import_run(_start_env(tmp_path, HOST="127.0.0.1"))
    assert result.returncode == 0, result.stderr
    assert "DEVELOPMENT MODE" in result.stdout + result.stderr


# ---- Deployment manifests ----------------------------------------------------

def test_dockerfile_runs_in_production_mode():
    assert re.search(r"^ENV APP_ENV=production$", (ROOT / "Dockerfile").read_text(), re.M)


def test_procfile_runs_in_production_mode():
    assert "APP_ENV=production gunicorn" in (ROOT / "Procfile").read_text()


def test_render_blueprint_runs_in_production_mode_and_asks_for_secrets():
    text = (ROOT / "render.yaml").read_text()
    assert re.search(r"- key: APP_ENV\s+value: production", text)
    for name in ("SECRET_KEY", "ENCRYPTION_KEY", "ADMIN_PASSCODE"):
        assert re.search(rf"- key: {name}\s+sync: false", text), name


def test_render_blueprint_keeps_data_on_a_persistent_disk():
    """Render's filesystem is wiped on deploy and restart; data must live on the disk (#185)."""
    text = (ROOT / "render.yaml").read_text()
    disk = re.search(r"^    disk:\n((?:      .*\n)+)", text, re.MULTILINE)
    assert disk, "render.yaml must attach a persistent disk"
    mount = re.search(r"mountPath: (\S+)", disk.group(1))
    assert mount and mount.group(1).startswith("/")
    assert re.search(r"sizeGB: [1-9]", disk.group(1))
    data_dir = re.search(r"- key: DATA_DIR\s+value: (\S+)", text)
    assert data_dir and data_dir.group(1) == mount.group(1), "DATA_DIR must point at the disk mount path"
    # Persistent disks are not available on Render's free plan.
    plan = re.search(r"^    plan: (\S+)", text, re.MULTILINE)
    assert plan and plan.group(1) != "free"
