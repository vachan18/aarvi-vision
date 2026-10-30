"""API Key & Session-Based Access Control ([D7] Issue #48, [E5] Issue #57).

Provides optional API key verification for remote endpoints, plus
session-based admin passcode authentication for destructive operations
while maintaining frictionless local plug-and-play access by default.
"""
import functools
import hmac
import secrets
import time
from typing import Dict, Optional

from flask import Flask, current_app, jsonify, request

# In-memory store: token -> expiration timestamp
_active_admin_sessions: Dict[str, float] = {}


def is_authenticated() -> bool:
    """Check if the current request is authenticated against Config.API_KEY."""
    expected_key = current_app.config.get("API_KEY")
    # Open mode: if no API key is set, all requests are permitted
    if not expected_key:
        return True

    # 1. Check X-API-Key header
    provided_key = request.headers.get("X-API-Key")

    # 2. Check Authorization: Bearer <token>
    if not provided_key:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            provided_key = auth_header[7:].strip()

    # 3. Check query param ?api_key= (useful for SSE EventSource / media streams)
    if not provided_key:
        provided_key = request.args.get("api_key")

    # 4. Check cookie (useful for browser sessions)
    if not provided_key:
        provided_key = request.cookies.get("api_key")

    if not provided_key:
        return False

    return hmac.compare_digest(provided_key, expected_key)


def create_admin_session(passcode: str, ttl_seconds: float = 86400.0) -> Optional[str]:
    """Validate admin passcode and issue a secure session token ([E5] Issue #57)."""
    expected = current_app.config.get("ADMIN_PASSCODE")
    if not expected:
        return None

    from werkzeug.security import check_password_hash

    valid = False
    try:
        valid = check_password_hash(expected, passcode)
    except Exception:
        valid = False
    if not valid:
        try:
            valid = hmac.compare_digest(str(passcode), str(expected))
        except Exception:
            valid = False

    if not valid:
        return None

    token = secrets.token_hex(32)
    _active_admin_sessions[token] = time.time() + ttl_seconds
    return token


def revoke_admin_session(token: str) -> None:
    """Revoke an active admin session token."""
    _active_admin_sessions.pop(token, None)


def is_admin_authenticated() -> bool:
    """Check if caller holds an active admin session or if admin mode is open."""
    expected = current_app.config.get("ADMIN_PASSCODE")
    if not expected:
        # Open mode: no admin protection configured
        return True

    token = (
        request.cookies.get("admin_session")
        or request.headers.get("X-Admin-Token")
    )
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()

    if not token or token not in _active_admin_sessions:
        return False

    exp = _active_admin_sessions[token]
    if time.time() > exp:
        _active_admin_sessions.pop(token, None)
        return False

    return True


def admin_required(fn):
    """Decorator guarding write/destructive operations behind admin authentication."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_admin_authenticated():
            return (
                jsonify(
                    {
                        "status": "error",
                        "error": {
                            "code": 403,
                            "message": "Admin authorization required for this action. Please log in with the admin passcode.",
                        },
                    }
                ),
                403,
            )
        return fn(*args, **kwargs)

    return wrapper


def register_api_auth(app: Flask) -> None:
    """Register before_request hook to enforce API key when configured."""

    @app.before_request
    def check_api_authentication():
        # Only enforce on /api/ endpoints (exclude static assets and web UI pages)
        if not request.path.startswith("/api/"):
            return None

        # Exclude preflight OPTIONS requests for CORS
        if request.method == "OPTIONS":
            return None

        # Exclude public status, health, and login endpoints
        if request.path in (
            "/api/auth/verify",
            "/api/auth/login",
            "/api/auth/status",
            "/api/health",
        ):
            return None

        if not is_authenticated():
            return (
                jsonify(
                    {
                        "status": "error",
                        "error": {
                            "code": 401,
                            "message": "Unauthorized. A valid API key is required to access this endpoint.",
                        },
                    }
                ),
                401,
            )
        return None
