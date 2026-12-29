"""API key and admin session access control ([D7] #48, [E5] #57, [H6] #80).

Two credentials, both optional (open mode when unset):

* ``API_KEY`` guards every ``/api`` route. Scripts send it as ``X-API-Key`` or
  ``Authorization: Bearer``. Browsers sign in once, with the admin passcode
  (``POST /api/auth/login`` grants API access too, #236) or with
  ``POST /api/auth/key``, and then rely on the session cookie (``EventSource``
  sends it too). It is
  never read from a query string or a script-readable cookie.
* ``ADMIN_PASSCODE`` (a Werkzeug hash) guards writes and bulk exports. Browsers
  sign in with ``POST /api/auth/login``. Scripts can use the cookie jar, or an
  ``X-Admin-Token`` when ``ADMIN_TOKEN_HEADER_ENABLED`` is on.

Sessions live in Flask's signed, HttpOnly cookie, so they survive restarts and
work across workers. Each grant records its scope's ``auth_state`` epoch (in the
database) and a fingerprint of the secret it was issued for. Logging out bumps
the epoch and changing the secret changes the fingerprint; either one revokes
every outstanding session for that scope.
"""
import functools
import hashlib
import hmac
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from flask import Flask, current_app, has_request_context, jsonify, request, session
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from .startup_checks import is_password_hash

ADMIN_SCOPE = "admin"
API_SCOPE = "api"
AUTH_SCOPES = (ADMIN_SCOPE, API_SCOPE)

SESSION_COOKIE_NAME = "aarvi_session"
# Cookie used by the pre-#80 in-memory sessions; cleared on logout.
LEGACY_ADMIN_COOKIE = "admin_session"

