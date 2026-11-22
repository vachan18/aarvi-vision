# IRIS: AI Person and Facial Expression Recognition

<p align="center">
  <a href="https://github.com/vachan18/ai-person-recognition/actions/workflows/ci.yml"><img src="https://github.com/vachan18/ai-person-recognition/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI" /></a>
  <a href="https://github.com/vachan18/ai-person-recognition/actions/workflows/security.yml"><img src="https://github.com/vachan18/ai-person-recognition/actions/workflows/security.yml/badge.svg?branch=main" alt="Security" /></a>
  <img src="https://img.shields.io/badge/Python-3.12-blue.svg?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/Flask-3.x-black.svg?logo=flask&logoColor=white" alt="Flask 3" />
  <img src="https://img.shields.io/badge/OpenCV-ONNX%20models-red.svg?logo=opencv&logoColor=white" alt="OpenCV" />
  <img src="https://img.shields.io/badge/Accessibility-WCAG%20AA%20%2F%20AAA-blueviolet.svg" alt="WCAG AA/AAA" />
</p>

**IRIS** ("Intelligent Vision") is an accessible, assistive web application that helps blind and visually impaired people recognize familiar faces, notice unfamiliar people, and perceive visible facial expressions in real time through spoken audio feedback.

All face detection, recognition and expression analysis runs **on your own machine, on CPU**. Camera frames, face embeddings and spoken output are never sent to a cloud service or third-party API. (The web UI loads its font from Google Fonts; nothing else leaves the machine.)

Academic mini-project, developed to the specification in `MINI PROJECT HCB.pdf`. App version `1.0.0`, Phase 7.

