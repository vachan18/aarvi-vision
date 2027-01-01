"""Application factory for AARVI."""
import cv2
from flask import Flask

from .auth import register_api_auth
from .cli import register_cli
from .config import Config
from .db import init_app as init_db_app
from .errors import register_error_handlers
from .logging_config import setup_structured_logging
from .routes import register_blueprints
from .security import (
    configure_cors,
    configure_proxy,
    register_csrf_protection,
    register_security_headers,
)
from .services.embedding_crypto import run_embedding_migration
from .services.image_encryption_service import init_photo_encryption
from .services.offsite_snapshot_service import start_offsite_snapshot
from .services.recognition_log_service import init_history_thumbnails
from .services.scheduler_service import start_maintenance_scheduler
from .startup_checks import enforce_deployment_checks, enforce_startup_policy


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
    app.json.sort_keys = False  # keep response fields in a readable order

    setup_structured_logging(app)

    # The frame queue already runs two workers. More OpenCV threads only fight over the
    # fraction of a CPU a small host gives, which made live checks several times slower.
    cv2.setNumThreads(1)

    # Secure-by-default: production refuses to start without its secrets, before
    # any data directory or database is touched ([H4] #78).
    enforce_startup_policy(app)
    # Pinned model hashes and the ephemeral-storage warning ([I6] #211).
    enforce_deployment_checks(app)

    # Client IP comes from X-Forwarded-For only for declared proxy hops ([H5] #79).
    configure_proxy(app)

    # Cross-Origin Resource Sharing: off by default, credentials only for an
    # explicit allow-list ([D8] #49, [H3] #77). Raises on an unsafe config.
    configure_cors(app)

    init_db_app(app)
    # Resolve the persistent photo key; fails fast on unsafe production config ([H1] #75).
    init_photo_encryption(app)
    # Needs the photo key: encrypts any plaintext history thumbnails left from before [H7] #81.
    init_history_thumbnails(app)
    # Needs the photo key: encrypts face embeddings stored in plaintext before [H9] #145.
    run_embedding_migration(app)
    # Before the scheduler and the first request: an empty server gets its people back.
    start_offsite_snapshot(app)
    # Runs before authentication: a cross-site write is rejected whatever its credentials ([H10] #146).
    register_csrf_protection(app)
    register_api_auth(app)
    register_blueprints(app)
    register_error_handlers(app)
    register_security_headers(app)
    register_cli(app)

    # Hourly retention purge and unknown-cluster cleanup; one purger per database ([H8] #82).
    start_maintenance_scheduler(app)

    return app

