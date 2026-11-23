"""Flask CLI commands (run with ``flask --app run <command>``)."""
import click
from flask import Flask, current_app
from flask.cli import AppGroup

from app.auth import AUTH_SCOPES, audit_event, bump_auth_epoch
from app.services.image_encryption_service import EncryptionKeyError, ImageEncryptionService
from app.services.recognition_log_service import run_thumbnail_migration

photos_cli = AppGroup("photos", help="Manage encrypted face photos ([H1] Issue #75).")
history_cli = AppGroup("history", help="Manage recognition history ([H7] Issue #81).")


def _report(result: dict) -> None:
    click.echo(
        f"Re-encrypted {result['reencrypted']} photo(s) and "
        f"{result.get('thumbnails_reencrypted', 0)} history thumbnail(s); "
        f"{result['already_current']} photo(s) already used the current key."
    )
    if result["failed"]:
        click.echo(
            f"{len(result['failed'])} photo(s) could not be decrypted: {', '.join(result['failed'])}",
            err=True,
        )
        raise click.exceptions.Exit(1)


@photos_cli.command("reencrypt")
@click.option(
    "--legacy-secret",
    multiple=True,
    envvar="LEGACY_ENCRYPTION_SECRET",
    help=(
        "Old ENCRYPTION_KEY or SECRET_KEY that encrypted v1 photos. "
        "Prefer the LEGACY_ENCRYPTION_SECRET env var so the secret stays out of shell history."
    ),
)
def reencrypt_command(legacy_secret):
    """Upgrade v1 and old-key photos to the current key."""
    _report(ImageEncryptionService.reencrypt_all(legacy_seeds=legacy_secret))


@photos_cli.command("rotate-key")
def rotate_key_command():
    """Generate a new photo key and re-encrypt every photo. Stop the app first."""
    try:
        result = ImageEncryptionService.rotate_key()
    except EncryptionKeyError as exc:
        audit_event("rotate_photo_key", "failure", source="cli")
        raise click.ClickException(str(exc)) from exc
    audit_event("rotate_photo_key", "success", source="cli", key_id=result["key_id"])
    click.echo(f"New photo key id: {result['key_id']}. Back up the new key file now.")
    _report(result)


@history_cli.command("encrypt-thumbnails")
def encrypt_thumbnails_command():
    """Encrypt plaintext thumbnails left from before #81 (also runs at startup)."""
    result = run_thumbnail_migration(current_app._get_current_object())
    click.echo(
        f"Encrypted {result['encrypted']} thumbnail(s); discarded {result['discarded']} "
        "that HISTORY_THUMBNAILS does not keep or that were not valid JPEG data."
    )


@click.command("hash-passcode")
def hash_passcode_command():
    """Print a Werkzeug hash of a new admin passcode, for ADMIN_PASSCODE ([H6] #80)."""
    from werkzeug.security import generate_password_hash

    passcode = click.prompt(
        "New admin passcode", hide_input=True, confirmation_prompt=True, prompt_suffix=": "
    ).strip()
    if not passcode:
        raise click.ClickException("The passcode must not be empty.")
    click.echo(generate_password_hash(passcode))


auth_cli = AppGroup("auth", help="Manage sign-in sessions ([H6] Issue #80).")


@auth_cli.command("revoke-sessions")
@click.option(
    "--scope",
    type=click.Choice([*AUTH_SCOPES, "all"]),
    default="all",
    show_default=True,
    help="admin: admin sign-ins and tokens. api: API-key browser sign-ins.",
)
def revoke_sessions_command(scope):
    """Sign every browser and script out (works while the app is running)."""
    from app.db import get_db

    scopes = AUTH_SCOPES if scope == "all" else (scope,)
    for name in scopes:
        bump_auth_epoch(get_db(), name)
    audit_event("revoke_sessions", "success", scopes=list(scopes), source="cli")
    click.echo(f"Revoked all {', '.join(scopes)} sessions.")


def register_cli(app: Flask) -> None:
    app.cli.add_command(hash_passcode_command)
    app.cli.add_command(auth_cli)
    app.cli.add_command(photos_cli)
    app.cli.add_command(history_cli)
    # Top-level alias named in the issue.
    app.cli.add_command(rotate_key_command, name="rotate-encryption-key")
