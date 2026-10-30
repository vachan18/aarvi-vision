"""API Key Authentication for Remote Deployments ([D7] Issue #48).

Provides optional authentication for remote deployments while allowing
open plug-and-play access in local environments by default.
"""
import hmac
from typing import Optional

from flask import Flask, current_app, jsonify, request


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

        # Exclude public status check or verify endpoint
        if request.path in ("/api/auth/verify", "/api/health"):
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

