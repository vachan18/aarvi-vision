"""Flask CLI commands (run with ``flask --app run <command>``)."""
import click
from flask import Flask
from flask.cli import AppGroup

from app.services.image_encryption_service import EncryptionKeyError, ImageEncryptionService

photos_cli = AppGroup("photos", help="Manage encrypted face photos ([H1] Issue #75).")


def _report(result: dict) -> None:
    click.echo(
        f"Re-encrypted {result['reencrypted']} photo(s); "
        f"{result['already_current']} already used the current key."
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


def register_cli(app: Flask) -> None:
    app.cli.add_command(photos_cli)
    # Top-level alias named in the issue.
    app.cli.add_command(rotate_key_command, name="rotate-encryption-key")
