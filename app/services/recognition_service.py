"""Recognition pipeline combining face detection, embedding extraction, and identity matching."""
import logging
import time
from typing import Any, Dict, Hashable, List, Optional, Tuple

import cv2
import numpy as np
from flask import current_app

from app.services import identity_gallery
from app.services.expressions import get_expression_classifier
from app.services.face_detector import get_face_detector
from app.services.face_recognizer import get_face_recognizer
from app.services.face_track_service import CONFIRMED, NONE, TrackInput, get_face_tracker
from app.services.liveness_service import FrameLivenessResult, get_liveness_service
from app.services.match_policy import RECOGNIZED, UNCERTAIN, MatchPolicy, classify, face_sharpness

log = logging.getLogger(__name__)


MAX_DETECT_LONG_SIDE = 1280


def _detect_with_cap(detector: Any, image_bgr: np.ndarray) -> List[Dict[str, Any]]:
    """Run YuNet on a bounded-size image and rescale detections back to ``image_bgr``."""
    h, w = image_bgr.shape[:2]
    long_side = max(h, w)
    if long_side <= MAX_DETECT_LONG_SIDE:
        return detector.detect_faces(image_bgr)
    scale = MAX_DETECT_LONG_SIDE / float(long_side)
    resized = cv2.resize(
        image_bgr,
        (max(1, round(w * scale)), max(1, round(h * scale))),
        interpolation=cv2.INTER_AREA,
    )
    inv = 1.0 / scale
    faces = detector.detect_faces(resized)
    for face in faces:
        box = face["box"]
        box["x"] = int(round(box["x"] * inv))
        box["y"] = int(round(box["y"] * inv))
        box["width"] = int(round(box["width"] * inv))
        box["height"] = int(round(box["height"] * inv))
        if face.get("landmarks"):
            face["landmarks"] = [(float(lx * inv), float(ly * inv)) for lx, ly in face["landmarks"]]
        if face.get("raw_face") is not None:
            raw = np.array(face["raw_face"], dtype=np.float32, copy=True)
            raw[:14] *= inv
            face["raw_face"] = raw
    return faces


