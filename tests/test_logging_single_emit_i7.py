"""[I7] Issue #90: every log record is written exactly once.

Flask's default text handler used to stay on the ``app`` logger next to the
JSON handler, so each record appeared twice (text on stderr, JSON on stdout).
"""
import io
import json
import logging

import pytest
from flask.logging import default_handler

from app import create_app
from app.config import TestingConfig

IMAGE_DATA = "data:image/png;base64," + "A" * 64


@pytest.fixture(autouse=True)
def flask_default_handler_installed():
    """Recreate the production logger state.

    Flask attaches ``default_handler`` to the ``app`` logger only when no handler
    up the hierarchy handles the level. Under gunicorn the root logger has none,
    so Flask adds it; under pytest the log-capture handler on root stops it. Add
    it here so these tests see what production sees.
    """
    app_logger = logging.getLogger("app")
    app_logger.addHandler(default_handler)
    yield
    app_logger.removeHandler(default_handler)


def build_app(tmp_path, **overrides):
    class IsolatedConfig(TestingConfig):
        DATA_DIR = str(tmp_path / "data")
        DATABASE_PATH = str(tmp_path / "data" / "test.db")
        UPLOAD_DIR = str(tmp_path / "data" / "faces")
        RETENTION_SCHEDULER_ENABLED = False

    for key, value in overrides.items():
        setattr(IsolatedConfig, key, value)
    return create_app(IsolatedConfig)


def _lines(text):
    return [line for line in text.splitlines() if line.strip()]


def _json_lines(text):
    parsed = []
    for line in _lines(text):
        try:
            parsed.append(json.loads(line))
        except ValueError:
            pass
    return parsed


def _request_root(app, capsys):
    capsys.readouterr()  # drop startup output
    # Inside a request Flask's default handler writes to environ["wsgi.errors"],
    # which the test client binds to the real stderr unless given a stream.
    wsgi_errors = io.StringIO()
    response = app.test_client().get(
        "/", headers={"X-Correlation-ID": "corr-i7"}, errors_stream=wsgi_errors
    )
    assert response.headers["X-Correlation-ID"] == "corr-i7"
    assert wsgi_errors.getvalue() == ""
    return capsys.readouterr()


def test_json_mode_writes_one_access_line_per_request(tmp_path, capsys):
    app = build_app(tmp_path, LOG_FORMAT="json")
    captured = _request_root(app, capsys)

    access = [r for r in _json_lines(captured.out) if r.get("path") == "/" and "status_code" in r]
    assert len(access) == 1
    assert access[0]["correlation_id"] == "corr-i7"
    assert access[0]["message"].startswith("GET / ")
    # Every stdout line is JSON, and Flask's text handler wrote nothing.
    assert len(_json_lines(captured.out)) == len(_lines(captured.out))
    assert "INFO in " not in captured.err
    assert "GET / " not in captured.err


def test_text_mode_writes_one_readable_line_per_request(tmp_path, capsys):
    app = build_app(tmp_path, LOG_FORMAT="text")
    captured = _request_root(app, capsys)

    access = [line for line in _lines(captured.out) if " GET / " in line]
    assert len(access) == 1
    assert "[corr=corr-i7]" in access[0]
    assert " INFO app " in access[0]
    assert _json_lines(captured.out) == []
    assert "GET / " not in captured.err


@pytest.mark.parametrize("log_format", ["json", "text"])
def test_child_logger_record_is_written_once(tmp_path, capsys, log_format):
    build_app(tmp_path, LOG_FORMAT=log_format)
    capsys.readouterr()

    logging.getLogger("app.services.i7_probe").warning("i7 probe %s", "marker")
    captured = capsys.readouterr()

    assert sum("i7 probe marker" in line for line in _lines(captured.out)) == 1
    assert "i7 probe marker" not in captured.err


@pytest.mark.parametrize("log_format", ["json", "text"])
def test_biometric_redaction_applies_in_both_formats(tmp_path, capsys, log_format):
    build_app(tmp_path, LOG_FORMAT=log_format)
    capsys.readouterr()

    logging.getLogger("app.services.i7_probe").warning("upload %s", IMAGE_DATA)
    out = capsys.readouterr().out

    assert "[REDACTED_IMAGE_DATA]" in out
    assert IMAGE_DATA not in out


def test_repeated_create_app_keeps_a_single_handler(tmp_path):
    build_app(tmp_path / "one", LOG_FORMAT="json")
    app = build_app(tmp_path / "two", LOG_FORMAT="text")

    ours = [h for h in app.logger.handlers if getattr(h, "_aarvi_structured", False)]
    assert len(ours) == 1
    assert default_handler not in app.logger.handlers
    assert app.logger.handlers == ours
    # Propagation stays on, and nothing on the root logger prints a second copy.
    assert app.logger.propagate is True
    printing_root_handlers = [
        h for h in logging.getLogger().handlers
        if type(h) is logging.StreamHandler
    ]
    assert printing_root_handlers == []


def test_log_level_comes_from_config(tmp_path, capsys):
    build_app(tmp_path, LOG_LEVEL="WARNING")
    capsys.readouterr()

    probe = logging.getLogger("app.services.i7_probe")
    probe.info("i7 info hidden")
    probe.warning("i7 warning shown")
    out = capsys.readouterr().out

    assert "i7 info hidden" not in out
    assert "i7 warning shown" in out


def test_unknown_log_format_stops_the_app(tmp_path):
    with pytest.raises(ValueError, match="LOG_FORMAT"):
        build_app(tmp_path, LOG_FORMAT="xml")
