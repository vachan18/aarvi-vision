"""Server-side liveness challenges and face anti-spoofing."""
import logging
import os
import secrets
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, Hashable, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from flask import current_app

from app.services.face_detector import get_face_detector
from app.services.face_recognizer import get_face_recognizer

log = logging.getLogger(__name__)

MODEL_INPUT_SIZE = 128
PAD_LOGIT_THRESHOLD = 0.0
MIN_FACE_SIZE = 64
MIN_CHALLENGE_FRAMES = 8
MAX_CHALLENGE_FRAMES = 24
# Share of frames without exactly one usable face (blur, a passer-by) that is ignored.
MAX_SKIPPED_FRAME_SHARE = 0.2
# About 7 s go to the action itself; the rest is for a slow phone connection to upload it.
CHALLENGE_TTL_SECONDS = 40.0
# How long a verification may run once its frames arrived: gunicorn's request timeout.
VERIFICATION_TIMEOUT_SECONDS = 120.0
PROOF_TTL_SECONDS = 8.0
# Frames that keep passing renew the proof, but never beyond this after the challenge.
PROOF_MAX_SECONDS = 60.0
TRACK_COSINE_THRESHOLD = 0.30
MAX_STREAMS = 512

CHALLENGE_PROMPTS = {
    "turn_head": "Please turn your head gently to one side, then face the camera again.",
    "smile": "Please relax your face, then smile for the camera.",
}

# Why a check failed, as the client shows and speaks it.
FAILURE_MESSAGES = {
    "expired": "The live check ran out of time. Please try again.",
    "interrupted": "The live check was interrupted. Please try again.",
    "no_face": "I could not see a face clearly. Face the camera in good light and try again.",
    "multiple_faces": "I can see more than one person. Please try with one person in view.",
    "too_far": "Please move closer to the camera and try again.",
    "action_not_seen": "I did not see the movement. Follow the spoken direction and try again.",
    "not_live": (
        "I could not confirm a live person. Please move away from photos or screens "
        "and follow the voice challenge."
    ),
}


class LivenessModelNotLoadedError(RuntimeError):
    """Raised when the pinned face anti-spoof model cannot be used."""