**Live deployment:** [vachaisoftware.indevs.in](https://vachaisoftware.indevs.in)

---

## Contents

1. [Problem and objectives](#1-problem-and-objectives)
2. [How it works](#2-how-it-works)
3. [Features](#3-features)
4. [Tech stack](#4-tech-stack)
5. [Project structure](#5-project-structure)
6. [Getting started](#6-getting-started)
7. [Configuration](#7-configuration)
8. [Using the app](#8-using-the-app)
9. [Demo script](#9-demo-script)
10. [API reference](#10-api-reference)
11. [Testing and CI](#11-testing-and-ci)
12. [Performance](#12-performance)
13. [Privacy, ethics and security](#13-privacy-ethics-and-security)
14. [Deployment](#14-deployment)
15. [Known limitations](#15-known-limitations)
16. [Contributing](#16-contributing)
17. [Documentation](#17-documentation)
18. [License and attribution](#18-license-and-attribution)

---

## 1. Problem and objectives

### Problem
Visual impairment makes it hard to recognize acquaintances, notice unknown people, and read non-verbal facial cues in everyday social situations. Commercial cloud solutions exist, but they bring network latency, subscription costs and serious biometric privacy risks.

### Objectives
1. **Real-time face detection** with a lightweight local model (YuNet).
2. **Identity recognition** by cosine similarity against registered people (SFace).
3. **Unknown-person handling:** clearly flag and announce people below the match threshold.
4. **Facial expression estimation** across 7 categories with a separate classifier (MobileFaceNet).
5. **Optional eye-blink detection** in the browser, kept in memory only.
6. **Spoken feedback** through browser speech synthesis.
7. **Accessible profile management:** register consenting people, validate photos, manage profiles.
8. **Accessible design:** full keyboard support, visible focus rings, dark and light themes, WCAG AA/AAA contrast, screen-reader announcements.
9. **Measured evaluation** of latency, thresholds, memory and CPU use on ordinary hardware.

---

## 2. How it works

Three pre-trained OpenCV Zoo models run through OpenCV's ONNX runtime:

```
[Browser camera]
        │  frame every 1.2 s (continuous mode) or on demand
        ▼
POST /api/recognize
        │
        ▼
[YuNet face detector] ──► bounding box + 5 facial landmarks
        │
        ├──────────────────────────────┐
        ▼                              ▼
[SFace feature extractor]     [MobileFaceNet expression classifier]
  • 128-d L2-normalized vector  • 5-point affine warp to 112×112
  • cosine match vs SQLite      • softmax over 7 classes
  • ≥ 0.363 → recognized        • < 0.45 top score → uncertain
        │                              │
        └──────────────┬───────────────┘
                       ▼
          [Structured recognition result]
                       │
                       ▼
         [Web Speech + Web Audio in browser]
   "Recognized Alice. Estimated visible expression: smiling."
```

Optional eye-blink detection runs separately, entirely in the browser: a same-origin Web Worker runs the bundled MediaPipe Face Landmarker. See [docs/eye-blink-detection.md](docs/eye-blink-detection.md).

### Models

| Task | Model file | Size | Source | Key settings |
|---|---|---|---|---|
| Face detection | `models/face_detection_yunet_2023mar.onnx` | 227 KB | OpenCV Zoo YuNet (`cv2.FaceDetectorYN`) | score ≥ 0.6, NMS 0.3 |
| Face recognition | `models/face_recognition_sface_2021dec.onnx` | 36.9 MB | OpenCV Zoo SFace (`cv2.FaceRecognizerSF`) | cosine ≥ 0.363 recognized; 0.30–0.363 uncertain; < 0.30 unknown |
| Expression | `models/facial_expression_recognition_mobilefacenet_2022july.onnx` | 4.6 MB | OpenCV Zoo FER MobileFaceNet (Jiang et al., 2021; RAF-DB) | top score < 0.45 → uncertain; min face 24 px |
| Eye blink (browser) | `app/static/models/face_landmarker.task` | 3.6 MB | MediaPipe Tasks Vision 1.2.3 | heuristic blink thresholds |

Expression classes: `angry`, `disgust`, `fearful`, `happy`, `neutral`, `sad`, `surprised`.

All thresholds can be changed with environment variables (see [Configuration](#7-configuration)).

---

## 3. Features

**Recognition and feedback**
- Live recognition from the webcam, single-shot or continuous (every 1.2 s), with multi-face scenes ("Detected 2 people: Recognized Alice, 1 unrecognized person").
- Spoken announcements with mute, speed (0.8×–1.2×), repeat cooldown (4/6/10 s) and replay; duplicate announcements are suppressed during the cooldown.
- Web Audio chimes for a match and for an unknown visitor.
- Live face-count HUD (recognized vs unknown) and an SVG confidence gauge marking the 36.3% threshold.
- Annotated snapshot capture and optional auto-save on high-confidence matches.
- Webcam device selector that switches cameras without a page reload.
- Test-photo upload for trying the pipeline without a webcam.
- Optional on-device eye-blink counting.

**People and data**
- Multi-photo registration wizard (`/register`): 1–5 guided poses, webcam snapshot studio, drag-and-drop. Matching uses both the centroid and the nearest stored example.
- Batch enrollment from a folder or ZIP upload with automatic face extraction.
- Person profile page (`/person/<id>`): photo gallery, per-photo delete, activity timeline, consent record.
- Grouping of recurring unknown faces, with a one-click "enroll this person" suggestion.
- Recognition history (`/history`): debounced logging (60 s default), thumbnails, filters, stats, CSV export.
- Analytics dashboard (`/analytics`): headline metrics, expression distribution, latency trend, presence timeline with CSV export.
- Backup and restore of the database and photos as a ZIP, with SHA-256 checks and zip-slip protection.

**System**
- Diagnostics page (`/diagnostics`): model status, cache clear, embedding recompute, and re-indexing when model files change (SHA-256 model signatures).
- Benchmark endpoint (`/api/benchmark`) that profiles each pipeline stage and reports FPS.
- Server-Sent Events (`/api/events`) for live status updates. Only pages that use them connect (currently Manage), tabs in one browser share a single connection, at most `SSE_MAX_SUBSCRIBERS` streams are open at once (extra ones get `503` with `Retry-After`), and each stream ends after `SSE_STREAM_MAX_SECONDS` so it never holds a worker thread for long (#84). See [ADR 0001](docs/adr/0001-sse-concurrency-model.md).
- Versioned, automatic database migrations (`/api/database/migrations`).
- Rate limiting (HTTP 429 with `Retry-After`) and a bounded frame queue that drops stale frames under load.
- Structured JSON logs with `X-Correlation-ID` and redaction of embeddings and image data.
- Installable PWA with an offline fallback page.

**Accessibility and design**
- Keyboard shortcuts on the dashboard: `Space` recognize, `C` start/stop camera, `M` mute, `R` repeat, `?` help, `Esc` close.
- Dark and light themes that follow the OS setting, are remembered, and sync across tabs.
- 3px focus rings, ARIA live announcements, `prefers-reduced-motion` support and View Transitions between pages.
- Onboarding walkthrough for first-time users.
- "Mixpanel Modern" visual design with the IRIS animated logo; a live style reference is at `/design-system`.

---

## 4. Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, Flask 3, SQLite, Gunicorn |
| Computer vision | OpenCV (`opencv-python-headless`) with ONNX models, NumPy, Pillow |
| Security | `cryptography` (AES-256-GCM photo encryption), Flask-CORS |
| Frontend | Server-rendered Jinja templates, vanilla JavaScript, CSS custom-property design tokens |
| In-browser ML | MediaPipe Tasks Vision Web 1.2.3 (bundled locally, runs in a Web Worker) |
| Audio | Web Speech API, Web Audio API |
| Testing and CI | pytest, BeautifulSoup, ruff, bandit, pip-audit, GitHub Actions, Dependabot |
| Deployment | Docker, Render (`render.yaml`), Procfile |

Exact runtime minimums are in [requirements.txt](requirements.txt). Dev tools are pinned in [requirements-dev.txt](requirements-dev.txt).

---

## 5. Project structure

```
.
├── app/
│   ├── __init__.py          # create_app() factory
│   ├── config.py            # all settings, overridable by environment variables
│   ├── routes/
│   │   ├── pages.py         # HTML pages
│   │   └── api.py           # JSON API under /api
│   ├── services/            # detection, recognition, expressions, history, analytics,
│   │                        # backup, encryption, retention, migrations, rate limiting, ...
│   ├── templates/           # Jinja pages and components
│   └── static/              # CSS, JS, icons, PWA manifest, service worker,
│                            # bundled MediaPipe runtime and blink model
├── models/                  # the 3 ONNX models (committed to the repo)
├── scripts/download_models.py  # re-downloads any missing model from OpenCV Zoo
├── tests/                   # pytest suite and sample face image
├── docs/                    # architecture, design, testing, branding docs
├── .github/                 # CI and security workflows, Dependabot, PR template
├── .claude/skills/          # ticket and PR workflow skill
├── Dockerfile, Procfile, render.yaml
├── run.py                   # local entry point (python run.py)
└── CLAUDE.md, AGENTS.md, GEMINI.md   # contributor and AI-agent rules
```

Runtime data (the SQLite database and face photos) goes in `data/`, which is git-ignored.

---

## 6. Getting started

**Requirements:** Python 3.12 (3.13 also works), a webcam for live use, and any modern Chromium, Firefox or Safari browser. 4 GB RAM is enough; no GPU is needed.

### 1. Clone

```bash
git clone https://github.com/vachan18/ai-person-recognition.git
cd ai-person-recognition
```

### 2. Create a virtual environment

Windows (PowerShell):
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks the script, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first.)*

macOS / Linux:
```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt   # or requirements.txt for runtime only
```

### 4. Check the models

The three ONNX models are committed in `models/`, so a normal clone already has them. To check, or to re-download any that are missing:

```bash
python scripts/download_models.py
```

### 5. (Optional) Create a `.env`

```bash
cp .env.example .env
```

Set `SECRET_KEY` so sessions survive restarts. Keep `HOST=127.0.0.1` for local use: with nothing else set, the app runs in development mode and logs an open-mode warning. See [Configuration](#7-configuration) for everything else, and [Production mode](#production-mode) before exposing the app to a network.

### 6. Run

```bash
python run.py
```

Then open **http://127.0.0.1:5000**.

> Browsers only allow camera access on `localhost`/`127.0.0.1` or over HTTPS. Opening the app by a LAN IP over plain HTTP will block the webcam.

| Page | URL |
|---|---|
| Dashboard (live recognition) | `/` |
| Register a person | `/register` |
| Manage people | `/manage` |
| Person profile | `/person/<id>` |
| Recognition history | `/history` |
| Analytics | `/analytics` |
| Diagnostics | `/diagnostics` |
| Design system reference | `/design-system` |
| Health check (JSON) | `/api/health` |

---

## 7. Configuration

Every setting has a safe default. Set any of these as environment variables or in `.env`:

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` on a loopback `HOST`, otherwise `production` | `production` refuses to start without the secrets listed in [Production mode](#production-mode). Any value other than `development` or `production` stops the app. |
| `SECRET_KEY` | random per start (development only) | Flask session signing. Required in production, at least 32 characters. |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Bind address for `python run.py`. A non-loopback `HOST` (such as `0.0.0.0`) turns on production mode unless `APP_ENV` is set. |
| `FLASK_DEBUG` | `0` | `1` enables the debugger and auto-reload (development only). |
| `DATA_DIR`, `DATABASE_PATH`, `UPLOAD_DIR` | `data/`, `data/app.db`, `data/faces` | Where data is stored. |
| `MODELS_DIR` (+ `YUNET_MODEL_PATH`, `SFACE_MODEL_PATH`, `FER_MODEL_PATH`) | `models/` | Model locations. |
| `RECOGNITION_COSINE_THRESHOLD` | `0.363` | Minimum similarity to call a match. |
| `RECOGNITION_UNCERTAIN_LOWER` | `0.30` | Lower edge of the "uncertain" band. |
| `YUNET_SCORE_THRESHOLD` / `YUNET_NMS_THRESHOLD` | `0.6` / `0.3` | Face detector sensitivity. |
| `FER_CONFIDENCE_THRESHOLD` / `FER_MIN_FACE_SIZE` | `0.45` / `24` | Expression confidence and minimum face size (px). |
| `RECOGNITION_LOG_ENABLED` / `RECOGNITION_LOG_DEBOUNCE_SECONDS` | `1` / `60` | History logging and repeat suppression. |
| `MAX_IMAGE_SIZE_BYTES` | 10 MB | Upload size limit. |
| `API_KEY` | unset (open) | Requires `X-API-Key` or `Authorization: Bearer` on the API when set. |
| `ADMIN_PASSCODE` | unset | Passcode-protects admin actions (login via `/api/auth/login`). Required in production, as a Werkzeug password hash. |
| `ENCRYPTION_KEY` | unset (key file in `data/`) | Encrypts stored face photos with AES-256-GCM. Required in production, at least 32 characters. |
| `DATA_RETENTION_DAYS` | `0` (keep forever) | Auto-purge history older than N days. |
| `ALLOWED_ORIGINS` / `CORS_MAX_AGE` | empty / `86400` | CORS policy. Empty (default) means same-origin only. List exact origins, comma-separated, to allow them with credentials, or `*` for public access without credentials. `*` mixed with other origins, or a malformed origin (path, trailing slash, wildcard subdomain, `null`), stops the app at startup. |
| `RATELIMIT_ENABLED`, `RATELIMIT_RECOGNIZE_PER_SEC`, `RATELIMIT_PEOPLE_PER_MIN` | `1`, `10`, `30` | Rate limits, counted per client IP. |
| `TRUSTED_PROXY_COUNT` | `0` | Reverse proxies in front of the app. `0` ignores `X-Forwarded-For`. See [Client IP behind a proxy](#client-ip-behind-a-proxy). |
| `LOGIN_LOCKOUT_ENABLED`, `LOGIN_LOCKOUT_THRESHOLD`, `LOGIN_LOCKOUT_BASE_SECONDS`, `LOGIN_LOCKOUT_MAX_SECONDS` | `1`, `5`, `30`, `900` | After 5 failed admin logins in a row, that IP is locked out for 30 s, doubling per further failure, up to 15 min. |
| `LOGIN_GLOBAL_FAILURE_LIMIT`, `LOGIN_GLOBAL_WINDOW_SECONDS` | `100`, `600` | 100 failed logins from all IPs within 10 min pause every login (30 s, doubling on repeats). |
| `FRAME_QUEUE_MAX_SIZE` | `16` | Backpressure queue size. |
| `SSE_MAX_SUBSCRIBERS` | `2` | Max open live-event streams. Each holds a Gunicorn thread, so keep it below `--threads`. `0` disables the cap. |
| `SSE_STREAM_MAX_SECONDS` / `SSE_HEARTBEAT_SECONDS` / `SSE_RETRY_MS` | `300` / `15` / `5000` | Stream lifetime, keep-alive interval, browser reconnect delay. |
| `WS_ENABLED` / `WS_PORT` | `1` / `5001` | WebSocket server settings (see [Known limitations](#15-known-limitations)). |

---

## 8. Using the app

### Register a person
1. Open **Register** (`/register`).
2. Enter a name and add 1–5 clear photos: upload them, or capture them with the webcam using the guided poses.
3. Tick the **informed biometric consent** box. A profile can't be saved without it.
4. Save. Each photo's 128-d embedding is stored in the local SQLite database.

For many people at once, use batch enrollment (folder or ZIP upload) on the **Manage** page.

### Live recognition
1. On the **Dashboard**, click **Start camera** and allow access.
2. Click **Recognize face** (or press `Space`), or turn on **Continuous mode** to announce every 1.2 s.
3. You'll hear, for example:
   - Recognized: *"Recognized Alice. Estimated visible expression: smiling."*
   - Unknown: *"An unrecognized person is in front of you. Estimated visible expression: neutral."*
   - Uncertain: *"Person not identified with confidence. Please try again."*
   - Several faces: *"Detected 2 people: Recognized Alice, 1 unrecognized person."*
4. Use the voice controls to mute, change speed, set the repeat cooldown or replay the last announcement.

### No webcam?
Use **Test photo upload** on the dashboard to run the full pipeline on any image.

### Eye-blink detection
Turn it on from the dashboard while the camera is running. Counts stay in memory, reset when you stop, and are never saved to history.

---

## 9. Demo script

A 10-step sequence for a project demonstration:

1. Run `python run.py` and open `http://127.0.0.1:5000/api/health` to show `"status": "ok"` and phase 7.
2. Open the dashboard at `http://127.0.0.1:5000`.
3. Toggle the theme from the header to show instant dark/light switching.
4. Go to `/register`, enter "Test Participant", add a clear photo, tick consent and save.
5. Open `/manage` to show the new profile and its thumbnail.
6. Back on the dashboard, click **Start camera**.
7. Have the participant face the camera (or upload their photo) and click **Recognize face**. The app shows a green result and says *"Recognized Test Participant."*
8. Smile and recognize again to show the expression changing.
9. Have an unregistered person face the camera. The app draws a red box and says *"An unrecognized person is in front of you."*
10. Turn on continuous mode to show repeats being suppressed during the cooldown, then use **Mute** and **Repeat announcement**.

---

## 10. API reference

All endpoints are under `/api` and return JSON. When `API_KEY` is set, send it as `X-API-Key: <key>` or `Authorization: Bearer <key>`.

| Area | Endpoints |
|---|---|
| Health | `GET /health` |
| Recognition | `POST /recognize` |
| People | `GET, POST /persons` · `GET, PUT, DELETE /persons/<id>` · `GET, POST /persons/<id>/image` · `GET, POST /persons/<id>/images` · `GET, DELETE /persons/<id>/images/<image_id>` · `GET /persons/<id>/consent` |
| Batch enrollment | `POST /persons/batch` (alias `POST /people/batch`) |
| Unknown-face suggestions | `GET /suggestions/unknown` · `POST /suggestions/unknown/<cluster_id>/enroll` · `POST /suggestions/unknown/<cluster_id>/dismiss` · `POST /suggestions/unknown/clear` |
| History | `GET, DELETE /history` · `GET /history/export` · `GET /history/stats` · `GET, DELETE /history/<log_id>` |
| Analytics | `GET /analytics/metrics` · `GET /analytics/expressions` · `GET /analytics/latency` · `GET /analytics/presence` · `GET /analytics/presence/export` |
| Backup | `GET /database/export` · `POST /database/import` · `GET /database/migrations` |
| Diagnostics | `GET /diagnostics` · `POST /diagnostics/recompute` · `POST /diagnostics/clear-cache` · `POST /diagnostics/reindex-embeddings` · `GET, POST /benchmark` |
| Data retention | `POST /retention/purge` |
| Auth | `GET /auth/verify` · `POST /auth/login` · `POST /auth/logout` · `GET /auth/status` |
| Live events | `GET /events` (Server-Sent Events) |

Full request and response details are in [docs/architecture.md](docs/architecture.md).

---

## 11. Testing and CI

### Run the tests

```bash
python -m pytest -q
```

The suite has **342 tests**, covering the vision pipeline, database, API, security and privacy, backup and restore, batch enrollment, analytics, PWA, accessibility, themes and design-system rules. It runs in about 30 seconds on a laptop CPU.

### Run the same checks as CI

```bash
ruff check .                                   # lint
bandit -r app scripts run.py -ll               # security scan
pip-audit -r requirements.txt --strict         # known-vulnerable dependencies
for f in app/static/js/*.js app/static/sw.js; do node --check "$f"; done   # JS syntax
```

### GitHub Actions

| Workflow | Runs on | Jobs |
|---|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | Push and PR to `main` | Lint (ruff, agent-rule link check, JS syntax) → Tests (pytest, Python 3.12) → Docker build |
| [`security.yml`](.github/workflows/security.yml) | Push and PR to `main`, weekly | `pip-audit`, `bandit` |
| [`dependabot.yml`](.github/dependabot.yml) | Weekly | Update PRs for pip packages, Actions and the Docker base image |

---

## 12. Performance

Measured on an Intel Core laptop CPU, no GPU (full method and tables in [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md)):

| Stage | Mean latency |
|---|---|
| YuNet face detection | 13.95 ms |
| SFace alignment + embedding | 9.00 ms |
| MobileFaceNet expression | 3.71 ms |
| Cosine gallery match | 0.028 ms |
| **Total pipeline** | **26.68 ms (~37 FPS possible)** |
| Full `POST /api/recognize` round trip | 31.26 ms |
| Process memory after inference | ~159 MB RSS |

The live app only sends a frame every 1.2 s, so the CPU stays far from saturated. Re-measure on your own machine with `GET /api/benchmark`.

**Contrast (WCAG):** primary text on white 15.9:1, secondary 9.6:1, status colors 7.3–8.1:1, dark-theme primary text 15.2:1. All exceed AAA (7:1).

---

## 13. Privacy, ethics and security

- **Local processing:** detection, recognition and expression analysis happen on the server you run. No frames, embeddings or speech go to third parties.
- **Consent required:** a profile cannot be created without explicit consent, and the consent record is stored with it.
- **Protected photos:** face photos live in `data/faces/` outside the web root, are served only through API endpoints with `Cache-Control: private, no-store`, and are encrypted at rest with AES-256-GCM. The key comes from `ENCRYPTION_KEY` or is generated once in `data/.encryption_key`, independent of `SECRET_KEY`. **Back it up**: see [docs/photo-encryption.md](docs/photo-encryption.md).
- **Full deletion:** deleting a person removes their database rows, embeddings and photo files.
- **Retention:** history can be purged automatically after `DATA_RETENTION_DAYS`.
- **Same-origin API by default:** cross-origin access to `/api/*` is off unless `ALLOWED_ORIGINS` lists exact trusted origins, and a wildcard never allows credentials (#77).
- **Access control:** optional `API_KEY` for the API. Set `ADMIN_PASSCODE` to require it for every action that changes data or bulk-exports it: editing or deleting people, backup export and import, clearing or exporting history, presence CSV exports, benchmarks and maintenance actions. The browser asks for the passcode when it is needed. Login, logout and live recognition stay open. Leave it unset for open local use. A route-inventory test stops new endpoints from skipping the check. Full list and rules: [docs/admin-access-policy.md](docs/admin-access-policy.md).
- **Login brute-force protection:** `POST /api/auth/login` allows 10 attempts per minute per client, plus an exponential lockout after repeated failures and a global pause during a distributed attack. The client IP comes only from the socket or from declared proxies (`TRUSTED_PROXY_COUNT`), so rotating `X-Forwarded-For` does not reset the limits (#79).
- **Hardening:** strict Content-Security-Policy, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a `Permissions-Policy` that allows only the camera, rate limiting, upload type and size checks, and parameterized SQL.
- **Honest output:** expressions are presented as probabilistic visual cues, not statements about anyone's feelings.
- **Not a surveillance tool:** the app does not catalog or track unregistered people. Unknown-face grouping only suggests enrollment, which still requires consent.
- **Blink detection is not liveness detection:** it must not be used as anti-spoofing.

---

## 14. Deployment

### Production mode

`APP_ENV=production` is set in the `Dockerfile`, `Procfile` and `render.yaml`. It is also the default whenever `HOST` is not a loopback address. In production the app **refuses to start** unless every variable below is set. It exits with one error that names each missing or weak variable, and it never prints their values.

| Variable | Requirement | Generate with |
|---|---|---|
| `SECRET_KEY` | At least 32 characters | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ENCRYPTION_KEY` | At least 32 characters. **Back it up**: losing it makes stored photos unreadable ([docs/photo-encryption.md](docs/photo-encryption.md)) | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ADMIN_PASSCODE` | A Werkzeug password hash, not the plaintext passcode | `python -c "import getpass; from werkzeug.security import generate_password_hash as h; print(h(getpass.getpass()))"` |
| `FLASK_DEBUG` | Must be `0` (the default) | |

`API_KEY` stays optional. Also set it if the recognition and read-only API should not be public.

For local use, keep `HOST=127.0.0.1`, which runs in development mode and logs an open-mode warning. You can also set `APP_ENV=development` explicitly.

### Docker

```bash
docker build -t ai-person-recognition .
# prod.env holds SECRET_KEY, ENCRYPTION_KEY and ADMIN_PASSCODE (see Production mode)
docker run -d -p 5000:5000 \
  --env-file prod.env \
  -v iris-data:/app/data \
  --name iris ai-person-recognition
```
Without those variables the container exits immediately and lists what is missing. The `iris-data` volume keeps photos across restarts.

An older container may have kept its photo key only in `data/.encryption_key`. Setting `ENCRYPTION_KEY` keeps those photos readable, because the old file becomes a decrypt-only key. Run `flask --app run photos reencrypt` to move the photos to the new key ([docs/photo-encryption.md](docs/photo-encryption.md)).

The image runs Gunicorn (1 worker, 4 threads) as a non-root user. Mount `/app/data` as a volume, or registered people are lost when the container is replaced.

### Render

[`render.yaml`](render.yaml) defines the service. Connect the repo in Render (**New + → Blueprint**) and it uses:

- **Build:** `pip install -r requirements.txt && python scripts/download_models.py`
- **Start:** `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 run:app`
- Keep `SSE_MAX_SUBSCRIBERS` below `--threads` so live-event streams always leave threads for normal requests. To check a deployment, run `python scripts/sse_load_test.py --base-url <url> --sse-clients 10`.

The blueprint sets `APP_ENV=production` and asks for `SECRET_KEY`, `ENCRYPTION_KEY` and `ADMIN_PASSCODE` (see [Production mode](#production-mode)). Set them under **Environment** as secret values **before** deploying this version. Otherwise the new deploy fails to boot and Render keeps the previous one running.

If the service already has an `ENCRYPTION_KEY`, keep it unchanged. To replace a short one, follow the rotation steps in [docs/photo-encryption.md](docs/photo-encryption.md).

Add a persistent disk mounted at `data/` (or set `DATA_DIR`) so data survives redeploys. Keep `ALLOWED_ORIGINS` empty unless another site must call the API.

### Client IP behind a proxy

HTTP rate limits, the admin-login lockout and the consent-record IP hash all use one resolver, `get_client_identifier()`. It never reads `X-Forwarded-For` itself, because a client can put anything in that header. Limits key IPv6 clients by their /64 network, because one host usually controls the whole block. The WebSocket server is not covered here: it uses its own socket peer address and never reads proxy headers.

- `TRUSTED_PROXY_COUNT=0` (default, local and Docker): the header is ignored, and the client IP is the socket address.
- `TRUSTED_PROXY_COUNT=N`: Werkzeug's `ProxyFix` takes the N-th address from the **right** of `X-Forwarded-For`, which is the one your outermost trusted proxy appended. Anything a client puts on the left is ignored. `X-Forwarded-Proto` is trusted for the same N hops; `X-Forwarded-Host` never is.

Set it to the exact number of proxies. Neither direction is safe:

- **Too high:** clients can choose their own IP again.
- **Too low:** every client shares the proxy's address. One attacker can then trigger the login lockout for everyone, the admin included.

`render.yaml` sets `2`. On Render, requests pass through Cloudflare, which appends the client IP, and then Render's proxy, which appends the Cloudflare edge IP. The header arrives as `client, cloudflare-edge`. This is based on community reports, not official Render documentation, so confirm it after deploying. Send one request from a known IP and check the `remote_addr` in the request log:

- your IP: the count is correct
- a Cloudflare address (for example `104.x` or `172.64–71.x`): the count is too low
- a value you put in your own `X-Forwarded-For`: the count is too high

### Custom domain

The app is served at [vachaisoftware.indevs.in](https://vachaisoftware.indevs.in). To point a domain at Render:

1. In your DNS provider, add a `CNAME` record: name `vachaisoftware`, target `<your-service>.onrender.com`.
2. In Render, open **Settings → Custom Domains**, add the domain, and wait for DNS and SSL verification.

Use HTTPS in production: browsers block camera access on plain HTTP outside localhost.

---

## 15. Known limitations

- **WebSocket streaming is not active.** `app/services/websocket_service.py` contains a WebSocket server (port 5001), and the dashboard tries to connect to it. But the app never starts that server, so the dashboard always falls back to HTTP `POST /api/recognize`, which works normally.
- **Single process.** Rate limits, the frame queue and caches live in memory, so the app is meant to run as one Gunicorn worker.
- **Expression labels** are model estimates trained on RAF-DB and can be wrong, especially in poor lighting or at an angle. (Removing the `disgust` class is tracked in [#70](https://github.com/vachan18/ai-person-recognition/issues/70).)
- **Blink thresholds are heuristics** and have not been evaluated on representative webcam video.

---

## 16. Contributing

Rules for people and AI agents are in [CLAUDE.md](CLAUDE.md), with [AGENTS.md](AGENTS.md) and [GEMINI.md](GEMINI.md) pointing to the same rules. The short version:

1. Work on a branch (`feature/<ticket>-…`, `fix/<ticket>-…`), never directly on `main`.
2. Track work on the [project board](https://github.com/users/vachan18/projects/2) and link PRs to issues with `Closes #<n>`.
3. Run the tests and the CI checks above locally before opening a PR.
4. Only the repository owner merges PRs, after CI passes.

The full ticket and PR lifecycle is in [.claude/skills/ai-person-recognition-workflow/SKILL.md](.claude/skills/ai-person-recognition-workflow/SKILL.md). It covers board statuses, verification, the PR description, CI, the bug-closing ritual and post-merge steps. PR descriptions follow [.github/pull_request_template.md](.github/pull_request_template.md). CI fails if a link in `CLAUDE.md`, `AGENTS.md`, `GEMINI.md` or these files points to a file that does not exist (`python scripts/check_doc_references.py`).

---

## 17. Documentation

| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Components, data flow, API details, diagrams |
| [docs/adr/0001-sse-concurrency-model.md](docs/adr/0001-sse-concurrency-model.md) | Why live events use capped, time-limited streams on gthread instead of gevent |
| [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md) | Test environment, benchmarks, threshold analysis, accessibility audit |
| [docs/admin-access-policy.md](docs/admin-access-policy.md) | Endpoints the admin passcode protects, rate limits, adding endpoints safely |
| [docs/photo-encryption.md](docs/photo-encryption.md) | Photo encryption key: sources, backup, rotation, v1 migration |
| [docs/eye-blink-detection.md](docs/eye-blink-detection.md) | How the optional blink detection works and its privacy rules |
| [docs/mixpanel-modern.md](docs/mixpanel-modern.md) | Current visual design: tokens, type, spacing, components |
| [docs/design.md](docs/design.md) / [design.md](design.md) | Accessibility and assistive-interaction design standards |
| [docs/design-system-spec.md](docs/design-system-spec.md) | Design-system specification |
| [docs/branding/IRIS_Brand_Guidelines.md](docs/branding/IRIS_Brand_Guidelines.md) | IRIS brand guidelines, copy and brand kit |
| [docs/project-report-outline.md](docs/project-report-outline.md) | Academic report outline per `MINI PROJECT HCB.pdf` |

---

## 18. License and attribution

Developed for educational and academic research purposes as a college mini-project.

- YuNet, SFace and MobileFaceNet FER models: [OpenCV Zoo](https://github.com/opencv/opencv_zoo), under their respective Apache 2.0 / BSD-style licenses.
- MediaPipe Tasks Vision runtime and Face Landmarker model: Apache 2.0 (see [app/static/vendor/mediapipe/LICENSE](app/static/vendor/mediapipe/LICENSE)).
