"""Application factory for AI Person Recognition."""
from flask import Flask

from .auth import register_api_auth
from .config import Config
from .db import init_app as init_db_app
from .errors import register_error_handlers
from .logging_config import setup_structured_logging
from .routes import register_blueprints
from .security import configure_cors, register_security_headers


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
    app.json.sort_keys = False  # keep response fields in a readable order

    setup_structured_logging(app)

    # Cross-Origin Resource Sharing: off by default, credentials only for an
    # explicit allow-list ([D8] #49, [H3] #77). Raises on an unsafe config.
    configure_cors(app)

    init_db_app(app)
    register_api_auth(app)
    register_blueprints(app)
    register_error_handlers(app)
    register_security_headers(app)

    return app

