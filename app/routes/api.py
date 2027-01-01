"""JSON API endpoints for health check, person registration, and real-time face recognition."""
import base64
import io
import os
import re
import time
from datetime import datetime, timezone

import cv2
import numpy as np
from flask import Blueprint, Response, current_app, jsonify, request, send_file

from app.services.expressions import ModelNotLoadedError as FERModelNotLoadedError
from app.services.face_detector import ModelNotLoadedError
from app.services.person_service import ERASE_REASON_CONSENT_WITHDRAWN, PersonService
from app.services.recognition_log_service import RecognitionLogService
from app.services.recognition_service import RecognitionService
from app.validators import (
    ValidationError,
    validate_consent,
    validate_image_bytes,
    validate_image_file,
    validate_person_name,
)
from app.auth import (
    ADMIN_SCOPE,
    API_SCOPE,
    LEGACY_ADMIN_COOKIE,
    admin_exempt,
    admin_required,
    admin_token_header_enabled,
    audit_event,
    end_session,
    has_admin_credential,
    has_api_session,
    has_session,
    is_admin_authenticated,
    is_authenticated,
    issue_admin_token,
    start_session,
    verify_admin_passcode,
    verify_api_key,
)
from app.services.benchmark_service import BenchmarkService
from app.services.consent_service import ConsentService
from app.services.offsite_snapshot_service import copies_offsite
from app.services.event_bus import SubscriberLimitReached, get_event_bus
from app.services.frame_queue import FrameQueueFullError, get_frame_queue
from app.services.image_encryption_service import ImageEncryptionService
from app.services.liveness_service import (
    MAX_CHALLENGE_FRAMES,
    MIN_CHALLENGE_FRAMES,
    LivenessModelNotLoadedError,
    get_liveness_service,
)
from app.services.migration_service import MigrationService
from app.services.rate_limiter import (
    LockoutPolicy,
    client_bucket_key,
    get_client_identifier,
    get_login_guard,
    rate_limit,
    too_many_requests,
)
from app.services.retention_service import RetentionService

api_bp = Blueprint("api", __name__)

# Room for multipart boundaries and form fields around an uploaded archive.
_MULTIPART_OVERHEAD = 1024 * 1024

# A live camera session's id, chosen by the client (#92).
_STREAM_ID_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")
_CHALLENGE_ID_RE = re.compile(r"[A-Za-z0-9_-]{24,64}")
# Both live pages send 128 random bits as 32 hex characters.
_UNGUESSABLE_STREAM_ID_LENGTH = 32


def _live_stream_key(stream_id: str) -> tuple:
    """The key of one camera stream's live check, proof and name tracks.

    A long random id is its own secret, so it works alone: a phone that changes network
    (or a proxy that reports another address) keeps its live check. A shorter id could be
    guessed, so it stays bound to the client address.
    """
    if len(stream_id) >= _UNGUESSABLE_STREAM_ID_LENGTH:
        return ("", stream_id)
    return (get_client_identifier(), stream_id)


_MAX_LIVENESS_FRAME_PIXELS = 2_000_000
_MAX_LIVENESS_FRAME_SIDE = 640


def _error_response(message: str, code: int = 400):
    return jsonify({"status": "error", "error": {"code": code, "message": message}}), code


