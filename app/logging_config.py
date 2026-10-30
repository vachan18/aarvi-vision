"""Structured JSON Logging & Observability ([D9] Issue #50).

Provides structured JSON log formatting, request correlation ID tracing,
sensitive biometric data redaction, and configurable log levels.
"""
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from flask import Flask, g, has_request_context, request

# Pattern to detect raw base64 data URLs or long base64 strings
BASE64_DATA_PATTERN = re.compile(r"data:image\/[a-zA-Z]+;base64,[A-Za-z0-9+/=]{30,}")
# Pattern to detect float array embeddings like [-0.1234, 0.5678, ...]
VECTOR_PATTERN = re.compile(r"\[\s*(-?\d+\.\d+[\s,]*){5,}\]")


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


class JSONLogFormatter(logging.Formatter):
    """Outputs log records as single-line structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Include correlation ID and request info if running in a Flask request context
        if has_request_context():
            correlation_id = getattr(g, "correlation_id", None) or request.headers.get("X-Correlation-ID")
            if correlation_id:
                payload["correlation_id"] = correlation_id
            payload["method"] = request.method
            payload["path"] = request.path
            payload["remote_addr"] = request.remote_addr

        # Pull any explicitly attached extras
        for extra_key in ("correlation_id", "status_code", "duration_ms", "face_count", "client_ip", "event_type"):
            if hasattr(record, extra_key):
                payload[extra_key] = getattr(record, extra_key)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


def setup_structured_logging(app: Flask) -> None:
    """Configure application logging handlers, level, and request middleware."""
    log_level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    log_level = getattr(logging, log_level_name, logging.INFO)

    # Configure root app logger
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(log_level)
    handler.setFormatter(JSONLogFormatter())
    handler.addFilter(BiometricRedactionFilter())

    app.logger.setLevel(log_level)
    # Avoid duplicate handlers on re-creation
    if not any(isinstance(h.formatter, JSONLogFormatter) for h in app.logger.handlers):
        app.logger.addHandler(handler)

    @app.before_request
    def attach_correlation_id() -> None:
        import secrets
        corr_id = (
            request.headers.get("X-Correlation-ID")
            or request.headers.get("X-Request-ID")
            or secrets.token_hex(8)
        )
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