_SESSION_KEY = "auth"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Admin audit trail ([N1] #116): one structured "admin_action" record per sign-in,
# sign-out, state change and bulk export. IDs and outcomes only, never names,
# passcodes or face data. Records go to stdout with the other logs.
audit_logger = logging.getLogger("app.audit")
_TOKEN_SALT = "aarvi-admin-token"
MIN_SESSION_TTL_SECONDS = 60


def _now() -> float:
    return time.time()


def _fingerprint(app: Flask, value: Optional[str]) -> Optional[str]:
    """Keyed digest of a secret: identifies which secret a grant was issued for."""
    if not value:
        return None
    key = str(app.config["SECRET_KEY"]).encode()
    return hmac.new(key, f"aarvi-auth:{value}".encode(), hashlib.sha256).hexdigest()[:32]


def configure_auth(app: Flask) -> None:
    """Session cookie flags, secret fingerprints and the hashed admin passcode.

    Runs after ``enforce_startup_policy`` (which guarantees SECRET_KEY and
    rejects a plaintext passcode in production).
    """
    config = app.config
    admin_ttl = max(MIN_SESSION_TTL_SECONDS, int(config.get("ADMIN_SESSION_TTL_SECONDS") or 86400))
    api_ttl = max(MIN_SESSION_TTL_SECONDS, int(config.get("API_SESSION_TTL_SECONDS") or 30 * 86400))
    config["ADMIN_SESSION_TTL_SECONDS"] = admin_ttl
    config["API_SESSION_TTL_SECONDS"] = api_ttl
    # The cookie must outlive the longest grant; each grant carries its own expiry.
    config["PERMANENT_SESSION_LIFETIME"] = timedelta(seconds=max(admin_ttl, api_ttl))
    config["SESSION_COOKIE_NAME"] = SESSION_COOKIE_NAME
    config["SESSION_COOKIE_HTTPONLY"] = True
    config["SESSION_COOKIE_SAMESITE"] = "Lax"
    secure = config.get("SESSION_COOKIE_SECURE")
    if secure is None:
        secure = str(config.get("APP_ENV") or "").strip().lower() == "production"
    config["SESSION_COOKIE_SECURE"] = bool(secure)

    passcode = config.get("ADMIN_PASSCODE")
    # Fingerprint the configured value (before any hashing below), so restarts
    # and other workers agree and only a real passcode change revokes sessions.
    config["ADMIN_PASSCODE_FINGERPRINT"] = _fingerprint(app, passcode)
    config["API_KEY_FINGERPRINT"] = _fingerprint(app, config.get("API_KEY"))
    if passcode and not is_password_hash(passcode):
        # Development only (production refuses plaintext at startup): keep just
        # a hash in memory so there is a single, hash-based check.
        config["ADMIN_PASSCODE"] = generate_password_hash(passcode)
        if not config.get("TESTING"):
            app.logger.warning(
                "ADMIN_PASSCODE is plaintext. It was hashed in memory for this run; "
                "store a hash instead (flask --app run hash-passcode)."
            )


# ---- Session epochs (auth_state table, migration 8) --------------------------

def get_auth_epoch(conn, scope: str) -> int:
    row = conn.execute("SELECT epoch FROM auth_state WHERE scope = ?", (scope,)).fetchone()
    return int(row[0]) if row else 0


def bump_auth_epoch(conn, scope: str) -> int:
    """Revoke every session and token of ``scope``. Returns the new epoch."""
    conn.execute(
        """
        INSERT INTO auth_state (scope, epoch, updated_at) VALUES (?, 1, ?)
        ON CONFLICT(scope) DO UPDATE SET epoch = epoch + 1, updated_at = excluded.updated_at
        """,
        (scope, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    return get_auth_epoch(conn, scope)


def _current_epoch(scope: str) -> int:
    from .db import get_db

    return get_auth_epoch(get_db(), scope)


def _scope_fingerprint(scope: str) -> Optional[str]:
    key = "ADMIN_PASSCODE_FINGERPRINT" if scope == ADMIN_SCOPE else "API_KEY_FINGERPRINT"
    return current_app.config.get(key)


def _grant_is_valid(scope: str, grant) -> bool:
    if not isinstance(grant, dict):
        return False
    expected_fp = _scope_fingerprint(scope)
    if not expected_fp or not hmac.compare_digest(str(grant.get("fp", "")), expected_fp):
        return False
    exp = grant.get("exp")
    if not isinstance(exp, (int, float)) or _now() >= exp:
        return False
    return grant.get("epoch") == _current_epoch(scope)


# ---- Session grants ----------------------------------------------------------

def has_session(scope: str) -> bool:
    """True when the signed session cookie holds a live grant for ``scope``."""
    grants = session.get(_SESSION_KEY)
    return isinstance(grants, dict) and _grant_is_valid(scope, grants.get(scope))


def _session_ttl(scope: str) -> int:
    key = "ADMIN_SESSION_TTL_SECONDS" if scope == ADMIN_SCOPE else "API_SESSION_TTL_SECONDS"
    return int(current_app.config[key])


def start_session(scope: str) -> None:
    """Grant ``scope`` in the session cookie. Call only after verifying the secret."""
    grants = session.get(_SESSION_KEY)
    grants = dict(grants) if isinstance(grants, dict) else {}
    # A fresh session on every sign-in, so a planted cookie cannot be upgraded.
    session.clear()
    now = int(_now())
    grants[scope] = {
        "iat": now,
        "exp": now + _session_ttl(scope),
        "epoch": _current_epoch(scope),
        "fp": _scope_fingerprint(scope),
    }
    session[_SESSION_KEY] = {s: g for s, g in grants.items() if s == scope or _grant_is_valid(s, g)}
    session.permanent = True


def end_session(scope: str, revoke_everywhere: bool) -> None:
    """Drop ``scope`` from this session; with ``revoke_everywhere``, from all of them."""
    from .db import get_db

    if revoke_everywhere:
        bump_auth_epoch(get_db(), scope)
    grants = session.get(_SESSION_KEY)
    if isinstance(grants, dict) and scope in grants:
        grants = {s: g for s, g in grants.items() if s != scope}
        if grants:
            session[_SESSION_KEY] = grants
        else:
            session.pop(_SESSION_KEY, None)


# ---- Credentials -------------------------------------------------------------

def verify_admin_passcode(passcode: str) -> bool:
    """Check ``passcode`` against the configured hash (the hash itself never works)."""
    expected = current_app.config.get("ADMIN_PASSCODE")
    if not expected or not passcode:
        return False
    try:
        return check_password_hash(expected, str(passcode))
    except (TypeError, ValueError):
        return False


def _secrets_equal(provided: str, expected: str) -> bool:
    # Bytes, so a non-ASCII value is a mismatch rather than a TypeError.
    return hmac.compare_digest(str(provided).encode(), str(expected).encode())


def verify_api_key(provided: str) -> bool:
    expected = current_app.config.get("API_KEY")
    return bool(expected and provided) and _secrets_equal(provided, expected)


def _token_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=_TOKEN_SALT)


def admin_token_header_enabled() -> bool:
    return bool(current_app.config.get("ADMIN_TOKEN_HEADER_ENABLED"))


def issue_admin_token() -> str:
    """Signed admin token for non-browser clients, bound to the current epoch."""
    return _token_serializer().dumps(
        {"epoch": _current_epoch(ADMIN_SCOPE), "fp": _scope_fingerprint(ADMIN_SCOPE)}
    )


def _admin_token_is_valid(token: str) -> bool:
    try:
        data = _token_serializer().loads(
            token, max_age=int(current_app.config["ADMIN_SESSION_TTL_SECONDS"])
        )
    except BadSignature:  # includes SignatureExpired
        return False
    expected_fp = _scope_fingerprint(ADMIN_SCOPE)
    return (
        isinstance(data, dict)
        and bool(expected_fp)
        and hmac.compare_digest(str(data.get("fp", "")), expected_fp)
        and data.get("epoch") == _current_epoch(ADMIN_SCOPE)
    )


def has_admin_credential() -> bool:
    """A real admin session or token (never true merely because admin mode is open)."""
    if not current_app.config.get("ADMIN_PASSCODE"):
        return False
    if has_session(ADMIN_SCOPE):
        return True
    if admin_token_header_enabled():
        token = request.headers.get("X-Admin-Token")
        if token:
            return _admin_token_is_valid(token)
    return False


def _api_key_from_headers() -> Optional[str]:
    provided = request.headers.get("X-API-Key")
    if not provided:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            provided = auth_header[7:].strip()
    return provided or None


def has_api_session() -> bool:
    return has_session(API_SCOPE) or has_admin_credential()


def is_authenticated() -> bool:
    """Whether the request may use the API (always, when API_KEY is unset).

    Accepts the key in ``X-API-Key`` / ``Authorization: Bearer``, or a signed
    session granted by the key sign-in or by an admin sign-in. Never reads the
    key from the query string or a cookie value ([H6] #80).
    """
    if not current_app.config.get("API_KEY"):
        return True
    provided = _api_key_from_headers()
    if provided:
        return verify_api_key(provided)
    return has_api_session()


def is_admin_authenticated() -> bool:
    """Check if caller holds an active admin session or if admin mode is open."""
    if not current_app.config.get("ADMIN_PASSCODE"):
        return True  # Open mode: no admin protection configured
    return has_admin_credential()


def _admin_credential_kind() -> str:
    if not current_app.config.get("ADMIN_PASSCODE"):
        return "open_mode"
    return "session" if has_session(ADMIN_SCOPE) else "token"


def audit_event(action: str, outcome: str, **details) -> None:
    """Write one admin audit record. ``details`` must not hold names or secrets."""
    record = {"action": action, "outcome": outcome, **details}
    if has_request_context():
        record.setdefault("method", request.method)
        record.setdefault("path", request.path)
    audit_logger.info(
        "admin audit: %s %s",
        action,
        outcome,
        extra={"event_type": "admin_action", "audit": record},
    )


def _is_download(response) -> bool:
    return "attachment" in response.headers.get("Content-Disposition", "")


def admin_required(fn):
    """Decorator guarding write/destructive operations behind admin authentication.

    Every state change, and every bulk download, is written to the audit log
    with its outcome. Refused writes are audited too; refused reads are not,
    because kiosks poll some admin-only reads.
    """

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_admin_authenticated():
            if request.method in UNSAFE_METHODS:
                audit_event(request.endpoint or "unknown", "denied", target=dict(request.view_args or {}))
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
        response = current_app.make_response(fn(*args, **kwargs))
        if request.method in UNSAFE_METHODS or _is_download(response):
            audit_event(
                request.endpoint or "unknown",
                "success" if response.status_code < 400 else "failure",
                status_code=response.status_code,
                credential=_admin_credential_kind(),
                target=dict(request.view_args or {}),
            )
        return response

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
        "api.api_key_login",
        "api.api_key_logout",
        "api.liveness_challenge",
        "api.liveness_verify",
        "api.recognize",
    }
)

