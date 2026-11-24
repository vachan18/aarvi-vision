"""Response headers that protect privacy, enforce CSP nonces, and limit browser capabilities."""
import logging
import re
import secrets
from collections.abc import Iterable

from urllib.parse import urlsplit

from flask import Flask, Response, current_app, g, jsonify, request

logger = logging.getLogger(__name__)

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# One exact origin: http(s)://host[:port], no path, no trailing slash, no
# wildcards. Anything looser is rejected because flask-cors treats strings that
# contain regex characters (such as "*") as patterns. IPv6 literals are not
# supported for the same reason ("[" is a regex character).
_ORIGIN_RE = re.compile(r"https?://[a-z0-9](?:[a-z0-9.\-]*[a-z0-9])?(?::\d{1,5})?")

_CORS_ALLOW_HEADERS = ["Content-Type", "Authorization", "X-API-Key", "X-Correlation-ID"]
_CORS_METHODS = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]


def parse_allowed_origins(
    raw: str | Iterable[str] | None,
) -> str | list[str] | None:
    """Parse ALLOWED_ORIGINS into None (no CORS), "*" (public, no credentials)
    or a list of exact origins (credentials allowed).

    Raises ValueError for "*" mixed with other entries or a malformed origin.
    """
    if raw is None:
        return None
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    entries = [str(item).strip() for item in items if str(item).strip()]
    if not entries:
        return None
    if "*" in entries:
        if len(entries) > 1:
            raise ValueError(
                "ALLOWED_ORIGINS: '*' cannot be combined with other origins. "
                "Use '*' alone (public, no credentials) or list exact origins."
            )
        return "*"

    origins: list[str] = []
    for entry in entries:
        origin = entry.lower()
        if not _ORIGIN_RE.fullmatch(origin):
            raise ValueError(
                f"ALLOWED_ORIGINS: invalid origin {entry!r}. Expected an exact "
                "origin like 'https://app.example.com' or 'http://localhost:3000' "
                "(no path, trailing slash or wildcard)."
            )
        if origin not in origins:
            origins.append(origin)
    return origins


def configure_cors(app: Flask) -> None:
    """Register CORS for /api/* according to ALLOWED_ORIGINS ([H3] Issue #77).

    - empty (default): CORS is not registered, so only same-origin pages can
      read API responses.
    - "*": any origin may read responses, but credentials are never allowed.
    - exact origins: only those origins, with credentials allowed.
    """
    origins = parse_allowed_origins(app.config.get("ALLOWED_ORIGINS"))
    if origins is None:
        logger.debug("CORS disabled: ALLOWED_ORIGINS is empty (same-origin only)")
        return

    # Credentials only for an explicit allow-list, never for "*".
    supports_credentials = origins != "*"

    try:
        from flask_cors import CORS
    except ImportError:
        logger.warning(
            "ALLOWED_ORIGINS is set but flask-cors is not installed; "
            "cross-origin requests will be blocked by browsers."
        )
        return

    CORS(
        app,
        resources={r"/api/*": {"origins": origins}},
        max_age=app.config.get("CORS_MAX_AGE", 86400),
        supports_credentials=supports_credentials,
        send_wildcard=origins == "*",
        allow_headers=_CORS_ALLOW_HEADERS,
        methods=_CORS_METHODS,
    )


def _origin_is_trusted(origin: str, allowed: str | list[str] | None) -> bool:
    """True when `origin` is this server's own origin or listed exactly in ALLOWED_ORIGINS.

    Only the host and port are compared with the request's Host header, so an
    https page behind a TLS-terminating proxy (Flask sees http) still matches.
    "*" never authorises writes: it means public reads without credentials.
    """
    origin = origin.strip().lower()
    if not origin or origin == "null":
        return False
    if isinstance(allowed, list) and origin in allowed:
        return True
    parts = urlsplit(origin)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    return parts.netloc == request.host.lower()


def is_cross_site_write(allowed: str | list[str] | None) -> bool:
    """Decide whether this request is a state-changing browser request from a foreign origin.

    Browsers send Sec-Fetch-Site (all current engines) and Origin (all POSTs and
    cross-origin requests); a page cannot forge either. Requests with neither
    header come from non-browser clients (curl, scripts) and are not CSRF.
    """
    if request.method not in _UNSAFE_METHODS or not request.path.startswith("/api/"):
        return False
    fetch_site = (request.headers.get("Sec-Fetch-Site") or "").lower()
    origin = request.headers.get("Origin")
    if fetch_site in ("same-origin", "none"):
        return False
    if fetch_site in ("same-site", "cross-site"):
        return not (origin and _origin_is_trusted(origin, allowed))
    if origin is None:
        return False
    return not _origin_is_trusted(origin, allowed)


