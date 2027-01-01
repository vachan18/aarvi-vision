"""The encrypted copy in an outside database (app/services/offsite_snapshot_service.py).

Runs against a real PostgreSQL when TEST_SNAPSHOT_DATABASE_URL is set (CI does), and
always against an in-memory store with the same rules.
"""
import os
import shutil

import pytest

from app import create_app
from app.config import TestingConfig
from app.db import get_db
from app.services import offsite_snapshot_service as offsite
from app.services.consent_service import ConsentService
from app.services.person_service import PersonService
from app.services.recognition_log_service import RecognitionLogService

PG_URL = os.environ.get("TEST_SNAPSHOT_DATABASE_URL")
KEY = "test-encryption-key-of-at-least-32-characters"


class MemoryStore:
    def __init__(self):
        self.version, self.owner, self.manifest, self.database, self.photos = 0, None, None, None, {}
        self.sent, self.down = [], False

    def _check(self):
        if self.down:
            raise ConnectionError("password=hunter2")

    def setup(self):
        self._check()

    def head(self):
        self._check()
        return offsite.Head(self.version, self.owner, self.manifest is not None)

    def download(self, on_photo):
        self._check()
        for name, (_sha, data) in sorted(self.photos.items()):
            on_photo(name, data)
        return self.version, self.manifest, self.database

    def claim(self, owner, version):
        self._check()
        if version != self.version:
            return False
        self.owner = owner
        return True

    def save(self, owner, manifest, database, photos, read_photo):
        self._check()
        if owner != self.owner:
            return False
        new = {n: (sha, read_photo(n)) for n, sha in photos.items() if self.photos.get(n, ("",))[0] != sha}
        self.sent = sorted(new)
        kept = {n: v for n, v in self.photos.items() if n in photos and n not in new}
        self.photos, self.manifest, self.database = {**kept, **new}, manifest, database
        self.version += 1
        return True


class RecordingPostgres(offsite.PostgresStore):
    """The real store; ``down`` and ``sent`` as in MemoryStore."""

    def __init__(self, url):
        super().__init__(url)
        self.sent, self.down = [], False

    def _transaction(self):
        if self.down:
            raise ConnectionError("password=hunter2")
        return super()._transaction()

    def save(self, owner, manifest, database, photos, read_photo):
        sent = []
        result = super().save(owner, manifest, database, photos, lambda n: (sent.append(n), read_photo(n))[1])
        self.sent = sorted(sent)
        return result

    @property
    def photos(self):
        with self._transaction() as cur:
            cur.execute("SELECT name, sha256, data FROM aarvi_private.photo")
            return {n: (s, bytes(d)) for n, s, d in cur.fetchall()}

    @property
    def manifest(self):
        return self._column("manifest")

    @property
    def database(self):
        return bytes(self._column("database"))

    def _column(self, name):
        with self._transaction() as cur:
            cur.execute(f"SELECT {name} FROM aarvi_private.snapshot")
            return cur.fetchone()[0]


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.skipif(not PG_URL, reason="no database"))])
def store(request, monkeypatch):
    if request.param == "memory":
        instance = MemoryStore()
    else:
        instance = RecordingPostgres(PG_URL)
        with instance._transaction() as cur:
            cur.execute("DROP SCHEMA IF EXISTS aarvi_private CASCADE")
    monkeypatch.setattr(offsite, "PostgresStore", lambda url, ca: instance)
    monkeypatch.setattr(offsite, "START_TIMEOUT_SECONDS", 0)
    return instance


@pytest.fixture()
def start(tmp_path, store):
    """start("a") starts a server on data folder a; another name is a fresh, empty disk."""

    def _start(name, key=KEY, url="postgresql://u:p@db.example/x"):
        class Cfg(TestingConfig):
            DATA_DIR = str(tmp_path / name)
            DATABASE_PATH = str(tmp_path / name / "app.db")
            UPLOAD_DIR = str(tmp_path / name / "faces")
            ENCRYPTION_KEY = key
            SNAPSHOT_DATABASE_URL = url

        return create_app(Cfg)

    return _start


@pytest.fixture()
def register(valid_face):
    def _register(app, name="Asha Rao", photos=1):
        import io

        data = {"name": name, "consent": "true", "images": [(io.BytesIO(valid_face), f"{i}.jpg") for i in range(photos)]}
        return app.test_client().post("/api/persons", data=data)

    return _register


@pytest.fixture()
def valid_face():
    path = os.path.join(os.path.dirname(__file__), "data", "sample_face.jpg")
    with open(path, "rb") as f:
        return f.read()


def names(app):
    with app.app_context():
        return sorted(p["name"] for p in PersonService.list_persons())


