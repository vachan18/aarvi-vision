"""Stored face photos never keep EXIF/GPS or other identifying metadata ([N1] #116)."""
import io
import zipfile

from PIL import Image, PngImagePlugin

from app.services.image_encryption_service import ImageEncryptionService
from app.services.person_service import PersonService
from app.validators import strip_image_metadata, validate_image_bytes

GPS_IFD = 0x8825
ORIENTATION = 0x0112


def _jpeg_with_exif(size=(60, 40), orientation=None) -> bytes:
    img = Image.new("RGB", size, (120, 90, 60))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif[0x0131] = "Camera App 1.0"  # Software
    exif.get_ifd(GPS_IFD)[2] = (12.0, 58.0, 0.0)  # GPSLatitude
    if orientation:
        exif[ORIENTATION] = orientation
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def _has_exif(data: bytes) -> bool:
    with Image.open(io.BytesIO(data)) as img:
        return "exif" in img.info or len(img.getexif()) > 0


def test_jpeg_exif_and_gps_are_removed():
    original = _jpeg_with_exif()
    assert _has_exif(original)
    cleaned, ext, meta = validate_image_bytes(original, filename="phone.jpg")
    assert ext == "jpg"
    assert not _has_exif(cleaned)
    assert b"PhoneMaker" not in cleaned
    assert meta["size_bytes"] == len(cleaned)


def test_orientation_is_applied_before_it_is_removed():
    # Orientation 6 = rotate 90 degrees clockwise to display upright.
    cleaned = strip_image_metadata(_jpeg_with_exif(size=(60, 40), orientation=6))
    with Image.open(io.BytesIO(cleaned)) as img:
        assert img.size == (40, 60)
        assert len(img.getexif()) == 0


def test_png_text_chunks_are_removed():
    info = PngImagePlugin.PngInfo()
    info.add_text("Author", "Someone Identifiable")
    out = io.BytesIO()
    Image.new("RGB", (32, 32), (10, 20, 30)).save(out, format="PNG", pnginfo=info)
    cleaned = strip_image_metadata(out.getvalue())
    assert b"Someone Identifiable" not in cleaned
    with Image.open(io.BytesIO(cleaned)) as img:
        assert not img.text


def test_image_without_metadata_is_kept_byte_for_byte(sample_image_bytes):
    assert strip_image_metadata(sample_image_bytes) == sample_image_bytes


def test_batch_enrolment_stores_photos_without_exif(app, client):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("Exif Person/photo.jpg", _jpeg_with_exif())
    archive.seek(0)
    resp = client.post(
        "/api/people/batch",
        data={"batch": (archive, "a.zip"), "consent": "true", "require_face": "false"},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200, resp.get_json()
    pid = resp.get_json()["results"][0]["person_id"]
    with app.app_context():
        path, _ = PersonService.get_person_image_file(pid)
        stored = ImageEncryptionService.read_image_file(path)
    assert path.endswith(".jpg") and not path.endswith("..jpg")
    assert not _has_exif(stored)
