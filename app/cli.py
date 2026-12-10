"""Flask CLI commands (run with ``flask --app run <command>``)."""
import os
import sys

import click
from flask import Flask, current_app
from flask.cli import AppGroup

from app.auth import AUTH_SCOPES, audit_event, bump_auth_epoch
from app.services.embedding_crypto import run_embedding_migration
from app.services.image_encryption_service import (
    EncryptionKeyError,
    ImageEncryptionService,
    keys_from_secret_text,
)
from app.services.recognition_log_service import run_thumbnail_migration

photos_cli = AppGroup("photos", help="Manage encrypted face photos ([H1] Issue #75).")
history_cli = AppGroup("history", help="Manage recognition history ([H7] Issue #81).")
embeddings_cli = AppGroup("embeddings", help="Manage encrypted face embeddings ([H9] Issue #145).")
keys_cli = AppGroup("keys", help="Check the encryption key and every encrypted store ([H14] Issue #206).")
persons_cli = AppGroup("persons", help="Erase enrolled people ([H15] Issue #207).")
ledger_cli = AppGroup(
    "ledger", help="Export or import the erasure ledger, so a restore cannot bring back erased people ([I6] #211)."
)


@ledger_cli.command("export")
@click.argument("path", type=click.Path(dir_okay=False, writable=True))
def ledger_export_command(path):
    """Write the signed erasure ledger (fingerprints only, no names) to PATH.

    Keep the newest copy with your off-site backups: if this server is lost, a
    restore onto a new one needs it to keep erased people erased.
    """
    from app.services.backup_service import export_ledger

    data = export_ledger()
    with open(path, "wb") as f:
        f.write(data)
    audit_event("ledger_export", "success", source="cli")
    click.echo(f"Wrote the erasure ledger to {path}.")


@ledger_cli.command("import")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
def ledger_import_command(path):
    """Merge a signed erasure ledger export and erase anyone it names."""
    from app.services.backup_service import import_ledger
    from app.validators import ValidationError

    with open(path, "rb") as f:
        raw = f.read(5 * 1024 * 1024)
    try:
        result = import_ledger(raw)
    except ValidationError as exc:
        audit_event("ledger_import", "failure", source="cli")
        raise click.ClickException(str(exc))
    audit_event("ledger_import", "success", source="cli", **result)
    click.echo(
        f"Added {result['entries_added']} erasure record(s); erased {result['re_erased']} person(s) again."
    )


def _report(result: dict) -> None:
    click.echo(
        f"Re-encrypted {result['reencrypted']} photo(s) and "
        f"{result.get('thumbnails_reencrypted', 0)} history thumbnail(s) and "
        f"{result.get('embeddings_reencrypted', 0)} face embedding(s); "
        f"{result['already_current']} photo(s) already used the current key."
    )
    if result["failed"]:
        click.echo(
            f"{len(result['failed'])} item(s) could not be decrypted: {', '.join(result['failed'])}",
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


@embeddings_cli.command("encrypt")
def encrypt_embeddings_command():
    """Encrypt face embeddings stored in plaintext before #145 (also runs at startup)."""
    result = run_embedding_migration(current_app._get_current_object())
    click.echo(f"Encrypted {result['encrypted']} face embedding(s).")
    if result["invalid"]:
        click.echo(f"{len(result['invalid'])} malformed embedding row(s) were left untouched.", err=True)
        raise click.exceptions.Exit(1)


@keys_cli.command("status")
def keys_status_command():
    """Show every encrypted store by key; exit 1 if anything cannot be decrypted."""
    status = ImageEncryptionService.status()
    source = "ENCRYPTION_KEY" if status["source"] == "env" else "key file"
    click.echo(f"Active key id {status['key_id']} (from {source}).")
    previous = ", ".join(status["previous_key_ids"]) or "none"
    click.echo(f"Previous keys configured: {previous}.")
    for store, counts in status["stores"].items():
        parts = ", ".join(f"{name.replace('_', ' ')} {count}" for name, count in counts.items() if count)
        click.echo(f"  {store}: {parts or 'empty'}")
    if status["outdated"]:
        click.echo(f"{status['outdated']} item(s) are not under the active key: run `flask --app run photos reencrypt`.")
    if status["unreadable"]:
        click.echo(
            f"{status['unreadable']} item(s) cannot be decrypted with any configured key. "
            "Restore the key that encrypted them (ENCRYPTION_KEY_PREVIOUS).",
            err=True,
        )
        raise click.exceptions.Exit(1)
    click.echo("Every encrypted item is readable.")


@keys_cli.command("verify-backup-copy")
def verify_backup_copy_command():
    """Check that an escrowed key copy matches the active key, without printing either.

    Pass the copy in the AARVI_KEY_CANDIDATE environment variable or on stdin
    (for example `flask --app run keys verify-backup-copy < key-copy.txt`). It is
    never accepted as an argument, so it stays out of shell history.
    """
    candidate = os.environ.get("AARVI_KEY_CANDIDATE")
    if candidate is None:
        if sys.stdin is not None and sys.stdin.isatty():
            candidate = click.prompt("Key copy", hide_input=True, prompt_suffix=": ")
        else:
            candidate = sys.stdin.read()
    if not candidate or not candidate.strip():
        raise click.ClickException("No key copy was given (stdin or AARVI_KEY_CANDIDATE).")
    active = ImageEncryptionService.get_keyring().primary
    if active.key_id in {key.key_id for key in keys_from_secret_text(candidate)}:
        click.echo(f"Match: this copy is the active key (id {active.key_id_hex}).")
        return
    click.echo(f"No match: this copy is not the active key (id {active.key_id_hex}).", err=True)
    raise click.exceptions.Exit(1)


@persons_cli.command("erase")
@click.argument("person_id", type=int)
@click.option(
    "--reason",
    type=click.Choice(["consent_withdrawn", "deleted"]),
    default="consent_withdrawn",
    show_default=True,
)
def erase_person_command(person_id, reason):
    """Erase a person and every trace of their biometric data."""
    from app.services.person_service import PersonService

    receipt = PersonService.erase_person(person_id, reason)
    if receipt is None:
        audit_event("erase_person", "failure", target={"person_id": person_id}, source="cli")
        raise click.ClickException(f"Person {person_id} not found.")
    audit_event("erase_person", "success", target={"person_id": person_id}, reason=reason, source="cli")
    click.echo(
        f"Erased person {person_id}: {receipt['photos_deleted']} photo(s), "
        f"{receipt['history_deleted']} history row(s). Tombstone {receipt['fingerprint']}."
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
    app.cli.add_command(embeddings_cli)
    app.cli.add_command(keys_cli)
    app.cli.add_command(persons_cli)
    app.cli.add_command(ledger_cli)
    # Top-level alias named in the issue.
    app.cli.add_command(rotate_key_command, name="rotate-encryption-key")
