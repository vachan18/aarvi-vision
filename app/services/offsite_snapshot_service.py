"""An encrypted copy of everything in an outside Postgres database.

For hosts whose disk is wiped on every restart (Render's free plan). SQLite stays the
live database. After each change to people, the changed parts are copied out before the
request is answered; an empty server restores the copy when it starts.

What the provider sees: photo files exactly as stored here (AES-256-GCM), the SQLite file
sealed under a subkey of the photo key, and a signed manifest without personal data. It
never gets the key. One copy is kept, so an erased person does not stay in an older one.

Rules that protect the copy:

* Each server claims the copy when it starts and only the claimer may save, so a server
  that is being replaced cannot overwrite the new one's data.
* If the copy cannot be read, the app refuses to start: an empty server would replace it.
* People who agreed to the older consent text, which promised that nothing leaves this
  server, are left out of the copy.
"""
import atexit
import functools
import hashlib
import json
import logging
import os
import secrets
import sqlite3
import ssl
import threading
import time
import zipfile
import zlib
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Dict, NamedTuple, Optional
from urllib.parse import parse_qs, unquote, urlsplit

from flask import Flask, current_app, make_response

from app.config import is_loopback_host
from app.db import connect
from app.services import backup_service
from app.services.consent_service import ConsentService
from app.services.image_encryption_service import ImageEncryptionService, UnknownKeyError, seal, unseal
from app.validators import ValidationError

logger = logging.getLogger(__name__)

EXTENSION_KEY = "aarvi_offsite_snapshot"
BACKUP_HEADER = "X-AARVI-Backup"
SAVED, PENDING, PARTIAL = "saved", "pending", "partial"

START_TIMEOUT_SECONDS = 30.0
RETRY_SECONDS = 60.0
HISTORY_SECONDS = 600.0
NETWORK_TIMEOUT_SECONDS = 20

_DB_MAGIC = b"AEROFF1\0"
_DB_LABEL = b"aarvi-offsite-database:v1"
_OWNER_FILE = ".snapshot_owner"


class SnapshotError(RuntimeError):
    """The outside copy cannot be used safely; the app must not start."""


class Head(NamedTuple):
    version: int
    owner: Optional[str]
    has_copy: bool