def register_csrf_protection(app: Flask) -> None:
    """Reject state-changing /api requests sent by a browser from another origin ([H10] #146).

    Covers cookie-authenticated admin sessions (SameSite=Lax still lets sibling
    subdomains send the cookie) and open mode, where no credential is needed and
    any web page could otherwise POST to a local AARVI. Allow a cross-origin
    browser client by listing its exact origin in ALLOWED_ORIGINS.
    """
    allowed = parse_allowed_origins(app.config.get("ALLOWED_ORIGINS"))

    @app.before_request
    def reject_cross_site_writes():
        if not is_cross_site_write(allowed):
            return None
        logger.warning(
            "Rejected cross-site %s %s (Origin=%r, Sec-Fetch-Site=%r)",
            request.method,
            request.path,
            request.headers.get("Origin"),
            request.headers.get("Sec-Fetch-Site"),
        )
        # "reason" lets admin_auth.js tell this apart from an admin 403 (no passcode prompt).
        return jsonify({
            "status": "error",
            "error": {
                "code": 403,
                "reason": "csrf_failed",
                "message": "Cross-site request rejected. Use AARVI from its own address.",
            },
        }), 403


MAX_TRUSTED_PROXY_COUNT = 5


def configure_proxy(app: Flask) -> None:
    """Honour X-Forwarded-For/-Proto only from trusted proxy hops ([H5] Issue #79).

    With TRUSTED_PROXY_COUNT = 0 (default) the headers are ignored and
    request.remote_addr is the socket peer. With N > 0, ProxyFix rewrites
    remote_addr from the N-th address counted from the right of
    X-Forwarded-For (the one the outermost trusted proxy appended), so values a
    client puts on the left are never used. Host and prefix headers are never
    trusted. Raises ValueError for a count outside 0..MAX_TRUSTED_PROXY_COUNT.
    """
    raw = app.config.get("TRUSTED_PROXY_COUNT", 0)
    if isinstance(raw, int) and not isinstance(raw, bool):
        count = raw
    elif isinstance(raw, str) and re.fullmatch(r"[0-9]+", raw.strip()):
        count = int(raw.strip())
    else:
        count = -1  # malformed: never fall back silently to 0
    if not 0 <= count <= MAX_TRUSTED_PROXY_COUNT:
        raise ValueError(
            f"TRUSTED_PROXY_COUNT must be an integer from 0 to {MAX_TRUSTED_PROXY_COUNT} "
            f"(got {raw!r}). Set it to the number of reverse proxies in front of the app."
        )
    if count == 0:
        return

    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=count, x_proto=count)
    logger.info("Trusting %d reverse proxy hop(s) for client IP and scheme", count)


def generate_csp_nonce() -> str:
    """Generate cryptographically secure random nonce per HTTP request ([E1] Issue #53)."""
    return secrets.token_urlsafe(16)


def register_security_headers(app: Flask) -> None:
    @app.before_request
    def attach_nonce():
        g.csp_nonce = generate_csp_nonce()

    @app.context_processor
    def inject_csp_nonce():
        return dict(csp_nonce=getattr(g, "csp_nonce", ""))

    @app.after_request
    def add_headers(response: Response) -> Response:
        nonce = getattr(g, "csp_nonce", None)
        script_src = (
            f"script-src 'self' 'nonce-{nonce}' 'wasm-unsafe-eval'"
            if nonce
            else "script-src 'self' 'wasm-unsafe-eval'"
        )

        csp_directives = [
            "default-src 'self'",
            script_src,
            "worker-src 'self'",
            # The nonce lets libraries inject <style> elements that carry it (the React
            # app's dialog scroll lock, [O1] #140); inline style="" attributes stay blocked.
            f"style-src 'self' 'nonce-{nonce}' https://fonts.googleapis.com"
            if nonce
            else "style-src 'self' https://fonts.googleapis.com",
            "img-src 'self' data:",
            "media-src 'self' blob:",
            "connect-src 'self' ws: wss:",
            "font-src 'self' https://fonts.gstatic.com data:",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
        response.headers["Content-Security-Policy"] = "; ".join(csp_directives)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        # HTTPS only: browsers ignore HSTS on plain HTTP, and sending it there could
        # pin a local http:// address. Behind a proxy, is_secure comes from the
        # trusted X-Forwarded-Proto ([N1] #116). No includeSubDomains: other
        # services on the parent domain are not ours to force onto HTTPS.
        hsts_max_age = int(current_app.config.get("HSTS_MAX_AGE", 0) or 0)
        if hsts_max_age > 0 and request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", f"max-age={hsts_max_age}")
        # Allow the camera for this origin only; deny other powerful features.
        response.headers.setdefault(
            "Permissions-Policy", "camera=(self), microphone=(), geolocation=()"
        )
        # Content-hashed React build files never change: cache them for a year ([O1] #140).
        if request.path.startswith("/app/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        # Pages and API responses may later contain personal data: never cache.
        elif not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers.setdefault("Pragma", "no-cache")
        else:
            response.headers["Cache-Control"] = (
                "public, max-age=86400, stale-while-revalidate=604800"
            )
        return response
