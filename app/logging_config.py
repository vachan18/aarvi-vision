"""Structured JSON Logging & Observability ([D9] Issue #50).

Provides structured JSON log formatting, request correlation ID tracing,
sensitive biometric data redaction, and configurable log levels.

Every record is written exactly once, to stdout, by a single handler on the
``app`` logger ([I7] Issue #90). Flask's own text handler is removed.
"""
import hashlib
import hmac
import json
import logging
import re
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from flask import Flask, current_app, g, has_request_context, request
from flask.logging import default_handler

# Pattern to detect raw base64 data URLs or long base64 strings
BASE64_DATA_PATTERN = re.compile(r"data:image\/[a-zA-Z]+;base64,[A-Za-z0-9+/=]{30,}")
# Pattern to detect float array embeddings like [-0.1234, 0.5678, ...]
VECTOR_PATTERN = re.compile(r"\[\s*(-?\d+\.\d+[\s,]*){5,}\]")

LOG_FORMATS = ("json", "text")


class BiometricRedactionFilter(logging.Filter):
    """Redacts raw face embedding vectors and base64 facial image data from logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            msg = record.msg
            # Redact base64 image data
            if "data:image" in msg or "base64" in msg:
                msg = BASE64_DATA_PATTERN.sub("[REDACTED_IMAGE_DATA]", msg)
            # Redact numeric embedding vectors
            if "[" in msg and "]" in msg:
                msg = VECTOR_PATTERN.sub("[REDACTED_BIOMETRIC_VECTOR]", msg)
            record.msg = msg

        # Also redact if message is formatted with args
        if record.args:
            redacted_args = []
            for arg in record.args if isinstance(record.args, tuple) else (record.args,):
                if isinstance(arg, str):
                    if "data:image" in arg:
                        arg = BASE64_DATA_PATTERN.sub("[REDACTED_IMAGE_DATA]", arg)
                    if "[" in arg and "]" in arg:
                        arg = VECTOR_PATTERN.sub("[REDACTED_BIOMETRIC_VECTOR]", arg)
                redacted_args.append(arg)
            record.args = tuple(redacted_args) if isinstance(record.args, tuple) else redacted_args[0]

        return True


# Config keys whose values must never reach a log line ([H6] #80).
SECRET_CONFIG_KEYS = (
    "API_KEY",
    "ADMIN_PASSCODE",
    "SECRET_KEY",
    "ENCRYPTION_KEY",
    "ENCRYPTION_KEY_PREVIOUS",
)
# Shorter values are not masked as literals: they would mangle ordinary text.
_MIN_LITERAL_SECRET_LENGTH = 6
REDACTED = "[REDACTED]"
# "Authorization: Bearer x", "X-API-Key=x", "'x-admin-token': 'x'" (header dumps, reprs).
_SECRET_HEADER_PATTERN = re.compile(
    r"(?i)\b(authorization|x-api-key|x-admin-token|cookie)(['\"]?\s*[:=]\s*['\"]?)"
    r"(?:bearer\s+|basic\s+)?[^\s'\",;}]+"
)
# "?api_key=x&..." in request lines, URLs and form bodies.
_SECRET_PARAM_PATTERN = re.compile(
    r"(?i)\b(api[_-]?key|token|passcode|password|pin|aarvi_session|admin_session)=[^&\s'\";]+"
)


class SecretRedactionFilter(logging.Filter):
    """Masks credentials in log records ([H6] #80).

    Replaces credential headers and query/form parameters by pattern, and any
    configured secret value (API key, passcode, signing and photo keys) by
    literal match. The message is formatted first, so secrets passed as
    ``%s`` arguments are caught too.
    """

    def __init__(self, app: Flask) -> None:
        super().__init__()
        self._app = app
        # Captured now: the plaintext development passcode is replaced by its
        # hash during startup ([H6] #80), but must still be masked.
        self._initial_secrets = self._configured_secrets()

    def _configured_secrets(self) -> set:
        values = set()
        for key in SECRET_CONFIG_KEYS:
            value = self._app.config.get(key)
            if isinstance(value, str) and len(value.strip()) >= _MIN_LITERAL_SECRET_LENGTH:
                values.add(value.strip())
        return values

    def redact(self, text: str) -> str:
        text = _SECRET_HEADER_PATTERN.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)
        text = _SECRET_PARAM_PATTERN.sub(lambda m: f"{m.group(1)}={REDACTED}", text)
        # Longest first, so a secret containing another is masked whole.
        for secret in sorted(self._initial_secrets | self._configured_secrets(), key=len, reverse=True):
            if secret in text:
                text = text.replace(secret, REDACTED)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # malformed %-args: leave the record to logging's own handling
            return True
        redacted = self.redact(message)
        if redacted != message or record.args:
            record.msg = redacted
            record.args = None
        return True


def _install_werkzeug_filter(secret_filter: SecretRedactionFilter) -> None:
    """The dev server's access line carries the query string; mask it there too."""
    werkzeug_logger = logging.getLogger("werkzeug")
    for existing in list(werkzeug_logger.filters):
        if isinstance(existing, SecretRedactionFilter):
            werkzeug_logger.removeFilter(existing)
    werkzeug_logger.addFilter(secret_filter)


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _correlation_id(record: logging.LogRecord) -> Optional[str]:
    """A correlation id attached as a log extra, else the current request's."""
    explicit = getattr(record, "correlation_id", None)
    if explicit:
        return explicit
    if has_request_context():
        return getattr(g, "correlation_id", None)
    return None


LOG_CLIENT_IP_MODES = ("hashed", "raw", "off")
_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


def pseudonymize_ip(ip: Optional[str], secret: Optional[str]) -> str:
    """A keyed, truncated hash: stable per client, not reversible without SECRET_KEY."""
    key = str(secret or "").encode("utf-8")
    return hmac.new(key, str(ip or "").encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def _client_address_fields() -> Dict[str, str]:
    mode = str(current_app.config.get("LOG_CLIENT_IP") or "hashed").strip().lower()
    if mode == "off":
        return {}
    if mode == "raw":
        return {"remote_addr": request.remote_addr or ""}
    return {"client_ip_hash": pseudonymize_ip(request.remote_addr, current_app.config.get("SECRET_KEY"))}


class JSONLogFormatter(logging.Formatter):
    """Outputs log records as single-line structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": _timestamp(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        correlation_id = _correlation_id(record)
        if correlation_id:
            payload["correlation_id"] = correlation_id

        # Include request info if running in a Flask request context
        if has_request_context():
            payload["method"] = request.method
            payload["path"] = request.path
            payload.update(_client_address_fields())

        # Pull any explicitly attached extras
        for extra_key in ("status_code", "duration_ms", "face_count", "client_ip", "event_type", "audit"):
            if hasattr(record, extra_key):
                payload[extra_key] = getattr(record, extra_key)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


class TextLogFormatter(logging.Formatter):
    """One human-readable line per record, for local development (LOG_FORMAT=text)."""

    def format(self, record: logging.LogRecord) -> str:
        line = f"{_timestamp()} {record.levelname} {record.name}"
        correlation_id = _correlation_id(record)
        if correlation_id:
            line += f" [corr={correlation_id}]"
        line += f" {record.getMessage()}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def _resolve_log_format(app: Flask) -> str:
    log_format = str(app.config.get("LOG_FORMAT") or "json").strip().lower()
    if log_format not in LOG_FORMATS:
        raise ValueError(
            f"LOG_FORMAT={log_format!r} is not supported. Use one of: {', '.join(LOG_FORMATS)}."
        )
    return log_format


def _check_client_ip_mode(app: Flask) -> None:
    mode = str(app.config.get("LOG_CLIENT_IP") or "hashed").strip().lower()
    if mode not in LOG_CLIENT_IP_MODES:
        raise ValueError(
            f"LOG_CLIENT_IP={mode!r} is not supported. Use one of: {', '.join(LOG_CLIENT_IP_MODES)}."
        )


def setup_structured_logging(app: Flask) -> None:
    """Configure application logging handlers, level, and request middleware."""
    log_format = _resolve_log_format(app)
    _check_client_ip_mode(app)
    log_level_name = str(app.config.get("LOG_LEVEL") or "INFO").strip().upper()
    log_level = getattr(logging, log_level_name, None)
    if not isinstance(log_level, int):
        log_level = logging.INFO

    logger = app.logger
    # Flask's text handler (stderr) plus ours printed every record twice ([I7] #90).
    logger.removeHandler(default_handler)
    # Replace the handler from an earlier create_app() so its stream, level and
    # format always match the current config, and handlers never pile up.
    for existing in list(logger.handlers):
        if getattr(existing, "_aarvi_structured", False):
            logger.removeHandler(existing)

    handler = logging.StreamHandler(sys.stdout)
    handler._aarvi_structured = True
    handler.setLevel(log_level)
    handler.setFormatter(JSONLogFormatter() if log_format == "json" else TextLogFormatter())
    handler.addFilter(BiometricRedactionFilter())
    secret_filter = SecretRedactionFilter(app)
    handler.addFilter(secret_filter)
    _install_werkzeug_filter(secret_filter)
    logger.addHandler(handler)
    logger.setLevel(log_level)
    # propagate stays True: the root logger has no handlers in our deployments,
    # so this adds no second line, and records stay visible to pytest's caplog
    # and to any root handler an operator configures.

    @app.before_request
    def attach_correlation_id() -> None:
        import secrets
        supplied = request.headers.get("X-Correlation-ID") or request.headers.get("X-Request-ID") or ""
        # A client-chosen id is echoed back and logged: accept only a short, plain token.
        corr_id = supplied if _CORRELATION_ID_RE.match(supplied) else secrets.token_hex(8)
        g.correlation_id = corr_id
        g.request_start_time = time.perf_counter()

    @app.after_request
    def record_request_telemetry(response):
        if hasattr(g, "correlation_id"):
            response.headers["X-Correlation-ID"] = g.correlation_id

        if hasattr(g, "request_start_time") and not request.path.startswith("/static/"):
            duration_ms = round((time.perf_counter() - g.request_start_time) * 1000, 2)
            # Log structured access event
            app.logger.info(
                "%s %s %d - %.2fms",
                request.method,
                request.path,
                response.status_code,
                duration_ms,
                extra={
                    "correlation_id": g.correlation_id,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "path": request.path,
                    "method": request.method,
                },
            )
        return response
