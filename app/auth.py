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

from .startup_checks import is_password_hash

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

    if is_password_hash(expected):
        # Hashed passcode (required in production, [H4] #78): verify against the
        # hash only, so the hash string itself never works as a passcode.
        try:
            valid = check_password_hash(expected, passcode)
        except Exception:
            valid = False
    else:
        # Plaintext passcode (development only).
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

    wrapper.__admin_required__ = True
    return wrapper


def admin_exempt(fn):
    """Mark a state-changing /api route as intentionally open (no admin check).

    Has no runtime effect; it records the decision so the route-inventory
    policy test ([H2] Issue #76) can tell "exempt on purpose" from "forgotten".
    """
    fn.__admin_exempt__ = True
    return fn


# ---- Admin route policy ([H2] Issue #76) --------------------------------------
# Every /api route accepting a method outside SAFE_METHODS must carry
# @admin_required, unless its endpoint is listed in ADMIN_EXEMPT_ENDPOINTS
# (and decorated @admin_exempt). Bulk-export GET endpoints listed in
# ADMIN_GUARDED_GET_ENDPOINTS must also carry @admin_required.
# Enforced by tests/test_admin_route_policy.py.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

ADMIN_EXEMPT_ENDPOINTS = frozenset(
    {
        "api.admin_login",
        "api.admin_logout",
        "api.recognize",
    }
)

ADMIN_GUARDED_GET_ENDPOINTS = frozenset(
    {
        "api.export_database",
        "api.export_history_csv",
        "api.analytics_presence_export",
        "api.run_performance_benchmark",
    }
)


def find_admin_policy_violations(app: Flask) -> list:
    """Return (rule, methods) pairs for /api routes that break the admin policy."""
    violations = []
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue
        view = app.view_functions.get(rule.endpoint)
        if view is None:
            continue
        unsafe = sorted((rule.methods or set()) - SAFE_METHODS)
        needs_guard = bool(unsafe) or rule.endpoint in ADMIN_GUARDED_GET_ENDPOINTS
        if not needs_guard:
            continue
        guarded = getattr(view, "__admin_required__", False)
        exempt = (
            getattr(view, "__admin_exempt__", False)
            and rule.endpoint in ADMIN_EXEMPT_ENDPOINTS
        )
        if not (guarded or exempt):
            violations.append((rule.rule, sorted(rule.methods or set())))
    return violations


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