def service(app):
    return app.extensions[offsite.EXTENSION_KEY]


def test_a_person_survives_the_loss_of_the_disk(start, register, tmp_path):
    first = start("a")
    response = register(first, photos=2)
    assert response.status_code == 201 and response.headers[offsite.BACKUP_HEADER] == offsite.SAVED
    person = response.get_json()["person"]
    photo = first.test_client().get(f"/api/persons/{person['id']}/image").data

    second = start("b")
    assert names(second) == ["Asha Rao"]
    assert second.test_client().get(f"/api/persons/{person['id']}/image").data == photo
    with second.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM face_embeddings").fetchone()[0] == 2
    assert not [n for n in os.listdir(tmp_path / "b") if n.startswith(".restore-")]


def test_an_erased_person_leaves_the_copy(start, register, store):
    app = start("a")
    person = register(app).get_json()["person"]
    assert len(store.photos) == 1
    assert app.test_client().post(f"/api/persons/{person['id']}/consent/withdraw").status_code == 200
    assert store.photos == {}
    assert names(start("b")) == []


def test_only_new_photos_are_sent(start, register, store):
    app = start("a")
    register(app, "One")
    register(app, "Two")
    assert len(store.sent) == 1 and len(store.photos) == 2
    person = app.test_client().get("/api/persons").get_json()["persons"][0]
    app.test_client().put(f"/api/persons/{person['id']}", json={"name": "Renamed"})
    assert store.sent == []


def test_the_provider_sees_no_name_or_photo(start, register, store, valid_face):
    register(start("a"), "Zyxwvut Qponm")
    seen = store.database + store.manifest.encode() + b"".join(data for _sha, data in store.photos.values())
    assert b"Zyxwvut" not in seen and b"SQLite format" not in seen
    assert all(not data.startswith(b"\xff\xd8") for _sha, data in store.photos.values())


def test_a_failed_save_is_reported_and_retried(start, register, store, caplog):
    app = start("a")
    store.down = True
    response = register(app)
    assert response.status_code == 201
    assert response.headers[offsite.BACKUP_HEADER] == offsite.PENDING
    assert "hunter2" not in caplog.text
    store.down = False
    service(app).tick()
    assert names(start("b")) == ["Asha Rao"]


def test_start_is_refused_when_the_copy_cannot_be_read(start, register, store):
    register(start("a"))
    store.down = True
    with pytest.raises(offsite.SnapshotError) as error:
        start("b")
    assert "hunter2" not in str(error.value)


def test_a_wrong_key_refuses_to_start_and_keeps_the_copy(start, register, store):
    app = start("a")
    register(app)
    with pytest.raises(offsite.SnapshotError):
        start("b", key="another-encryption-key-of-at-least-32-chars")
    assert service(app).save() == offsite.SAVED  # the running server still owns the copy
    assert names(start("c")) == ["Asha Rao"]


def test_a_replaced_server_cannot_overwrite_the_new_one(start, register):
    old = start("a")
    register(old, "Before")
    new = start("b")
    assert register(old, "Too Late").headers[offsite.BACKUP_HEADER] == offsite.PENDING
    register(new, "After")
    assert names(start("c")) == ["After", "Before"]


def test_a_save_during_the_restore_is_not_lost(start, register, store, monkeypatch):
    old = start("a")
    register(old, "First")
    claim, raced = store.claim, []

    def claim_after_a_late_save(owner, version):
        if not raced:
            raced.append(1)
            register(old, "Second")
        return claim(owner, version)

    monkeypatch.setattr(store, "claim", claim_after_a_late_save)
    assert names(start("b")) == ["First", "Second"]


def test_a_restart_on_the_same_disk_keeps_its_own_data(start, register, store):
    app = start("a")
    register(app, "Saved")
    store.down = True
    register(app, "Not Saved Yet")
    store.down = False
    again = start("a")
    assert names(again) == ["Not Saved Yet", "Saved"]
    service(again).tick()
    assert names(start("b")) == ["Not Saved Yet", "Saved"]


def test_an_erasure_that_was_not_saved_is_not_undone_by_a_restart(start, register, store):
    app = start("a")
    person = register(app).get_json()["person"]
    store.down = True
    app.test_client().delete(f"/api/persons/{person['id']}")
    store.down = False
    assert names(start("a")) == []


def test_a_server_with_other_people_cannot_take_over_the_copy(start, register, tmp_path):
    register(start("other", url=None), "Local Person")
    register(start("a"), "Live Person")
    with pytest.raises(offsite.SnapshotError, match="its own people"):
        start("other")
    assert names(start("c")) == ["Live Person"]


