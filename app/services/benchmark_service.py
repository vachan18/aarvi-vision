"""Automated Performance Benchmarking Service ([D10] Issue #51).

Profiles model execution speed across detection, alignment, embedding,
and expression classification stages, calculating inference FPS and
recommending hardware acceleration configurations.
"""
import logging
import os
import platform
import statistics
import time
from typing import Any, Dict, List, Sequence

import cv2
import numpy as np

logger = logging.getLogger(__name__)

MATCHING_GALLERY_SIZES = (1, 50, 500)
MATCHING_PHOTOS_PER_IDENTITY = 5
MATCHING_RUNS = 50


class BenchmarkService:
    @classmethod
    def _create_synthetic_test_frame(cls) -> np.ndarray:
        """Create a synthetic 640x480 test image containing a synthetic face."""
        img = np.full((480, 640, 3), 200, dtype=np.uint8)
        # Draw face oval
        cv2.ellipse(img, (320, 240), (100, 130), 0, 0, 360, (230, 210, 190), -1)
        # Draw eyes
        cv2.circle(img, (285, 210), 12, (50, 40, 30), -1)
        cv2.circle(img, (355, 210), 12, (50, 40, 30), -1)
        # Draw nose
        cv2.line(img, (320, 220), (320, 250), (180, 160, 140), 3)
        # Draw smile
        cv2.ellipse(img, (320, 275), (40, 20), 0, 0, 180, (80, 50, 50), 3)
        return img

    @classmethod
    def benchmark_matching(
        cls,
        sizes: Sequence[int] = MATCHING_GALLERY_SIZES,
        photos_per_identity: int = MATCHING_PHOTOS_PER_IDENTITY,
        runs: int = MATCHING_RUNS,
    ) -> Dict[str, Any]:
        """Time gallery matching for one face on synthetic galleries ([I2] #85).

        Uses random unit embeddings, so it measures the matching step alone,
        independent of how many people are enrolled on this server.
        """
        from app.services.identity_gallery import EMBEDDING_DIM, GallerySnapshot

        rng = np.random.default_rng(85)
        results = []
        for size in sizes:
            identities = []
            for pid in range(1, size + 1):
                embs = list(rng.normal(size=(photos_per_identity, 1, EMBEDDING_DIM)).astype(np.float32))
                mean = np.mean(np.vstack(embs), axis=0, keepdims=True)
                identities.append({
                    "person_id": pid,
                    "name": f"benchmark-{pid}",
                    "embeddings": embs,
                    "centroid": mean / np.linalg.norm(mean),
                    "photos_count": photos_per_identity,
                })
            snapshot = GallerySnapshot.from_identities(
                identities, token=None, model_signature="benchmark", database_path="", next_expiry=None
            )
            probe = rng.normal(size=(1, EMBEDDING_DIM)).astype(np.float32)
            snapshot.match(probe)  # warm-up
            timings = []
            for _ in range(runs):
                start = time.perf_counter()
                snapshot.match(probe)
                timings.append((time.perf_counter() - start) * 1000.0)
            results.append({
                "identities": size,
                "embeddings": size * photos_per_identity,
                "p50_ms": round(float(np.percentile(timings, 50)), 3),
                "p95_ms": round(float(np.percentile(timings, 95)), 3),
            })
        return {"photos_per_identity": photos_per_identity, "faces_per_frame": 1, "runs": runs, "galleries": results}

    @classmethod
    def run_benchmark(cls, iterations: int = 5) -> Dict[str, Any]:
        """Execute benchmark runs measuring detection, alignment, embedding, and emotion inference."""
        from app.services.expressions import get_expression_classifier
        from app.services.face_detector import get_face_detector
        from app.services.face_recognizer import get_face_recognizer

        iterations = max(1, min(iterations, 20))
        detector = get_face_detector()
        recognizer = get_face_recognizer()
        classifier = get_expression_classifier()

        test_frame = cls._create_synthetic_test_frame()

        detection_times: List[float] = []
        embedding_times: List[float] = []
        expression_times: List[float] = []
        total_times: List[float] = []

        # Synthetic face coordinates for fallback if detector skips synthetic face
        fallback_face = np.array(
            [220.0, 110.0, 200.0, 260.0, 285.0, 210.0, 355.0, 210.0, 320.0, 245.0, 290.0, 275.0, 350.0, 275.0, 0.95],
            dtype=np.float32,
        )

        for _ in range(iterations):
            iter_start = time.perf_counter()

            # 1. Detection stage
            t0 = time.perf_counter()
            faces = []
            try:
                faces = detector.detect_faces(test_frame)
            except Exception:
                pass
            detection_duration = (time.perf_counter() - t0) * 1000.0
            detection_times.append(detection_duration)

            face_coords = faces[0]["raw_face"] if faces else fallback_face

            # 2. Alignment & Feature Embedding stage
            t1 = time.perf_counter()
            try:
                recognizer.extract_feature(test_frame, face_coords)
            except Exception:
                pass
            embedding_duration = (time.perf_counter() - t1) * 1000.0
            embedding_times.append(embedding_duration)

            # 3. Facial Expression Recognition stage
            t2 = time.perf_counter()
            try:
                if hasattr(classifier, "classify_face"):
                    classifier.classify_face(test_frame)
                elif hasattr(classifier, "classify"):
                    classifier.classify(test_frame, face_coords)
            except Exception:
                pass
            expression_duration = (time.perf_counter() - t2) * 1000.0
            expression_times.append(expression_duration)

            iter_duration = (time.perf_counter() - iter_start) * 1000.0
            total_times.append(iter_duration)

        def _stats(arr: List[float]) -> Dict[str, float]:
            return {
                "avg_ms": round(statistics.mean(arr), 2),
                "min_ms": round(min(arr), 2),
                "max_ms": round(max(arr), 2),
            }

        avg_total_ms = statistics.mean(total_times)
        fps = round(1000.0 / avg_total_ms, 1) if avg_total_ms > 0 else 0.0

        # Acceleration Hardware Profile
        has_cuda = False
        try:
            has_cuda = cv2.cuda.getCudaEnabledDeviceCount() > 0
        except Exception:
            pass

        has_opencl = False
        try:
            has_opencl = cv2.ocl.haveOpenCL()
        except Exception:
            pass

        recommendations = []
        if has_cuda:
            recommendations.append("NVIDIA CUDA GPU detected. Enable cv2.dnn.DNN_BACKEND_CUDA for up to 5x inference acceleration.")
        else:
            recommendations.append("No CUDA GPU detected. System is running on CPU inference.")

        if has_opencl:
            recommendations.append("OpenCL acceleration is available on this host.")

        recommendations.append("For Intel CPUs or iGPUs, consider Intel OpenVINO backend (cv2.dnn.DNN_BACKEND_INFERENCE_ENGINE) for 2x performance.")
        recommendations.append("Reduce camera resolution to 640x480 to minimize resize overhead and maximize FPS.")

        return {
            "status": "ok",
            "iterations": iterations,
            "fps": fps,
            "total_latency": _stats(total_times),
            "stages": {
                "detection": _stats(detection_times),
                "face_embedding": _stats(embedding_times),
                "expression_classification": _stats(expression_times),
            },
            "matching_stage": cls.benchmark_matching(),
            "system_info": {
                "os": platform.system(),
                "os_release": platform.release(),
                "python_version": platform.python_version(),
                "cpu_count": os.cpu_count() or 1,
                "opencv_version": cv2.__version__,
                "cuda_enabled": has_cuda,
                "opencl_enabled": has_opencl,
            },
            "recommendations": recommendations,
        }

