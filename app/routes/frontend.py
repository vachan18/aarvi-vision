"""Serve the React app (frontend/dist) at /app/* from the same origin ([O1] #140).

Same origin keeps the aarvi_session cookie, the CSRF origin check and the nonce
CSP working unchanged. Hashed files under /app/assets/ are cached for a year
(security.py); index.html is never cached and carries the per-request nonce.
Deep links (/app/history) return index.html so the client router can render them.
Hashed assets go out Brotli- or gzip-compressed when the build wrote a copy
(frontend/vite.config.ts) and the browser accepts it: gunicorn does not compress.
"""

import mimetypes
import os

from flask import Blueprint, Response, abort, current_app, g, request, send_from_directory
from werkzeug.security import safe_join

frontend_bp = Blueprint("frontend", __name__)

NONCE_PLACEHOLDER = "__CSP_NONCE__"

# Precompressed copies the build writes next to each asset, best first.
PRECOMPRESSED = (("br", ".br"), ("gzip", ".gz"))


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
        return _send_file(path, candidate)
    # A missing asset must be a 404, never index.html served as JavaScript.
    if path.startswith("assets/") or "." in os.path.basename(path):
        abort(404)
    return _index()


def _send_file(path: str, candidate: str) -> Response:
    if not path.startswith("assets/"):
        return send_from_directory(_dist_dir(), path)
    for encoding, suffix in PRECOMPRESSED:
        if request.accept_encodings.quality(encoding) > 0 and os.path.isfile(candidate + suffix):
            # The original's type, not the .br/.gz one; the ETag differs per encoding.
            mimetype = mimetypes.guess_type(path)[0] or "application/octet-stream"
            response = send_from_directory(_dist_dir(), path + suffix, mimetype=mimetype)
            response.headers["Content-Encoding"] = encoding
            break
    else:
        response = send_from_directory(_dist_dir(), path)
    response.vary.add("Accept-Encoding")
    return response
