"""Application factory for AI Person Recognition."""
from flask import Flask

from .auth import register_api_auth
from .cli import register_cli
from .config import Config
from .db import init_app as init_db_app
from .errors import register_error_handlers
from .logging_config import setup_structured_logging
from .routes import register_blueprints
from .security import register_security_headers
from .services.image_encryption_service import init_photo_encryption


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
    app.json.sort_keys = False  # keep response fields in a readable order

    setup_structured_logging(app)

    # Configurable Cross-Origin Resource Sharing (CORS) ([D8] Issue #49)
    try:
        from flask_cors import CORS

        origins = app.config.get("ALLOWED_ORIGINS", "*")
        if isinstance(origins, str) and origins.strip() != "*":
            origins = [o.strip() for o in origins.split(",") if o.strip()]
        CORS(
            app,
            resources={r"/api/*": {"origins": origins}},
            max_age=app.config.get("CORS_MAX_AGE", 86400),
            supports_credentials=True,
            allow_headers=["Content-Type", "Authorization", "X-API-Key", "X-Correlation-ID"],
            methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        )
    except ImportError:
        pass

    init_db_app(app)
    # Resolve the persistent photo key; fails fast on unsafe production config ([H1] #75).
    init_photo_encryption(app)
    register_api_auth(app)
    register_blueprints(app)
    register_error_handlers(app)
    register_security_headers(app)
    register_cli(app)

    return app

