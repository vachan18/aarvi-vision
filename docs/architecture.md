# System Architecture: AI Person and Facial Expression Recognition

This document provides a comprehensive architectural description of the **AI-Based Person and Facial Expression Recognition** assistive system. The application operates **100% locally on CPU** without sending images, embeddings, or audio to any external cloud or AI services.

Security view: trust boundaries, assets and STRIDE threats are in [threat-model.md](threat-model.md); how to report a vulnerability is in [SECURITY.md](../SECURITY.md).

---

## 1. High-Level Architecture Overview

```mermaid
graph TD
    subgraph Client Browser [Client Browser Layer]
        UI[Web UI: Dashboard / Register / Manage]
        Cam[WebRTC Camera Stream]
        Canvas[Annotation Overlay & Frame Extraction]
        Speech[Web Speech Synthesis Engine]
        AbortCtrl[AbortController & Stale Guards]
        Challenge[Randomized spoken liveness challenge]
    end

    subgraph Flask Backend [Local Python / Flask Backend]
        App[Flask Application Factory]
        Routes[API & Page Routing]
        Sec[Security & CSP Middleware]
        DBService[Person & Image Database Service]
        RecService[Recognition Orchestrator]
        LiveService[Bounded liveness verifier]
    end

    subgraph CV Pipeline [Local Computer Vision Pipeline]
        YuNet[OpenCV Zoo YuNet Face Detection]
        SFace[OpenCV Zoo SFace Feature Extraction]
        FER[OpenCV Zoo MobileFaceNet Expression Analysis]
        PAD[MiniFASNet V2 SE Anti-Spoof Model]
    end

    subgraph Storage [Local Storage Layer]
        SQLite[(SQLite Database: app.db)]
        DiskFaces[(Local File Storage: data/faces/)]
        ONNXModels[(Local ONNX Weights: models/)]
    end

    Cam -->|Live preview| UI
    Cam --> Challenge
    Challenge -->|8-24 transient camera frames| Routes
    Routes --> LiveService --> PAD
    LiveService -->|verified stream-bound proof| RecService
    Canvas -->|POST /api/recognize frame| Routes
    RecService --> YuNet
    YuNet -->|Bounding box & 5 landmarks| SFace
    YuNet -->|Aligned 112x112 crop| FER
    YuNet -->|Face crop and landmarks| LiveService
    SFace -->|128-d float32 embedding| DBService
    DBService -->|Cosine similarity match| SQLite
    RecService -->|Structured JSON Response| Routes
    Routes -->|JSON Result| Canvas
    Canvas -->|Text announcement| Speech
    Speech -->|Spoken audio feedback| UI
    ONNXModels -.->|Local weights| YuNet
    ONNXModels -.->|Local weights| SFace
    ONNXModels -.->|Local weights| FER
    ONNXModels -.->|Pinned PAD weights| PAD
    DBService -.->|Image files| DiskFaces
```

---

## 2. Core Components and Responsibilities

### 2.1 Frontend Client (`app/static/`)
- **`camera.js` (WebRTC Hardware Isolation):**
  - Manages webcam stream lifecycle (`getUserMedia`, play, pause, release tracks).
  - Preserves strict hardware boundary: never performs network calls, canvas frame grabbing, or speech synthesis.
- **`recognition.js` (Assistive Client & Audio Dispatcher):**
  - Grabs video frames onto an offscreen canvas at controlled 1200ms intervals.
  - Implements single-flight request backpressure using `AbortController` and an incrementing `activeRequestId` to cancel in-flight network requests and reject stale out-of-order responses.
  - Draws color-coded bounding boxes on the canvas overlay (Green = Recognized, Amber = Uncertain, Red = Unknown).
  - Dispatches natural-language spoken announcements via the browser `window.speechSynthesis` API (`SpeechSynthesisUtterance`).
  - Enforces duplicate speech suppression, cooldown intervals (4s, 6s, 10s), voice mute toggle, and manual repeat controls.
  - Renders multi-face breakdown cards showing individual face coordinates, identity match scores, and expression estimates.