class PostgresStore:
    """The copy's two tables. They live in their own schema: Supabase publishes ``public``."""

    _SETUP = (
        "CREATE SCHEMA IF NOT EXISTS aarvi_private",
        """CREATE TABLE IF NOT EXISTS aarvi_private.snapshot (
            id smallint PRIMARY KEY CHECK (id = 1), version bigint NOT NULL, owner text,
            manifest text, database bytea, saved_at timestamptz)""",
        """CREATE TABLE IF NOT EXISTS aarvi_private.photo (
            name text PRIMARY KEY, sha256 text NOT NULL, data bytea NOT NULL)""",
        "ALTER TABLE aarvi_private.snapshot ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE aarvi_private.photo ENABLE ROW LEVEL SECURITY",
        "INSERT INTO aarvi_private.snapshot (id, version) VALUES (1, 0) ON CONFLICT (id) DO NOTHING",
    )

    def __init__(self, url: str, ca_cert: str = "") -> None:
        try:
            parts = urlsplit(url)
            port = parts.port or 5432
        except ValueError:
            parts, port = None, 0
        if parts is None or parts.scheme not in ("postgres", "postgresql") or not parts.hostname or not parts.username:
            raise SnapshotError(
                "SNAPSHOT_DATABASE_URL is not valid. Expected postgresql://user:password@host:5432/database "
                "(percent-encode special characters in the password)."
            )
        sslmode = parse_qs(parts.query).get("sslmode", [""])[0]
        if sslmode == "disable" and not is_loopback_host(parts.hostname):
            raise SnapshotError("SNAPSHOT_DATABASE_URL must not turn encryption off (sslmode=disable).")
        context = None
        if sslmode != "disable":
            context = ssl.create_default_context()  # checks the certificate and the host name
            if ca_cert:
                try:
                    context.load_verify_locations(cadata=ca_cert.replace("\\n", "\n"))
                except (ssl.SSLError, ValueError) as exc:
                    raise SnapshotError("SNAPSHOT_DATABASE_CA_CERT is not a valid PEM certificate.") from exc
        self._params = {
            "user": unquote(parts.username),
            "password": unquote(parts.password or ""),
            "host": parts.hostname,
            "port": port,
            "database": unquote(parts.path.lstrip("/")) or "postgres",
            "ssl_context": context,
            "timeout": NETWORK_TIMEOUT_SECONDS,
        }

    @contextmanager
    def _transaction(self):
        import pg8000.dbapi

        conn = pg8000.dbapi.connect(**self._params)
        try:
            yield conn.cursor()
            conn.commit()
        finally:
            conn.close()

    def setup(self) -> None:
        with self._transaction() as cur:
            for statement in self._SETUP:
                cur.execute(statement)

    def head(self) -> Head:
        with self._transaction() as cur:
            cur.execute("SELECT version, owner, manifest IS NOT NULL FROM aarvi_private.snapshot WHERE id = 1")
            return Head(*cur.fetchone())

    def download(self, on_photo: Callable[[str, bytes], None]):
        """(version, manifest, database) and every photo, all from one moment in time."""
        with self._transaction() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            cur.execute("SELECT version, manifest, database FROM aarvi_private.snapshot WHERE id = 1")
            version, manifest, database = cur.fetchone()
            cur.execute("SELECT name FROM aarvi_private.photo ORDER BY name")
            for (name,) in cur.fetchall():
                cur.execute("SELECT data FROM aarvi_private.photo WHERE name = %s", (name,))
                on_photo(name, bytes(cur.fetchone()[0]))
            return version, manifest, bytes(database)

    def claim(self, owner: str, version: int) -> bool:
        with self._transaction() as cur:
            cur.execute(
                "UPDATE aarvi_private.snapshot SET owner = %s WHERE id = 1 AND version = %s", (owner, version)
            )
            return cur.rowcount == 1

    def save(
        self, owner: str, manifest: str, database: bytes, photos: Dict[str, str], read_photo: Callable[[str], bytes]
    ) -> bool:
        """Replace the copy in one transaction, sending only photos it lacks. False: another server owns it."""
        with self._transaction() as cur:
            cur.execute(
                "UPDATE aarvi_private.snapshot SET version = version + 1, manifest = %s, database = %s, "
                "saved_at = now() WHERE id = 1 AND owner = %s",
                (manifest, database, owner),
            )
            if cur.rowcount != 1:
                return False
            cur.execute("SELECT name, sha256 FROM aarvi_private.photo")
            stored = {name: sha256 for name, sha256 in cur.fetchall()}
            for name in stored:
                if photos.get(name) != stored[name]:
                    cur.execute("DELETE FROM aarvi_private.photo WHERE name = %s", (name,))
            for name, sha256 in photos.items():
                if stored.get(name) != sha256:
                    cur.execute(
                        "INSERT INTO aarvi_private.photo (name, sha256, data) VALUES (%s, %s, %s)",
                        (name, sha256, read_photo(name)),
                    )
            return True


