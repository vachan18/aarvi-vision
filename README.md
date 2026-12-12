<p align="center">
  <img src="app/static/img/aarvi-logo.svg" alt="AARVI — Your vision companion" width="520" />
</p>

<p align="center"><strong>Your vision companion</strong><br />AI-Powered Assistive Vision Technology</p>

<p align="center">
  <a href="https://github.com/vachan18/aarvi-vision/actions/workflows/ci.yml"><img src="https://github.com/vachan18/aarvi-vision/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI" /></a>
  <a href="https://github.com/vachan18/aarvi-vision/actions/workflows/security.yml"><img src="https://github.com/vachan18/aarvi-vision/actions/workflows/security.yml/badge.svg?branch=main" alt="Security" /></a>
  <img src="https://img.shields.io/badge/Python-3.15-blue.svg?logo=python&logoColor=white" alt="Python 3.15" />
  <img src="https://img.shields.io/badge/Flask-3.x-black.svg?logo=flask&logoColor=white" alt="Flask 3" />
  <img src="https://img.shields.io/badge/OpenCV-ONNX%20models-red.svg?logo=opencv&logoColor=white" alt="OpenCV" />
  <img src="https://img.shields.io/badge/Accessibility-WCAG%202.2%20AA-0F766E.svg" alt="WCAG 2.2 AA" />
</p>

# AARVI

**AARVI** is an assistive vision companion for blind and visually impaired people and older adults. Point a camera at the people around you and AARVI tells you, out loud, who is there: a familiar person by name, or someone it does not know.

You register the people who matter to you (with their consent). AARVI detects faces in the camera view, matches them against those registered people, and announces the result through your device's speech. Recognition runs on CPU on the computer or server you run it on; no third-party recognition service is involved.

