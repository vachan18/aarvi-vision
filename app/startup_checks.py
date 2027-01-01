"""Secure-by-default startup policy ([H4] Issue #78).

Production (``APP_ENV=production``, the default whenever ``HOST`` is not a
loopback address) refuses to start unless every secret needed for a public
deployment is set. It names every problem in one error and never echoes a value.
Development keeps working with nothing set, but logs a loud open-mode warning.
"""
import secrets
from typing import List, Mapping

from flask import Flask

from .config import is_loopback_host

VALID_APP_ENVS = ("development", "production")
MIN_SECRET_LENGTH = 32

# Werkzeug's generate_password_hash() output: "<method>$<salt>$<hash>".
_HASH_METHODS = ("scrypt", "pbkdf2")

_GEN_SECRET_KEY = 'python -c "import secrets; print(secrets.token_hex(32))"'
_GEN_ENCRYPTION_KEY = 'python -c "import secrets; print(secrets.token_urlsafe(32))"'
_GEN_PASSCODE_HASH = "flask --app run hash-passcode"


class InsecureConfigError(RuntimeError):
    """The configuration is unsafe for the selected APP_ENV; the app must not start."""


def is_password_hash(value) -> bool:
    """True when ``value`` looks like a Werkzeug password hash (not a plaintext passcode)."""
    if not isinstance(value, str):
        return False
    parts = value.split("$")
    return len(parts) == 3 and parts[0].startswith(_HASH_METHODS) and all(parts)


def _secret_problem(name: str, value, generator: str, missing_note: str = "", short_note: str = "") -> List[str]:
    value = (value or "").strip() if isinstance(value, str) else value
    if not value:
        return [f"{name} is not set.{missing_note} Generate one with: {generator}"]
    if len(value) < MIN_SECRET_LENGTH:
        return [
            f"{name} is shorter than {MIN_SECRET_LENGTH} characters.{short_note} "
            f"Generate a stronger one with: {generator}"
        ]
    return []


def find_production_problems(config: Mapping) -> List[str]:
    """Return one actionable message per unsafe production setting (never the value)."""
    problems: List[str] = []
    problems += _secret_problem("SECRET_KEY", config.get("SECRET_KEY"), _GEN_SECRET_KEY)
    problems += _secret_problem(
        "ENCRYPTION_KEY",
        config.get("ENCRYPTION_KEY"),
        _GEN_ENCRYPTION_KEY,
        missing_note=" Keep a backup: losing it makes stored face photos unreadable.",
        short_note=(
            " Rotate it: set the current value as ENCRYPTION_KEY_PREVIOUS, or existing "
            "photos become unreadable (see docs/photo-encryption.md)."
        ),
    )

    problems += _secret_problem(
        "API_KEY",
        config.get("API_KEY"),
        _GEN_SECRET_KEY,
        missing_note=(
            " Without it every /api endpoint, including live recognition, is open to "
            "anyone who can reach the server."
        ),
    )

    passcode = config.get("ADMIN_PASSCODE")
    if not passcode:
        problems.append(
            "ADMIN_PASSCODE is not set, so anyone could enrol, edit or delete people. "
            f"Set it to a Werkzeug password hash made with: {_GEN_PASSCODE_HASH}"
        )
    elif not is_password_hash(passcode):
        problems.append(
            "ADMIN_PASSCODE must be a Werkzeug password hash in production, not a plaintext "
            f"passcode. Make one with: {_GEN_PASSCODE_HASH}"
        )

    if config.get("DEBUG"):
        problems.append(
            "FLASK_DEBUG is on. The interactive debugger allows remote code execution; "
            "set FLASK_DEBUG=0."
        )
    return problems


def _why_production(config: Mapping) -> str:
    if config.get("APP_ENV_SOURCE") == "auto":
        return f" (selected automatically because HOST={config.get('HOST')!r} is not a loopback address)"
    return ""


def enforce_startup_policy(app: Flask) -> None:
    """Refuse an insecure production start; warn about open mode in development."""
    config = app.config
    app_env = str(config.get("APP_ENV") or "").strip().lower()

    if app_env not in VALID_APP_ENVS:
        message = (
            f"Refusing to start: APP_ENV={config.get('APP_ENV')!r} is not valid. "
            f"Use one of: {', '.join(VALID_APP_ENVS)}."
        )
        app.logger.critical(message)
        raise InsecureConfigError(message)

    if app_env == "production":
        problems = find_production_problems(config)
        if problems:
            message = (
                f"Refusing to start: APP_ENV=production{_why_production(config)}, "
                "but the configuration is insecure:\n"
                + "\n".join(f"  - {p}" for p in problems)
                + "\nSet these as secret environment variables (see README, section "
                "'Production mode'). For local use only, bind HOST=127.0.0.1 or set "
                "APP_ENV=development."
            )
            app.logger.critical(message)
            raise InsecureConfigError(message)
    elif not config.get("TESTING"):
        _warn_open_mode(app)

    if not config.get("SECRET_KEY"):
        # Development only (production refused above): sessions reset on restart.
        config["SECRET_KEY"] = secrets.token_hex(32)


def enforce_deployment_checks(app: Flask) -> None:
    """Production checks that need files rather than settings ([I6] #211).

    * A pinned model file that does not match its SHA-256 stops the app: a
      swapped recognizer could silently match the wrong people. A missing one is
      logged; the readiness probe then reports the app as not ready.
    * ``PERSISTENT_STORAGE=false`` (a host whose disk is wiped on every deploy,
      such as Render's free plan) logs a loud warning on every start.
    """
    from .model_integrity import check_configured_models

    config = app.config
    if str(config.get("APP_ENV") or "").strip().lower() != "production":
        return
    tampered, missing = check_configured_models(config)
    if tampered:
        message = (
            "Refusing to start: model files do not match their pinned SHA-256:\n"
            + "\n".join(f"  - {p}" for p in tampered)
            + "\nRebuild the image or run `python scripts/download_models.py`."
        )
        app.logger.critical(message)
        raise InsecureConfigError(message)
    for problem in missing:
        app.logger.error("Model unavailable: %s. Recognition will not work until it is restored.", problem)
    if not config.get("PERSISTENT_STORAGE", True) and not config.get("SNAPSHOT_DATABASE_URL"):
        app.logger.warning(
            "PERSISTENT_STORAGE is off: the database, encrypted face photos and the erasure "
            "ledger are on storage that is wiped on every deploy or restart. Export a backup "
            "and the erasure ledger before each deploy. This deployment is NOT production-ready "
            "for biometric data (see docs/deployment.md)."
        )


def _warn_open_mode(app: Flask) -> None:
    config = app.config
    open_parts = []
    if not config.get("API_KEY"):
        open_parts.append("API_KEY is unset: the API needs no key")
    if not config.get("ADMIN_PASSCODE"):
        open_parts.append(
            "ADMIN_PASSCODE is unset: anyone who can reach this server can enrol, "
            "edit, delete, export or import people"
        )
    public = not is_loopback_host(str(config.get("HOST") or ""))
    if not open_parts and not public:
        return

    lines = ["=" * 72, "DEVELOPMENT MODE (APP_ENV=development)"]
    lines += [f"  * {p}" for p in open_parts]
    if public:
        lines.append(
            f"  * HOST={config.get('HOST')!r} is not loopback: this server may be "
            "reachable from other machines. Use APP_ENV=production for any public host."
        )
    lines += ["  Fine for local use on 127.0.0.1. Never expose this to a network.", "=" * 72]
    app.logger.warning("\n".join(lines))
