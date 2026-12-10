"""Measure expression-estimate accuracy on locally labelled, consented face photos (#70).

    python scripts/eval/evaluate_expressions.py --data data/eval/local_expr

Layout: ``data/eval/local_expr/<label>/*.jpg`` where <label> is one of the
reported classes (angry, fearful, happy, neutral, sad, surprised). Only photos
of people who agreed to it; the folder is under data/, which git ignores.

Runs the production classifier (alignment, minimum face size, disgust
suppression) on the largest face of each photo and reports per-class recall, a
confusion matrix, and for several confidence thresholds how often an
expression would be spoken and how often it would be right. Writes
``data/eval/reports/<UTC time>/expressions.json`` and prints a summary.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.services.expressions import REPORTED_EXPRESSION_LABELS, ExpressionClassifier  # noqa: E402
from app.services.face_detector import FaceDetector, largest_face  # noqa: E402
from app.services.recognition_eval import expression_report  # noqa: E402

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "eval" / "local_expr")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "eval" / "reports")
    args = parser.parse_args(argv)
    if not args.data.is_dir():
        parser.error(f"{args.data} is not a folder (layout in this file's docstring)")

    detector = FaceDetector(Config.YUNET_MODEL_PATH, Config.YUNET_SCORE_THRESHOLD, Config.YUNET_NMS_THRESHOLD)
    classifier = ExpressionClassifier(
        model_path=Config.FER_MODEL_PATH,
        confidence_threshold=Config.FER_CONFIDENCE_THRESHOLD,
        min_face_size=Config.FER_MIN_FACE_SIZE,
    )
    true, predicted, confidence = [], [], []
    for folder in sorted(p for p in args.data.iterdir() if p.is_dir()):
        if folder.name not in REPORTED_EXPRESSION_LABELS:
            print(f"skip {folder.name}: not a reported class {REPORTED_EXPRESSION_LABELS}")
            continue
        for path in sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES):
            image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
            face = largest_face(detector.detect_faces(image)) if image is not None else None
            result = (
                classifier.classify_face(image, landmarks=face["landmarks"], box=face["box"]) if face else None
            )
            true.append(folder.name)
            if not result or result["status"] == "unusable":
                predicted.append(None)
                confidence.append(0.0)
            else:
                predicted.append(result.get("candidate") or result.get("label"))
                confidence.append(float(result.get("confidence") or 0.0))
    if not true:
        parser.error("no labelled photos found")

    report = expression_report(true, predicted, confidence)
    report["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report["fer_confidence_threshold"] = Config.FER_CONFIDENCE_THRESHOLD
    out = args.out / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=True)
    (out / "expressions.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"{report['faces']} faces, accuracy of usable estimates {report['accuracy']:.1%}")
    for label, recall in report["per_class_recall"].items():
        print(f"  {label:<10} recall {recall:.1%}")
    for row in report["by_threshold"]:
        print(f"  confidence >= {row['threshold']:.2f}: spoken {row['coverage']:.1%}, right {row['accuracy']:.1%}")
    print(f"Report: {out / 'expressions.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
