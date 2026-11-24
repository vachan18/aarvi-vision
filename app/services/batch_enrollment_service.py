"""Batch identity registration service from ZIP archives ([C13] Issue #38)."""
import io
import logging
import os
import zipfile
from typing import Any, Dict, List, Optional

from app.db import get_db
from app.services.person_service import PersonService
from app.validators import ValidationError, validate_image_bytes

log = logging.getLogger(__name__)

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_ARCHIVE_SIZE = 50 * 1024 * 1024  # 50 MB max batch zip


def _is_safe_zip_path(path: str) -> bool:
    """Ensure path has no directory traversal components."""
    norm = os.path.normpath(path)
    if norm.startswith("..") or os.path.isabs(norm):
        return False
    return True


def process_batch_zip(
    zip_bytes: bytes, require_face: bool = True, client_ip: Optional[str] = None
) -> Dict[str, Any]:
    """Process a ZIP archive containing images grouped by person name.

    The caller must have checked consent; ``client_ip`` goes into each new
    person's consent record.

    Hierarchy supported:
    1. Folders: `Person Name/photo1.jpg`, `Person Name/photo2.jpg`
    2. Flat: `Person Name.jpg` in the archive root.
    """
    if len(zip_bytes) > MAX_ARCHIVE_SIZE:
        raise ValidationError(f"Batch archive exceeds 50MB limit ({len(zip_bytes)} bytes).")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise ValidationError("Uploaded file is not a valid ZIP archive.") from exc

    # Parse and organize images by person name
    person_images: Dict[str, List[Dict[str, Any]]] = {}
    skipped: List[Dict[str, Any]] = []

    for info in zf.infolist():
        if info.is_dir():
            continue

        raw_name = info.filename
        if not _is_safe_zip_path(raw_name):
            skipped.append({"filename": raw_name, "reason": "Path traversal attempt detected"})
            continue

        # Ignore OS artifacts
        parts = [p for p in raw_name.replace("\\", "/").split("/") if p]
        if any(p.startswith(".") or p == "__MACOSX" for p in parts):
            continue

        base_filename = os.path.basename(raw_name)
        ext = os.path.splitext(base_filename)[1].lower()
        if ext not in ALLOWED_IMAGE_EXTENSIONS:
            continue

        # Determine person name:
        # If inside a folder, person name is the folder name
        # If flat, person name is the filename stem
        if len(parts) > 1:
            person_name = parts[-2].strip()
        else:
            person_name = os.path.splitext(base_filename)[0].strip()

        # Sanitize person name
        person_name = " ".join(person_name.split())
        if not person_name or len(person_name) < 2 or len(person_name) > 64:
            skipped.append({
                "filename": raw_name,
                "reason": f"Invalid person name: '{person_name}' (must be 2-64 characters)"
            })
            continue

        try:
            file_data = zf.read(info)
        except Exception as read_err:
            skipped.append({"filename": raw_name, "reason": f"Could not read file: {read_err}"})
            continue

        if len(file_data) > 15 * 1024 * 1024:
            skipped.append({"filename": raw_name, "reason": "Image exceeds 15MB limit"})
            continue

        # Same checks as single uploads: real JPEG/PNG/WEBP, minimum size, and
        # EXIF/GPS and other identifying metadata removed ([N1] #116).
        try:
            file_data, ext, _ = validate_image_bytes(
                file_data, filename=base_filename, max_size_bytes=15 * 1024 * 1024
            )
        except ValidationError as invalid:
            skipped.append({"filename": raw_name, "reason": str(invalid)})
            continue

        if person_name not in person_images:
            person_images[person_name] = []
        person_images[person_name].append({
            "filename": raw_name,
            "bytes": file_data,
            "ext": ext,
        })

    if not person_images and not skipped:
        raise ValidationError("No supported image files (.jpg, .jpeg, .png, .webp) found in the ZIP archive.")

    db = get_db()
    results: List[Dict[str, Any]] = []
    created_count = 0
    updated_count = 0
    enrolled_images_count = 0

    for name, img_items in person_images.items():
        existing_row = db.execute(
            "SELECT id, name FROM persons WHERE LOWER(name) = LOWER(?)",
            (name,),
        ).fetchone()

        person_success = False
        images_for_person = 0
        person_errors: List[str] = []

        if existing_row:
            person_id = existing_row["id"]
            for img in img_items:
                try:
                    PersonService.add_person_photo(
                        person_id=person_id,
                        image_bytes=img["bytes"],
                        extension=img["ext"],
                        metadata={"source": "batch_upload", "filename": img["filename"]},
                        require_face=require_face,
                    )
                    images_for_person += 1
                    enrolled_images_count += 1
                    person_success = True
                except Exception as exc:
                    person_errors.append(f"{img['filename']}: {exc}")
                    skipped.append({"filename": img["filename"], "reason": str(exc)})

            if person_success:
                updated_count += 1
                results.append({
                    "person": name,
                    "person_id": person_id,
                    "action": "updated",
                    "images_enrolled": images_for_person,
                    "errors": person_errors,
                })
        else:
            # New person registration
            valid_photos = []
            for img in img_items:
                valid_photos.append((
                    img["bytes"],
                    img["ext"],
                    {"source": "batch_upload", "filename": img["filename"], "pose": "unspecified"},
                ))

            try:
                # Try creating with all photos at once (up to 5)
                first_batch = valid_photos[:5]
                new_person = PersonService.create_person(
                    name=name,
                    photo_list=first_batch,
                    require_face=require_face,
                    client_ip=client_ip,
                )
                person_id = new_person["id"]
                created_count += 1
                images_for_person += len(first_batch)
                enrolled_images_count += len(first_batch)

                # If more than 5 photos, add the remaining
                for img in img_items[5:10]:
                    try:
                        PersonService.add_person_photo(
                            person_id=person_id,
                            image_bytes=img["bytes"],
                            extension=img["ext"],
                            metadata={"source": "batch_upload", "filename": img["filename"]},
                            require_face=require_face,
                        )
                        images_for_person += 1
                        enrolled_images_count += 1
                    except Exception as exc:
                        skipped.append({"filename": img["filename"], "reason": str(exc)})

                results.append({
                    "person": name,
                    "person_id": person_id,
                    "action": "created",
                    "images_enrolled": images_for_person,
                    "errors": [],
                })
            except Exception as exc:
                log.warning("Batch creation failed for one person folder: %s", type(exc).__name__)  # no names in logs (#116)
                # Try enrolling individual photos one by one
                saved_any = False
                for img in img_items:
                    try:
                        if not saved_any:
                            created = PersonService.create_person(
                                name=name,
                                photo_list=[(img["bytes"], img["ext"], {"source": "batch_upload"})],
                                require_face=require_face,
                                client_ip=client_ip,
                            )
                            person_id = created["id"]
                            saved_any = True
                            created_count += 1
                            images_for_person += 1
                            enrolled_images_count += 1
                        else:
                            PersonService.add_person_photo(
                                person_id=person_id,
                                image_bytes=img["bytes"],
                                extension=img["ext"],
                                metadata={"source": "batch_upload", "filename": img["filename"]},
                                require_face=require_face,
                            )
                            images_for_person += 1
                            enrolled_images_count += 1
                    except Exception as inner_exc:
                        skipped.append({"filename": img["filename"], "reason": str(inner_exc)})

                if saved_any:
                    results.append({
                        "person": name,
                        "person_id": person_id,
                        "action": "created_partial",
                        "images_enrolled": images_for_person,
                        "errors": [str(exc)],
                    })
                else:
                    results.append({
                        "person": name,
                        "action": "failed",
                        "images_enrolled": 0,
                        "errors": [str(exc)],
                    })

    return {
        "status": "success",
        "summary": {
            "total_files": sum(len(imgs) for imgs in person_images.values()) + len(skipped),
            "persons_created": created_count,
            "persons_updated": updated_count,
            "images_enrolled": enrolled_images_count,
            "skipped_files": len(skipped),
        },
        "results": results,
        "skipped": skipped,
    }

