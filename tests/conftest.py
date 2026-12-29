import io
import uuid
from PIL import Image
import pytest

from app import create_app
from app.config import TestingConfig


@pytest.fixture()
def app(tmp_path):
    """Create a test application instance with temporary database and uploads directory."""
    class IsolatedTestingConfig(TestingConfig):
        DATA_DIR = str(tmp_path / "data")
        DATABASE_PATH = str(tmp_path / "data" / "test.db")
        UPLOAD_DIR = str(tmp_path / "data" / "faces")

    return create_app(IsolatedTestingConfig)


@pytest.fixture()
def client(app):
    """Test client for HTTP requests."""
    return app.test_client()


ADMIN_TEST_PASSCODE = "supersecretadmin123"


@pytest.fixture()
def protected_app(tmp_path):
    """App instance with ADMIN_PASSCODE configured (admin protection enabled)."""
    class ProtectedTestingConfig(TestingConfig):
        ADMIN_PASSCODE = ADMIN_TEST_PASSCODE
        DATA_DIR = str(tmp_path / "data_prot")
        DATABASE_PATH = str(tmp_path / "data_prot" / "test_prot.db")
        UPLOAD_DIR = str(tmp_path / "data_prot" / "faces")

    return create_app(ProtectedTestingConfig)


@pytest.fixture()
def protected_client(protected_app):
    """Test client for an app with ADMIN_PASSCODE enabled and no admin session."""
    from app.db import get_db

    with protected_app.test_client() as c:
        with protected_app.app_context():
            get_db()
        yield c


@pytest.fixture()
def sample_image_bytes():
    """Generate a valid 100x100 RGB JPEG image in memory."""
    buf = io.BytesIO()
    img = Image.new("RGB", (100, 100), color=(73, 109, 137))
    img.save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture()
def sample_png_bytes():
    """Generate a valid 80x80 RGBA PNG image in memory."""
    buf = io.BytesIO()
    img = Image.new("RGBA", (80, 80), color=(255, 120, 0, 255))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def sample_webp_bytes():
    """Generate a valid 80x80 RGB WEBP image in memory."""
    buf = io.BytesIO()
    img = Image.new("RGB", (80, 80), color=(50, 150, 50))
    img.save(buf, format="WEBP")
    return buf.getvalue()


@pytest.fixture()
def sample_face_bytes():
    """Load a real valid portrait containing a detectable human face."""
    face_path = "tests/data/sample_face.jpg"
    with open(face_path, "rb") as f:
        return f.read()


@pytest.fixture()
def verified_liveness(monkeypatch):
    """Provide deterministic verified proofs for recognition-pipeline integration tests.

    The challenge/PAD decision itself is covered by test_liveness_service.py and
    test_liveness_api.py; this fixture isolates downstream identity behavior.
    """
    from app.services.liveness_service import FrameLivenessResult

    proof_ids = {}

    class VerifiedLiveness:
        def verify_frame(self, stream_key, image_bgr, detected_faces):
            if stream_key is None or not detected_faces:
                return FrameLivenessResult(status="required")

            from app.services.face_recognizer import get_face_recognizer

            proof_id = proof_ids.setdefault(stream_key, f"test-proof-{uuid.uuid4().hex}")
            embedding = get_face_recognizer().extract_feature(image_bgr, detected_faces[0]["raw_face"])
            return FrameLivenessResult(
                status="verified",
                target_index=0,
                embedding=embedding,
                proof_id=proof_id,
            )

    service = VerifiedLiveness()
    monkeypatch.setattr("app.services.recognition_service.get_liveness_service", lambda: service)