**Live deployment:** [vachaisoftware.indevs.in](https://vachaisoftware.indevs.in) · App version `1.0.0`

> AARVI started as an academic mini-project (specification: `MINI PROJECT HCB.pdf`) under the working names "AI Person Recognition" and "IRIS" (repository `ai-person-recognition`, now [`aarvi-vision`](https://github.com/vachan18/aarvi-vision); old links redirect). The code, database and API are unchanged by the rename.

---

## Contents

1. [Problem statement](#1-problem-statement)
2. [Vision and mission](#2-vision-and-mission)
3. [Key features](#3-key-features)
4. [System architecture](#4-system-architecture)
5. [Technology stack](#5-technology-stack)
6. [Installation](#6-installation)
7. [Configuration](#7-configuration)
8. [Usage](#8-usage)
9. [CLI commands](#9-cli-commands)
10. [Project structure](#10-project-structure)
11. [Privacy and security](#11-privacy-and-security)
12. [Deployment](#12-deployment)
13. [Roadmap](#13-roadmap)
14. [Contributing](#14-contributing)
15. [License](#15-license)

---

## 1. Problem statement

Recognising the people around you is something most people do without thinking. For someone who is blind, has low vision, or whose sight is declining with age, it is a daily barrier: not knowing who has walked into the room, who is at the door, or whether the person speaking is a friend or a stranger. That uncertainty costs confidence and independence, and it makes social situations harder.

Existing options have real drawbacks. Asking others creates dependence. Cloud-based recognition apps send biometric data (faces) to third parties, add network latency, and often need a subscription.

## 2. Vision and mission

**Vision:** a world where vision loss does not mean losing track of the people in your life.

**Mission:** give blind and visually impaired people and older adults a private, voice-first way to recognise the familiar people around them, built on four principles:

| Principle | What it means in AARVI |
|---|---|
| **Accessibility** | Voice output first. Every control works by keyboard and screen reader, with high-contrast light and dark themes. |
| **Independence** | Users learn who is nearby without having to ask someone. |
| **Privacy** | Faces are processed on the machine you run AARVI on. Photos are encrypted at rest. A person can only be registered with their consent. |
| **Human connection** | The goal is to help people greet the people they know, not to watch strangers. AARVI does not keep a catalogue of unregistered people. |

## 3. Key features

Every feature below is implemented in this repository.

### Recognition and voice

- **Face detection** with the YuNet model, including several faces in one frame.
- **Familiar-person recognition:** SFace embeddings matched by cosine similarity against every registered person (centroid plus nearest stored example). The thresholds were calibrated for this whole-gallery matching on a public benchmark; the measured error rates are in [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md) §4.
- **Look-alike protection:** a face that two registered people fit almost equally well is reported as uncertain, never named ([#95](https://github.com/vachan18/aarvi-vision/issues/95)).
- **Multi-frame confirmation:** in continuous mode a name is shown, spoken and logged only after 2 of the last 3 frames of the same face agree, so one bad frame cannot announce the wrong person ([#92](https://github.com/vachan18/aarvi-vision/issues/92)).
- **Unknown-person detection:** faces below the match threshold are announced as not recognized, and faces in the uncertain band prompt the user to try again with a clearer view.
- **Voice announcements** through the browser's speech synthesis, for example *"Recognized Alice."* or *"Detected 2 people: Recognized Alice, 1 person not recognized."* You can mute, change the speed (0.8×–1.2×), set the repeat cooldown (4/6/10 s) and replay the last announcement. Repeats are suppressed during the cooldown.
- **Audio cues:** different Web Audio chimes for a match and for an unknown visitor.
- **Single-shot or continuous recognition** (one frame every 1.2 s), and a test-photo upload when no webcam is available.
- **Estimated facial expression** (MobileFaceNet; angry, fearful, happy, neutral, sad, surprised; "disgust" is never reported, [#70](https://github.com/vachan18/aarvi-vision/issues/70)), presented as a probabilistic visual cue. In continuous mode only an expression held over several frames is spoken.
- **Optional eye-blink counting**, run entirely in the browser and kept in memory only.

### Person registration and management

- Guided registration wizard (`/register`): 1–5 photos from upload or webcam, photo validation and a required consent record.
- Batch enrollment from a folder or ZIP upload.
- Person profiles (`/person/<id>`) with a photo gallery, per-photo delete, activity timeline and consent record.
- Suggestions for recurring unknown faces, so you can register someone you meet often (registration still needs their consent).

### Recognition history

- History log (`/history`) with debounced entries (60 s default), thumbnails, filters, statistics and CSV export.
- Analytics (`/analytics`): headline metrics, expression distribution, latency trend and a presence timeline.

### Privacy and operations

- Processing on the AARVI server, with AES-256-GCM encryption of face photos at rest.
- Optional admin passcode for every action that changes data or bulk-exports it, and an optional API key.
- Backup and restore as a ZIP, with SHA-256 checks and zip-slip protection.
- Diagnostics (`/diagnostics`), a pipeline benchmark, versioned database migrations, rate limiting and structured JSON logs that redact embeddings and image data.
- Installable PWA with an offline page. The service worker is served at `/sw.js` so it covers the whole site; once a classic page has registered it, page loads without a connection show `/offline` (#202).

### Accessibility

- Keyboard shortcuts on the dashboard: `Space` recognise, `C` start/stop camera, `M` mute, `R` repeat, `?` help, `Esc` close.
- Screen-reader live announcements, visible focus rings, skip link, `prefers-reduced-motion` support and an onboarding walkthrough.
- Navy and teal palette whose text, button and focus colours meet WCAG 2.2 AA in light and dark themes (checked by `tests/test_aarvi_brand_identity.py`).

### Brand

<img src="app/static/img/aarvi-icon.svg" alt="AARVI app icon" width="72" align="left" />

The AARVI mark is an **A** folded like a ribbon, the continuous support AARVI gives, with **soundwave bars** inside it for the voice that tells you who is there. It runs from vibrant blue to electric violet, and the app icon sets it on a deep indigo tile. The tagline is *Your vision companion*.

The same drawing is used for the favicon, the PWA icons, the social card, the header of both interfaces and the first-visit intro. A test keeps those copies identical. Files, colours and usage rules are in the [brand guidelines](docs/branding/AARVI_Brand_Guidelines.md).
<br clear="left" />

## 4. System architecture

AARVI is a single Flask application. The browser captures camera frames and speaks the results; the server runs the vision models.

```text
┌──────────────────────── Browser ─────────────────────────┐
│ Camera → frame (every 1.2 s or on demand)                │
│ Speech synthesis + audio cues ◄── announcement text      │
│ Optional blink detection (MediaPipe, Web Worker)         │
└───────────────┬──────────────────────────▲───────────────┘
                │ POST /api/recognize      │ JSON result
┌───────────────▼──────────────────────────┴───────────────┐
│ Flask app (app/)                                          │
│  YuNet detector ─► face box + 5 landmarks                 │
│     ├─► SFace embedding (128-d) ─► cosine match vs SQLite │
│     │     ≥ 0.51 recognised · 0.40–0.51 uncertain         │
│     │     < 0.40 unknown · live: 2 of 3 frames confirm    │
│     └─► MobileFaceNet expression (6 reported classes)     │
│  Services: people, history, analytics, backup,            │
│  encryption, retention, migrations, rate limiting         │
└───────────────┬───────────────────────────────────────────┘
                ▼
     SQLite (data/app.db) + encrypted photos (data/faces/)
```

| Task | Model | Size | Source |
|---|---|---|---|
| Face detection | `models/face_detection_yunet_2023mar.onnx` | 227 KB | OpenCV Zoo YuNet |
| Face recognition | `models/face_recognition_sface_2021dec.onnx` | 36.9 MB | OpenCV Zoo SFace |
| Expression | `models/facial_expression_recognition_mobilefacenet_2022july.onnx` | 4.6 MB | OpenCV Zoo FER MobileFaceNet (RAF-DB) |
| Eye blink (browser) | `app/static/models/face_landmarker.task` | 3.6 MB | MediaPipe Tasks Vision 1.2.3 |

Measured on a laptop CPU without a GPU, the full pipeline takes about 27 ms per frame and a `POST /api/recognize` round trip about 31 ms ([docs/testing-and-evaluation.md](docs/testing-and-evaluation.md)). Re-measure on your machine with `GET /api/benchmark`.

More detail: [docs/architecture.md](docs/architecture.md) and [ADR 0001](docs/adr/0001-sse-concurrency-model.md) (live-event streams).

## 5. Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.15, Flask 3, SQLite, Gunicorn |
| Computer vision | OpenCV (`opencv-python-headless`) with ONNX models, NumPy, Pillow |
| Security | `cryptography` (AES-256-GCM), Flask-CORS |
| Frontend (main interface, at `/app`) | React 19, TypeScript 6 (strict), Vite 8, Tailwind CSS 4, Radix primitives, TanStack Query, Zod, React Hook Form, Motion, Phosphor Icons; see [frontend/README.md](frontend/README.md) and [ADR 0002](docs/adr/0002-react-frontend.md) |
| Frontend (classic, still served) | Server-rendered Jinja templates, vanilla JavaScript, CSS design tokens |
| In-browser ML | MediaPipe Tasks Vision Web 1.2.3 (bundled locally) |
| Audio | Web Speech API, Web Audio API |
| Quality | pytest, ruff, bandit, pip-audit; Vitest, Testing Library, Playwright, axe, ESLint, Prettier; GitHub Actions, Dependabot |
| Deployment | Docker, Render (`render.yaml`), Procfile |

Runtime minimums are in [requirements.txt](requirements.txt); dev tools are pinned in [requirements-dev.txt](requirements-dev.txt).

## 6. Installation

**You need:** Python 3.15 (the version CI, Docker and Render use; 3.13 also works), Node.js 20.19+ or 22.12+ to build the interface, a webcam for live use, and a current Chromium, Firefox or Safari browser. 4 GB RAM is enough; no GPU is needed.

```bash
git clone https://github.com/vachan18/aarvi-vision.git
cd aarvi-vision
```

Create a virtual environment.

Windows (PowerShell):

```powershell
py -3.15 -m venv .venv   # or py -3.13
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
python3.15 -m venv .venv   # or python3.13
source .venv/bin/activate
```

Install dependencies and check the models (they are committed in `models/`; the script re-downloads any that are missing):

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt   # or requirements.txt for runtime only
python scripts/download_models.py
```

Build the interface once (and again after changing anything in `frontend/`). Without a build, `/` falls back to the classic pages and `/app/` answers `503`:

```bash
cd frontend
npm ci
npm run build
cd ..
```

Optionally copy the example environment file and set `SECRET_KEY` so sessions survive restarts:

```bash
cp .env.example .env
```

Keep `HOST=127.0.0.1` for local use: with nothing else set, AARVI runs in development mode and logs an open-mode warning. Read [Production mode](#production-mode) before exposing it to a network.

Start AARVI and open **<http://127.0.0.1:5000>**:

```bash
python run.py
```

> Browsers only allow the camera on `localhost`/`127.0.0.1` or over HTTPS. Opening AARVI by a LAN IP over plain HTTP blocks the webcam.

## 7. Configuration

Every setting has a safe default. Set them as environment variables or in `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` on a loopback `HOST`, otherwise `production` | `production` refuses to start without the secrets listed in [Production mode](#production-mode). Any value other than `development` or `production` stops the app. |
| `SECRET_KEY` | random per start (development only) | Flask session signing. Required in production, at least 32 characters. |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Bind address for `python run.py`. A non-loopback `HOST` (such as `0.0.0.0`) turns on production mode unless `APP_ENV` is set. |
| `FLASK_DEBUG` | `0` | `1` enables the debugger and auto-reload (development only). |
| `DATA_DIR`, `DATABASE_PATH`, `UPLOAD_DIR` | `data/`, `data/app.db`, `data/faces` | Where data is stored. |
| `MODELS_DIR` (+ `YUNET_MODEL_PATH`, `SFACE_MODEL_PATH`, `FER_MODEL_PATH`) | `models/` | Model locations. |
| `RECOGNITION_COSINE_THRESHOLD` | `0.51` | Minimum similarity to name someone, calibrated for a 50-person gallery in [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md) §4. |
| `RECOGNITION_ADAPTIVE_THRESHOLD` | `1` | While the threshold is left at `0.51`, adjust it to the gallery size (0.44 at 10 people, 0.51 at 50, 0.57 at 200). Set `0`, or another threshold, to pin it. |
| `RECOGNITION_UNCERTAIN_LOWER` | `0.40` | Lower edge of the "uncertain" band. |
| `RECOGNITION_MIN_MARGIN` | `0.05` | How far the best person must beat the runner-up; closer is "uncertain" (look-alikes). |
| `RECOGNITION_MIN_FACE_PX` | `48` | Faces smaller than this (shorter side, px) are never named; they are reported as uncertain. `0` turns the check off. |
| `RECOGNITION_MIN_SHARPNESS` | `0` (off) | Minimum sharpness (Laplacian variance) of the face crop; blurrier faces are reported as uncertain. |
| `RECOGNITION_CONFIRM_FRAMES` / `RECOGNITION_CONFIRM_WINDOW` | `2` / `3` | Live mode confirms a name when it fills this many of the last frames of one face. |
| `RECOGNITION_TRACK_TTL_SECONDS` / `RECOGNITION_TRACK_COSINE` | `5` / `0.35` | How long an unseen face's track lives, and how alike two frames' faces must be to share a track. |
| `YUNET_SCORE_THRESHOLD` / `YUNET_NMS_THRESHOLD` | `0.6` / `0.3` | Face detector sensitivity. |
| `FER_CONFIDENCE_THRESHOLD` / `FER_MIN_FACE_SIZE` | `0.45` / `24` | Expression confidence and minimum face size (px). |
| `RECOGNITION_LOG_ENABLED` / `RECOGNITION_LOG_DEBOUNCE_SECONDS` | `1` / `60` | History logging and repeat suppression. |
| `HISTORY_THUMBNAILS` | `known_only` | Which history events keep an encrypted face thumbnail: `all`, `known_only` (unknown people's faces are not kept) or `off`. Any other value stops startup. |
| `MAX_IMAGE_SIZE_BYTES` | 10 MB | Upload size limit. |
| `BACKUP_MAX_UNCOMPRESSED_BYTES` / `BACKUP_MAX_ENTRIES` | 512 MB / `20000` | A backup import is refused if the ZIP would expand past these limits. |
| `API_KEY` | unset (open) | Requires `X-API-Key` or `Authorization: Bearer` on the API when set. Browsers sign in once with the admin passcode, or with the key when no passcode is set, and then use the session cookie (#236). Never accepted in the URL. |
| `ADMIN_PASSCODE` | unset | Passcode-protects admin actions (login via `/api/auth/login`). Required in production, as a Werkzeug password hash (`flask --app run hash-passcode`). |
| `ADMIN_SESSION_TTL_SECONDS` | `86400` | How long admin rights last after a passcode sign-in (minimum 60). See [Sessions](docs/admin-access-policy.md#sessions). |
| `API_SESSION_TTL_SECONDS` | `2592000` | How long a browser can use the app after a passcode or API-key sign-in, 30 days by default (minimum 60). |
| `SESSION_COOKIE_SECURE` | on in production | Marks the session cookie `Secure`. Set `0` only for production served over plain HTTP. |
| `ADMIN_TOKEN_HEADER_ENABLED` | `0` | Lets scripts request a signed `X-Admin-Token` at login (`"issue_token": true`). Off: use the cookie jar. |
| `ENCRYPTION_KEY` | unset (key file in `data/`) | Photo encryption key (AES-256-GCM). If unset in development, one is generated in `data/.encryption_key`. Required in production, at least 32 characters. |
| `DATA_RETENTION_DAYS` | `0` (keep forever) | When above 0: new non-guest profiles expire after N days, and recognition history older than N days is deleted on every retention purge. Guests default to 30 days. |
| `RETENTION_SCHEDULER_ENABLED`, `RETENTION_PURGE_INTERVAL_SECONDS`, `RETENTION_SCHEDULER_INITIAL_DELAY_SECONDS` | `1`, `3600`, `30` | Automatic retention purge: every interval (minimum 60 s), expired profiles and old history are deleted. Only one process per database runs it. See [Data retention](#11-privacy-and-security). |
| `ALLOWED_ORIGINS` / `CORS_MAX_AGE` | empty / `86400` | CORS policy. Empty means same-origin only. List exact origins to allow them with credentials, or `*` for public access without credentials. Invalid values stop the app at startup. Browser writes (`POST`/`PUT`/`PATCH`/`DELETE`) from any other origin are rejected as cross-site requests; only exact origins listed here may make them ([admin access policy](docs/admin-access-policy.md#cross-site-request-protection)). |
| `RATELIMIT_ENABLED`, `RATELIMIT_RECOGNIZE_PER_SEC`, `RATELIMIT_PEOPLE_PER_MIN` | `1`, `10`, `30` | Rate limits, counted per client IP. |
| `TRUSTED_PROXY_COUNT` | `0` | Reverse proxies in front of the app. `0` ignores `X-Forwarded-For`. See [Client IP behind a proxy](#client-ip-behind-a-proxy). |
| `LOGIN_LOCKOUT_ENABLED`, `LOGIN_LOCKOUT_THRESHOLD`, `LOGIN_LOCKOUT_BASE_SECONDS`, `LOGIN_LOCKOUT_MAX_SECONDS` | `1`, `5`, `30`, `900` | After 5 failed admin logins in a row, that IP is locked out for 30 s, doubling per further failure, up to 15 min. |
| `LOGIN_GLOBAL_FAILURE_LIMIT`, `LOGIN_GLOBAL_WINDOW_SECONDS` | `100`, `600` | 100 failed logins from all IPs within 10 min pause every login (30 s, doubling on repeats). |
| `LOG_LEVEL` | `INFO` | Minimum log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). An unknown name falls back to `INFO`. |
| `LOG_FORMAT` | `json` | Each log record is written once, to stdout. `json` writes one JSON object per line; `text` writes one readable line, for local development. Both include the request's correlation id and redact face data. Any other value stops the app. |
| `LOG_CLIENT_IP` | `hashed` | Client address in JSON request logs: `hashed` (a pseudonym keyed with `SECRET_KEY`), `raw` (the IP, only while checking `TRUSTED_PROXY_COUNT`) or `off`. Any other value stops the app. |
| `HSTS_MAX_AGE` | `31536000` | `Strict-Transport-Security` max-age on HTTPS responses. `0` disables it. |
| `FRAME_QUEUE_MAX_SIZE` | `16` | Frames that may wait for a recognition worker (minimum 1). When the queue is full, `/api/recognize` answers `503` with `Retry-After` and `reason: recognition_busy`, and the app waits before sending the next frame. |
| `SSE_MAX_SUBSCRIBERS` | `2` | Max open live-event streams; keep it below Gunicorn `--threads`. `0` disables the cap. |
| `SSE_STREAM_MAX_SECONDS` / `SSE_HEARTBEAT_SECONDS` / `SSE_RETRY_MS` | `300` / `15` / `5000` | Stream lifetime, keep-alive interval, browser reconnect delay. |
| `WS_ENABLED` / `WS_PORT` | `1` / `5001` | WebSocket settings (the server is not started; see [Known limitations](#known-limitations)). |

## 8. Usage

### Register a familiar person

1. Open **Register person** (`/register`).
2. Enter a name and add 1–5 clear photos: upload them, or take them with the webcam using the guided poses.
3. Tick the **informed biometric consent** box. A profile cannot be saved without it.
4. Save. Each photo's embedding is stored in the local SQLite database; the photo is encrypted on disk.

To register many people at once, use batch enrollment on **Manage people**.

### Recognise people nearby

1. Open **Live Vision** (`/live`), select **Start camera** and allow camera access.
2. Select **Recognize faces** (or press `Space`), or turn on **Recognize continuously**.
3. AARVI speaks the result, for example:
   - Familiar person: *"Recognized Alice."*
   - Unknown person: *"Person not recognized."*
   - Low confidence: *"I couldn’t confirm who this is. Try again with a clearer view."*
   - Several people: *"Detected 2 people: Recognized Alice, 1 person not recognized."*
4. Use the voice controls to mute, change speed, set the cooldown or replay the last announcement. More voice, sound and display options are on **Voice & accessibility** (`/accessibility`).

No webcam? Use **Recognize from photo** on Live Vision to run the same pipeline on an image.

### Pages

| Page | URL |
|---|---|
| Dashboard (overview) | `/classic` |
| Live Vision (camera, recognition, voice) | `/live` |
| Register a person | `/register` |
| Manage people | `/manage` |
| Person profile | `/person/<id>` |
| Recognition history | `/history` |
| Analytics | `/analytics` |
| Voice & accessibility settings | `/accessibility` |
| System health (diagnostics) | `/diagnostics` |
| Design system reference | `/design-system` |

**Main interface.** The React app is served at `/app/` and has every page: Home (`/app/`), Live Vision, "Who's here" (`/app/live`), Register (`/app/register`), People (`/app/manage`, `/app/person/<id>`), Activity: History (`/app/history`) and Insights (`/app/analytics`), and Settings: display and voice (`/app/accessibility`), privacy (`/app/privacy`) and system health (`/app/diagnostics`). The site root `/` redirects to it (`302`, #201). The classic pages in the table above are still served; the classic dashboard is at `/classic`. Build the app with `cd frontend && npm ci && npm run build`; until then `/app/` answers `503`, `/` shows the classic dashboard instead of redirecting, and the classic pages are unaffected.

### API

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
- `confirmation`: `{state, person_id, name, frames_agreeing, frames_required}`, the **stable** identity. `state` is `confirmed`, `pending` (this face matched someone, not yet on enough frames) or `none`. Without `stream_id` a recognized face is confirmed from its one frame. Show, speak and log only confirmed names.
- `track_id` (live streams), and `expression.stable_label`: the expression held over recent frames, or `null`.

The answer also carries `match_threshold`, the server's cutoff, so clients never hard-code it.

`GET /api/health` returns `"product": "AARVI"`, the tagline and the version. Its `"app"` field keeps the legacy value `"AI Person Recognition"` so existing monitors keep working.

## 9. CLI commands

| Command | What it does |
|---|---|
| `python run.py` | Start AARVI for local use (`HOST`/`PORT` from the environment). |
| `flask --app run photos reencrypt` | Re-encrypt photos that use an older format or key with the current key. Safe to repeat. Pass an old secret with `LEGACY_ENCRYPTION_SECRET`. |
| `flask --app run photos rotate-key` | File-based key only: generate a new photo key and re-encrypt every photo. Stop the app first and back up the new key. |
| `flask --app run rotate-encryption-key` | Alias of `photos rotate-key`. |
| `python scripts/download_models.py` | Check the ONNX models and re-download any that are missing. |
| `python scripts/sse_load_test.py --base-url <url> --sse-clients 10` | Load-test live-event streams against a running deployment. |
| `python scripts/check_doc_references.py` | Check that links in the contributor and agent rules point to real files. |

Key handling is explained in [docs/photo-encryption.md](docs/photo-encryption.md).

## 10. Project structure

```text
.
├── app/
│   ├── __init__.py          # create_app() factory
│   ├── cli.py               # flask CLI commands (photo encryption)
│   ├── config.py            # settings and product identity, overridable by env vars
│   ├── routes/
│   │   ├── pages.py         # HTML pages
│   │   ├── api.py           # JSON API under /api
│   │   └── frontend.py      # serves the React build at /app/*
│   ├── services/            # detection, recognition, expressions, history, analytics,
│   │                        # backup, encryption, retention, migrations, rate limiting
│   ├── templates/           # Jinja pages
│   └── static/              # CSS, JS, AARVI logo and icons, PWA manifest,
│                            # service worker, bundled MediaPipe runtime
├── frontend/                # new React + TypeScript interface (Vite), served at /app
├── models/                  # the 3 ONNX models
├── scripts/                 # model download, SSE load test, doc-link check
├── tests/                   # pytest suite and sample face image
├── docs/                    # architecture, design, testing, branding
├── .github/                 # CI and security workflows, Dependabot, PR template
├── Dockerfile, Procfile, render.yaml
└── run.py                   # entry point
```

Runtime data (the SQLite database and face photos) lives in `data/`, which is git-ignored.

## 11. Privacy and security

AARVI handles biometric data, so privacy is a design requirement, not an option.

- **Where processing happens:** the browser sends camera frames to the AARVI server you run, and detection, recognition and expression analysis happen there. Frames, embeddings and announcements are not sent to any third-party service. (The web UI loads its font from Google Fonts.) If you deploy AARVI to a cloud host, that host is where processing happens.
- **Consent:** a profile cannot be created without explicit consent, and the consent record is stored with it. Batch registration asks the admin to confirm consent for everyone in the archive. Registering a frequent unknown visitor from a suggestion also needs consent: the API refuses the request without `consent: true` and stores the same consent record (#162).
- **Photos:** face photos are stored outside the web root, served only through the API with `Cache-Control: private, no-store`, and encrypted at rest with AES-256-GCM. EXIF/GPS and other metadata are removed on upload. The key comes from `ENCRYPTION_KEY` or is generated once in `data/.encryption_key`. **Back it up** ([docs/photo-encryption.md](docs/photo-encryption.md)).
- **History thumbnails:** the small face crop saved with a history event is encrypted with the same key and served by `GET /api/history/<id>/thumbnail`. By default (`HISTORY_THUMBNAILS=known_only`) events for unknown people are logged without a thumbnail. On the first start after upgrading, older plaintext thumbnails are encrypted, those the setting does not keep are deleted, and the database file is compacted so no plaintext copy remains (#81).
- **Face data and backups:** face embeddings (the templates used for matching) are encrypted at rest with the same key and bound to their database row (#145). An exported backup is encrypted as a whole; its manifest holds no personal data (#205). `flask --app run keys status` checks that everything encrypted can still be read, and [docs/photo-encryption.md](docs/photo-encryption.md#recovery-runbook-h14-206) explains rotation and recovery (#206).
- **Deletion and consent withdrawal:** deleting a person, or withdrawing their consent (`POST /api/persons/<id>/consent/withdraw`, admin only), erases the profile, photos, embeddings and every history row with its face thumbnail in one step. The database overwrites the deleted rows, and a fingerprint without the name is kept so that restoring an older backup cannot bring the person back (#207).
- **Expiry and retention:** a profile past its expiry date (guests default to 30 days) is no longer recognised from that moment. A purge runs automatically every hour (`RETENTION_PURGE_INTERVAL_SECONDS`) and deletes the profile, its photos, embeddings and recognition history. It also deletes history older than `DATA_RETENTION_DAYS`. Each run writes one structured audit log event (`event_type: retention_purge`, person IDs only). Admins can also run it on demand with `POST /api/retention/purge` (`?dry_run=true` to preview). If several app processes share a database, a lease row in that database ensures only one of them purges (#82).
- **Model versions:** face data is only matched against data made by the same recognition model. After a model change, older face data is skipped until an admin re-indexes it from Diagnostics (#82).
- **Logs:** structured logs redact embeddings, image data and credentials (API key, passcode, tokens, session cookies) (#80). Client IPs are logged as a keyed pseudonym (`LOG_CLIENT_IP`), and live events and logs carry person ids, not names (#116).
- **Audit trail:** every admin sign-in, sign-out, change, refused change and bulk download writes one `event_type: admin_action` log record with its outcome and target ids (#116). See [Audit trail](docs/admin-access-policy.md#audit-trail).
- **Backups:** encrypted with the instance key and signed, so an edited backup is refused (#205). A restore is verified before anything changes and swapped in as one step. Keep backups, and an export of the erasure ledger, off the host ([docs/disaster-recovery.md](docs/disaster-recovery.md)).
- **Access control:** `API_KEY` protects the API and is required in production. `ADMIN_PASSCODE` protects every action that changes or bulk-exports data, and every read of names, photos, consent or history (#211). Live recognition needs only the API key ([docs/admin-access-policy.md](docs/admin-access-policy.md)).
- **Sessions:** sign-ins live in a signed, HttpOnly, `SameSite=Lax` cookie (`Secure` in production). They survive restarts and work across workers; logging out, or changing the passcode or key, ends every session on every device (#80). See [Sessions](docs/admin-access-policy.md#sessions).
- **Login brute-force protection:** `POST /api/auth/login` allows 10 attempts per minute per client, plus an exponential lockout after repeated failures and a global pause during a distributed attack. The client IP comes only from the socket or from declared proxies (`TRUSTED_PROXY_COUNT`), so rotating `X-Forwarded-For` does not reset the limits (#79).
- **Hardening:** same-origin API by default, a strict Content-Security-Policy, HSTS on HTTPS, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a `Permissions-Policy` that allows only the camera, rate limiting, upload checks and parameterised SQL.
- **Not a surveillance tool:** AARVI does not catalogue or track unregistered people. Unknown-face grouping only suggests registration, which still needs consent.
- **Honest output:** expression labels are estimates, not statements about how someone feels. Blink detection is not liveness detection and must not be used for anti-spoofing.
- **Threat model and reporting:** the assets, trust boundaries and every known threat, with its mitigation or accepted risk, are in [docs/threat-model.md](docs/threat-model.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md), never in a public issue.

### Known limitations

- **WebSocket streaming is not active:** the WebSocket server is never started, so the dashboard uses HTTP `POST /api/recognize` ([#88](https://github.com/vachan18/aarvi-vision/issues/88)).
- **Single process:** rate limits, the frame queue and caches are in memory, so run one Gunicorn worker. Sign-in sessions are not a reason: they already work across workers (#80).
- **Expression labels** come from a model trained on RAF-DB and can be wrong in poor lighting or at an angle. Their accuracy on webcam faces has not been measured yet: `scripts/eval/evaluate_expressions.py` does it once a labelled, consented set exists ([#70](https://github.com/vachan18/aarvi-vision/issues/70)).
- **Recognition error rates** were measured on LFW (public photos), not on webcam frames; see [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md) §4 and §7.
- **Blink thresholds are heuristics** and have not been evaluated on representative webcam video.

## 12. Deployment

Before exposing AARVI beyond `localhost`, work through the **[production hardening checklist](docs/threat-model.md#6-production-hardening-checklist)**: secrets, `API_KEY`, TLS, proxy count, persistent data, backups and a separate backup of the encryption key.

### Production mode

`APP_ENV=production` is set in the `Dockerfile`, `Procfile` and `render.yaml`. It is also the default whenever `HOST` is not a loopback address. In production AARVI **refuses to start** unless every variable below is set. It exits with one error that names each missing or weak variable, and it never prints their values.

| Variable | Requirement | Generate with |
|---|---|---|
| `SECRET_KEY` | At least 32 characters | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ENCRYPTION_KEY` | At least 32 characters. **Back it up**: losing it makes stored photos unreadable ([docs/photo-encryption.md](docs/photo-encryption.md)) | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ADMIN_PASSCODE` | A Werkzeug password hash, not the plaintext passcode | `flask --app run hash-passcode` |
| `API_KEY` | At least 32 characters. Kiosks and scripts send it; browsers sign in with the admin passcode instead | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `FLASK_DEBUG` | Must be `0` (the default) | |

For local use, keep `HOST=127.0.0.1`, which runs in development mode and logs an open-mode warning. You can also set `APP_ENV=development` explicitly.

### Docker

```bash
docker build -t aarvi .
# prod.env holds SECRET_KEY, ENCRYPTION_KEY, ADMIN_PASSCODE and API_KEY (see Production mode)
docker run -d -p 5000:5000 \
  --env-file prod.env \
  -v aarvi-data:/app/data \
  --name aarvi aarvi
```

Without those variables the container exits immediately and lists what is missing. Keep `/app/data` on a volume: it holds registered people and photos.

> **Upgrading an existing install?** Earlier instructions used a volume named `iris-data`. Keep passing that same volume name (`-v iris-data:/app/data`); a new volume name starts empty and your registered people would appear to be gone.

An older container may have kept its photo key only in `data/.encryption_key`. Setting `ENCRYPTION_KEY` keeps those photos readable, because the old file becomes a decrypt-only key. Run `flask --app run photos reencrypt` to move the photos to the new key ([docs/photo-encryption.md](docs/photo-encryption.md)).

The image runs Gunicorn (1 worker, 4 threads, [`gunicorn.conf.py`](gunicorn.conf.py)) as a non-root user, checks the model hashes at build time and reports health at `/api/health/ready`. Stop it with `docker stop -t 30` so in-flight requests can finish. More in [docs/deployment.md](docs/deployment.md).

### Render

[`render.yaml`](render.yaml) defines the service (**New + → Blueprint** in Render):

- **Runtime:** Docker, from the same `Dockerfile` (the React app is built in the image).
- **Health check:** `/api/health/ready`.
- Keep `SSE_MAX_SUBSCRIBERS` below `GUNICORN_THREADS` (4). To check a deployment, run `python scripts/sse_load_test.py --base-url <url> --sse-clients 10`.

The blueprint sets `APP_ENV=production` and asks for `SECRET_KEY`, `ENCRYPTION_KEY`, `ADMIN_PASSCODE` and `API_KEY` (see [Production mode](#production-mode)). Set them under **Environment** as secret values **before** deploying this version. Otherwise the new deploy fails to boot and Render keeps the previous one running. If the service already has an `ENCRYPTION_KEY`, keep it unchanged; to replace a short one, follow the rotation steps in [docs/photo-encryption.md](docs/photo-encryption.md).

The live service uses the free plan, which has no disk, so `render.yaml` sets `PERSISTENT_STORAGE=false` and every restart starts empty. **That is not production-ready** ([docs/deployment.md](docs/deployment.md)): for real use, add a disk mounted at `/app/data` and remove that setting. Keep `ALLOWED_ORIGINS` empty unless another site must call the API. Serve over HTTPS: browsers block the camera on plain HTTP outside localhost.

### Client IP behind a proxy

HTTP rate limits, the admin-login lockout and the consent-record IP hash all use one resolver, `get_client_identifier()`. It never reads `X-Forwarded-For` itself, because a client can put anything in that header. Limits key IPv6 clients by their /64 network, because one host usually controls the whole block. The WebSocket server is not covered here: it uses its own socket peer address and never reads proxy headers.

- `TRUSTED_PROXY_COUNT=0` (default, local and Docker): the header is ignored, and the client IP is the socket address.
- `TRUSTED_PROXY_COUNT=N`: Werkzeug's `ProxyFix` takes the N-th address from the **right** of `X-Forwarded-For`, which is the one your outermost trusted proxy appended. Anything a client puts on the left is ignored. `X-Forwarded-Proto` is trusted for the same N hops; `X-Forwarded-Host` never is.

Set it to the exact number of proxies. Neither direction is safe:

- **Too high:** clients can choose their own IP again.
- **Too low:** every client shares the proxy's address. One attacker can then trigger the login lockout for everyone, the admin included.

`render.yaml` sets `2`. On Render, requests pass through Cloudflare, which appends the client IP, and then Render's proxy, which appends the Cloudflare edge IP. The header arrives as `client, cloudflare-edge`. This is based on community reports, not official Render documentation, so confirm it after deploying. Request logs show a pseudonym instead of the IP by default, so set `LOG_CLIENT_IP=raw` for the check. Send one request from a known IP, check the `remote_addr` in the request log, then set `LOG_CLIENT_IP` back to `hashed`:

- your IP: the count is correct
- a Cloudflare address (for example `104.x` or `172.64–71.x`): the count is too low
- a value you put in your own `X-Forwarded-For`: the count is too high

### Custom domain

AARVI is served at [vachaisoftware.indevs.in](https://vachaisoftware.indevs.in). To point a domain at Render, add a `CNAME` record to `<your-service>.onrender.com`, then add the domain under **Settings → Custom Domains** in Render.

## 13. Roadmap

Planned work, tracked on the [project board](https://github.com/users/vachan18/projects/2). None of it is implemented yet.

| Theme | Planned work |
|---|---|
| **Assistive experience** ([#97](https://github.com/vachan18/aarvi-vision/issues/97)) | Announce arrivals and departures instead of repeating names; spatial audio cues; spoken camera-framing guidance; a one-tap, phone-first Simple Mode. |
| **Recognition trust** ([#91](https://github.com/vachan18/aarvi-vision/issues/91)) | Enrolment photo quality feedback; liveness checks; per-person thresholds and a "why this match?" view; a spike on fully in-browser inference. |
| **Privacy and security** ([#74](https://github.com/vachan18/aarvi-vision/issues/74)) | Open threats are listed in [docs/threat-model.md](docs/threat-model.md). |
| **Reliability and performance** ([#83](https://github.com/vachan18/aarvi-vision/issues/83)) | Faster in-memory identity gallery, binary frame upload, thread-safe singletons, removal of the unused WebSocket pipeline. |
| **Frontend and quality** ([#104](https://github.com/vachan18/aarvi-vision/issues/104), [#108](https://github.com/vachan18/aarvi-vision/issues/108)) | One consolidated design system, modular JavaScript, end-to-end and automated accessibility tests, coverage and performance budgets. |

## 14. Contributing

Contributions are welcome. Rules for people and AI agents are in [CLAUDE.md](CLAUDE.md); [AGENTS.md](AGENTS.md) and [GEMINI.md](GEMINI.md) point to the same rules. In short:

1. Work on a branch (`feature/<ticket>-…`, `fix/<ticket>-…`), never directly on `main`.
2. Link every PR to its issue and track it on the [project board](https://github.com/users/vachan18/projects/2).
3. Run the checks below before opening a PR.
4. Only the repository owner merges, after CI passes.

```bash
python -m pytest -q                                   # tests
python -m pytest -q --cov --cov-report=term --cov-report=json:coverage.json   # tests + line/branch coverage
python scripts/coverage_gate.py report coverage.json  # coverage summary + critical-path floor
ruff check .                                          # lint
bandit -r app scripts run.py -ll                      # security scan
pip-audit -r requirements.txt --strict                # vulnerable dependencies
for f in app/static/js/*.js app/static/sw.js; do node --check "$f"; done   # JS syntax
python scripts/check_doc_references.py                # agent-rule links
```

CI fails when coverage drops below the floors in [`.coveragerc`](.coveragerc). The floors only go up: raise them when your change raises coverage. See [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md#code-coverage).

CI ([`ci.yml`](.github/workflows/ci.yml)) runs lint, the agent-rule link check, JS syntax, the test suite and a Docker build on every push and PR to `main`; [`security.yml`](.github/workflows/security.yml) runs `pip-audit` and `bandit`, also weekly. The full ticket and PR lifecycle is in [.claude/skills/aarvi-workflow/SKILL.md](.claude/skills/aarvi-workflow/SKILL.md), and PR descriptions follow [.github/pull_request_template.md](.github/pull_request_template.md).

### Documentation

| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Components, data flow, API details |
| [docs/adr/0001-sse-concurrency-model.md](docs/adr/0001-sse-concurrency-model.md) | Live-event stream concurrency decision |
| [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md) | Benchmarks, threshold analysis, accessibility audit |
| [SECURITY.md](SECURITY.md) | How to report a vulnerability, supported versions, response targets |
| [docs/threat-model.md](docs/threat-model.md) | Biometric threat model (STRIDE) and the production hardening checklist |
| [docs/admin-access-policy.md](docs/admin-access-policy.md) | Admin-protected endpoints, rate limits and the audit trail |
| [docs/photo-encryption.md](docs/photo-encryption.md) | Photo key sources, backup, rotation, migration |
| [docs/eye-blink-detection.md](docs/eye-blink-detection.md) | Optional blink detection and its privacy rules |
| [docs/branding/AARVI_Brand_Guidelines.md](docs/branding/AARVI_Brand_Guidelines.md) | AARVI name, voice, logo, colours and accessibility rules |
| [docs/mixpanel-modern.md](docs/mixpanel-modern.md) | Visual system: tokens, type, spacing, components |
| [docs/design.md](docs/design.md) / [design.md](design.md) | Accessibility and assistive-interaction standards |
| [docs/project-report.md](docs/project-report.md) | College submission report: abstract, objectives, design, algorithms, database, testing, results, limitations, demo checklist |
| [docs/project-report-outline.md](docs/project-report-outline.md) | Academic report outline |

## 15. License

AARVI was developed for educational and academic research purposes as a college mini-project. No open-source license has been chosen for the AARVI source code yet, so all rights are reserved by the author until one is added.

Third-party components keep their own licenses:

- YuNet, SFace and MobileFaceNet FER models: [OpenCV Zoo](https://github.com/opencv/opencv_zoo), under their respective Apache 2.0 / BSD-style licenses.
- MediaPipe Tasks Vision runtime and Face Landmarker model: Apache 2.0 (see [app/static/vendor/mediapipe/LICENSE](app/static/vendor/mediapipe/LICENSE)).