class OffsiteSnapshotService:
    def __init__(self, app: Flask, store: Any) -> None:
        self.app = app
        self.store = store
        self.owner = self._owner_id()
        self._lock = threading.Lock()
        self._watch: Optional[sqlite3.Connection] = None
        self._saved_version: Optional[int] = None
        self._left_out = 0
        self._failed = False
        self._replaced = False
        self._restored = False
        self._last_save = time.monotonic()
        self._hashes: Dict[tuple, str] = {}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _owner_id(self) -> str:
        """One id per data directory: a restart on the same disk is the same server."""
        path = os.path.join(self.app.config["DATA_DIR"], _OWNER_FILE)
        try:
            with open(path, encoding="ascii") as f:
                owner = f.read().strip()
            if owner:
                return owner
        except FileNotFoundError:
            pass
        owner = secrets.token_hex(16)
        with open(path, "w", encoding="ascii") as f:
            f.write(owner)
        return owner

    # ---- Start ------------------------------------------------------------------

    def prepare(self) -> None:
        """Restore the copy if this server has no people, then claim it. Raises SnapshotError."""
        deadline = time.monotonic() + START_TIMEOUT_SECONDS
        while True:
            try:
                with self.app.app_context():
                    self.store.setup()
                    self._restore_and_claim()
                return
            except SnapshotError:
                raise
            except ValidationError as exc:
                raise SnapshotError(f"Refusing to start: the outside copy could not be restored. {exc}") from exc
            except Exception as exc:  # network and database errors: the database may be waking up
                if time.monotonic() >= deadline:
                    # The cause is not chained: driver errors can carry connection details.
                    raise SnapshotError(
                        f"Refusing to start: the outside copy could not be read ({type(exc).__name__}). Starting "
                        "empty could replace it. Check that the database is running (Supabase pauses unused "
                        "free projects), SNAPSHOT_DATABASE_URL and SNAPSHOT_DATABASE_CA_CERT."
                    ) from None
                logger.warning("The outside copy is not reachable yet (%s); retrying.", type(exc).__name__)
                time.sleep(2)

    def _restore_and_claim(self) -> None:
        for _ in range(5):
            head = self.store.head()
            version = head.version
            if head.has_copy:
                if self._restored or backup_service.count_persons(self.app.config["DATABASE_PATH"]) == 0:
                    version = self._restore()
                elif head.owner != self.owner:
                    raise SnapshotError(
                        "Refusing to start: this server has its own people, and SNAPSHOT_DATABASE_URL holds the "
                        "copy of another server. Use a separate database for each server."
                    )
            # Fails if the server being replaced saved in the meantime: read that newer copy.
            if self.store.claim(self.owner, version):
                return
        raise SnapshotError("Refusing to start: another server keeps changing the outside copy.")

    def _restore(self) -> int:
        with backup_service.private_stage() as stage:
            path = os.path.join(stage, "snapshot.zip")
            with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
                version, manifest_text, sealed = self.store.download(
                    lambda name, data: archive.writestr(f"faces/{name}", data)
                )
                manifest = json.loads(manifest_text)
                backup_service.verify_manifest(manifest, what="outside copy")
                try:
                    packed = unseal(sealed, _DB_MAGIC, _DB_LABEL, manifest["db_sha256"].encode("ascii"))
                except (UnknownKeyError, ValueError) as exc:
                    raise ValidationError("It could not be decrypted. Check ENCRYPTION_KEY.") from exc
                archive.writestr("people.db", zlib.decompress(packed))
            result = backup_service.BackupService.restore_verified(path, manifest)
        self._restored = True
        logger.info(
            "Restored the outside copy: %d people, %d photos.", result["persons_restored"], result["images_restored"]
        )
        return version

    # ---- Save -------------------------------------------------------------------

    def _data_version(self) -> int:
        """Changes whenever another connection commits to the live database."""
        if self._watch is None:
            self._watch = sqlite3.connect(self.app.config["DATABASE_PATH"], check_same_thread=False)
        return int(self._watch.execute("PRAGMA data_version").fetchone()[0])

    def _photo_hash(self, path: str) -> str:
        info = os.stat(path)
        key = (path, info.st_size, info.st_mtime_ns)
        if key not in self._hashes:
            with open(path, "rb") as f:
                data = f.read()
            if ImageEncryptionService.format_of(data) == "plaintext":
                raise SnapshotError("A stored photo is not encrypted, so it was not copied out.")
            self._hashes[key] = hashlib.sha256(data).hexdigest()
        return self._hashes[key]

    def _database_copy(self):
        """(database bytes, photo names, people left out) without people on the older consent."""
        conn = connect(":memory:")
        try:
            source = connect(self.app.config["DATABASE_PATH"])
            try:
                source.backup(conn)
            finally:
                source.close()
            left_out = [
                row[0]
                for row in conn.execute(
                    "SELECT id FROM persons WHERE consent_policy_hash IS NOT ?", (ConsentService.POLICY_HASH_OFFSITE,)
                )
            ]
            for person_id in left_out:
                conn.execute("DELETE FROM recognition_logs WHERE person_id = ?", (person_id,))
                conn.execute("DELETE FROM persons WHERE id = ?", (person_id,))
            conn.commit()
            names = [os.path.basename(row[0]) for row in conn.execute("SELECT file_path FROM facial_images")]
            people = int(conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0])
            return conn.serialize(), names, people, len(left_out)
        finally:
            conn.close()

    def _upload(self) -> bool:
        database, names, people, self._left_out = self._database_copy()
        folder = self.app.config["UPLOAD_DIR"]
        photos = {name: self._photo_hash(os.path.join(folder, name)) for name in names}
        self._hashes = {k: v for k, v in self._hashes.items() if os.path.basename(k[0]) in photos}
        key = ImageEncryptionService.get_keyring().primary
        db_sha256 = hashlib.sha256(database).hexdigest()
        manifest = backup_service.sign_manifest(
            {
                "format_version": 1,
                "kind": "aarvi-offsite-copy",
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "db_sha256": db_sha256,
                "person_count": people,
                "photo_key_id": key.key_id_hex,
                "files": {f"faces/{name}": sha256 for name, sha256 in photos.items()},
            },
            key,
        )
        sealed = seal(zlib.compress(database, 1), _DB_MAGIC, _DB_LABEL, db_sha256.encode("ascii"), key=key)

        def read_photo(name: str) -> bytes:
            with open(os.path.join(folder, name), "rb") as f:
                data = f.read()
            if hashlib.sha256(data).hexdigest() != photos[name]:
                raise FileNotFoundError(name)  # replaced since it was listed: start again
            return data

        return self.store.save(self.owner, json.dumps(manifest), sealed, photos, read_photo)

    def save(self) -> str:
        """Copy out what changed. SAVED, PARTIAL (people on the older consent left out) or PENDING."""
        with self._lock:
            if self._replaced:
                return PENDING
            try:
                with self.app.app_context():
                    version = self._data_version()
                    if version != self._saved_version:
                        try:
                            owned = self._upload()
                        except FileNotFoundError:  # a photo was erased meanwhile
                            version = self._data_version()
                            owned = self._upload()
                        if not owned:
                            self._replaced = True
                            logger.error("A newer server owns the outside copy; changes here are no longer saved.")
                            return PENDING
                        self._saved_version = version
                        self._last_save = time.monotonic()
                self._failed = False
            except Exception as exc:
                self._failed = True
                logger.error("Saving the outside copy failed (%s); retrying every minute.", type(exc).__name__)
                return PENDING
            return PARTIAL if self._left_out else SAVED

    # ---- Background ---------------------------------------------------------------

    def tick(self) -> None:
        """Retry a failed save each minute; otherwise save new history every ten."""
        if self._failed or self._saved_version is None or time.monotonic() - self._last_save >= HISTORY_SECONDS:
            self.save()

    def _loop(self) -> None:
        while not self._stop.wait(RETRY_SECONDS):
            self.tick()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="aarvi-offsite", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Final save at shutdown; runs once."""
        if self._stop.is_set():
            return
        self._stop.set()
        self.save()
        with self._lock:
            if self._watch is not None:
                self._watch.close()
                self._watch = None


def copies_offsite(view):
    """For routes that change stored data: save the outside copy before answering."""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        response = make_response(view(*args, **kwargs))
        service = current_app.extensions.get(EXTENSION_KEY)
        if service is not None and response.status_code < 400:
            response.headers[BACKUP_HEADER] = service.save()
        return response

    wrapper.copies_offsite = True
    return wrapper


def start_offsite_snapshot(app: Flask) -> None:
    """Restore and claim the outside copy when SNAPSHOT_DATABASE_URL is set."""
    url = app.config.get("SNAPSHOT_DATABASE_URL")
    if not url:
        return
    service = OffsiteSnapshotService(app, PostgresStore(url, app.config.get("SNAPSHOT_DATABASE_CA_CERT") or ""))
    service.prepare()
    app.extensions[EXTENSION_KEY] = service
    if not app.config.get("TESTING"):
        service.start()
        atexit.register(service.stop)
