"""Serve the React app (frontend/dist) at /app/* from the same origin ([O1] #140).

Same origin keeps the admin_session cookie, the CSRF origin check and the nonce
CSP working unchanged. Hashed files under /app/assets/ are cached for a year
(security.py); index.html is never cached and carries the per-request nonce.
Deep links (/app/history) return index.html so the client router can render them.
"""
import os

from flask import Blueprint, Response, abort, current_app, g, send_from_directory
from werkzeug.security import safe_join

frontend_bp = Blueprint("frontend", __name__)

NONCE_PLACEHOLDER = "__CSP_NONCE__"


def _dist_dir() -> str:
    return current_app.config["FRONTEND_DIST_DIR"]


def _index() -> Response:
    index_path = os.path.join(_dist_dir(), "index.html")
    if not os.path.isfile(index_path):
        return Response(
            "The new AARVI interface has not been built. Run `npm ci && npm run build` in frontend/, "
            "or use the current interface at /.",
            status=503,
            mimetype="text/plain",
        )
    with open(index_path, encoding="utf-8") as handle:
        html = handle.read()
    html = html.replace(NONCE_PLACEHOLDER, getattr(g, "csp_nonce", "") or "")
    return Response(html, mimetype="text/html")


@frontend_bp.get("/app")
@frontend_bp.get("/app/")
def app_index():
    return _index()


@frontend_bp.get("/app/<path:path>")
def app_path(path: str):
    # Real files (hashed assets, theme-init.js). safe_join rejects traversal like ../../.env.
    candidate = safe_join(_dist_dir(), path)
    if candidate and os.path.isfile(candidate):
        return send_from_directory(_dist_dir(), path)
    # A missing asset must be a 404, never index.html served as JavaScript.
    if path.startswith("assets/") or "." in os.path.basename(path):
        abort(404)
    return _index()