class RecognitionService:
    """Orchestrates face detection, identity recognition, and expression analysis."""

    @classmethod
    def recognize_faces(
        cls,
        image_bgr: np.ndarray,
        cosine_threshold: Optional[float] = None,
        uncertain_threshold: Optional[float] = None,
        stream_key: Optional[Hashable] = None,
        require_liveness: bool = True,
    ) -> Dict[str, Any]:
        """Detect all faces in image_bgr, match each against registered persons,
        and classify visible facial expressions.

        Each face's ``status`` is this frame's decision (``match_policy``). Its
        ``confirmation`` is the stable one: with a ``stream_key`` (a live stream),
        a name is confirmed only after several agreeing frames (#92). Identity
        results additionally require a short-lived liveness proof, so still
        images and calls without a verified stream return no identity.
        Callers that speak or log names must use ``confirmation``.

        Returns a structured dictionary with detected faces, matching identities,
        expression categories, similarities, bounding boxes, and processing duration.
        """
        start_time = time.perf_counter()

        config_policy = MatchPolicy.from_config(current_app.config)
        policy = MatchPolicy(
            threshold=config_policy.threshold if cosine_threshold is None else cosine_threshold,
            uncertain_lower=config_policy.uncertain_lower if uncertain_threshold is None else uncertain_threshold,
            min_margin=config_policy.min_margin,
            min_face_px=config_policy.min_face_px,
        )

        if require_liveness and stream_key is None:
            return cls._liveness_response("required", policy, start_time)

        detector = get_face_detector()
        recognizer = get_face_recognizer()

        # 1. Detect all faces in frame (downscaling oversized images to bound YuNet cost)
        t_detect_start = time.perf_counter()
        detected_faces = _detect_with_cap(detector, image_bgr)
        detection_ms = round((time.perf_counter() - t_detect_start) * 1000, 2)

        frame_liveness: Optional[FrameLivenessResult] = None
        confirmation_stream_key = stream_key
        if require_liveness:
            frame_liveness = get_liveness_service().verify_frame(stream_key, image_bgr, detected_faces)
            if frame_liveness.status != "verified":
                return cls._liveness_response(
                    frame_liveness.status,
                    policy,
                    start_time,
                    detection_ms=detection_ms,
                )
            target_index = frame_liveness.target_index
            if target_index is None:
                return cls._liveness_response(
                    "rejected",
                    policy,
                    start_time,
                    detection_ms=detection_ms,
                )
            detected_faces = [detected_faces[target_index]]
            confirmation_stream_key = (stream_key, frame_liveness.proof_id)

        if not detected_faces:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            try:
                from app.services.analytics_service import AnalyticsService
                AnalyticsService.record_latency(
                    total_ms=duration_ms,
                    detection_ms=detection_ms,
                    recognition_ms=0.0,
                    faces_count=0,
                )
            except Exception:
                pass
            return {
                "status": "ok",
                "faces_count": 0,
                "faces": [],
                "match_threshold": policy.threshold,
                "processing_time_ms": duration_ms,
                "detection_time_ms": detection_ms,
                "recognition_time_ms": 0.0,
                "message": "No faces detected in the provided image.",
            }

        exp_classifier = get_expression_classifier()

        # 2. The matchable gallery (unexpired, current-model embeddings only, [H8] #82),
        # cached as matrices until the data, model or time changes it ([I2] #85).
        gallery = identity_gallery.get_gallery(recognizer.get_model_signature())
        config_policy = MatchPolicy.from_config(current_app.config, gallery_size=len(gallery))
        policy = MatchPolicy(
            threshold=config_policy.threshold if cosine_threshold is None else cosine_threshold,
            uncertain_lower=config_policy.uncertain_lower if uncertain_threshold is None else uncertain_threshold,
            min_margin=config_policy.min_margin,
            min_face_px=config_policy.min_face_px,
            min_sharpness=config_policy.min_sharpness,
        )

        # 3. Expression and embedding for each detected face
        prepared: List[Tuple[Dict[str, Any], Dict[str, Any], Optional[np.ndarray]]] = []
        for face_index, face_info in enumerate(detected_faces):
            # A. Independent facial expression classification
            try:
                expression_info = exp_classifier.classify_face(
                    image_bgr, landmarks=face_info.get("landmarks"), box=face_info["box"]
                )
            except Exception as exc:
                log.warning("Expression classification error: %s", exc)
                expression_info = {
                    "status": "unusable",
                    "label": "unusable",
                    "confidence": 0.0,
                    "scores": {},
                    "warning": "Expression classification failed.",
                }

            # B. Independent identity feature extraction
            if require_liveness and frame_liveness is not None and face_index == 0:
                probe_embedding = frame_liveness.embedding
            else:
                try:
                    probe_embedding = recognizer.extract_feature(image_bgr, face_info["raw_face"])
                except Exception as exc:
                    log.warning("Feature extraction failed for a detected face: %s", exc)
                    probe_embedding = None
            prepared.append((face_info, expression_info, probe_embedding))

        # 4. Match every probe against the gallery in one step
        probes = [probe for _, _, probe in prepared if probe is not None]
        matches = iter(gallery.match(np.vstack(probes)) if probes else [])

        results: List[Dict[str, Any]] = []
        names_by_id = dict(zip(gallery.person_ids, gallery.names))
        for face_info, expression_info, probe_embedding in prepared:
            box = face_info["box"]
            detect_confidence = face_info["confidence"]
            if probe_embedding is None:
                results.append(
                    {
                        "box": box,
                        "detection_confidence": detect_confidence,
                        "status": "unknown",
                        "person_id": None,
                        "name": "Unknown",
                        "similarity": 0.0,
                        "expression": expression_info,
                        "warning": "Could not align face for recognition.",
                    }
                )
                continue

            match = next(matches)
            if match is None:  # empty gallery
                highest_similarity = -1.0
                best_person_id: Optional[int] = None
                best_person_name: Optional[str] = None
                best_photos_count = 1
            else:
                highest_similarity = match.similarity
                best_person_id = gallery.person_ids[match.index]
                best_person_name = gallery.names[match.index]
                best_photos_count = gallery.photos_count[match.index]

            # The thresholds, the look-alike margin and the face-quality gates live in
            # match_policy, shared with the evaluation harness (docs §4).
            sim_rounded = round(max(0.0, highest_similarity), 4)
            sharpness = face_sharpness(image_bgr, box) if policy.min_sharpness > 0 else None
            face_status = classify(
                None if match is None else match.similarity,
                None if match is None else match.runner_up_similarity,
                min(box["width"], box["height"]),
                policy,
                sharpness=sharpness,
            )

            if face_status == RECOGNIZED:
                matched_id = best_person_id
                matched_name = best_person_name
            elif face_status == UNCERTAIN:
                matched_id = None
                matched_name = "Uncertain"
            else:
                matched_id = None
                matched_name = "Unknown"

            results.append(
                {
                    "box": box,
                    "detection_confidence": detect_confidence,
                    "status": face_status,
                    "person_id": matched_id,
                    "name": matched_name,
                    "similarity": sim_rounded,
                    "expression": expression_info,
                    "multi_photo": best_photos_count > 1,
                    "photos_count": best_photos_count,
                }
            )

        record_unknown = cls._confirm(
            results,
            [probe for _, _, probe in prepared],
            names_by_id,
            confirmation_stream_key,
        )

        # Record unrecognized faces for clustering ([C14] Issue #39), throttled per track on live streams
        # so steady unknown faces don't re-encode JPEG + base64 on every frame (#224).
        for face_res, (_, _, probe_embedding), should_record in zip(results, prepared, record_unknown):
            if should_record and face_res["status"] in ("unknown", "uncertain") and probe_embedding is not None:
                try:
                    import base64
                    from app.services.unknown_face_service import get_unknown_tracker
                    box = face_res["box"]
                    crop_b64 = None
                    crop_bytes = None
                    bx = int(box["x"]) if isinstance(box, dict) else int(box[0])
                    by = int(box["y"]) if isinstance(box, dict) else int(box[1])
                    bw = int(box["width"]) if isinstance(box, dict) else int(box[2])
                    bh = int(box["height"]) if isinstance(box, dict) else int(box[3])
                    ih, iw = image_bgr.shape[:2]
                    x1, y1 = max(0, bx), max(0, by)
                    x2, y2 = min(iw, bx + bw), min(ih, by + bh)
                    if x2 > x1 and y2 > y1:
                        crop = image_bgr[y1:y2, x1:x2]
                        if crop.size > 0:
                            ret, enc = cv2.imencode(".jpg", crop)
                            if ret:
                                crop_bytes = enc.tobytes()
                                crop_b64 = "data:image/jpeg;base64," + base64.b64encode(crop_bytes).decode("ascii")
                    get_unknown_tracker().add_unknown_face(
                        embedding=probe_embedding,
                        crop_bytes=crop_bytes,
                        crop_b64=crop_b64,
                    )
                except Exception as unk_err:
                    log.warning("Could not track unknown face: %s", unk_err)

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        recognition_ms = max(0.0, round(duration_ms - detection_ms, 2))

        try:
            from app.services.analytics_service import AnalyticsService
            AnalyticsService.record_latency(
                total_ms=duration_ms,
                detection_ms=detection_ms,
                recognition_ms=recognition_ms,
                faces_count=len(results),
            )
        except Exception:
            pass

        return {
            "status": "ok",
            "faces_count": len(results),
            "faces": results,
            **({"liveness": cls._verified_liveness(frame_liveness)} if frame_liveness is not None else {}),
            "match_threshold": policy.threshold,
            "processing_time_ms": duration_ms,
            "detection_time_ms": detection_ms,
            "recognition_time_ms": recognition_ms,
        }

    @staticmethod
    def _verified_liveness(proof: FrameLivenessResult) -> Dict[str, Any]:
        liveness: Dict[str, Any] = {"status": "verified"}
        if proof.expires_in_seconds is not None:
            liveness["expires_in_seconds"] = proof.expires_in_seconds
        return liveness

    @staticmethod
    def _liveness_response(
        status: str,
        policy: MatchPolicy,
        start_time: float,
        detection_ms: float = 0.0,
    ) -> Dict[str, Any]:
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            "status": "ok",
            "faces_count": 0,
            "faces": [],
            "liveness": {"status": status},
            "match_threshold": policy.threshold,
            "processing_time_ms": duration_ms,
            "detection_time_ms": detection_ms,
            "recognition_time_ms": max(0.0, round(duration_ms - detection_ms, 2)),
            "message": (
                "A live camera challenge is required before AARVI can identify anyone."
                if status == "required"
                else "AARVI could not confirm a live person. Please follow the voice challenge."
            ),
        }

    @staticmethod
    def _confirm(
        results: List[Dict[str, Any]],
        embeddings: List[Optional[np.ndarray]],
        names_by_id: Dict[int, str],
        stream_key: Optional[Hashable],
    ) -> List[bool]:
        """Add ``track_id``, ``confirmation`` and a stable expression to each face, in place."""
        def stable_expression(face: Dict[str, Any]) -> Optional[str]:
            exp = face.get("expression")
            return exp.get("label") if isinstance(exp, dict) and exp.get("status") == "classified" else None

        if stream_key is None:
            for face in results:
                recognized = face["status"] == RECOGNIZED
                face["track_id"] = None
                face["confirmation"] = {
                    "state": CONFIRMED if recognized else NONE,
                    "person_id": face["person_id"] if recognized else None,
                    "name": face["name"] if recognized else None,
                    "frames_agreeing": 1 if recognized else 0,
                    "frames_required": 1,
                }
                if isinstance(face.get("expression"), dict):
                    face["expression"]["stable_label"] = stable_expression(face)
            return [True] * len(results)

        tracker = get_face_tracker()
        inputs = [
            TrackInput(
                box=face["box"],
                embedding=embedding,
                person_id=face["person_id"] if face["status"] == RECOGNIZED else None,
                expression=stable_expression(face),
            )
            for face, embedding in zip(results, embeddings)
        ]
        should_record: List[bool] = []
        for face, track in zip(results, tracker.update(stream_key, inputs)):
            state, person_id = track.state, track.person_id
            if state == CONFIRMED and person_id not in names_by_id:
                state, person_id = NONE, None  # deleted or expired since the frames were voted
            face["track_id"] = track.track_id
            face["confirmation"] = {
                "state": state,
                "person_id": person_id,
                "name": names_by_id.get(person_id) if person_id is not None else None,
                "frames_agreeing": track.frames_agreeing,
                "frames_required": track.frames_required,
            }
            if isinstance(face.get("expression"), dict):
                face["expression"]["stable_label"] = track.expression
            should_record.append(track.should_record_unknown)
        return should_record

    recognize_frame = recognize_faces