def test_people_on_the_older_consent_are_left_out(start, register, store):
    register(start("a", url=None), "Old Consent")
    app = start("a")
    response = register(app, "New Consent")
    assert response.headers[offsite.BACKUP_HEADER] == offsite.PARTIAL
    assert len(store.photos) == 1
    assert names(app) == ["New Consent", "Old Consent"]
    assert names(start("b")) == ["New Consent"]


def test_consent_text_matches_where_the_data_goes(start, register):
    for name, url, version in (("a", None, "v1.0"), ("b", "postgresql://u:p@db.example/x", "v2.0")):
        app = start(name, url=url)
        person = register(app).get_json()["person"]
        consent = app.test_client().get(f"/api/persons/{person['id']}/consent").get_json()["consent"]
        assert consent["consent_version"] == version and consent["verified"] is True
        assert ("external database provider" in consent["policy_text"]) is (url is not None)
        assert app.test_client().get("/api/auth/status").get_json()["offsite_copy"] is (url is not None)


def test_history_is_saved_by_the_timer_and_at_shutdown(start, register, store, monkeypatch):
    app = start("a")
    person = register(app).get_json()["person"]
    with app.app_context():
        RecognitionLogService.log_recognition(person_id=person["id"], confidence=0.9, expression="Happy", force=True)
    before = service(app).store.head().version
    service(app).tick()
    assert store.head().version == before  # not yet due
    service(app).stop()
    assert store.head().version == before + 1
    service(app).stop()
    assert store.head().version == before + 1


def test_an_unchanged_database_is_not_sent_again(start, register, store):
    app = start("a")
    register(app)
    before = store.head().version
    assert service(app).save() == offsite.SAVED
    assert store.head().version == before


def test_a_damaged_copy_refuses_to_start(start, register, store, tmp_path):
    register(start("a"))
    real = store.download

    def damaged(on_photo):
        return real(lambda name, data: on_photo(name, data[:-1] + bytes([data[-1] ^ 1])))

    store.download = damaged
    with pytest.raises(offsite.SnapshotError, match="could not be restored"):
        start("b")
    shutil.rmtree(tmp_path / "b")


@pytest.mark.parametrize(
    "url", ["mysql://u:p@h/d", "postgresql://h/d", "postgresql://u:p@db.example/d?sslmode=disable", "postgresql://u:p@h:x/d"]
)
def test_unsafe_or_invalid_addresses_are_refused_without_showing_them(url):
    with pytest.raises(offsite.SnapshotError) as error:
        offsite.PostgresStore(url)
    assert "u:p@" not in str(error.value)


def test_the_connection_checks_the_certificate_and_host():
    context = offsite.PostgresStore("postgresql://u:p%40ss@db.example/d?sslmode=require")._params["ssl_context"]
    assert context.check_hostname and context.verify_mode.name == "CERT_REQUIRED"
    with pytest.raises(offsite.SnapshotError, match="PEM"):
        offsite.PostgresStore("postgresql://u:p@db.example/d", "not a certificate")


def test_every_route_that_changes_data_saves_the_copy(app):
    unchanged = {
        "liveness_challenge", "liveness_verify", "recognize", "clear_diagnostics_cache", "dismiss_unknown_suggestion",
        "clear_unknown_suggestions", "run_performance_benchmark", "admin_login", "admin_logout", "api_key_login",
        "api_key_logout",
    }
    missing = {
        rule.endpoint
        for rule in app.url_map.iter_rules()
        if rule.methods & {"POST", "PUT", "PATCH", "DELETE"}
        and not getattr(app.view_functions[rule.endpoint], "copies_offsite", False)
        and rule.endpoint.split(".")[-1] not in unchanged
    }
    assert missing == set()


def test_policy_hashes_differ():
    assert ConsentService.POLICY_HASH != ConsentService.POLICY_HASH_OFFSITE


def test_classic_pages_say_where_the_data_goes(start):
    for name, url in (("a", None), ("b", "postgresql://u:p@db.example/x")):
        page = start(name, url=url).test_client().get("/register").get_data(as_text=True)
        assert ("never sent to a third-party service" in page) is (url is None)
        assert ("encrypted copy" in page) is (url is not None)


def test_the_web_server_saves_once_more_when_it_stops(start, register, store):
    import runpy
    import types

    app = start("a")
    register(app)
    with app.app_context():
        RecognitionLogService.log_recognition(person_id=None, confidence=0.1, expression="Neutral", force=True)
    before = store.head().version
    conf = runpy.run_path(os.path.join(os.path.dirname(__file__), "..", "gunicorn.conf.py"))
    conf["worker_exit"](types.SimpleNamespace(log=None), types.SimpleNamespace(wsgi=app))
    assert store.head().version == before + 1