class FaceAntiSpoofClassifier:
    """CPU inference for the pinned MiniFASNet V2 SE ONNX model."""

    def __init__(self, model_path: str) -> None:
        self.model_path = model_path
        if not os.path.isfile(model_path):
            raise LivenessModelNotLoadedError(
                f"Face anti-spoof model not found at '{model_path}'. "
                "Restore the pinned model before recognizing faces."
            )
        try:
            self._net = cv2.dnn.readNetFromONNX(model_path)
            self._net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
            self._net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        except Exception as exc:
            raise LivenessModelNotLoadedError(
                f"Failed to load face anti-spoof model from '{model_path}': {exc}"
            ) from exc
        self._lock = threading.Lock()

    @staticmethod
    def _crop(image_bgr: np.ndarray, box: Dict[str, int]) -> np.ndarray:
        image_height, image_width = image_bgr.shape[:2]
        x, y = int(box["x"]), int(box["y"])
        width, height = int(box["width"]), int(box["height"])
        if width < MIN_FACE_SIZE or height < MIN_FACE_SIZE:
            raise ValueError("Face is too small for anti-spoof analysis.")

        side = max(1, int(max(width, height) * 1.5))
        center_x, center_y = x + width / 2.0, y + height / 2.0
        left = int(center_x - side / 2.0)
        top = int(center_y - side / 2.0)
        right, bottom = left + side, top + side
        crop = image_bgr[max(0, top):min(image_height, bottom), max(0, left):min(image_width, right)]
        if crop.size == 0:
            raise ValueError("Face crop is outside the image.")
        crop = cv2.copyMakeBorder(
            crop,
            max(0, -top),
            max(0, bottom - image_height),
            max(0, -left),
            max(0, right - image_width),
            cv2.BORDER_REFLECT_101,
        )
        if crop.shape[0] != side or crop.shape[1] != side:
            raise ValueError("Face crop could not be padded to the expected square.")
        return crop

    def score(self, image_bgr: np.ndarray, box: Dict[str, int]) -> float:
        """Return the upstream real-logit minus spoof-logit score."""
        crop = self._crop(image_bgr, box)
        rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
        ratio = MODEL_INPUT_SIZE / float(max(rgb.shape[:2]))
        scaled_size = (
            max(1, int(rgb.shape[1] * ratio)),
            max(1, int(rgb.shape[0] * ratio)),
        )
        interpolation = cv2.INTER_LANCZOS4 if ratio > 1.0 else cv2.INTER_AREA
        resized = cv2.resize(rgb, scaled_size, interpolation=interpolation)
        delta_w = MODEL_INPUT_SIZE - scaled_size[0]
        delta_h = MODEL_INPUT_SIZE - scaled_size[1]
        resized = cv2.copyMakeBorder(
            resized,
            delta_h // 2,
            delta_h - delta_h // 2,
            delta_w // 2,
            delta_w - delta_w // 2,
            cv2.BORDER_REFLECT_101,
        )
        tensor = np.ascontiguousarray(
            resized.transpose(2, 0, 1)[None, ...].astype(np.float32) / 255.0
        )
        try:
            with self._lock:
                self._net.setInput(tensor)
                logits = np.asarray(self._net.forward(), dtype=np.float32).reshape(-1)
        except Exception as exc:
            raise LivenessModelNotLoadedError("Face anti-spoof inference failed.") from exc
        if logits.shape != (2,) or not np.isfinite(logits).all():
            raise LivenessModelNotLoadedError("Face anti-spoof model returned invalid logits.")
        return float(logits[0] - logits[1])


@dataclass(frozen=True)
class FrameLivenessResult:
    status: str
    target_index: Optional[int] = None
    embedding: Optional[np.ndarray] = None
    proof_id: Optional[str] = None
    expires_in_seconds: Optional[int] = None


@dataclass(frozen=True)
class _Challenge:
    challenge_id: str
    action: str
    issued_at: float
    expires_at: float


@dataclass(frozen=True)
class _Proof:
    proof_id: str
    embedding: np.ndarray
    expires_at: float
    hard_expires_at: float


