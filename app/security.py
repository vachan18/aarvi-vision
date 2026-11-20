"""Response headers that protect privacy, enforce CSP nonces, and limit browser capabilities."""
import secrets
from flask import Flask, Response, g, request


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
            "style-src 'self' https://fonts.googleapis.com",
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
        # Allow the camera for this origin only; deny other powerful features.
        response.headers.setdefault(
            "Permissions-Policy", "camera=(self), microphone=(), geolocation=()"
        )
        # Pages and API responses may later contain personal data: never cache.
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers.setdefault("Pragma", "no-cache")
        else:
            response.headers["Cache-Control"] = (
                "public, max-age=86400, stale-while-revalidate=604800"
            )
        return response
