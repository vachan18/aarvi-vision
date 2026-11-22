"""Ensure local ONNX model weights exist for face detection, recognition, and expressions.

Downloads missing model files directly from OpenCV Zoo if not already present.
"""
import os
import sys
import urllib.request

MODELS = {
    "face_detection_yunet_2023mar.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "facial_expression_recognition_mobilefacenet_2022july.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/facial_expression_recognition/facial_expression_recognition_mobilefacenet_2022july.onnx",
}


def ensure_models() -> None:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    models_dir = os.path.join(base_dir, "models")
    os.makedirs(models_dir, exist_ok=True)

    for filename, url in MODELS.items():
        target_path = os.path.join(models_dir, filename)
        if os.path.isfile(target_path) and os.path.getsize(target_path) > 1000:
            print(f"[OK] Model already exists: {filename} ({os.path.getsize(target_path)} bytes)")
            continue

        print(f"[DOWNLOADING] {filename} from OpenCV Zoo...")
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (AI-Person-Recognition-Deployment)"},
            )
            # URLs are hardcoded https:// OpenCV Zoo links, so no file:// or custom schemes.
            with urllib.request.urlopen(req, timeout=120) as resp, open(target_path, "wb") as out_f:  # nosec B310
                downloaded = 0
                chunk_size = 64 * 1024
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    out_f.write(chunk)
                    downloaded += len(chunk)
            print(f"[DOWNLOADED] {filename} successfully ({downloaded} bytes)")
        except Exception as exc:
            print(f"[WARNING] Could not download {filename}: {exc}", file=sys.stderr)
            # If download fails, don't break the build if the model is optional or fallback


if __name__ == "__main__":
    ensure_models()