def _decode_liveness_frames(encoded_frames):
    """Validate and decode a bounded challenge sequence into transient BGR arrays."""
    if not isinstance(encoded_frames, list) or not MIN_CHALLENGE_FRAMES <= len(encoded_frames) <= MAX_CHALLENGE_FRAMES:
        raise ValidationError(
            f"A liveness challenge requires {MIN_CHALLENGE_FRAMES}-{MAX_CHALLENGE_FRAMES} frames."
        )

    max_image_bytes = current_app.config.get("MAX_IMAGE_SIZE_BYTES", 5 * 1024 * 1024)
    frames = []
    for index, encoded in enumerate(encoded_frames):
        if not isinstance(encoded, str):
            raise ValidationError(f"Liveness frame {index + 1} must be a base64 image.")
        if encoded.startswith("data:"):
            header, separator, encoded = encoded.partition(",")
            if not separator or not re.fullmatch(
                r"data:image/(jpeg|png|webp);base64", header, re.IGNORECASE
            ):
                raise ValidationError(f"Liveness frame {index + 1} has an invalid data URL.")
        try:
            raw_bytes = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValidationError(f"Liveness frame {index + 1} has invalid base64 data.") from exc
        if not raw_bytes or len(raw_bytes) > max_image_bytes:
            raise ValidationError(f"Liveness frame {index + 1} is empty or too large.")
        clean_bytes, _extension, metadata = validate_image_bytes(
            raw_bytes,
            f"liveness_{index + 1}.jpg",
            max_image_bytes,
            {"jpg", "jpeg", "png", "webp"},
        )
        if metadata["width"] * metadata["height"] > _MAX_LIVENESS_FRAME_PIXELS:
            raise ValidationError(f"Liveness frame {index + 1} dimensions are too large.")
        frame = cv2.imdecode(np.frombuffer(clean_bytes, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValidationError(f"Liveness frame {index + 1} could not be decoded.")
        height, width = frame.shape[:2]
        long_side = max(height, width)
        if long_side > _MAX_LIVENESS_FRAME_SIDE:
            scale = _MAX_LIVENESS_FRAME_SIDE / float(long_side)
            frame = cv2.resize(
                frame,
                (max(1, round(width * scale)), max(1, round(height * scale))),
                interpolation=cv2.INTER_AREA,
            )
        frames.append(frame)
    return frames


def _publish_database_updated(action: str, **fields: object) -> None:
    """Tell live clients that people data changed, so other tabs refresh (#169).

    React ``useLivePeopleRefresh`` and classic ``manage.js`` refetch on any
    ``database_updated`` event. Payloads carry ids and counts, never names.
    """
    get_event_bus().publish("database_updated", {"action": action, **fields})


@api_bp.get("/health")
def health():
    """Health check endpoint reporting system status and Phase 7 capabilities."""
    return jsonify(
        {
            "status": "ok",
            "app": current_app.config["APP_NAME"],
            "product": current_app.config.get("PRODUCT_NAME", "AARVI"),
            "brand_descriptor": current_app.config.get(
                "BRAND_DESCRIPTOR", "AI-Powered Assistive Vision Technology"
            ),
            "tagline": current_app.config.get("BRAND_TAGLINE", "Your vision companion"),
            "version": current_app.config["APP_VERSION"],
            "phase": current_app.config["PHASE"],
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "capabilities": {
                "camera_preview": True,
                "face_detection": True,
                "face_recognition": True,
                "liveness_detection": True,
                "expression_analysis": True,
                "speech_feedback": True,
                "database": True,
            },
        }
    )


@api_bp.get("/health/ready")
def health_ready():
    """Readiness probe for the container and Render ([I6] #211).

    Ready means: the database answers, the data directory is writable and the
    face models load. The body never says which check failed (the log does),
    because the probe is reachable without the API key.
    """
    problems = []
    try:
        from app.db import get_db

        get_db().execute("SELECT 1").fetchone()
    except Exception:
        problems.append("database")
    data_dir = current_app.config.get("DATA_DIR") or os.path.dirname(current_app.config["DATABASE_PATH"])
    if not (os.path.isdir(data_dir) and os.access(data_dir, os.W_OK)):
        problems.append("data directory not writable")
    try:
        from app.services.face_detector import get_face_detector
        from app.services.face_recognizer import get_face_recognizer
        from app.services.liveness_service import get_liveness_service

        get_face_detector()
        get_face_recognizer()
        get_liveness_service()
    except Exception:
        problems.append("face models")
    if problems:
        current_app.logger.error("Readiness check failed: %s", ", ".join(problems))
        return jsonify({"status": "not_ready"}), 503
    return jsonify({"status": "ready"}), 200


@api_bp.get("/persons")
@admin_required
def list_persons():
    """List registered people with optional ?q= search filtering."""
    query = request.args.get("q", "").strip()
    persons = PersonService.list_persons(query if query else None)
    return jsonify({"status": "ok", "count": len(persons), "persons": persons})


@api_bp.post("/persons")
@admin_required
@rate_limit(window_seconds=60.0)
@copies_offsite
def create_person():
    """Register a new person with name, biometric consent, and 1 to 5 facial images ([C2] Issue #27, [E4] Issue #56, [E5] Issue #57)."""
    is_guest = False
    expires_in_days = None
    expires_at = None

    if request.is_json:
        data = request.get_json(silent=True) or {}
        name_raw = data.get("name")
        consent_raw = data.get("consent")
        images_raw = data.get("images") or data.get("image")
        if isinstance(images_raw, str):
            images_raw = [images_raw]
        is_guest_raw = data.get("is_guest")
        expires_in_days = data.get("expires_in_days")
        expires_at = data.get("expires_at")
    else:
        data = {}
        name_raw = request.form.get("name")
        consent_raw = request.form.get("consent")
        # Support multiple photos via getlist or individual keys
        images_raw = request.files.getlist("images")
        if not images_raw:
            images_raw = request.files.getlist("image")
        if not images_raw and "image" in request.files:
            images_raw = [request.files["image"]]
        is_guest_raw = request.form.get("is_guest")
        expires_in_days = request.form.get("expires_in_days")
        expires_at = request.form.get("expires_at")

    if is_guest_raw is not None:
        if isinstance(is_guest_raw, bool):
            is_guest = is_guest_raw
        else:
            is_guest = str(is_guest_raw).strip().lower() in ("true", "1", "yes", "on")

    if expires_in_days is not None and str(expires_in_days).strip() != "":
        try:
            expires_in_days = int(expires_in_days)
        except (ValueError, TypeError):
            expires_in_days = None

    if expires_at is not None and str(expires_at).strip() != "":
        expires_at = str(expires_at).strip()
    else:
        expires_at = None

    client_ip = get_client_identifier()

    try:
        name = validate_person_name(name_raw)
        validate_consent(consent_raw)

        if not images_raw or not any(images_raw):
            return _error_response("An image file is required.", 400)

        max_size = current_app.config.get("MAX_IMAGE_SIZE_BYTES", 5 * 1024 * 1024)
        allowed_exts = current_app.config.get(
            "ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp"}
        )

        validated_photos = []
        for idx, item in enumerate(images_raw):
            if not item:
                continue
            if isinstance(item, str):
                b64_content = item
                if "," in b64_content:
                    b64_content = b64_content.split(",", 1)[1]
                try:
                    raw_b = base64.b64decode(b64_content)
                except Exception:
                    return _error_response(f"Invalid base64 encoding in photo {idx + 1}.", 400)
                img_bytes, ext, metadata = validate_image_bytes(
                    raw_b, f"photo_{idx + 1}.jpg", max_size, allowed_exts
                )
            else:
                img_bytes, ext, metadata = validate_image_file(item, max_size, allowed_exts)

            pose_val = request.form.get(f"pose_{idx}") or (
                data.get(f"pose_{idx}") if request.is_json else None
            )
            if pose_val:
                metadata["pose"] = pose_val

            validated_photos.append((img_bytes, ext, metadata))

        if not validated_photos:
            return _error_response("An image file is required.", 400)

        if len(validated_photos) > 5:
            return _error_response("Maximum 5 photos allowed per person enrollment.", 400)

        person = PersonService.create_person(
            name=name,
            photos=validated_photos,
            is_guest=is_guest,
            expires_in_days=expires_in_days,
            expires_at=expires_at,
            client_ip=client_ip,
        )

    except ValidationError as exc:
        return _error_response(str(exc), 400)
    except Exception:
        current_app.logger.exception("Unexpected error during person creation.")
        return _error_response("Could not save person profile. Please try again.", 500)

    get_event_bus().publish("person_created", {"person_id": person["id"]})  # ids only, never names (#116)

    return (
        jsonify({"status": "ok", "message": "Person registered successfully.", "person": person}),
        201,
    )


@api_bp.get("/persons/<int:person_id>")
@admin_required
def get_person(person_id: int):
    """Retrieve a single person's profile."""
    person = PersonService.get_person(person_id)
    if not person:
        return _error_response("Person not found.", 404)
    return jsonify({"status": "ok", "person": person})


@api_bp.put("/persons/<int:person_id>")
@admin_required
@copies_offsite
def update_person(person_id: int):
    """Update a person's name."""
    if request.is_json:
        data = request.get_json(silent=True) or {}
        name_raw = data.get("name")
    else:
        name_raw = request.form.get("name")

    try:
        name = validate_person_name(name_raw)
    except ValidationError as exc:
        return _error_response(str(exc), 400)

    person = PersonService.update_person_name(person_id, name)
    if not person:
        return _error_response("Person not found.", 404)

    _publish_database_updated("person_updated", person_id=person_id)
    return jsonify({"status": "ok", "message": "Person updated successfully.", "person": person})


@api_bp.post("/persons/<int:person_id>/image")
@admin_required
@copies_offsite
def replace_person_image(person_id: int):
    """Replace one of a person's facial images and regenerate its embedding.

    The optional ``image_id`` form field picks the photo; without it the
    person's first photo is replaced.
    """
    existing = PersonService.get_person(person_id)
    if not existing:
        return _error_response("Person not found.", 404)

    image_id = None
    raw_image_id = request.form.get("image_id")
    if raw_image_id not in (None, ""):
        try:
            image_id = int(raw_image_id)
        except ValueError:
            return _error_response("image_id must be an integer.", 400)
        if image_id < 1:
            return _error_response("image_id must be a positive integer.", 400)

    file_storage = request.files.get("image")
    try:
        max_size = current_app.config.get("MAX_IMAGE_SIZE_BYTES", 5 * 1024 * 1024)
        allowed_exts = current_app.config.get(
            "ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp"}
        )
        img_bytes, ext, metadata = validate_image_file(file_storage, max_size, allowed_exts)
    except ValidationError as exc:
        return _error_response(str(exc), 400)

    try:
        person = PersonService.replace_person_image(
            person_id, img_bytes, ext, metadata, image_id=image_id
        )
    except ValidationError as exc:
        return _error_response(str(exc), 400)
    except Exception:
        current_app.logger.exception("Unexpected error during image replacement.")
        return _error_response("Could not update facial image. Please try again.", 500)

    if not person:
        if image_id is not None:
            return _error_response("Photo not found for this person.", 404)
        return _error_response("Person not found.", 404)

    _publish_database_updated("photo_replaced", person_id=person_id)
    return jsonify(
        {"status": "ok", "message": "Facial image updated successfully.", "person": person}
    )


