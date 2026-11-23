"""Flask CLI commands (run with ``flask --app run <command>``)."""
import click
from flask import Flask, current_app
from flask.cli import AppGroup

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
        raise click.ClickException(str(exc)) from exc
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


def register_cli(app: Flask) -> None:
    app.cli.add_command(photos_cli)
    app.cli.add_command(history_cli)
    # Top-level alias named in the issue.
    app.cli.add_command(rotate_key_command, name="rotate-encryption-key")
