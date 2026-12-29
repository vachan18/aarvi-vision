# AARVI: AI-Based Person and Facial Expression Recognition for Visually Impaired Users

**College mini-project report (Computer Science and Engineering)**
Project: AARVI, "Your vision companion" · Version 1.0.0 · Report date: 12 December 2026

This report is a historical identity-pipeline baseline written before the server-side liveness gate. Its photo-matching results, throughput, memory figures, and screenshots do not represent current public recognition behavior or PAD performance. New liveness/PAD accuracy, replay resistance, end-to-end latency and memory remain unevaluated.

---

## Contents

1. [Abstract](#1-abstract)
2. [Problem statement](#2-problem-statement)
3. [Objectives](#3-objectives)
4. [Existing system and proposed system](#4-existing-system-and-proposed-system)
5. [System architecture](#5-system-architecture)
6. [Data-flow diagrams](#6-data-flow-diagrams)
7. [Technology stack](#7-technology-stack)
8. [Modules](#8-modules)
9. [Algorithms](#9-algorithms)
10. [Database design](#10-database-design)
11. [Testing and evaluation](#11-testing-and-evaluation)
12. [Results and screenshots](#12-results-and-screenshots)
13. [Limitations](#13-limitations)
14. [Future enhancements](#14-future-enhancements)
15. [Installation and execution](#15-installation-and-execution)
16. [Demonstration checklist](#16-demonstration-checklist)
17. [References](#17-references)

---

## 1. Abstract

People who are blind or have low vision often cannot tell who has entered a room or who is speaking to them. AARVI is a web application that tells them, out loud. A carer registers the familiar people in the user's life, with each person's consent. The browser then captures frames from a webcam and sends them to the AARVI server, which detects every face with the YuNet detector, turns each face into a 128-number SFace embedding, and compares it with the registered people by cosine similarity. Each face is reported as **recognised** (with a name), **uncertain** or **unknown**. On a live camera a name is only announced after two of the last three frames of the same face agree, so a single bad frame cannot announce the wrong person. The browser speaks the result with the Web Speech API, plays a different chime for a familiar person and for a stranger, and can add an estimated facial expression from a MobileFaceNet classifier.

Processing runs on the CPU of the machine that hosts AARVI; no cloud recognition service is used. Photos and embeddings are encrypted at rest (AES-256-GCM), a person cannot be registered without a consent record, and withdrawing consent erases the person completely.

On the public LFW benchmark, with 50 people registered using 4 photos each, 0.07% of strangers were named as someone (false acceptance) and 1.85% of photos of registered people were not named (false rejection). In this report's end-to-end test of the running application, 40 of 40 unseen photos of 5 registered people were named correctly, and none of 80 strangers was named. The full pipeline takes about 45–79 ms per 1280×720 frame on a laptop CPU.

## 2. Problem statement

Recognising the people nearby is something sighted people do without thinking. For a blind or low-vision person, or an older adult with failing sight, it is a daily barrier: they do not know who has walked in, who is at the door, or whether the person speaking is a friend or a stranger. They must ask, which costs independence and confidence.

The tools that exist have three problems:

1. **Privacy.** Commercial recognition apps send face images to a cloud service. Faces are biometric data, and the user's family and visitors never agreed to that.
2. **Wrong names are worse than no name.** A system that confidently names the wrong person misleads someone who cannot check. Most demos optimise accuracy and ignore this asymmetry.
3. **Accessibility.** Many tools are designed visually first. A tool for blind users must work by voice, keyboard and screen reader before anything else.

**Problem:** build an accessible, privacy-preserving system that recognises the registered people in front of a camera and announces them by voice, says clearly when it does not know someone, and almost never names the wrong person.

## 3. Objectives

1. Detect human faces in a live camera view, including several faces in one frame.
2. Recognise registered people by comparing each detected face with stored face embeddings.
3. Report faces that match no one as unknown, and faces that match weakly or ambiguously as uncertain, never with a name.
4. Confirm a name over several live frames before announcing it, to keep wrong announcements rare.
5. Estimate a visible facial expression with a lightweight model and present it as an estimate.
6. Speak the results, with mute, repeat, speed control and suppression of repeated announcements.
7. Provide a web application to register people with consent, validate their photos, and manage, rename and delete them.
8. Keep a recognition history and simple analytics, and let the user export and delete them.
9. Make every screen usable by keyboard and screen reader, respecting reduced-motion and contrast preferences.
10. Measure recognition accuracy, latency and behaviour honestly, and document the limits.

## 4. Existing system and proposed system

### 4.1 Existing systems

| Approach | Drawbacks |
|---|---|
| Asking a sighted person | Dependence on others; not always possible. |
| Cloud apps (for example Seeing AI, Envision) | Faces leave the device for a third-party service; need a network and often a subscription; the people being recognised did not consent. |
| Classic OpenCV demos (Haar cascades + LBPH) | Low accuracy at angles and in poor light; a single threshold tuned for comparing two photos, which names strangers far too often when compared against a whole gallery (measured in §11.3: 13% of strangers named at the common 0.363 threshold). |
| Visual-first desktop software | Not operable by keyboard or screen reader. |

### 4.2 Proposed system: AARVI

| Feature | How AARVI addresses the problem |
|---|---|
| Private processing | Detection, recognition and expression run on the AARVI server the user runs (a laptop is enough). No third-party recognition service. |
| Consent | Registration is refused without a consent record; consent withdrawal erases the profile, photos, embeddings and history. |
| Safe decisions | Three outcomes (recognised / uncertain / unknown), a look-alike margin, a minimum face size, a threshold calibrated on a public benchmark, and multi-frame confirmation on live video. |
| Voice first | Spoken results, audio cues, mute, repeat, speed, cooldown, keyboard shortcuts and screen-reader live regions. |
| Accessible web app | React interface tested with axe at phone, tablet and desktop widths, in light and dark themes. |

## 5. System architecture

AARVI is one Flask application. The browser captures camera frames and speaks the results; the server runs the vision models and stores the data.

```text
┌──────────────────────────── Browser (React app at /app) ────────────────────────────┐
│ Camera (getUserMedia) ─► JPEG frame every 1.2 s, or on "Who's here?"                 │
│ Speech synthesis + chimes ◄── announcement policy (names only when confirmed)        │
│ Pages: Home · Live Vision · Register · People · History · Insights · Settings        │
└───────────────┬─────────────────────────────────────────────────▲────────────────────┘
                │ HTTPS/HTTP JSON: POST /api/recognize {image, stream_id}  │ faces + confirmation
┌───────────────▼─────────────────────────────────────────────────┴────────────────────┐
│ Flask app (app/)                                                                      │
│  Security layer: passcode session, CSRF origin check, rate limits, CSP headers        │
│  Recognition service:                                                                 │
│    YuNet detector ─► box + 5 landmarks per face                                       │
│      ├─► SFace: align + 128-d embedding ─► gallery match (cosine, all people)         │
│      │       └─► match policy: recognised / uncertain / unknown                        │
│      │       └─► face tracker: 2-of-3 frame vote per face (live streams)              │
│      └─► MobileFaceNet expression (6 reported classes, estimate)                      │
│  Other services: people, consent, history, analytics, backup, encryption,             │
│  retention, migrations, unknown-face suggestions, live events (SSE)                   │
└───────────────┬──────────────────────────────────────────────────────────────────────┘
                ▼
   SQLite database (data/app.db) + encrypted photos (data/faces/) + encryption key
```

| Layer | Location | Responsibility |
|---|---|---|
| Presentation | `frontend/src/` (React) and `app/templates/` (classic pages) | Camera capture, results, speech, forms, settings. |
| API | `app/routes/api.py` | JSON endpoints under `/api`, input validation, error responses. |
| Security | `app/auth.py`, `app/security.py`, `app/services/rate_limiter.py` | Sessions, admin passcode, CSRF origin policy, headers, rate limits. |
| Vision | `app/services/face_detector.py`, `face_recognizer.py`, `expressions.py`, `match_policy.py`, `face_track_service.py`, `recognition_service.py` | The recognition pipeline. |
| Data | `app/db.py`, `app/services/person_service.py`, `recognition_log_service.py`, `image_encryption_service.py`, `embedding_crypto.py` | Storage, encryption, history. |

More detail: [architecture.md](architecture.md) and [recognition-pipeline.md](recognition-pipeline.md).

## 6. Data-flow diagrams

### 6.1 Level 0 (context)

```mermaid
flowchart LR
    U[Blind or low-vision user] -- camera frames, voice controls --> A((AARVI))
    A -- spoken names, chimes, on-screen text --> U
    C[Carer / admin] -- people, photos, consent, passcode --> A
    A -- people list, history, analytics, backups --> C
```

### 6.2 Level 1 (recognition and registration)

```mermaid
flowchart TB
    subgraph Browser
      CAM[1. Capture frame] --> REQ[2. POST /api/recognize]
      RES[7. Announcement policy] --> TTS[8. Speak and chime]
    end
    REQ --> DET[3. Detect faces - YuNet]
    DET --> EMB[4. Align and embed - SFace]
    DET --> EXP[4b. Estimate expression - MobileFaceNet]
    EMB --> MATCH[5. Match against gallery + policy]
    D1[(D1 face_embeddings)] --> MATCH
    MATCH --> TRK[6. Confirm over frames - tracker]
    TRK --> RES
    TRK --> LOG[6b. Log confirmed sightings]
    LOG --> D2[(D2 recognition_logs)]
    EXP --> RES

    REG[Register person + consent] --> VAL[Validate photos: one face each]
    VAL --> ENC[Encrypt photo, compute embedding]
    ENC --> D3[(D3 persons, facial_images)]
    ENC --> D1
```

### 6.3 Sequence of one live scan

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as Flask /api/recognize
    participant V as Vision pipeline
    participant DB as SQLite
    B->>F: JPEG frame + stream_id
    F->>V: decode, detect, embed, classify
    V->>DB: read gallery (cached in memory)
    V-->>F: per-face status + confirmation
    F->>DB: log confirmed names (debounced 60 s)
    F-->>B: JSON faces
    B->>B: speak only confirmed names; stay quiet while confirming
```

## 7. Technology stack

| Layer | Technology | Why |
|---|---|---|
| Backend | Python 3.13/3.15, Flask 3.1, Gunicorn | Small, well-known web framework; one process serves the API and the built frontend. |
| Computer vision | OpenCV 5.1 (`FaceDetectorYN`, `FaceRecognizerSF`, DNN), NumPy, Pillow | Runs the ONNX models on CPU without a GPU or a deep-learning framework. |
| Models | YuNet (2023mar, 227 KB), SFace (2021dec, 36.9 MB), MobileFaceNet FER (2022july, 4.6 MB), all from OpenCV Zoo | Lightweight, real-time on CPU, freely licensed. |
| Database | SQLite 3 (standard library) | No server to install; foreign keys and transactions; enough for a household. |
| Security | `cryptography` (AES-256-GCM), Werkzeug password hashes, signed session cookies | Encryption at rest and safe sign-in. |
| Frontend | React 19, TypeScript 6 (strict), Vite 8, Tailwind CSS 4, Radix UI, TanStack Query, React Router, Zod, React Hook Form, Motion, Phosphor Icons | Typed, accessible components; data caching; validated forms. |
| Browser APIs | `getUserMedia`, Canvas, Web Speech (`speechSynthesis`), Web Audio, Server-Sent Events | Camera, speech and chimes with no plug-ins. |
| Testing | pytest, pytest-cov, ruff; Vitest, Testing Library, jest-axe, Playwright, axe-core, ESLint, Prettier | Unit, integration, browser end-to-end and accessibility tests. |
| Delivery | Docker, Render, GitHub Actions | Reproducible builds and CI. |

## 8. Modules

| # | Module | Main files | What it does |
|---|---|---|---|
| 1 | Face detection | `app/services/face_detector.py` | Runs YuNet on the frame (downscaled to at most 640 px for speed); returns each face's box, confidence and 5 landmarks. |
| 2 | Face recognition | `face_recognizer.py`, `identity_gallery.py`, `match_policy.py` | Aligns each face from its landmarks, computes a 128-d SFace embedding, scores it against every registered person, and decides recognised / uncertain / unknown. |
| 3 | Multi-frame confirmation | `face_track_service.py` | Follows each face across live frames and confirms a name only when 2 of the last 3 frames agree. |
| 4 | Expression estimation | `expressions.py` | MobileFaceNet classifier; reports 6 classes (never "disgust"), "uncertain" below 45% confidence. |
| 5 | Recognition service and API | `recognition_service.py`, `routes/api.py` | Orchestrates modules 1–4, validates input, logs confirmed sightings, records unknown faces for suggestions. |
| 6 | Person registration and management | `person_service.py`, `validators.py`, `batch_enrollment_service.py`; React `features/people/` | Register with 1–5 photos (each must contain exactly one face) and consent; rename; add, replace or delete photos; batch enrolment; delete. |
| 7 | Consent and erasure | `consent_service.py` | Stores a consent record; withdrawal erases photos, embeddings and history and keeps a name-free fingerprint so an old backup cannot restore the person. |
| 8 | History and analytics | `recognition_log_service.py`, `analytics_service.py`; React `features/activity/` | Debounced history (60 s), filters, CSV export, delete; daily metrics, expression distribution, latency, presence. |
| 9 | Voice and audio | React `services/voice/`, `services/audio/`, `features/live-vision/announcement.ts` | Builds the sentence, decides whether to speak (new person, changed message, cooldown), speaks with the chosen speed and voice, plays chimes. |
| 10 | Live Vision page | React `features/live-vision/` | Camera control, "Who's here?" single scan, "Keep watching" continuous mode, results, voice panel, keyboard shortcuts. |
| 11 | Security and privacy | `auth.py`, `security.py`, `image_encryption_service.py`, `embedding_crypto.py`, `retention_service.py` | Passcode sign-in with lockout, CSRF origin check, rate limits, CSP, AES-256-GCM encryption, retention purge. |
| 12 | Operations | `backup_service.py`, `migration_service.py`, `diagnostics_service.py` | Encrypted signed backups, schema migrations, diagnostics and benchmark. |

## 9. Algorithms

### 9.1 Face detection: YuNet

YuNet is a small convolutional detector with an anchor-free head. For each face it outputs a box, a score and five landmarks (eyes, nose tip, mouth corners). AARVI keeps faces scoring at least 0.6 (`YUNET_SCORE_THRESHOLD`) and removes overlapping boxes with non-maximum suppression (0.3). Large frames are downscaled to 640 px on the long side before detection, which cuts detection time from 32–56 ms to 10–19 ms without losing the faces AARVI can recognise.

### 9.2 Face embedding: SFace

The five landmarks align the face to a 112×112 crop (`alignCrop`, a similarity transform). SFace, a MobileFaceNet-style network trained with a sigmoid-constrained hypersphere loss, maps the crop to a 128-dimensional vector. Two photos of the same person give vectors pointing in similar directions.

### 9.3 Matching and the decision policy

For a probe embedding *p* and each registered person *j* with photo embeddings *e₁…eₙ*:

- cosine similarity: sim(a, b) = (a · b) / (‖a‖ ‖b‖)
- score(j) = max( maxᵢ sim(p, eᵢ), sim(p, mean(e₁…eₙ)) )

Let *s₁* be the best score and *s₂* the runner-up. The function `classify` in `app/services/match_policy.py` decides:

```text
if s1 < 0.40                         -> unknown
elif s1 < T                          -> uncertain        (T = 0.51 for 50 people; adaptive, see below)
elif s1 - s2 < 0.05                  -> uncertain        (look-alikes)
elif face shorter side < 48 px       -> uncertain        (too small to trust)
else                                 -> recognised as the best person
```

*T* adapts to the number of registered people, interpolated in log10(gallery size) between measured anchors: 0.44 at 10 people, 0.51 at 50 and 0.57 at 200. A larger gallery gives a stranger more chances to resemble someone, so the bar rises.

### 9.4 Multi-frame confirmation

On a live stream the tracker links a face to an existing track only when its box overlaps the track's last box **and** its embedding has cosine ≥ 0.35 with the track's running mean, so two people crossing paths do not swap identities. Each track keeps the last 3 per-frame decisions. `vote` confirms person *X* when *X* is named in at least 2 of those 3 frames and no other person is named in the window. Only a confirmed name is shown, spoken and logged; while a face is "confirming" AARVI stays silent.

### 9.5 Expression estimation

The face crop (at least 24 px) is fed to MobileFaceNet, which outputs 7 logits. Softmax turns them into probabilities, P(c) = e^{z_c} / Σₖ e^{z_k}. "Disgust" is never reported. If the top probability is below 0.45 the expression is "uncertain". On live video only an expression that is the majority of the last 3 frames is spoken.

### 9.6 Announcement policy

`decideAnnouncement` (frontend) speaks when (1) someone new enters the view, (2) the message changed and at least 3 s passed, or (3) the same message repeats after the user's cooldown (4, 6 or 10 s). Names come only from confirmed faces; an uncertain face produces "I couldn't confirm who this is. Try again with a clearer view."

## 10. Database design

SQLite, schema created and migrated by `app/db.py` and `app/services/migration_service.py` (versions recorded in `schema_version`).

```mermaid
erDiagram
    persons ||--o{ facial_images : has
    persons ||--o{ face_embeddings : has
    facial_images ||--o| face_embeddings : "source of"
    persons ||--o{ recognition_logs : "seen in"
```

| Table | Key columns | Notes |
|---|---|---|
| `persons` | `id` PK, `name`, `is_guest`, `expires_at`, `consent_given_at`, `consent_version`, `consent_policy_hash`, `client_ip_hash`, `created_at`, `updated_at` | One row per registered person, with the consent record. |
| `facial_images` | `id` PK, `person_id` FK → persons (cascade delete), `file_path`, `metadata`, `created_at` | Photo files are AES-256-GCM encrypted on disk; EXIF/GPS removed. |
| `face_embeddings` | `id` PK, `person_id` FK (cascade), `facial_image_id` FK (cascade), `embedding` BLOB (encrypted), `model_name`, `model_version`, `model_signature`, `created_at` | One 128-d embedding per photo; only embeddings of the current model are matched. |
| `recognition_logs` | `id` PK, `person_id` FK (set null), `timestamp`, `confidence`, `expression`, `thumbnail_enc` BLOB | History; thumbnails encrypted and kept for known people only by default. |
| `erasure_ledger` | `id` PK, `person_fingerprint` UNIQUE, `erased_at`, `reason` | Name-free fingerprints of erased people, so a restored backup cannot bring them back. |
| `schema_version`, `scheduler_leases`, `auth_state`, `gallery_state` | | Migrations, the retention-purge lease, session revocation epochs, gallery cache invalidation. |

All queries are parameterised. Foreign keys are enforced, so deleting a person removes their photos and embeddings in the same transaction.

## 11. Testing and evaluation

### 11.1 Test environment

Windows 11 (build 26340), Intel 64-bit laptop CPU (no GPU), 16 GB RAM, Python 3.13.12, OpenCV 5.1.0, NumPy 2.5.5, Flask 3.1.3, SQLite 3.50.4, pytest 9.1.1, Node.js 24.13.1, Vitest 5.1.2, Playwright with Chrome.

### 11.2 Automated tests (run on 12 December 2026)

| Suite | Command | Result |
|---|---|---|
| Backend unit and integration tests | `python -m pytest -q` | **1358 passed**, 0 failed |
| Backend coverage (line + branch, `app/`) | `python -m pytest -q --cov` then `python scripts/coverage_gate.py report coverage.json` | 87.9% overall (floor 85%); 87.0% for `app/services/` and `app/auth.py` (floor 84%) |
| Backend lint | `ruff check .` | No issues |
| Frontend unit and component tests (incl. axe) | `cd frontend && npm test` | **164 passed** in 22 files |
| TypeScript type check | `npm run typecheck` | No errors |
| Frontend lint | `npm run lint` | No warnings |
| Production build | `npm run build` | Succeeds |
| Browser end-to-end (real Flask app, Chrome, fake camera with a real face) | `npm run build && npx playwright test` | **28 passed** |
| Live API end-to-end (this report, §11.4) | `python scripts/eval/live_api_check.py …` | **82 passed** + **5 passed** after restart |

The Playwright suite covers: recognising an enrolled person from the camera and speaking their name; only one request in flight in continuous mode; multi-frame confirmation before a name is shown; camera release on stop; keyboard shortcuts (Space scans, M mutes); the skip link; sign-in and sign-out; deep links and the 404 page; registration form errors announced and linked to their fields; the camera studio; no axe violations at 375, 768 and 1280 px in light and dark themes; no horizontal scroll; every button at least 48 px tall; the production Content-Security-Policy with no console errors.

### 11.3 Recognition accuracy on LFW (from [testing-and-evaluation.md](testing-and-evaluation.md) §4)

Labeled Faces in the Wild: 13,233 photos of 5,749 people. *k* photos per registered person; other photos of registered people are genuine probes; up to 9,000 photos of other people are impostor probes; three random enrolments pooled.

| Photos per person | People registered | Strangers named (FAR) | Wrong registered person named | Registered person not named (FRR) |
|---|---|---|---|---|
| 4 | 10 | 0.01% | 0.00% | 1.35% |
| 4 | 50 | 0.07% | 0.00% | 1.85% |
| 4 | 200 | 0.23% | 0.03% | 1.46% |
| 1 | 50 | 0.01% | 0.00% | 12.71% |

With the commonly used SFace threshold (0.363) 13.4% of strangers were named in a 50-person gallery; the calibrated policy brings this to 0.07%. Multi-frame confirmation (2 of 3) lowers FRR further (1.34% at 50 people) without raising FAR. Reproduce with `python scripts/eval/evaluate_recognition.py --lfw data/eval/lfw`.

### 11.4 End-to-end test of the running application

Method: the real server (`python run.py`) on an empty data folder, with an admin passcode, driven over HTTP by `scripts/eval/live_api_check.py`. 5 LFW people were registered with 3 photos each; recognition used photos that were not registered. Lighting, angle and distance changes were applied to one real photo with OpenCV (synthetic, not real webcam conditions).

| Area | Checks | Result |
|---|---|---|
| Start-up, health, readiness, all 11 app routes | 13 | All pass |
| Sign-in: protection on, refused before sign-in, wrong passcode 401, cross-site sign-in 403, sign-in, sign-out | 7 | All pass |
| Input validation: bad base64, non-image, missing image, no face, bad stream id | 5 | All pass |
| Registration: refused without consent, empty name, no photo, photo with no face; 5 people registered | 9 | All pass |
| Management: list, search, photos, consent record, rename, add photo, 404 | 7 | All pass |
| Known people: 40 unseen photos of the 5 registered people | 2 | **40/40 named correctly**, 0 wrong person |
| Strangers: 80 people never registered | 2 | **0/80 named**; 80 reported unknown; no uncertain face carried a name |
| Several faces: registered + stranger + registered side by side | 4 | Both registered people named, stranger "unknown" |
| Conditions (one photo): dim, very dark, bright, low contrast, tilt ±15°, tilt 30°, mirrored, blur | 9 | All named correctly (similarity 0.58–0.73) |
| Conditions: face at 50% and 25% size | 2 | Reported **uncertain**, not named (below the 48 px gate) |
| Live stream: first frame "pending", confirmed on frame 2 of 2 required; a stranger over 5 frames never confirmed | 3 | All pass |
| History: entries, no stranger logged by name, filter, statistics, CSV export, delete | 7 | All pass |
| Analytics, suggestions, diagnostics, backup export | 7 | All pass |
| Delete a person; withdraw consent; both no longer named | 5 | All pass |
| After restart: sign-in needed again; people, history and recognition intact | 5 | All pass |

One bug was found and fixed by this test: the CSV export sent `Content-Type: text/csv; charset=utf-8; charset=utf-8`. It now sends a single charset (regression test in `tests/test_history.py`).

### 11.5 Latency (from [recognition-pipeline.md](recognition-pipeline.md))

1280×720 frame, one face, laptop CPU, p50: detection 10–19 ms (input capped at 640 px), SFace 12–28 ms, expression 7–13 ms, gallery match < 1 ms, whole `recognize_faces` 45–79 ms; about 15–20 frames per second per process; 113 MiB resident memory. The live client sends one frame every 1.2 s, so the server is never the bottleneck. In this report's end-to-end run, the server's own latency monitor averaged 35 ms per request on 250×250 photos.

### 11.6 Accessibility

Automated: axe-core finds no violations on every page in the Vitest component tests and, in Playwright, at 375, 768 and 1280 px in light and dark themes. Keyboard: skip link first, visible focus, shortcuts (Space, C, M, R, Esc), dialogs trap and return focus. Screen readers: route changes and results are announced through live regions; form errors are summarised and linked. Motion: the system `prefers-reduced-motion` setting and an in-app Motion setting both disable animation. A full manual pass with a screen reader (NVDA or VoiceOver) by a blind user has **not** been done.

## 12. Results and screenshots

**Results.** AARVI meets the objectives in §3. In the end-to-end test it named every unseen photo of a registered person correctly, named no stranger, handled three faces in one frame, stayed silent until a live name was confirmed, and refused to name small or ambiguous faces. Registration without consent, photos without exactly one face, and cross-site requests are refused. Deletion and consent withdrawal remove a person from recognition immediately, and data survives a restart.

**Screenshots to include in the report** (take them with consenting people or the sample face in `tests/data/`, not with LFW celebrities):

| Figure | Page and state |
|---|---|
| Fig. 1 | Home page (`/app/`) with the people summary. |
| Fig. 2 | Register (`/app/register`): name, photo slots or camera studio with pose guide, consent box. |
| Fig. 3 | Register: validation errors summarised at the top (for example, no consent). |
| Fig. 4 | People (`/app/manage`): list of registered people with search. |
| Fig. 5 | Person profile (`/app/person/<id>`): photos, activity, consent record. |
| Fig. 6 | Live Vision (`/app/live`): camera on, one recognised person, name in the Answer card. |
| Fig. 7 | Live Vision: one known and one unknown person in the same frame. |
| Fig. 8 | Live Vision: "confirming" state (first frame), then the confirmed name. |
| Fig. 9 | Live Vision: the voice panel under "More" (mute, repeat, speed). |
| Fig. 10 | Unknown-visitor banner / suggestion. |
| Fig. 11 | History (`/app/history`) with filters and the CSV export button. |
| Fig. 12 | Insights (`/app/analytics`): metrics and expression chart. |
| Fig. 13 | Settings (`/app/accessibility`): text size, theme, contrast, motion, voice. |
| Fig. 14 | Dark theme and large text versions of one page. |
| Fig. 15 | System (`/app/diagnostics`): model status and latency. |
| Fig. 16 | Terminal: `pytest`, `npm test` and `playwright test` summaries. |
| Fig. 17 | Terminal: `live_api_check.py` "TOTAL 82/82 passed". |

## 13. Limitations

1. **Benchmark photos are not webcam frames.** Accuracy was measured on LFW press photos (mostly frontal, well lit). Real webcam frames are smaller and blurrier; expect a higher false-rejection rate. A small local consented webcam set has not been collected yet (protocol in [testing-and-evaluation.md](testing-and-evaluation.md) §7.1).
2. **Lighting, angle and distance were tested synthetically** on photos, not with people in real rooms.
3. **Small faces are never named.** A face under 48 px (about 3 m or more from a 720p webcam) is reported as uncertain. This is deliberate, but it limits range.
4. **Look-alikes and twins** are protected only by the 0.05 margin; LFW has no twins, so this was not measured.
5. **No liveness detection.** A photo of a registered person held up to the camera will be recognised. Blink counting exists but is not an anti-spoofing measure.
6. **Expression accuracy on webcam faces is not measured.** The model's 88% figure is from the RAF-DB dataset.
7. **Speech depends on the browser's voices**; quality and language vary by operating system.
8. **Single process.** Rate limits, caches and the frame queue are in memory: run one server process. Live-event streams are capped at 2 (`SSE_MAX_SUBSCRIBERS`); extra browser tabs share one connection, and a third client gets 503 and retries.
9. **No demographic evaluation**: LFW has no reliable demographic labels.
10. **No user study** with blind or low-vision participants has been done.

## 14. Future enhancements

1. Collect a consented local webcam set and re-measure accuracy in real rooms and lighting.
2. Liveness detection (for example, challenge-response or depth) to resist photo spoofing.
3. Spoken guidance for framing ("move the camera left", "come closer") and spatial audio for where a person is.
4. Announce arrivals and departures instead of repeating names.
5. Fully in-browser inference (WebAssembly/WebGPU) so frames never leave the device.
6. A phone-first, one-tap "Simple mode" and a wearable or Raspberry Pi version.
7. Per-person thresholds and a "why this match?" explanation for carers.
8. Usability study with blind and low-vision users.

## 15. Installation and execution

Requirements: Python 3.13 or 3.15, Node.js 20.19+ or 22.12+, a webcam, Chrome, Edge, Firefox or Safari.

```bash
git clone https://github.com/vachan18/aarvi-vision.git
cd aarvi-vision

# Python environment (Windows: py -3.13 -m venv .venv  then  .\.venv\Scripts\Activate.ps1)
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/download_models.py          # checks the four ONNX models in models/

# Build the interface once
cd frontend && npm ci && npm run build && cd ..

# Run (Windows PowerShell: $env:ADMIN_PASSCODE = "choose-a-passcode"; python run.py)
ADMIN_PASSCODE=choose-a-passcode python run.py
```

Open <http://127.0.0.1:5000>, which redirects to `/app/`. Sign in with the passcode when asked. The camera only works on `localhost`/`127.0.0.1` or over HTTPS.

Run the checks:

```bash
python -m pytest -q
ruff check .
cd frontend && npm test && npm run typecheck && npm run lint && npm run build
npx playwright test                       # needs the build; set AARVI_PYTHON to the venv's python
```

Reproduce the evaluations:

```bash
python scripts/eval/fetch_lfw.py                                     # downloads LFW into data/eval/
python scripts/eval/evaluate_recognition.py --lfw data/eval/lfw     # §11.3
# §11.4: start a throwaway server first, never on your real data folder
DATA_DIR=/tmp/aarvi-check ADMIN_PASSCODE=demo-pass-2468 python run.py
python scripts/eval/live_api_check.py --base-url http://127.0.0.1:5000 --passcode demo-pass-2468 --out /tmp/check.json
# restart the server on the same DATA_DIR, then:
python scripts/eval/live_api_check.py --base-url http://127.0.0.1:5000 --passcode demo-pass-2468 --out /tmp/persist.json --state /tmp/check.json.state.json --phase persist
```

## 16. Demonstration checklist

Before the demonstration:

- [ ] Use a **fresh data folder** for the demo (`DATA_DIR=demo-data`) so no personal data appears on screen.
- [ ] `npm run build` done; `python run.py` starts and <http://127.0.0.1:5000/api/health> shows `"status": "ok"`.
- [ ] Webcam works in the browser; speakers on and volume up; browser allowed to use the camera.
- [ ] Two consenting volunteers (or the presenter plus one) available; good front lighting.
- [ ] Terminal ready with the test commands and their last results.

During the demonstration:

1. **Sign in** with the passcode (show the wrong-passcode error first).
2. **Register** volunteer A: name, 3–4 photos with the camera studio, tick consent. Show that saving without consent is refused.
3. **People page**: A is listed; open the profile, show photos and the consent record; rename and rename back.
4. **Live Vision**: start the camera, press **Who's here?** (or Space). AARVI says "Recognized A."
5. Turn on **Keep watching**: A steps out and back in; the name appears only after confirmation, and is not repeated within the cooldown.
6. Volunteer B (not registered) steps in: "Person not recognized" with the unknown chime. With A and B together: "Detected 2 people: Recognized A, 1 person not recognized."
7. **Voice controls**: mute (M), repeat (R), change speed under More.
8. Turn away or move far back: AARVI says it could not confirm who this is, instead of guessing.
9. **History** and **Insights**: the sightings, the CSV export, deleting an entry.
10. **Settings**: large text, high contrast, dark theme, reduced motion.
11. **Privacy**: withdraw A's consent or delete A; show A is now "not recognized".
12. Keyboard only: Tab through a page, use the skip link.
13. Show the test results (§11.2) and explain the LFW numbers and limitations (§11.3, §13).

## 17. References

1. W. Wu, H. Peng, S. Yu, "YuNet: A Tiny Millisecond-level Face Detector," *Machine Intelligence Research*, 2023. Model: OpenCV Zoo `face_detection_yunet_2023mar`.
2. Y. Zhong, W. Deng et al., "SFace: Sigmoid-Constrained Hypersphere Loss for Robust Face Recognition," *IEEE Transactions on Image Processing*, 2021. Model: OpenCV Zoo `face_recognition_sface_2021dec`.
3. J. Jiang, W. Deng, "Boosting Facial Expression Recognition by A Semi-Supervised Progressive Teacher," *IEEE Transactions on Affective Computing*, 2021. Model: OpenCV Zoo `facial_expression_recognition_mobilefacenet_2022july` (trained on RAF-DB).
4. G. B. Huang, M. Ramesh, T. Berg, E. Learned-Miller, "Labeled Faces in the Wild: A Database for Studying Face Recognition in Unconstrained Environments," UMass Amherst, Tech. Rep. 07-49, 2007.
5. W3C, *Web Content Accessibility Guidelines (WCAG) 2.2*, 2023.
6. W3C, *Web Speech API* specification.
7. OpenCV documentation: `cv::FaceDetectorYN`, `cv::FaceRecognizerSF`.
8. Flask 3.1, React 19 and SQLite documentation.