@api_bp.delete("/persons/<int:person_id>")
@admin_required
@copies_offsite
def delete_person(person_id: int):
    """Delete a person, associated facial images, and feature embeddings."""
    deleted = PersonService.delete_person(person_id)
    if not deleted:
        return _error_response("Person not found.", 404)

    _publish_database_updated("person_deleted", person_id=person_id)
    return jsonify({"status": "ok", "message": "Person deleted successfully."})


@api_bp.post("/persons/<int:person_id>/consent/withdraw")
@admin_required
@copies_offsite
def withdraw_person_consent(person_id: int):
    """Record a withdrawal of biometric consent and erase the person completely ([H15] #207).

    Removes the profile, photos, embeddings and every history row with their
    face thumbnail, and keeps a tombstone without personal data so a backup
    restore cannot bring them back. The receipt carries no name.
    """
    receipt = PersonService.erase_person(person_id, ERASE_REASON_CONSENT_WITHDRAWN)
    if receipt is None:
        return _error_response("Person not found.", 404)

    _publish_database_updated("person_deleted", person_id=person_id)
    return jsonify(
        {
            "status": "ok",
            "message": "Consent withdrawn. The person's photos, face data and history were erased.",
            "erasure": receipt,
        }
    )


@api_bp.get("/persons/<int:person_id>/image")
@admin_required
def get_person_image(person_id: int):
    """Serve a person's registered facial image safely through an application route."""
    file_info = PersonService.get_person_image_file(person_id)
    if not file_info:
        return _error_response("Image not found.", 404)

    full_path, mime_type = file_info
    try:
        raw_bytes = ImageEncryptionService.read_image_file(full_path)
    except Exception:
        current_app.logger.exception("Failed to read image file %s", full_path)
        return _error_response("Could not read image file.", 500)

    resp = send_file(io.BytesIO(raw_bytes), mimetype=mime_type, max_age=0)
    resp.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@api_bp.get("/persons/<int:person_id>/images")
@admin_required
def list_person_images(person_id: int):
    """List all registered facial images for a person ([C2] Issue #27)."""
    person = PersonService.get_person(person_id)
    if not person:
        return _error_response("Person not found.", 404)
    images = PersonService.get_person_images(person_id)
    return jsonify({"status": "ok", "person_id": person_id, "images": images})


@api_bp.post("/persons/<int:person_id>/images")
@admin_required
@copies_offsite
def add_person_image(person_id: int):
    """Add an additional facial photo and embedding to an existing person ([C2] Issue #27)."""
    existing = PersonService.get_person(person_id)
    if not existing:
        return _error_response("Person not found.", 404)

    file_storage = request.files.get("image")
    if not file_storage and "images" in request.files:
        file_storage = request.files.get("images")

    raw_bytes = None
    if request.is_json:
        data = request.get_json(silent=True) or {}
        img_data = data.get("image")
        if img_data:
            if "," in img_data:
                img_data = img_data.split(",", 1)[1]
            try:
                raw_bytes = base64.b64decode(img_data)
            except Exception:
                return _error_response("Invalid base64 image data.", 400)

    try:
        max_size = current_app.config.get("MAX_IMAGE_SIZE_BYTES", 5 * 1024 * 1024)
        allowed_exts = current_app.config.get(
            "ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp"}
        )
        if raw_bytes is not None:
            img_bytes, ext, metadata = validate_image_bytes(
                raw_bytes, "photo.jpg", max_size, allowed_exts
            )
        else:
            img_bytes, ext, metadata = validate_image_file(file_storage, max_size, allowed_exts)

        pose_val = request.form.get("pose")
        if pose_val:
            metadata["pose"] = pose_val

        person = PersonService.add_person_photo(person_id, img_bytes, ext, metadata)
    except ValidationError as exc:
        return _error_response(str(exc), 400)
    except Exception:
        current_app.logger.exception("Unexpected error adding photo to person %s", person_id)
        return _error_response("Could not add photo. Please try again.", 500)

    _publish_database_updated("photo_added", person_id=person_id)
    return jsonify({"status": "ok", "message": "Photo added successfully.", "person": person})


@api_bp.get("/persons/<int:person_id>/images/<int:image_id>")
@admin_required
def get_specific_person_image(person_id: int, image_id: int):
    """Serve a specific registered facial image file ([C2] Issue #27)."""
    file_info = PersonService.get_person_image_by_id(person_id, image_id)
    if not file_info:
        return _error_response("Image not found.", 404)

    full_path, mime_type = file_info
    try:
        raw_bytes = ImageEncryptionService.read_image_file(full_path)
    except Exception:
        current_app.logger.exception("Failed to read image file %s", full_path)
        return _error_response("Could not read image file.", 500)

    resp = send_file(io.BytesIO(raw_bytes), mimetype=mime_type, max_age=0)
    resp.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@api_bp.delete("/persons/<int:person_id>/images/<int:image_id>")
@admin_required
@copies_offsite
def delete_specific_person_image(person_id: int, image_id: int):
    """Delete an individual facial image and its associated embedding ([C2] Issue #27)."""
    try:
        deleted = PersonService.delete_person_image(person_id, image_id)
    except ValidationError as exc:
        return _error_response(str(exc), 400)

    if not deleted:
        return _error_response("Image not found.", 404)

    _publish_database_updated("photo_deleted", person_id=person_id, image_id=image_id)
    return jsonify({"status": "ok", "message": "Photo deleted successfully."})


