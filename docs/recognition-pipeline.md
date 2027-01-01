# Recognition pipeline: architecture and performance

This document describes how one camera frame becomes a spoken name. It records what each stage costs, measured with `scripts/eval/benchmark_pipeline.py` ([#221](https://github.com/vachan18/aarvi-vision/issues/221)), and ranks the bottlenecks.

Accuracy (FAR, FRR, thresholds) is covered in [testing-and-evaluation.md](testing-and-evaluation.md) §4 and [ADR 0003](adr/0003-recognition-thresholds.md).

## 1. One frame, end to end

```mermaid
flowchart LR
    Cam[Camera 1280x720<br/>useCamera.ts] -->|randomized action + 8-24 frames| Challenge[POST /api/liveness/*]
    Challenge --> Gate[YuNet + MiniFASNet PAD<br/>motion + SFace continuity]
    Gate -->|proof bound to stream, 8 s, renewed up to 60 s| API[POST /api/recognize<br/>api.py]
    Cam -->|JPEG q0.85 frame<br/>every 1.2 s, one in flight| API
    API -->|rate limit, size check,<br/>base64 + imdecode| Q[Frame queue<br/>frame_queue.py]
    Q --> Det[YuNet detect<br/>face_detector.py]
    Det -->|box + 5 landmarks| Emb[SFace alignCrop + feature<br/>face_recognizer.py]
    Det --> Exp[Expression net<br/>expressions.py]
    Emb -->|128-d embedding| Gal[Gallery match<br/>identity_gallery.py]
    Gal -->|best, runner-up| Pol[classify<br/>match_policy.py]
    Pol -->|recognized / uncertain / unknown| Trk[Track + vote<br/>face_track_service.py]
    Trk -->|confirmation| Log[History<br/>recognition_log_service.py]
    Trk -->|JSON| Say[Announce<br/>announcement.ts]
```

Still-image uploads, missing proofs, expired proofs and failed current-frame PAD checks return no identity. The browser's optional blink counter is local-only; the server does not accept its count as proof.

| # | Stage | Code | What it does |
|---|---|---|---|
| 0 | Liveness challenge | `app/routes/api.py`, `app/services/liveness_service.py` | Server selects a one-use `turn_head` or `smile` prompt (40 s expiry, measured when the frames have fully arrived, so server processing time does not count). The browser sends 10 images; the server accepts 8–24, bounds their size and pixels, and processes them transiently. YuNet requires exactly one face of at least 64 px; up to 20% of the frames may miss that and are skipped, with at least 8 left. MiniFASNet scores PAD on every remaining frame, SFace checks continuity, and server-side landmarks/expression scores must show the selected action. A failed check returns a `reason`: `expired` (too late), `interrupted` (the challenge was replaced, used or lost in a restart), `no_face`, `multiple_faces`, `too_far`, `action_not_seen` or `not_live`. A successful proof is bound to the camera stream for 8 s: to its random id alone when that has 32 or more characters, so a phone that changes network keeps its check, otherwise to client address and id. |
| 1 | Capture | `frontend/src/hooks/useCamera.ts`, `features/live-vision/frames.ts`, `useRecognitionLoop.ts` | Asks the camera for 1280×720 (`ideal`). After a challenge, sends JPEG frames (quality 0.85) one at a time, at most every 1200 ms. Backs off on 429/503 and pauses while the tab is hidden. |
| 2 | Admission | `app/routes/api.py` `recognize`, `app/services/rate_limiter.py`, `app/services/frame_queue.py` | Rate and request-size limits apply to challenge, verification and recognition. Recognition frames use the bounded queue; a full queue returns 503 with `Retry-After`. Gunicorn: 1 worker, 4 threads. |
| 3 | Live proof | `LivenessService.verify_frame` | Requires an unexpired proof, matches the face to the challenge embedding, and re-runs MiniFASNet on the current identity frame. A passing frame renews the proof for 8 s, for at most 60 s after the challenge; the response reports `liveness.expires_in_seconds`. If PAD or continuity fails, the proof is invalidated and no matching, logging or unknown-face clustering occurs. |
| 4 | Detection | `FaceDetector.detect_faces` | `cv2.FaceDetectorYN` (YuNet 2023mar) runs on a capped copy and returns the face box, score and 5 landmarks. |
| 5 | Embedding | `FaceRecognizer.extract_feature` | `alignCrop` warps the face to 112×112 from the 5 landmarks. SFace (2021dec, fp32) then turns it into a 128-d float32 vector, checked for shape and NaN/Inf. |
| 6 | Expression | `ExpressionClassifier.classify_face` | A MobileFaceNet expression model runs on the verified face. |
| 7 | Gallery | `identity_gallery.get_gallery`, `GallerySnapshot.match` | A cached matrix snapshot of unit exemplars plus per-person centroids. |
| 8 | Decision | `match_policy.classify` | **Recognized** needs similarity ≥ 0.51 and a lead of ≥ 0.05 over the runner-up. **Uncertain** covers 0.40–0.51, or a look-alike tie. Anything lower is **unknown**. |
| 9 | Unknown faces | `unknown_face_service.py` | Only verified live faces can enter unknown/uncertain clustering. |
| 10 | Confirmation | `FaceTracker.update`, `vote` | Names are confirmed after 2 of the last 3 frames for the same proof-bound stream. |
| 11 | History and speech | `recognition_log_service.py`, `announcement.ts` | Only verified and confirmed identity results are logged or announced. Thumbnails are encrypted with AES-256-GCM. |

The four models load once per process (lazy singletons) and run on the CPU through OpenCV DNN. ONNX Runtime is not used. Each model instance is shared and serialised by its own lock, because a `cv2` net is not thread-safe ([#148](https://github.com/vachan18/aarvi-vision/issues/148)).

## 2. Measured cost

Two back-to-back runs, 2026-12-11. The command was `python scripts/eval/benchmark_pipeline.py --runs 50 --warmup 5`, run on:
- Windows 11 on an Intel laptop (Family 6 Model 186), 16 logical CPUs, no GPU;
- Python 3.13.12, OpenCV 5.1.0, NumPy 2.5.5;
- OpenCV's default of 16 threads.

Frames are synthetic: `tests/data/sample_face.jpg` scaled to half the frame height on grey, one face per frame. The face's shorter side is 66 px at 640×480, 101 px at 1280×720 and 154 px at 1920×1080.

Times are p50 in ms, shown as run 1 / run 2. The same stage varied by up to 2× between the two runs, so **read ratios, not single values** (see §4).

### 2.1 Per-frame stages

| Stage | 640×480 | 1280×720 (camera default) | 1920×1080 |
|---|---|---|---|
| Decode base64 + JPEG | 2.1 / 3.5 | 4.7 / 6.5 | 12.0 / 14.6 |
| YuNet at native resolution | 11.0 / 22.3 | **31.6 / 55.7** | **106.4 / 117.5** |
| YuNet capped at 640 px long side, including the resize | (already ≤ 640) | 10.2 / 18.5 | 11.2 / 14.1 |
| YuNet capped at 480 px, including the resize | 8.3 / 15.6 | 8.3 / 17.0 | 7.7 / 11.4 |
| SFace align + embed, per face | 12.2 / 16.3 | 12.4 / 27.6 | 11.1 / 12.7 |
| Expression net, per face | 5.5 / 7.9 | 7.1 / 13.2 | 6.9 / 7.0 |

- The capped detector still found the face in every capped case. These faces are close-up, though: how small a face can shrink before it is lost is an accuracy question for [#222](https://github.com/vachan18/aarvi-vision/issues/222).
- CPU time per call is 3–9× the wall time for the model stages. Each OpenCV call already spreads over several cores.

### 2.2 Gallery matching, one face, synthetic gallery

| People × photos | Exemplars | p50 ms |
|---|---|---|
| 2 × 5 | 10 | 0.02 / 0.04 |
| 20 × 5 | 100 | 0.02 / 0.07 |
| 200 × 5 | 1 000 | 0.04 / 0.08 |
| 2 000 × 5 | 10 000 | 0.71 / 0.88 |

### 2.3 Full `RecognitionService.recognize_faces` call (1280×720, one face, with a stream key)

| Path | p50 ms | p95 ms |
|---|---|---|
| Stranger: empty gallery, so unknown-face clustering runs | 154.4 / 44.9 | 452.8 / 54.2 |
| Enrolled person, recognized | 79.1 / 57.0 | 118.4 / 89.6 |

Run 1's stranger figures are host noise, not code:
- A profile of 20 such calls put 70% of the time in YuNet's `detect`, 18% in SFace and 9% in the expression net.
- The rest — gallery token read, tracker, unknown-face clusterer, crop JPEG, latency analytics — came to about 1 ms per call.
- Per-call times did not grow over 80 calls.

This call excludes:
- the HTTP layer;
- the rate limiter;
- the frame queue;
- JSON serialisation;
- history logging (in `api.py`).

### 2.4 Throughput and threads (detect + embed, 1280×720)

| Concurrent callers | Shared model instances, as production does (frames/s) | One instance per thread (frames/s) |
|---|---|---|
| 1 | 19.9 / 15.2 | 21.1 / 17.5 |
| 2 | 21.5 / 18.5 | 17.5 / 20.3 |
| 4 | 17.4 / 19.5 | 19.3 / 18.7 |

| OpenCV threads | Detect + embed p50 ms |
|---|---|
| 1 | 108.9 / 93.2 |
| 16 (default) | 37.6 / 42.7 |

### 2.5 Memory

- Baseline resident memory after loading the three pre-liveness models: **113 MiB**. MiniFASNet was added later; current four-model memory has not been measured.
- Peak for the whole run: 862 / 871 MiB. This includes up to three extra model sets loaded for the per-thread test, and the 1080p frames.
- Python's own allocations peaked at 7.2 MiB. tracemalloc does not see OpenCV's native buffers.

| Model file | Size |
|---|---|
| YuNet `face_detection_yunet_2023mar.onnx` | 0.2 MiB |
| SFace `face_recognition_sface_2021dec.onnx` | 36.9 MiB |
| Expression `facial_expression_recognition_mobilefacenet_2022july.onnx` | 4.6 MiB |
| Face anti-spoofing `face_antispoofing_minifasnet_v2se.onnx` | 1.82 MiB |

The throughput and latency figures in this section are identity-pipeline baselines; they exclude challenge capture, PAD inference and end-to-end liveness verification.

## 3. Bottlenecks, ranked

1. **YuNet at full frame resolution.** This is the largest per-frame cost at the camera's 1280×720, and it grows with the pixel count: about 3× the 640-px-capped cost at 720p, and 8–10× at 1080p. Faces are aligned for SFace from the landmarks, so detection could run on a smaller copy while embedding still uses the full frame. Before choosing a default cap, its effect on small or distant faces must be measured (#222). The cap itself is [#224](https://github.com/vachan18/aarvi-vision/issues/224).
2. **SFace embedding, about 11–28 ms per face.** This is the price of the identity model itself. A cheaper int8 or ONNX Runtime variant is compared in [#225](https://github.com/vachan18/aarvi-vision/issues/225); it would need a re-index and recalibration.
3. **The expression net on every face, every frame, about 6–13 ms per face.** That is roughly half of SFace's cost, or about 13% of a 720p frame. Running it less often is part of #224.
4. **Base64 JPEG upload and decode, 5–7 ms at 720p** (a 55 KiB payload, one third larger as base64). Binary frames are [#87](https://github.com/vachan18/aarvi-vision/issues/87).
5. **The throughput ceiling is about 15–20 frames/s per process.** More threads do not raise it, whether they share the model instances or each have their own:
   - OpenCV already uses every core inside each call; forcing it to 1 thread makes detect + embed 2.2–2.9× slower.
   - So the per-model locks are not what limits throughput, and extra model copies would only cost memory.
   - At Live Vision's one frame per 1.2 s, that ceiling serves roughly 18–24 single-face cameras at once on this host. Production's smaller instance will serve fewer; it was not measured here.

**Not bottlenecks:**
- gallery matching (under 1 ms even at 10 000 exemplars);
- the gallery token read, the tracker and the unknown-face clusterer (about 1 ms together).

Faster matching or caching would not change frame time.

## 4. Limits of these measurements

- **One noisy host.** This is a laptop with power management and no CPU pinning. The same stage's p50 differed by up to 2× between two consecutive runs. Compare ratios within a run, and compare runs only on the same machine.
- **Not measured on production.** Production runs on Render's free plan in Docker on Linux, with fewer cores; expect higher latency there.
- **Synthetic frames.**
  - One frontal face on a plain background.
  - A cluttered scene changes detection cost a little.
  - Each extra face adds one SFace and one expression pass.
  - The `--image` option times a real camera frame; no such frame is included here.
- **Small faces untested.** Detection at reduced resolution was checked only on faces of 66–154 px. The cost to small and distant faces is measured in #222.
- **The full call is not the full request.** It excludes the HTTP layer, the rate limiter, the frame queue and history logging.
- **CPU only.** OpenCL is available on this host but unused by the app; CUDA is absent. No GPU or accelerator numbers exist.
- **ONNX Runtime not measured.** That comparison is #225.

## 5. Reproduce

```sh
python scripts/eval/benchmark_pipeline.py                 # 50 timed runs per stage, ~2 minutes
python scripts/eval/benchmark_pipeline.py --image frame.jpg  # also time a real camera frame
python scripts/eval/benchmark_pipeline.py --skip-full        # models only, no app or database
```

The report goes to `data/eval/reports/<UTC>-pipeline/report.md` and `report.json`, which are not committed. It records:
- the host and its CPU count;
- the Python, OpenCV and NumPy versions;
- OpenCV's thread count;
- OpenCL/CUDA availability;
- each model file's size and SHA-256 prefix.

Compare runs only on the same host and power settings.