- **`register.js` & `manage.js`:**
  - Client-side form validation, informed consent verification, profile editing, and deletion.
  - `manage.js` reloads the people list when `sse:person_created` or `sse:database_updated` arrives.
- **`events.js` (live events, loaded only on pages that use them — currently `/manage`):**
  - One `/api/events` connection per browser: tabs elect a leader with the Web Locks API (`iris-sse-leader`), and the leader re-sends events to other tabs on `BroadcastChannel('iris-sse')`. These names predate the AARVI rename and are kept so that tabs running old and new code during an upgrade still share one connection.
  - Lets the browser reconnect after the server ends a stream (`retry:`), and backs off with jitter after a refusal (503).
  - The React app (`/app/manage`, `/app/person/<id>`) uses a port of this relay, `frontend/src/services/events/serverEvents.ts`, with the same names ([O3] #142).
  - The server publishes `person_created` (`person_id`, `name`) from registration and from enrolling an unknown-face suggestion. It publishes `database_updated` with an `action` after every other successful people change ([O3-F3] #169). The `action` values are `person_updated`, `person_deleted`, `photo_added`, `photo_replaced` and `photo_deleted`, which carry `person_id` (plus `image_id` for `photo_deleted`). `backup_restored` carries `count`. `batch_registered` carries `created` and `updated`, and is sent only when the batch changed something. `reindex_embeddings` and `auto_purge` carry `count`. Payloads hold only ids and counts. Both frontends refresh on any `database_updated` event and ignore `action`. The bus runs inside one process, so this relies on the single gunicorn worker.

### 2.2 Flask Application Server (`app/`)
- **Application Factory (`create_app` in `app/__init__.py`):**
  - Initializes application context, routes, SQLite database, error handlers, and security headers.
- **Security Middleware (`app/security.py`):**
  - Injects strict Content Security Policy (`script-src 'self'`, `default-src 'self'`, `media-src 'self' blob:`, `connect-src 'self'`).
  - Sets `Permissions-Policy: camera=(self), microphone=(), geolocation=()`.
  - Enforces `Cache-Control: no-store` on all dynamic routes and API responses.
- **Routing Layer (`app/routes/`):**
  - `pages.py`: Server-rendered Jinja2 views for `/` (Dashboard), `/register` (Registration), and `/manage` (Profile Directory).
  - `api.py`: JSON endpoints for `/api/liveness/challenge`, `/api/liveness/verify`, `/api/recognize`, and the other health/person routes.
- **Live events (`/api/events`, `app/services/event_bus.py`):**
  - Each open stream holds one Gunicorn worker thread. Streams are capped (`SSE_MAX_SUBSCRIBERS`, default 2; extra connections get `503` + `Retry-After`) and end after `SSE_STREAM_MAX_SECONDS` (default 300) so threads are recycled. A closed tab is released at the next heartbeat (`SSE_HEARTBEAT_SECONDS`). See [ADR 0001](adr/0001-sse-concurrency-model.md).

### 2.3 Computer Vision & ML Subsystems (`app/services/`)
Stage-by-stage flow, measured costs and ranked bottlenecks: [recognition-pipeline.md](recognition-pipeline.md).

- **Face Detector (`app/services/face_detector.py`):**
  - Implements OpenCV Zoo YuNet (`cv2.FaceDetectorYN`) in ONNX format (`face_detection_yunet_2023mar.onnx`).
  - Detects single and multiple faces, returning bounding box `[x, y, w, h]`, confidence score, and 5 facial landmarks (right eye, left eye, nose tip, right mouth corner, left mouth corner).
- **Face Recognizer (`app/services/face_recognizer.py`):**
  - Implements OpenCV Zoo SFace (`cv2.FaceRecognizerSF`) in ONNX format (`face_recognition_sface_2021dec.onnx`).
  - Aligns face crops using the 5 detected landmarks (`alignCrop`) and extracts 128-dimensional L2-normalized float32 feature embeddings (`feature`).
  - Computes cosine similarity between two embeddings (`compute_similarity`). Live matching uses the identity gallery below.
  - Decision rule (`app/services/match_policy.py`, defaults calibrated in [testing-and-evaluation.md](testing-and-evaluation.md) §4): $\ge 0.51$ and at least $0.05$ ahead of the runner-up person &rarr; Recognized; $0.40 \dots 0.51$, or a look-alike tie &rarr; Uncertain; $< 0.40$ &rarr; Unknown.
  - On live streams (`stream_id`), `app/services/face_track_service.py` follows each face across frames and confirms a name on 2 of the last 3 frames ([#92](https://github.com/vachan18/aarvi-vision/issues/92)); only confirmed names are shown, spoken and logged.
- **Facial Expression Classifier (`app/services/expressions.py`):**
  - Implements OpenCV Zoo MobileFaceNet (`cv2.dnn.readNetFromONNX`) in ONNX format (`facial_expression_recognition_mobilefacenet_2022july.onnx`).
  - Performs 5-point landmark similarity affine warping to standard $112 \times 112$ anchor coordinates (`cv2.estimateAffinePartial2D`).
  - Classifies into 7 universal categories: `angry`, `disgust`, `fearful`, `happy`, `neutral`, `sad`, `surprised`.
  - Converts raw logits to calibrated probabilities via Softmax ($P(c) = \frac{e^{z_c}}{\sum_k e^{z_k}}$).
  - Handles uncertainty (flags `uncertain` if top probability $< 0.45$) and degraded images (< 24px flags `unusable`).
  - Operates completely independently from identity recognition.
- **Liveness verifier (`app/services/liveness_service.py`):**
  - Issues a cryptographically random, one-use action challenge bound to a client and stream. Challenges expire after 20 seconds, measured when the frames have arrived. Proofs expire after 8 seconds; each passing identity frame renews them, for at most 60 seconds after the challenge.
  - Checks 8–24 bounded frames with YuNet, MiniFASNet PAD logits, SFace face continuity, and a server-selected head-turn or smile action. The verified face is bound to the short-lived proof; every identity frame is rechecked with PAD and SFace continuity.
  - Challenge frames are not retained or logged. A proof keeps only one transient face embedding in process memory; still uploads, legacy WebSocket recognition calls without proof, and failed challenges return no identity.
  - Client-side blink counting remains optional and is not trusted as server liveness evidence.
- **Recognition Orchestrator (`app/services/recognition_service.py`):**
  - Coordinates detection, gallery retrieval, identity matching, and expression analysis into a structured JSON payload with execution latency metrics.
  - The gallery (`PersonService.get_registered_identities_gallery`) holds only matchable identities: profiles whose `expires_at` has not passed, and only embeddings whose `model_signature` equals the active model's. Embeddings from another model are never compared; Diagnostics counts them and offers *Re-index now* ([H8] #82).
- **Identity gallery cache (`app/services/identity_gallery.py`, [I2] #85):**
  - Holds the gallery as matrices: unit-length exemplars grouped by person, and one centroid per person. All faces in a frame are matched in one step: each person's score is the higher of the similarity to their centroid and to their nearest exemplar, and the best person wins (the lowest id on a tie).
  - The snapshot is reused until something that affects matching changes. Database triggers (migration 10) give `gallery_state.token` a new random value on any insert, update or delete of an embedding, and on a person's rename, expiry change or deletion, so every write path is covered, including re-index, retention purge and raw SQL. A frame reads only that token; a cache hit runs no embeddings query.
  - Expiry needs no write, so the snapshot also keeps the earliest future `expires_at` and is rebuilt once that time passes. A restored backup brings its own token, and the restore also drops the snapshot.
  - `/api/benchmark` reports `matching_stage`: p50 and p95 matching time for one face at 1, 50 and 500 identities × 5 photos.
- **Recognition history (`app/services/recognition_log_service.py`):**
  - `/api/recognize` logs each face as a debounced row in `recognition_logs`. Its face thumbnail, when `HISTORY_THUMBNAILS` keeps one (default: registered people only), is stored AES-256-GCM encrypted in `thumbnail_enc` with the photo key and served by `GET /api/history/<id>/thumbnail`; API responses carry only `thumbnail_url` ([H7] #81).
  - Migration 9 adds the column; after the photo key loads, startup (and backup restore) encrypts any pre-#81 plaintext thumbnails, drops the old column and runs `VACUUM`.
- **Retention and maintenance scheduler (`app/services/retention_service.py`, `app/services/scheduler_service.py`):**
  - Each app process starts one daemon thread (`aarvi-maintenance`) that ticks every `RETENTION_PURGE_INTERVAL_SECONDS` (default 3600, minimum 60). Disabled under tests and with `RETENTION_SCHEDULER_ENABLED=0`.
  - Every tick clears expired unknown-face clusters in that process's memory.
  - The retention purge runs only in the process holding the `retention_purge` row in `scheduler_leases`. The row is claimed by one atomic upsert that succeeds only when it is free, expired, or already held by the caller; the holder renews it each tick, releases it on shutdown, and a crashed holder's lease expires after one interval plus 60 s. This works the same on Windows and Linux and needs no OS file lock.
  - The purge is idempotent. For each expired profile it deletes the recognition history (including thumbnails), the person row (cascading to photos and embeddings) and the photo files; it then deletes history older than `DATA_RETENTION_DAYS`, and logs one `retention_purge` audit event with person IDs only.
  - Expiry instants are stored as canonical UTC ISO-8601 (`2026-12-01T10:00:00+00:00`); caller input is normalised and invalid input is a 400, so SQL string comparison is chronological.

---

### 2.4 Concurrency and thread safety

Gunicorn runs one process with 4 request threads, and recognition frames run on 2 frame-queue workers (`app/services/frame_queue.py`). Shared in-memory state is protected as follows ([I6] #89, [I8] #148):

| Shared state | Used by | Protection |
|---|---|---|
| YuNet, SFace and expression nets (`face_detector.py`, `face_recognizer.py`, `expressions.py`) | Frame workers, enrolment, benchmark | A lock per model around each inference call. OpenCV nets are not safe to call from two threads at once. |
| Frame queue (`FrameQueueManager`) | Request threads | Lock. A full queue raises `FrameQueueFullError`; `/api/recognize` answers `503` with `Retry-After: 1` and `reason: recognition_busy`. Size: `FRAME_QUEUE_MAX_SIZE`. |
| Unknown-face clusters (`UnknownFaceTracker`) | Frame workers, suggestion endpoints | Re-entrant lock on every method. Enrolling a suggestion claims the cluster first, so two clicks register one person; a failed registration puts the cluster back. |
| Recognition-log debounce (`_LAST_LOGGED`) | Request threads | Lock; the window check and the timestamp are one step. A failed insert releases its claim. |
| Identity gallery snapshot (`identity_gallery.py`) | Frame workers | Immutable snapshot replaced in one assignment; rebuilds take a lock so only one thread rebuilds. |
| Event bus, rate limiters, analytics metrics cache | Request threads | Locks (already in place). |
| Latency history (`_LATENCY_HISTORY`, a bounded `deque`) | Frame workers | Needs no lock: `append` and `list()` are atomic under the GIL. |
| WebSocket server (`websocket_service.py`) | Nothing: never started | Dead code; removal is tracked in #88. |

## 3. Data Flow Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User as Visually Impaired User
    participant Browser as Client Browser (recognition.js)
    participant Flask as Flask API (/api/recognize)
    participant CV as OpenCV CV Pipeline (YuNet / SFace / FER)
    participant DB as SQLite Gallery (app.db)
    participant Speech as Web Speech Synthesis

    User->>Browser: Selects "Start Camera" or "Continuous Mode"
    loop Every 1200ms
        Browser->>Browser: Capture frame to offscreen canvas
        Browser->>Flask: POST /api/recognize { image: base64 }
        Flask->>CV: Detect faces (YuNet)
        CV-->>Flask: Bounding boxes & 5 landmarks
        alt Faces detected
            Flask->>DB: Fetch registered embeddings
            DB-->>Flask: Gallery vectors
            Flask->>CV: SFace alignCrop & extract 128-d feature
            Flask->>CV: Cosine matching vs gallery
            Flask->>CV: FER landmark alignment & Softmax logits
            CV-->>Flask: Identity & 7-class expression probabilities
        else No faces
            Flask-->>Browser: { faces_count: 0, status: ok }
        end
        Flask-->>Browser: JSON response { faces: [...], processing_time_ms: 27ms }
        Browser->>Browser: Cancel stale response if activeRequestId changed
        Browser->>Browser: Draw bounding box & multi-face cards
        Browser->>Speech: Dispatch announcement with cooldown check
        Speech->>User: Spoken voice: "Recognized Alice. Estimated visible expression: smiling."
    end
```

---

## 4. API Endpoints Specification

| Method | Endpoint | Description | Request Payload | Response Schema |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | System health, version, phase, and capabilities | None | `{"status": "ok", "app": "...", "version": "1.0.0", "phase": 7, "capabilities": {...}}` |
| `GET` | `/api/persons` | List registered profiles with optional `?q=` search | Query params | `{"status": "ok", "count": N, "persons": [...]}` |
| `POST` | `/api/persons` | Register a new person with photo and consent | `multipart/form-data` (name, photo, consent) | `{"status": "ok", "person": {"id": 1, "name": "..."}}` |
| `GET` | `/api/persons/<id>` | Retrieve profile by ID | None | `{"status": "ok", "person": {...}}` |
| `PUT` | `/api/persons/<id>` | Update person name | `{"name": "New Name"}` | `{"status": "ok", "person": {...}}` |
| `POST` | `/api/persons/<id>/image` | Replace person reference image & recompute embedding | `multipart/form-data` (photo) | `{"status": "ok", "person": {...}}` |
| `DELETE` | `/api/persons/<id>` | Delete person, disk photos, and face embeddings | None | `{"status": "ok", "message": "..."}` |
| `GET` | `/api/persons/<id>/image` | Serve protected facial photo | None | Binary image (`image/jpeg`, `Cache-Control: no-store`) |
| `POST` | `/api/recognize` | Perform face detection, identity matching, and FER | `{"image": "data:image/jpeg;base64,..."}` | `{"status": "ok", "faces_count": N, "faces": [...], "processing_time_ms": 26.7}` |


The table above shows the main endpoints. The full list:

### 4.1 Complete endpoint list

All endpoints are under `/api` and return JSON. When `API_KEY` is set, send it as `X-API-Key: <key>` or `Authorization: Bearer <key>`. Browsers sign in once with `POST /api/auth/key` and then use the session cookie. The key is never accepted as `?api_key=` (#80).

| Area | Endpoints |
|---|---|
| Health | `GET /health` |
| Recognition | `POST /recognize` (send the same `stream_id` with every frame of a live session to get multi-frame `confirmation`; see below) |
| People | `GET, POST /persons` · `GET, PUT, DELETE /persons/<id>` · `GET, POST /persons/<id>/image` · `GET, POST /persons/<id>/images` · `GET, DELETE /persons/<id>/images/<image_id>` · `GET /persons/<id>/consent` · `POST /persons/<id>/consent/withdraw` |
| Batch enrollment | `POST /persons/batch` (alias `POST /people/batch`) |
| Unknown-face suggestions | `GET /suggestions/unknown` · `POST /suggestions/unknown/<cluster_id>/enroll` · `POST /suggestions/unknown/<cluster_id>/dismiss` · `POST /suggestions/unknown/clear` |
| History | `GET, DELETE /history` · `GET /history/export` · `GET /history/stats` · `GET, DELETE /history/<log_id>` |
| Analytics | `GET /analytics/metrics` · `GET /analytics/expressions` · `GET /analytics/latency` · `GET /analytics/presence` · `GET /analytics/presence/export` |
| Backup | `GET /database/export` · `POST /database/import` · `GET /database/migrations` |
| Diagnostics | `GET /diagnostics` · `POST /diagnostics/recompute` · `POST /diagnostics/clear-cache` · `POST /diagnostics/reindex-embeddings` · `GET, POST /benchmark` |
| Data retention | `POST /retention/purge` |
| Auth | `GET /auth/verify` · `POST /auth/login` · `POST /auth/logout` · `POST /auth/key` · `POST /auth/key/logout` · `GET /auth/status` |
| Live events | `GET /events` (Server-Sent Events) |

**`POST /api/recognize`** takes `{"image": "<data URL>", "stream_id": "<optional>"}` (or multipart `image` and `stream_id`). `stream_id` is 8–64 of `A-Za-z0-9_-`, chosen by the client once per live session. Each face in the answer has:

- `status`, `person_id`, `name`, `similarity`: **this frame's** decision (`recognized`, `uncertain` or `unknown`).
- `confirmation`: `{state, person_id, name, frames_agreeing, frames_required}`, the **stable** identity. `state` is `confirmed`, `pending` (this face matched someone, not yet on enough frames) or `none`. A liveness proof is required before identity matching; without it (including still images) no name is returned. Show, speak and log only confirmed names.
- `track_id` (live streams), and `expression.stable_label`: the expression held over recent frames, or `null`.

The answer also carries `match_threshold`, the server's cutoff, so clients never hard-code it.

`GET /api/health` returns `"product": "AARVI"`, the tagline and the version. Its `"app"` field keeps the legacy value `"AI Person Recognition"` so existing monitors keep working.

---

## 5. Database Schema

Stored in local SQLite database (`data/app.db`) with foreign key constraints and cascade deletion enabled:

```mermaid
erDiagram
    PERSONS ||--o{ FACIAL_IMAGES : "has"
    PERSONS ||--o{ FACE_EMBEDDINGS : "has"
    FACIAL_IMAGES ||--o| FACE_EMBEDDINGS : "originates"

    PERSONS {
        INTEGER id PK "AUTOINCREMENT"
        TEXT name "NOT NULL"
        INTEGER consent_given "NOT NULL DEFAULT 1"
        TEXT created_at "NOT NULL"
        TEXT updated_at "NOT NULL"
    }

    FACIAL_IMAGES {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER person_id FK "REFERENCES persons(id) ON DELETE CASCADE"
        TEXT file_path "NOT NULL UNIQUE"
        TEXT original_filename "NOT NULL"
        INTEGER file_size_bytes "NOT NULL"
        INTEGER width_px "NOT NULL"
        INTEGER height_px "NOT NULL"
        TEXT mime_type "NOT NULL"
        TEXT created_at "NOT NULL"
    }

    FACE_EMBEDDINGS {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER person_id FK "REFERENCES persons(id) ON DELETE CASCADE"
        INTEGER image_id FK "REFERENCES facial_images(id) ON DELETE CASCADE"
        BLOB embedding "NOT NULL (512-byte binary float32 buffer)"
        TEXT model_name "NOT NULL ('sface_2021dec')"
        INTEGER embedding_dim "NOT NULL (128)"
        TEXT created_at "NOT NULL"
    }
```

---

## 6. Error-Handling and Graceful Degradation

1. **Hardware Access Errors:**
   - Handled gracefully in `camera.js` with human-readable error banners for `NotAllowedError` (blocked permission), `NotFoundError` (unplugged camera), and `NotReadableError` (camera busy in another app).
2. **Missing AI Model Weights:**
   - Handled via `ModelNotLoadedError` with clear operational diagnostics without crashing the Flask worker.
3. **No Faces in Frame:**
   - Responds with `faces_count: 0` without raising an error. The client announces "No faces detected in view" once upon scene departure.
4. **Poor Quality / Small Face Crops (< 24px):**
   - Flagged with status `"unusable"`, bypassing expression inference to avoid hallucinated predictions.
5. **Low Identity Confidence (0.40 to 0.51, or a look-alike tie):**
   - Categorized as `"uncertain"`. The voice synthesis communicates "Person not identified with confidence. Please try again" rather than falsely guessing an identity.
6. **Network Request Aborts & Tab Unload:**
   - When continuous recognition is stopped or the tab unloads, `activeAbortController.abort()` cleanly cancels in-flight fetches, and `window.speechSynthesis.cancel()` immediately halts queued speech.