@api_bp.post("/liveness/challenge")
@admin_exempt
@rate_limit(window_seconds=1.0)
def liveness_challenge():
    """Issue a one-use, randomized action challenge bound to one client stream."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error_response("A JSON object with stream_id is required.", 400)
    stream_id = data.get("stream_id")
    if not isinstance(stream_id, str) or not _STREAM_ID_RE.fullmatch(stream_id):
        return _error_response("stream_id must be 8-64 letters, digits, '-' or '_'.", 400)

    try:
        challenge = get_liveness_service().issue_challenge(_live_stream_key(stream_id))
        return jsonify(challenge), 200
    except LivenessModelNotLoadedError:
        current_app.logger.exception("Liveness model is unavailable.")
        return _error_response("Live identity checks are temporarily unavailable.", 503)
    except Exception:
        current_app.logger.exception("Could not issue a liveness challenge.")
        return _error_response("Could not start the live identity check.", 500)


@api_bp.post("/liveness/verify")
@admin_exempt
@rate_limit(window_seconds=1.0)
def liveness_verify():
    """Verify a short sequence against the one-use server challenge."""
    data = request.get_json(silent=True)
    # After the body is read: a client must not gain time by holding the upload open.
    received_at = time.monotonic()
    if not isinstance(data, dict):
        return _error_response("A JSON object with stream_id, challenge_id and frames is required.", 400)
    stream_id = data.get("stream_id")
    challenge_id = data.get("challenge_id")
    if not isinstance(stream_id, str) or not _STREAM_ID_RE.fullmatch(stream_id):
        return _error_response("stream_id must be 8-64 letters, digits, '-' or '_'.", 400)
    if not isinstance(challenge_id, str) or not _CHALLENGE_ID_RE.fullmatch(challenge_id):
        return _error_response("challenge_id is invalid.", 400)
    try:
        frames = _decode_liveness_frames(data.get("frames"))
    except ValidationError as exc:
        return _error_response(str(exc), 400)

    client_id = get_client_identifier()
    stream_key = _live_stream_key(stream_id)
    app_obj = current_app._get_current_object()
    try:
        def _do_verification():
            with app_obj.app_context():
                return get_liveness_service().verify_challenge(
                    stream_key, challenge_id, frames, received_at=received_at
                )

        result = get_frame_queue().submit_frame(client_id, _do_verification)
        if result is None:
            response = jsonify({
                "status": "error",
                "error": {
                    "code": 503,
                    "reason": "recognition_busy",
                    "message": "AARVI is busy. Please try the live identity check again.",
                },
            })
            response.status_code = 503
            response.headers["Retry-After"] = "1"
            return response
        return jsonify(result), 200
    except FrameQueueFullError:
        return _error_response("AARVI is busy. Please try the live identity check again.", 503)
    except LivenessModelNotLoadedError:
        current_app.logger.exception("Liveness model is unavailable.")
        return _error_response("Live identity checks are temporarily unavailable.", 503)
    except Exception:
        current_app.logger.exception("Could not verify a liveness challenge.")
        return _error_response("Could not complete the live identity check.", 500)


@api_bp.post("/recognize")
@admin_exempt
@rate_limit(window_seconds=1.0)
def recognize():
    """Detect and match a face only after a recent server-verified liveness challenge.

    Live clients send the same ``stream_id`` (8-64 of ``A-Za-z0-9_-``) with every
    frame of one camera session. Still images and frames without a valid stream
    proof never produce identities or recognition side effects.
    """
    raw_bytes = None
    raw_stream_id = None

    if request.is_json:
        data = request.get_json(silent=True) or {}
        img_data = data.get("image")
        raw_stream_id = data.get("stream_id")
        if not img_data:
            return _error_response("No image provided in JSON request.", 400)
        # Strip data URL prefix if present (e.g. data:image/jpeg;base64,...)
        if "," in img_data:
            img_data = img_data.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(img_data)
        except Exception:
            return _error_response("Invalid base64 image data.", 400)
    elif "image" in request.files:
        max_img_bytes = current_app.config.get("MAX_IMAGE_SIZE_BYTES", 10 * 1024 * 1024)
        raw_bytes = request.files["image"].read(max_img_bytes + 1024)
        if len(raw_bytes) > max_img_bytes:
            return _error_response("Image file exceeds maximum allowed size.", 413)
        raw_stream_id = request.form.get("stream_id")
    else:
        return _error_response("Image file (multipart) or base64 image (JSON) is required.", 400)

    if not raw_bytes:
        return _error_response("Uploaded image payload is empty.", 400)

    if raw_stream_id in (None, ""):
        stream_id = None
    elif isinstance(raw_stream_id, str) and _STREAM_ID_RE.fullmatch(raw_stream_id):
        stream_id = raw_stream_id
    else:
        return _error_response("stream_id must be 8-64 letters, digits, '-' or '_'.", 400)

    nparr = np.frombuffer(raw_bytes, np.uint8)
    img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        return _error_response("The provided image could not be decoded for processing.", 400)

    try:
        client_id = get_client_identifier()
        app_obj = current_app._get_current_object()
        # Nobody can feed frames into another client's tracks by guessing its stream id.
        stream_key = _live_stream_key(stream_id) if stream_id else None

        def _do_recognition():
            with app_obj.app_context():
                return RecognitionService.recognize_faces(img_bgr, stream_key=stream_key)

        result = get_frame_queue().submit_frame(client_id, _do_recognition)
        if result is None:
            return jsonify({"status": "dropped", "message": "Frame dropped due to backpressure."}), 200

        # Automatic debounced activity logging ([C1] Issue #26)
        if (
            result.get("liveness", {}).get("status") == "verified"
            and current_app.config.get("RECOGNITION_LOG_ENABLED", True)
        ):
            for face in result.get("faces", []):
                confirmation = face.get("confirmation") or {}
                if face.get("status") == "recognized" and confirmation.get("state") != "confirmed":
                    continue  # logged once the name is confirmed (#92)
                try:
                    exp_obj = face.get("expression")
                    exp_label = (
                        exp_obj.get("label") or "unavailable"
                        if isinstance(exp_obj, dict)
                        else str(exp_obj or "unavailable")
                    )
                    RecognitionLogService.log_recognition(
                        person_id=confirmation.get("person_id"),
                        confidence=face.get("similarity") or face.get("detection_confidence"),
                        expression=exp_label,
                        image_bgr=img_bgr,
                        box=face.get("box"),
                    )
                except Exception as log_exc:
                    current_app.logger.warning("Could not record recognition event: %s", log_exc)

        return jsonify(result), 200
    except FrameQueueFullError:
        # Back-pressure, not a server fault: clients wait Retry-After and resend (#148).
        response = jsonify({
            "status": "error",
            "error": {
                "code": 503,
                "reason": "recognition_busy",
                "message": "AARVI is busy recognising other frames. Try again in a moment.",
            },
        })
        response.status_code = 503
        response.headers["Retry-After"] = "1"
        return response
    except LivenessModelNotLoadedError:
        current_app.logger.exception("Liveness model is unavailable during recognition.")
        return _error_response("Live identity checks are temporarily unavailable.", 503)
    except (ModelNotLoadedError, FERModelNotLoadedError) as err:
        return _error_response(str(err), 503)
    except Exception as exc:
        current_app.logger.exception("Unexpected error during face recognition: %s", exc)
        return _error_response("Internal error during face recognition processing.", 500)


# ==========================================================================
# Recognition History & Activity Log Endpoints ([C1] Issue #26)
# ==========================================================================

@api_bp.get("/history")
@admin_required
def list_history():
    """List recognition history records with optional search, person, and date range filters."""
    query = request.args.get("q")
    person_id_raw = request.args.get("person_id")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    expression = request.args.get("expression")
    limit = request.args.get("limit", default=50, type=int)
    offset = request.args.get("offset", default=0, type=int)

    person_id = None
    if person_id_raw is not None and person_id_raw != "":
        try:
            person_id = int(person_id_raw)
        except ValueError:
            return _error_response("Invalid person_id parameter.", 400)

    data = RecognitionLogService.list_logs(
        query=query,
        person_id=person_id,
        start_date=start_date,
        end_date=end_date,
        expression=expression,
        limit=min(max(1, limit), 500),
        offset=max(0, offset),
    )
    return jsonify({"status": "ok", **data})


@api_bp.get("/history/export")
@admin_required
@rate_limit(limit=10, window_seconds=60.0)
def export_history_csv():
    """Export recognition history records matching the given filters as a downloadable CSV."""
    query = request.args.get("q")
    person_id_raw = request.args.get("person_id")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    expression = request.args.get("expression")

    person_id = None
    if person_id_raw is not None and person_id_raw != "":
        try:
            person_id = int(person_id_raw)
        except ValueError:
            return _error_response("Invalid person_id parameter.", 400)

    csv_data = RecognitionLogService.export_csv(
        query=query,
        person_id=person_id,
        start_date=start_date,
        end_date=end_date,
        expression=expression,
    )

    now_str = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"recognition-history-{now_str}.csv"
    # content_type, not mimetype: Flask appends its own charset to a mimetype, doubling this one.
    response = Response(csv_data, content_type="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    return response


@api_bp.get("/history/stats")
def history_stats():
    """Retrieve telemetry metrics for the recognition activity history."""
    stats = RecognitionLogService.get_stats()
    return jsonify({"status": "ok", "stats": stats})


@api_bp.get("/history/<int:log_id>")
@admin_required
def get_history_item(log_id: int):
    """Retrieve details for a single recognition log entry."""
    entry = RecognitionLogService.get_log(log_id)
    if not entry:
        return _error_response("Recognition log entry not found.", 404)
    return jsonify({"status": "ok", "log": entry})


@api_bp.get("/history/<int:log_id>/thumbnail")
@admin_required
def get_history_thumbnail(log_id: int):
    """Serve a recognition-log face thumbnail, decrypted on the fly ([H7] Issue #81)."""
    try:
        jpeg = RecognitionLogService.get_thumbnail(log_id)
    except ValueError:
        current_app.logger.exception("Failed to decrypt thumbnail of recognition log %s", log_id)
        return _error_response("Could not read thumbnail.", 500)
    if jpeg is None:
        return _error_response("Thumbnail not found.", 404)

    resp = send_file(io.BytesIO(jpeg), mimetype="image/jpeg", max_age=0)
    resp.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@api_bp.delete("/history/<int:log_id>")
@admin_required
@copies_offsite
def delete_history_item(log_id: int):
    """Delete a specific recognition log entry."""
    deleted = RecognitionLogService.delete_log(log_id)
    if not deleted:
        return _error_response("Recognition log entry not found.", 404)
    return jsonify({"status": "ok", "message": "Recognition log entry deleted successfully."})


@api_bp.delete("/history")
@admin_required
@copies_offsite
def clear_history():
    """Delete all recognition history records."""
    count = RecognitionLogService.clear_logs()
    return jsonify(
        {"status": "ok", "message": f"{count} recognition log entries cleared.", "count": count}
    )


# ---- Database Export & Import (Backup & Restore) ([C4] Issue #29) ------------

@api_bp.get("/database/export")
@admin_required
@rate_limit(limit=5, window_seconds=60.0)
def export_database():
    """Generate and download a complete ZIP archive backup of the SQLite database and enrolled images."""
    try:
        from app.services.backup_service import BackupService
        buf, filename = BackupService.export_backup()
        resp = send_file(
            buf,
            mimetype="application/zip",
            as_attachment=True,
            download_name=filename,
            max_age=0,
        )
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return resp
    except ValidationError as exc:
        return _error_response(str(exc), 400)
    except Exception:
        current_app.logger.exception("Unexpected error exporting database backup.")
        return _error_response("Failed to generate database backup. Please try again.", 500)


@api_bp.post("/database/import")
@admin_required
@rate_limit(limit=5, window_seconds=60.0)
@copies_offsite
def import_database():
    """Safely restore or merge profiles from an uploaded backup ZIP archive."""
    # Backups may be larger than the app-wide 10 MB request limit ([I6] #211).
    max_backup_bytes = 50 * 1024 * 1024
    if request.content_length and request.content_length > max_backup_bytes + _MULTIPART_OVERHEAD:
        return _error_response("Backup archive exceeds maximum allowed size (50MB).", 413)
    request.max_content_length = max_backup_bytes + _MULTIPART_OVERHEAD

    file_storage = request.files.get("backup") or request.files.get("file")
    if not file_storage:
        return _error_response("A backup ZIP archive file is required.", 400)

    try:
        from app.services.backup_service import BackupService
        raw_bytes = file_storage.read(max_backup_bytes + 1024)
        if len(raw_bytes) > max_backup_bytes:
            return _error_response("Backup archive exceeds maximum allowed size (50MB).", 413)
        mode = request.form.get("mode", "restore")
        allow_unsigned = request.form.get("allow_unsigned", "").strip().lower() in {"1", "true", "yes", "on"}
        # Optional signed erasure-ledger export from the instance the backup came from.
        ledger_storage = request.files.get("ledger")
        ledger_bytes = ledger_storage.read(5 * 1024 * 1024) if ledger_storage else None
        result = BackupService.import_backup(
            raw_bytes, mode=mode, allow_unsigned=allow_unsigned, ledger_bytes=ledger_bytes
        )
        _publish_database_updated("backup_restored", count=result.get("persons_restored", 0))
        return jsonify(result), 200
    except ValidationError as exc:
        return _error_response(str(exc), 400)
    except Exception:
        current_app.logger.exception("Unexpected error importing database backup.")
        return _error_response("Failed to import database backup. Please check archive integrity.", 500)


# ---- System Diagnostics & Telemetry ([C10] Issue #35) ------------------------

@api_bp.get("/diagnostics")
def get_diagnostics():
    """Retrieve full system diagnostics, model runtime health, and database metrics."""
    try:
        from app.services.diagnostics_service import DiagnosticsService
        stats = DiagnosticsService.get_system_diagnostics()
        if not is_admin_authenticated():
            # Runtime versions help an attacker pick exploits: admins only (#116).
            env = stats.get("environment") or {}
            for key in ("python", "opencv", "os", "architecture"):
                env.pop(key, None)
        return jsonify(stats), 200
    except Exception:
        current_app.logger.exception("Error gathering diagnostics telemetry.")
        return _error_response("Could not retrieve system diagnostics.", 500)


@api_bp.post("/diagnostics/recompute")
@admin_required
@copies_offsite
def recompute_embeddings():
    """Recompute all face embeddings across the database."""
    try:
        from app.services.diagnostics_service import DiagnosticsService
        result = DiagnosticsService.recompute_embeddings()
        return jsonify(result), 200
    except Exception:
        current_app.logger.exception("Error recomputing embeddings.")
        return _error_response("Failed to recompute embeddings.", 500)


@api_bp.post("/diagnostics/clear-cache")
@admin_required
def clear_diagnostics_cache():
    """Clear memory caches and reset temporary buffers."""
    try:
        import gc
        gc.collect()
        return jsonify({"status": "ok", "message": "Memory cache cleared successfully."}), 200
    except Exception:
        return _error_response("Failed to clear cache.", 500)


# ---- Batch Identity Registration via ZIP Upload ([C13] Issue #38) -----------

@api_bp.post("/people/batch")
@api_bp.post("/persons/batch")
@admin_required
@copies_offsite
def batch_register_people():
    """Process a ZIP archive containing face images organized by person for batch enrollment."""
    # Batch archives may be larger than the app-wide 10 MB request limit ([I6] #211).
    max_zip_size = 50 * 1024 * 1024
    if request.content_length and request.content_length > max_zip_size + _MULTIPART_OVERHEAD:
        return _error_response("Batch ZIP archive exceeds maximum allowed size (50MB).", 413)
    request.max_content_length = max_zip_size + _MULTIPART_OVERHEAD

    file_storage = (
        request.files.get("batch")
        or request.files.get("file")
        or request.files.get("archive")
    )
    if not file_storage:
        return _error_response("A ZIP archive file containing images is required.", 400)

    # The operator confirms that every person in the archive consented ([N1] #116);
    # each new profile then gets the same consent record as POST /api/persons.
    try:
        validate_consent(request.form.get("consent"))
    except ValidationError:
        return _error_response(
            "Confirm that every person in the archive has consented to having their face stored.", 400
        )

    require_face = request.form.get("require_face", "true").lower() != "false"
    if request.args.get("require_face"):
        require_face = request.args.get("require_face", "true").lower() != "false"

    try:
        from app.services.batch_enrollment_service import process_batch_zip
        zip_bytes = file_storage.read(max_zip_size + 1024)
        if len(zip_bytes) > max_zip_size:
            return _error_response("Batch ZIP archive exceeds maximum allowed size (50MB).", 413)
        summary = process_batch_zip(zip_bytes, require_face=require_face, client_ip=get_client_identifier())
        counts = summary.get("summary", {})
        created = counts.get("persons_created", 0)
        updated = counts.get("persons_updated", 0)
        if created or updated:
            _publish_database_updated("batch_registered", created=created, updated=updated)
        return jsonify(summary), 200
    except ValidationError as exc:
        return _error_response(str(exc), 400)
    except Exception:
        current_app.logger.exception("Unexpected error processing batch ZIP enrollment.")
        return _error_response("Failed to process batch registration archive.", 500)


# ---- Unknown Face Grouping & Enrollment Suggestions ([C14] Issue #39) -------

@api_bp.get("/suggestions/unknown")
@admin_required
def get_unknown_suggestions():
    """List recurring unknown face clusters recommended for enrollment.

    Admin only ([N1] #116): each suggestion carries a face crop of someone who
    has not consented to anything, so an API-key kiosk must not read it.
    """
    from app.services.unknown_face_service import get_unknown_tracker
    tracker = get_unknown_tracker()
    suggestions = tracker.get_suggestions()
    return jsonify({"status": "ok", "suggestions": suggestions}), 200


@api_bp.post("/suggestions/unknown/<cluster_id>/enroll")
@admin_required
@copies_offsite
def enroll_unknown_suggestion(cluster_id: str):
    """Enroll a recurring unknown face cluster with a name and the person's consent.

    Requires ``consent: true`` and records it like ``POST /api/persons`` ([H12] #162).
    Validation runs before the cluster is claimed, so a refused request leaves
    the suggestion in place.
    """
    from app.services.unknown_face_service import get_unknown_tracker
    tracker = get_unknown_tracker()

    if request.is_json:
        data = request.get_json(silent=True) or {}
        name_raw = data.get("name")
        consent_raw = data.get("consent")
    else:
        name_raw = request.form.get("name")
        consent_raw = request.form.get("consent")

    if not name_raw:
        return _error_response("A name is required for registration.", 400)

    try:
        name = validate_person_name(name_raw)
        validate_consent(consent_raw)
    except ValidationError as val_err:
        return _error_response(str(val_err), 400)

    require_face = request.args.get("require_face", "true").lower() != "false"
    try:
        person = tracker.enroll_suggestion(
            cluster_id, name, require_face=require_face, client_ip=get_client_identifier()
        )
        get_event_bus().publish("person_created", {"person_id": person["id"]})  # ids only, never names (#116)
        return jsonify({
            "status": "ok",
            "message": f"Successfully enrolled {person['name']}.",
            "person": person,
        }), 201
    except ValidationError as exc:
        return _error_response(str(exc), 400)
    except Exception:
        current_app.logger.exception("Failed to enroll unknown suggestion %s", cluster_id)
        return _error_response("Failed to enroll unknown face cluster.", 500)


@api_bp.post("/suggestions/unknown/<cluster_id>/dismiss")
@admin_required
def dismiss_unknown_suggestion(cluster_id: str):
    """Dismiss an unknown cluster suggestion."""
    from app.services.unknown_face_service import get_unknown_tracker
    tracker = get_unknown_tracker()
    dismissed = tracker.dismiss_suggestion(cluster_id)
    if not dismissed:
        return _error_response("Suggestion cluster not found.", 404)
    return jsonify({"status": "ok", "message": "Suggestion dismissed."}), 200


@api_bp.post("/suggestions/unknown/clear")
@admin_required
def clear_unknown_suggestions():
    """Clear all unknown face clusters."""
    from app.services.unknown_face_service import get_unknown_tracker
    tracker = get_unknown_tracker()
    count = tracker.clear()
    return jsonify({"status": "ok", "message": f"{count} unknown clusters cleared."}), 200


# ==============================================================================
# Phase 8: Backend & Architecture Improvements (D1 - D10)
# ==============================================================================

@api_bp.get("/events")
def events_stream():
    """Server-Sent Events (SSE) streaming real-time status and alerts ([D2] Issue #43)."""
    # Each stream holds a worker thread, so streams are capped and time-limited
    # to keep threads free for normal requests ([I1] Issue #84).
    cfg = current_app.config
    retry_ms = max(int(cfg.get("SSE_RETRY_MS", 5000)), 1000)
    bus = get_event_bus()
    try:
        client_q = bus.subscribe(max_subscribers=int(cfg.get("SSE_MAX_SUBSCRIBERS", 2)))
    except SubscriberLimitReached:
        current_app.logger.info(
            "SSE connection rejected: subscriber limit reached (%d open).", bus.subscriber_count
        )
        body, code = _error_response("Too many live event streams are open. Try again shortly.", 503)
        body.headers["Retry-After"] = str(max(retry_ms // 1000, 1))
        return body, code

    response = Response(
        bus.stream(
            client_q,
            heartbeat=float(cfg.get("SSE_HEARTBEAT_SECONDS", 15.0)),
            max_lifetime=float(cfg.get("SSE_STREAM_MAX_SECONDS", 300.0)),
            retry_ms=retry_ms,
        ),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
    # close() runs even if the generator never started (client gone before the
    # first chunk), so the subscriber slot is always released.
    response.call_on_close(lambda: bus.unsubscribe(client_q))
    return response


@api_bp.get("/auth/verify")
def auth_verify():
    """Verify authentication status and API key validity ([D7] Issue #48)."""
    api_key_configured = bool(current_app.config.get("API_KEY"))
    authenticated = is_authenticated()
    return jsonify({
        "status": "ok",
        "auth_enabled": api_key_configured,
        "authenticated": authenticated,
    }), 200


@api_bp.get("/database/migrations")
def list_migrations():
    """List applied database schema migrations and current version ([D5] Issue #46)."""
    from app.db import get_db
    conn = get_db()
    current_ver = MigrationService.get_current_version(conn)
    history = MigrationService.get_migration_history(conn)
    return jsonify({
        "status": "ok",
        "current_version": current_ver,
        "migrations": history,
    }), 200


@api_bp.post("/diagnostics/reindex-embeddings")
@admin_required
@copies_offsite
def reindex_embeddings():
    """Re-index all legacy facial embeddings with active model signature ([D6] Issue #47)."""
    try:
        from app.services.diagnostics_service import DiagnosticsService
        result = DiagnosticsService.recompute_embeddings()
        get_event_bus().publish("database_updated", {"action": "reindex_embeddings", "count": result.get("recomputed", 0)})
        return jsonify(result), 200
    except Exception:
        current_app.logger.exception("Error reindexing embeddings.")
        return _error_response("Failed to re-index facial embeddings.", 500)


@api_bp.route("/benchmark", methods=["GET", "POST"])
@admin_required
@rate_limit(limit=3, window_seconds=60.0)
def run_performance_benchmark():
    """Automated Performance Benchmarking Endpoint ([D10] Issue #51)."""
    try:
        iterations = int(request.args.get("iterations") or 5)
        if request.is_json:
            data = request.get_json(silent=True) or {}
            iterations = int(data.get("iterations") or iterations)
        # Cap iterations between 1 and 50 to prevent DoS
        iterations = max(1, min(iterations, 50))
        res = BenchmarkService.run_benchmark(iterations=iterations)
        return jsonify(res), 200
    except Exception as exc:
        current_app.logger.exception("Error running performance benchmark: %s", exc)
        return _error_response("Performance benchmark run failed. Check server logs.", 500)


# ==============================================================================
# Phase 9: Security & Privacy Enhancements (E1 - E5)
# ==============================================================================

@api_bp.post("/retention/purge")
@admin_required
@copies_offsite
def purge_retention():
    """Trigger data retention policy check and purge expired profiles ([E3] Issue #55)."""
    dry_run = request.args.get("dry_run", "false").lower() in ("true", "1", "yes")
    result = RetentionService.purge_expired_profiles(dry_run=dry_run)
    return jsonify({"status": "ok", "result": result}), 200


@api_bp.get("/persons/<int:person_id>/consent")
@admin_required
def get_person_consent(person_id: int):
    """Retrieve verifiable biometric consent audit record and digital certificate ([E4] Issue #56)."""
    person = PersonService.get_person(person_id)
    if not person:
        return _error_response("Person not found.", 404)
    certificate = ConsentService.generate_certificate(person)
    return jsonify({"status": "ok", "person_id": person_id, "consent": certificate}), 200


def _credential_from_body(*names: str) -> str:
    """First non-empty field from a JSON or form body (never the query string)."""
    data = (request.get_json(silent=True) or {}) if request.is_json else request.form
    if not hasattr(data, "get"):
        return ""
    for name in names:
        value = data.get(name)
        if value:
            return str(value)
    return ""


def _guarded_sign_in(guard_prefix: str, verify):
    """Run ``verify`` behind the brute-force lockout ([H5] #79).

    The attempt is checked and counted as a failure atomically before the
    secret is evaluated, so guesses made while locked out (or racing past the
    threshold) can never succeed. Returns a 429 response, or None/True/False.
    """
    attempt = None
    client_key = f"{guard_prefix}{client_bucket_key()}"
    if current_app.config.get("LOGIN_LOCKOUT_ENABLED", True):
        policy = LockoutPolicy.from_config(current_app.config)
        retry_after, attempt = get_login_guard().begin_attempt(client_key, policy)
        if retry_after:
            return too_many_requests(
                retry_after,
                "Too many failed login attempts. Sign-in is locked; "
                f"try again in {retry_after} second(s).",
            )
    if not verify():
        return False
    if attempt is not None:
        get_login_guard().record_success(client_key, attempt)
    return True


@api_bp.post("/auth/login")
@admin_exempt
@rate_limit(limit=10, window_seconds=60.0, key_prefix="admin_login")
def admin_login():
    """Sign in with the admin passcode ([E5] #57, [H6] #80).

    Sets the signed, HttpOnly session cookie. The body never carries a token,
    except for a script that asks for one (``"issue_token": true``) while
    ADMIN_TOKEN_HEADER_ENABLED is on.
    """
    if not current_app.config.get("ADMIN_PASSCODE"):
        return _error_response("Admin protection is not enabled.", 400)
    passcode = _credential_from_body("passcode", "pin", "password").strip()
    if not passcode:
        return _error_response("Passcode is required.", 400)

    result = _guarded_sign_in("", lambda: verify_admin_passcode(passcode))
    if result is False:
        audit_event("admin_login", "failure")
        return _error_response("Invalid admin passcode.", 401)
    if result is not True:
        audit_event("admin_login", "locked_out")
        return result  # 429 lockout

    start_session(ADMIN_SCOPE)
    if current_app.config.get("API_KEY"):
        # The passcode is the browser's way in (#236): app access outlasts the
        # admin grant (API_SESSION_TTL_SECONDS vs ADMIN_SESSION_TTL_SECONDS).
        start_session(API_SCOPE)
    audit_event("admin_login", "success")
    body = {"status": "ok", "message": "Admin authenticated successfully."}
    wants_token = request.is_json and (request.get_json(silent=True) or {}).get("issue_token") is True
    if wants_token and admin_token_header_enabled():
        body["token"] = issue_admin_token()
    resp = jsonify(body)
    resp.delete_cookie(LEGACY_ADMIN_COOKIE)
    return resp, 200


@api_bp.post("/auth/logout")
@admin_exempt
def admin_logout():
    """Sign out of admin everywhere ([E5] #57, [H6] #80).

    A caller holding a valid admin session or token revokes every admin
    session and token (logout everywhere). Anyone else only clears their own
    cookie, so an anonymous request cannot sign other people out.
    """
    revoke = has_admin_credential()
    end_session(ADMIN_SCOPE, revoke_everywhere=revoke)
    audit_event("admin_logout", "success", revoked_all_sessions=revoke)
    resp = jsonify({"status": "ok", "message": "Logged out successfully."})
    resp.delete_cookie(LEGACY_ADMIN_COOKIE)
    return resp, 200


@api_bp.post("/auth/key")
@admin_exempt
@rate_limit(limit=10, window_seconds=60.0, key_prefix="api_key_login")
def api_key_login():
    """Sign a browser in with the API key ([H6] #80).

    The key is sent once in the body; afterwards the signed session cookie
    authenticates every API call and the live-events stream.
    """
    if not current_app.config.get("API_KEY"):
        return _error_response("API key protection is not enabled.", 400)
    provided = _credential_from_body("api_key", "key").strip()
    if not provided:
        return _error_response("API key is required.", 400)

    result = _guarded_sign_in("api_key:", lambda: verify_api_key(provided))
    if result is False:
        audit_event("api_key_login", "failure")
        return _error_response("Invalid API key.", 401)
    if result is not True:
        audit_event("api_key_login", "locked_out")
        return result  # 429 lockout

    start_session(API_SCOPE)
    audit_event("api_key_login", "success")
    return jsonify({"status": "ok", "message": "API key accepted."}), 200


@api_bp.post("/auth/key/logout")
@admin_exempt
def api_key_logout():
    """End API-key browser sessions everywhere (only for a signed-in caller)."""
    end_session(API_SCOPE, revoke_everywhere=has_session(API_SCOPE))
    return jsonify({"status": "ok", "message": "Signed out."}), 200


@api_bp.get("/auth/status")
def admin_status():
    """Admin and API-key protection status for the web UI ([E5] #57, [H6] #80)."""
    api_key_required = bool(current_app.config.get("API_KEY"))
    return jsonify(
        {
            "status": "ok",
            "admin_protection_enabled": bool(current_app.config.get("ADMIN_PASSCODE")),
            "is_admin": is_admin_authenticated(),
            "api_key_required": api_key_required,
            "api_authenticated": (not api_key_required) or has_api_session(),
            # An encrypted copy is kept with an outside provider: privacy text must say so.
            "offsite_copy": bool(current_app.config.get("SNAPSHOT_DATABASE_URL")),
        }
    ), 200


# ==============================================================================
# Phase 10: Analytics & Insights Dashboard (G1 - G4)
# ==============================================================================

@api_bp.get("/analytics/metrics")
def analytics_metrics():
    """Retrieve daily summary telemetry metrics with period comparisons ([G1] Issue #65)."""
    from app.services.analytics_service import AnalyticsService
    refresh = request.args.get("refresh", "false").lower() in ("true", "1", "yes")
    metrics = AnalyticsService.get_daily_metrics(force_refresh=refresh)
    return jsonify(metrics), 200


@api_bp.get("/analytics/expressions")
def analytics_expressions():
    """Retrieve aggregated observed facial-expression estimate labels ([G2] Issue #66)."""
    from app.services.analytics_service import AnalyticsService
    date_range = request.args.get("range", "7d")
    dist = AnalyticsService.get_expression_distribution(date_range=date_range)
    return jsonify(dist), 200


@api_bp.get("/analytics/latency")
def analytics_latency():
    """Retrieve rolling inference latency samples and trends ([G3] Issue #67)."""
    from app.services.analytics_service import AnalyticsService
    trends = AnalyticsService.get_latency_trends()
    return jsonify(trends), 200


@api_bp.get("/analytics/presence")
@admin_required
def analytics_presence():
    """Retrieve individual or global person presence summaries and interaction timelines ([G4] Issue #68)."""
    from app.services.analytics_service import AnalyticsService
    person_id_raw = request.args.get("person_id")
    person_id = None
    if person_id_raw and str(person_id_raw).strip():
        try:
            person_id = int(person_id_raw)
        except (ValueError, TypeError):
            return _error_response("Invalid person_id parameter.", 400)

    presence = AnalyticsService.get_presence_overview(person_id=person_id)
    if presence.get("status") == "error":
        return _error_response(presence.get("message", "Error"), 404)
    return jsonify(presence), 200


@api_bp.get("/analytics/presence/export")
@admin_required
@rate_limit(limit=10, window_seconds=60.0)
def analytics_presence_export():
    """Export presence and recognition log history as downloadable CSV ([G4] Issue #68)."""
    from app.services.analytics_service import AnalyticsService
    person_id_raw = request.args.get("person_id")
    person_id = None
    if person_id_raw and str(person_id_raw).strip():
        try:
            person_id = int(person_id_raw)
        except (ValueError, TypeError):
            return _error_response("Invalid person_id parameter.", 400)

    csv_data = AnalyticsService.export_presence_csv(person_id=person_id)
    now_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"presence_log_{person_id}_{now_str}.csv" if person_id else f"presence_log_all_{now_str}.csv"

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )





