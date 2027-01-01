"""Gunicorn settings for every deployment (Docker, Render, Procfile) ([I6] #211).

One worker on purpose: rate limits, login lockouts and the recognition gallery
are kept in process memory (see docs/admin-access-policy.md), and SQLite has a
single writer. Threads serve concurrent requests, including SSE streams.
"""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '5000')}"
workers = 1
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
# A recognition request on a slow CPU can take seconds; anything past this is stuck.
timeout = 120
# On SIGTERM, finish in-flight requests for up to this long, then exit. It stays
# below Docker's default stop grace (set `docker stop -t 30` or `stop_grace_period`)
# and Render's 30 s. Open SSE streams are cut; browsers reconnect on their own.
graceful_timeout = int(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "25"))
keepalive = 5
# Access log to stdout; client IPs follow LOG_CLIENT_IP in the app logs.
accesslog = "-"
errorlog = "-"
# Nothing (keys, photos) is ever written to a shared temp dir by the server itself.
worker_tmp_dir = "/dev/shm" if os.path.isdir("/dev/shm") else None
# No runtime control socket (gunicornc): nothing uses it, and in the image the
# app user's home (/app) is read-only, so creating one would fail.
control_socket_disable = True


def worker_exit(server, worker):
    """Stop the maintenance scheduler cleanly, then save the outside copy a last time."""
    # The app this worker loaded; absent when the worker failed to boot, and
    # it must not be imported again here.
    app = getattr(worker, "wsgi", None)
    if app is None or not hasattr(app, "extensions"):
        return
    try:
        from app.services.scheduler_service import EXTENSION_KEY

        scheduler = app.extensions.get(EXTENSION_KEY)
        if scheduler is not None:
            scheduler.stop(5.0)
    except Exception as exc:  # Shutdown must never hang on this.
        server.log.warning("Could not stop the maintenance scheduler: %s", exc)
    try:
        from app.services.offsite_snapshot_service import EXTENSION_KEY as OFFSITE_KEY

        offsite = app.extensions.get(OFFSITE_KEY)
        if offsite is not None:
            offsite.stop()
    except Exception as exc:
        server.log.warning("Could not save the outside copy on shutdown: %s", type(exc).__name__)