ADMIN_GUARDED_GET_ENDPOINTS = frozenset(
    {
        "api.export_database",
        "api.export_history_csv",
        "api.analytics_presence_export",
        "api.run_performance_benchmark",
        # Face crops of people who never consented ([N1] #116).
        "api.get_unknown_suggestions",
        # Reads that return names, face photos, consent records or recognition
        # history. Without an admin session they would expose biometric data to
        # anyone holding (or not needing) the API key ([I6] #211).
        "api.list_persons",
        "api.get_person",
        "api.get_person_image",
        "api.list_person_images",
        "api.get_specific_person_image",
        "api.get_person_consent",
        "api.list_history",
        "api.get_history_item",
        "api.get_history_thumbnail",
        "api.analytics_presence",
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


# Reachable without the API key: status probes and the sign-in/out endpoints.
API_KEY_EXEMPT_PATHS = frozenset(
    {
        "/api/auth/verify",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/status",
        "/api/auth/key",
        "/api/auth/key/logout",
        "/api/health",
        "/api/health/ready",
    }
)


def register_api_auth(app: Flask) -> None:
    """Register before_request hook to enforce API key when configured."""
    configure_auth(app)

    @app.before_request
    def check_api_authentication():
        # Only enforce on /api/ endpoints (exclude static assets and web UI pages)
        if not request.path.startswith("/api/"):
            return None

        # Exclude preflight OPTIONS requests for CORS
        if request.method == "OPTIONS":
            return None

        if request.path in API_KEY_EXEMPT_PATHS:
            return None

        if not is_authenticated():
            return (
                jsonify(
                    {
                        "status": "error",
                        "error": {
                            "code": 401,
                            # Lets the web UI open the API-key prompt ([H6] #80).
                            "reason": "api_key_required",
                            "message": "Unauthorized. A valid API key is required to access this endpoint.",
                        },
                    }
                ),
                401,
            )
        return None