class LivenessService:
    """Bounded, process-local challenge state; frames are only used during verification."""

    def __init__(
        self,
        classifier: FaceAntiSpoofClassifier,
        *,
        detector_getter: Callable[[], Any] = get_face_detector,
        recognizer_getter: Callable[[], Any] = get_face_recognizer,
        expression_getter: Optional[Callable[[], Any]] = None,
        clock: Callable[[], float] = time.monotonic,
        challenge_ttl_seconds: float = CHALLENGE_TTL_SECONDS,
        proof_ttl_seconds: float = PROOF_TTL_SECONDS,
    ) -> None:
        self.classifier = classifier
        self._detector_getter = detector_getter
        self._recognizer_getter = recognizer_getter
        self._expression_getter = expression_getter
        self._clock = clock
        self.challenge_ttl_seconds = challenge_ttl_seconds
        self.proof_ttl_seconds = proof_ttl_seconds
        self._challenges: "OrderedDict[Hashable, _Challenge]" = OrderedDict()
        self._challenge_epochs: "OrderedDict[Hashable, Tuple[str, float]]" = OrderedDict()
        self._proofs: "OrderedDict[Hashable, _Proof]" = OrderedDict()
        self._lock = threading.Lock()

    def issue_challenge(self, stream_key: Hashable) -> Dict[str, Any]:
        now = self._clock()
        action = secrets.choice(tuple(CHALLENGE_PROMPTS))
        challenge = _Challenge(
            challenge_id=secrets.token_urlsafe(24),
            action=action,
            issued_at=now,
            expires_at=now + self.challenge_ttl_seconds,
        )
        with self._lock:
            self._purge(now)
            self._proofs.pop(stream_key, None)
            self._challenges[stream_key] = challenge
            self._challenges.move_to_end(stream_key)
            self._challenge_epochs[stream_key] = (
                challenge.challenge_id,
                challenge.expires_at + VERIFICATION_TIMEOUT_SECONDS,
            )
            self._challenge_epochs.move_to_end(stream_key)
            self._cap(self._challenges)
            self._cap(self._challenge_epochs)
        return {
            "status": "ok",
            "challenge_id": challenge.challenge_id,
            "action": action,
            "prompt": CHALLENGE_PROMPTS[action],
            "expires_in_seconds": int(self.challenge_ttl_seconds),
        }

    def verify_challenge(
        self,
        stream_key: Hashable,
        challenge_id: str,
        frames_bgr: Sequence[np.ndarray],
        received_at: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Check the frames of one challenge.

        The time limit applies to ``received_at`` (``time.monotonic()`` when the frames
        had fully arrived), so a slow server never fails a person who answered in time.
        """
        now = self._clock()
        if received_at is None:
            received_at = now

        def fail(reason: str) -> Dict[str, Any]:
            # No stream key or challenge id: both lead back to one person's browser.
            log.info(
                "Live check failed: %s; frames arrived %s after the challenge; %d frames.",
                reason,
                "at an unknown time" if challenge is None else f"{received_at - challenge.issued_at:.1f}s",
                len(frames_bgr),
            )
            return self._failed_verification(reason)

        with self._lock:
            challenge = self._challenges.pop(stream_key, None)
            epoch = self._challenge_epochs.get(stream_key)
            if epoch is not None and epoch[0] == challenge_id:
                # Keep the epoch while the frames are processed, or _purge would drop it.
                self._challenge_epochs[stream_key] = (challenge_id, now + VERIFICATION_TIMEOUT_SECONDS)
            self._proofs.pop(stream_key, None)
        if (
            challenge is None
            or challenge.challenge_id != challenge_id
            or epoch is None
            or epoch[0] != challenge_id
            or not MIN_CHALLENGE_FRAMES <= len(frames_bgr) <= MAX_CHALLENGE_FRAMES
        ):
            # Replaced, already used, or lost in a server restart: not a timeout.
            return fail("interrupted")
        if received_at >= challenge.expires_at:
            return fail("expired")

        try:
            detector = self._detector_getter()
            recognizer = self._recognizer_getter()
            expression_classifier = (
                self._expression_getter() if challenge.action == "smile" and self._expression_getter else None
            )
            yaw_values: List[float] = []
            happy_values: List[float] = []
            embeddings: List[np.ndarray] = []
            pad_scores: List[float] = []
            skipped: "Counter[str]" = Counter()
            max_skipped = min(
                int(len(frames_bgr) * MAX_SKIPPED_FRAME_SHARE),
                len(frames_bgr) - MIN_CHALLENGE_FRAMES,
            )

            for frame in frames_bgr:
                if (
                    not isinstance(frame, np.ndarray)
                    or frame.ndim != 3
                    or frame.shape[2] != 3
                    or frame.size == 0
                ):
                    return fail("no_face")
                faces = detector.detect_faces(frame)
                problem = self._frame_problem(faces)
                if problem is not None:
                    skipped[problem] += 1
                    if sum(skipped.values()) > max_skipped:
                        return fail(skipped.most_common(1)[0][0])
                    continue
                face = faces[0]
                pad_scores.append(self.classifier.score(frame, face["box"]))
                embeddings.append(recognizer.extract_feature(frame, face["raw_face"]))
                yaw_values.append(self._yaw(face.get("landmarks")))
                if expression_classifier is not None:
                    expression = expression_classifier.classify_face(
                        frame, landmarks=face.get("landmarks"), box=face["box"]
                    )
                    happy_values.append(float(expression.get("scores", {}).get("happy", 0.0)))

            real_frames_required = int(np.ceil(len(pad_scores) * 0.8))
            if sum(score >= PAD_LOGIT_THRESHOLD for score in pad_scores) < real_frames_required:
                return fail("not_live")
            if not self._same_face(embeddings, recognizer):
                return fail("not_live")
            if challenge.action == "turn_head" and not self._turned_head(yaw_values):
                return fail("action_not_seen")
            if challenge.action == "smile" and not self._smiled(happy_values):
                return fail("action_not_seen")
        except Exception:
            log.exception("Liveness challenge verification failed.")
            raise

        verified_at = self._clock()
        proof = _Proof(
            proof_id=secrets.token_urlsafe(18),
            embedding=embeddings[-1].reshape(-1).copy(),
            expires_at=verified_at + self.proof_ttl_seconds,
            hard_expires_at=verified_at + PROOF_MAX_SECONDS,
        )
        with self._lock:
            completed_at = self._clock()
            self._purge(completed_at)
            current_epoch = self._challenge_epochs.get(stream_key)
            if (
                current_epoch is None
                or current_epoch[0] != challenge_id
                or stream_key in self._challenges
            ):
                return fail("interrupted")
            self._proofs[stream_key] = proof
            self._proofs.move_to_end(stream_key)
            self._cap(self._proofs)
        return {
            "status": "ok",
            "verified": True,
            "expires_in_seconds": int(self.proof_ttl_seconds),
        }

    def verify_frame(
        self,
        stream_key: Optional[Hashable],
        image_bgr: np.ndarray,
        detected_faces: Sequence[Dict[str, Any]],
    ) -> FrameLivenessResult:
        if stream_key is None:
            return FrameLivenessResult(status="required")
        now = self._clock()
        with self._lock:
            proof = self._proofs.get(stream_key)
            if proof is not None and now < proof.expires_at:
                self._proofs.move_to_end(stream_key)
            else:
                self._proofs.pop(stream_key, None)
                proof = None
        if proof is None:
            return FrameLivenessResult(status="required")
        if not detected_faces:
            self._invalidate_proof(stream_key, proof.proof_id)
            return FrameLivenessResult(status="rejected")

        recognizer = self._recognizer_getter()
        candidates: List[Tuple[float, int, np.ndarray]] = []
        for index, face in enumerate(detected_faces):
            try:
                embedding = recognizer.extract_feature(image_bgr, face["raw_face"])
                similarity = recognizer.compute_similarity(proof.embedding, embedding)
            except Exception:
                log.exception("Could not verify face continuity for an active liveness proof.")
                raise
            candidates.append((similarity, index, embedding))
        similarity, target_index, embedding = max(candidates, key=lambda item: item[0])
        target_face = detected_faces[target_index]
        if (
            similarity < TRACK_COSINE_THRESHOLD
            or min(target_face["box"]["width"], target_face["box"]["height"]) < MIN_FACE_SIZE
            or self.classifier.score(image_bgr, target_face["box"]) < PAD_LOGIT_THRESHOLD
        ):
            self._invalidate_proof(stream_key, proof.proof_id)
            return FrameLivenessResult(status="rejected")

        with self._lock:
            checked_at = self._clock()
            current = self._proofs.get(stream_key)
            if current is None or current.proof_id != proof.proof_id or checked_at >= current.expires_at:
                return FrameLivenessResult(status="required")
            expires_at = min(checked_at + self.proof_ttl_seconds, current.hard_expires_at)
            self._proofs[stream_key] = replace(current, expires_at=expires_at)
        return FrameLivenessResult(
            status="verified",
            target_index=target_index,
            embedding=embedding,
            proof_id=proof.proof_id,
            expires_in_seconds=int(expires_at - checked_at),
        )

    def _invalidate_proof(self, stream_key: Hashable, proof_id: str) -> None:
        with self._lock:
            current = self._proofs.get(stream_key)
            if current is not None and current.proof_id == proof_id:
                self._proofs.pop(stream_key, None)

    @staticmethod
    def _yaw(landmarks: Any) -> float:
        points = np.asarray(landmarks, dtype=np.float32)
        if points.shape != (5, 2):
            raise ValueError("Face detector returned invalid landmarks.")
        eye_mid = (points[0] + points[1]) / 2.0
        eye_distance = float(np.linalg.norm(points[0] - points[1]))
        if eye_distance < 1.0:
            raise ValueError("Face detector returned invalid eye landmarks.")
        return float((points[2, 0] - eye_mid[0]) / eye_distance)

    @staticmethod
    def _turned_head(yaw_values: Sequence[float]) -> bool:
        if len(yaw_values) < 6:
            return False
        baseline = float(np.median(yaw_values[:3]))
        return max(abs(value - baseline) for value in yaw_values[3:]) >= 0.14

    @staticmethod
    def _smiled(happy_values: Sequence[float]) -> bool:
        if len(happy_values) < 6:
            return False
        # Any relaxed moment before the smile counts, so someone already smiling can pass.
        return any(
            value >= 0.5 and value - float(np.mean(sorted(happy_values[:index])[:2])) >= 0.2
            for index, value in enumerate(happy_values)
            if index >= 2
        )

    @staticmethod
    def _same_face(embeddings: Sequence[np.ndarray], recognizer: Any) -> bool:
        if len(embeddings) < MIN_CHALLENGE_FRAMES:
            return False
        reference = embeddings[0]
        return all(
            recognizer.compute_similarity(reference, embedding) >= TRACK_COSINE_THRESHOLD
            for embedding in embeddings[1:]
        )

    @staticmethod
    def _frame_problem(faces: Sequence[Dict[str, Any]]) -> Optional[str]:
        """Why a challenge frame is unusable, or None. With several faces none is picked:
        a live person must not vouch for a photo held beside them."""
        if not faces:
            return "no_face"
        if len(faces) > 1:
            return "multiple_faces"
        box = faces[0]["box"]
        return "too_far" if min(box["width"], box["height"]) < MIN_FACE_SIZE else None

    @staticmethod
    def _failed_verification(reason: str) -> Dict[str, Any]:
        return {
            "status": "ok",
            "verified": False,
            "reason": reason,
            "message": FAILURE_MESSAGES[reason],
        }

    def _purge(self, now: float) -> None:
        for key in list(self._challenges):
            # Kept a while past the deadline, so a late answer is told it was late.
            if now >= self._challenges[key].expires_at + VERIFICATION_TIMEOUT_SECONDS:
                self._challenges.pop(key, None)
        for key in list(self._proofs):
            if now >= self._proofs[key].expires_at:
                self._proofs.pop(key, None)
        for key in list(self._challenge_epochs):
            if now >= self._challenge_epochs[key][1]:
                self._challenge_epochs.pop(key, None)

    @staticmethod
    def _cap(items: OrderedDict) -> None:
        while len(items) > MAX_STREAMS:
            items.popitem(last=False)


_service: Optional[LivenessService] = None
_service_lock = threading.Lock()


def get_liveness_service() -> LivenessService:
    """Return the process-wide verifier for the configured, pinned PAD model."""
    global _service
    model_path = current_app.config["PAD_MODEL_PATH"]
    if _service is None or _service.classifier.model_path != model_path:
        with _service_lock:
            if _service is None or _service.classifier.model_path != model_path:
                classifier = FaceAntiSpoofClassifier(model_path)
                from app.services.expressions import get_expression_classifier

                _service = LivenessService(
                    classifier,
                    expression_getter=get_expression_classifier,
                )
    return _service


def reset_liveness_service() -> None:
    """Clear process-local challenge state, primarily for application teardown and tests."""
    global _service
    with _service_lock:
        _service = None
