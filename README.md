<p align="center">
  <img src="app/static/img/aarvi-logo.svg" alt="AARVI — Your vision companion" width="520" />
</p>

<p align="center"><strong>Your vision companion</strong><br />AI-Based Person and Facial Expression Recognition for Visually Impaired Users</p>

<p align="center">
  <a href="https://github.com/vachan18/aarvi-vision/actions/workflows/ci.yml"><img src="https://github.com/vachan18/aarvi-vision/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.13%20%7C%203.15-blue.svg?logo=python&logoColor=white" alt="Python 3.13 | 3.15" />
  <img src="https://img.shields.io/badge/Flask-3.1-black.svg?logo=flask&logoColor=white" alt="Flask 3.1" />
  <img src="https://img.shields.io/badge/React-19-149ECA.svg?logo=react&logoColor=white" alt="React 19" />
  <img src="https://img.shields.io/badge/OpenCV-5.1-red.svg?logo=opencv&logoColor=white" alt="OpenCV 5.1" />
</p>

# AARVI

**AARVI** is a final-year Computer Science and Engineering mini-project. It is a web application that helps blind and visually impaired people know who is in front of them. A carer registers family and friends, with their consent. When the camera sees a face, AARVI says out loud who it is, or that it does not know the person.

All recognition runs on the computer that hosts AARVI, on an ordinary CPU. No cloud recognition service is used.

**Live demo:** [vachaisoftware.indevs.in](https://vachaisoftware.indevs.in) (demo only: its data is cleared on every restart) · **Full project report:** [docs/project-report.md](docs/project-report.md)

---

## Contents

1. [Abstract](#1-abstract)
2. [Problem statement](#2-problem-statement)
3. [Objectives](#3-objectives)
4. [Key features](#4-key-features)
5. [System architecture](#5-system-architecture)
6. [Installation](#6-installation)
7. [Configuration](#7-configuration)
8. [Usage](#8-usage)
9. [Testing and results](#9-testing-and-results)
10. [Project structure](#10-project-structure)
11. [Privacy, security and limitations](#11-privacy-security-and-limitations)
12. [Deployment](#12-deployment)
13. [Future enhancements](#13-future-enhancements)
14. [Documentation](#14-documentation)
15. [License and acknowledgements](#15-license-and-acknowledgements)

---

## 1. Abstract

The browser captures frames from a webcam and sends them to the AARVI server. Before any identity is returned, the server issues a short-lived randomized voice challenge, checks the response sequence for head or expression movement, and runs a face anti-spoofing model on the frames. A still image cannot complete this camera challenge and never returns a name. For a live, verified face, AARVI uses the **YuNet** detector, compares a 128-number **SFace** embedding with registered people, and confirms a name only after 2 of the last 3 frames agree. The browser speaks the result and plays a different sound for a familiar person and for a stranger. It can also mention an estimated facial expression from **MobileFaceNet**.

On the public LFW face benchmark, with 50 people registered using 4 photos each, **0.07% of strangers were named** as someone and **1.85% of photos of registered people were missed**. In an end-to-end test of the running app, 40 of 40 new photos of registered people were named correctly and none of 80 strangers was named.

## 2. Problem statement

A blind or low-vision person often cannot tell who has entered the room or who is speaking to them, and has to ask. Existing apps send face images to cloud services, which raises privacy concerns, needs an internet connection and often a subscription. Many of them are also designed for sighted users first. For someone who cannot check the answer, a wrong name is worse than no name.

**Goal:** build an accessible, private system that recognises registered people from a camera and announces them by voice, says clearly when it does not know someone, and almost never names the wrong person.

## 3. Objectives

1. Detect faces in a live camera view, including several faces in one frame.
2. Recognise registered people by comparing face embeddings.
3. Report unregistered faces as unknown, and weak or ambiguous matches as uncertain, never with a name.
4. Confirm a name over several frames before announcing it.
5. Estimate the visible facial expression and present it as an estimate.
6. Speak the results, with mute, repeat, speed control and no repeated announcements.
7. Let a carer register people (with consent), manage them and delete them.
8. Keep a recognition history with simple analytics.
9. Make every screen usable by keyboard and screen reader.
10. Require a live camera challenge and anti-spoof check before any identity result.
11. Measure accuracy and speed honestly and document the limitations.

## 4. Key features

**Recognition and voice**
- Face detection with YuNet, including several people at once.
- Face recognition with SFace and a decision policy calibrated on the LFW benchmark: recognised, uncertain or unknown.
- Protection against look-alikes and very small faces: both are reported as uncertain instead of guessed.
- Multi-frame confirmation in live mode (2 of the last 3 frames).
- Spoken announcements such as *"Recognized Alice."*, *"Person not recognized."* or *"Detected 2 people: Recognized Alice, 1 person not recognized."*
- Voice controls: mute, repeat, speed (0.8×–1.2×), repeat cooldown (4/6/10 s), and different sounds for known and unknown people.
- Single scan ("Who's here?") or continuous mode ("Keep watching"). A photo upload may be viewed but cannot identify a person.
- Estimated facial expression (6 classes), spoken only when it is stable over several frames.

**People and history**
- Registration with 1–5 photos from upload or a guided camera capture. Each photo must contain exactly one face, and consent is required.
- People list with search, profiles, rename, add or remove photos, batch registration, and deletion.
- Recognition history with filters, CSV export and delete, plus analytics: daily counts, expressions and response time.
- Suggestions to register someone who appears often (still needs their consent).

**Accessibility**
- Keyboard shortcuts on Live Vision: `Space` scan, `C` camera on/off, `M` mute, `R` repeat; `Ctrl K` opens search.
- Screen-reader announcements, a skip link, visible focus, large text, high contrast, light and dark themes, and reduced motion.
- No accessibility violations found by automated axe checks at phone, tablet and desktop sizes.

**Privacy**
- Processing on your own machine; photos and face data encrypted at rest (AES-256-GCM).
- A passcode protects every page that shows or changes personal data.
- Withdrawing a person's consent erases their photos, face data and history.

## 5. System architecture

```text
┌───────────────────────── Browser (React app) ─────────────────────────┐
│ Camera ─► randomized voice challenge + short frame sequence           │
│            ─► one frame every 1.2 s after liveness passes              │
│ Speech + sounds ◄── speaks only confirmed names                       │
└──────────────┬─────────────────────────────────────▲──────────────────┘
               │ /api/liveness/*, /api/recognize     │ JSON result
┌──────────────▼─────────────────────────────────────┴──────────────────┐
│ Flask server                                                          │
│  MiniFASNet PAD + motion/expression challenge gate                    │
│  YuNet: find faces + 5 landmarks                                      │
│   ├─► SFace: 128-d embedding ─► compare with every registered person  │
│   │     ─► recognised / uncertain / unknown ─► confirm over frames    │
│   └─► MobileFaceNet: estimated expression                             │
│  People · consent · history · analytics · encryption · backups        │
└──────────────┬────────────────────────────────────────────────────────┘
               ▼
     SQLite database + encrypted photos (data/)
```

| Task | Model (ONNX) | Size |
|---|---|---|
| Face detection | YuNet `face_detection_yunet_2023mar` | 227 KB |
| Face recognition | SFace `face_recognition_sface_2021dec` | 36.9 MB |
| Expression | MobileFaceNet `facial_expression_recognition_mobilefacenet_2022july` (trained on RAF-DB) | 4.6 MB |
| Face anti-spoofing | MiniFASNet V2 SE `face_antispoofing_minifasnet_v2se` | 1.82 MB |

The anti-spoof model's upstream report is not an AARVI accuracy result. Replay resistance and false-accept/false-reject rates still need evaluation on consented camera and spoof sequences.

**How a face is decided** (`app/services/match_policy.py`). The face is compared with every registered person. For each person, the score is the better of the cosine similarity to their closest photo and to the average of their photos. Then:

| Condition | Result |
|---|---|
| Best score below 0.40 | Unknown |
| Best score below the threshold (0.51 for 50 people; 0.44 for 10, 0.57 for 200) | Uncertain |
| Best person ahead of the runner-up by less than 0.05 (look-alikes) | Uncertain |
| Face smaller than 48 px | Uncertain |
| Otherwise | Recognised |

**Technology stack**

| Layer | Technology |
|---|---|
| Backend | Python, Flask 3.1, SQLite, Gunicorn |
| Computer vision | OpenCV 5.1 (DNN, `FaceDetectorYN`, `FaceRecognizerSF`), NumPy, Pillow |
| Security | `cryptography` (AES-256-GCM), hashed passcode, signed session cookies |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, Radix UI, TanStack Query, React Router, Zod |
| Browser APIs | Camera (`getUserMedia`), Web Speech, Web Audio |
| Testing | pytest, ruff, Vitest, Testing Library, Playwright, axe |
| Deployment | Docker, GitHub Actions |

More detail: [docs/architecture.md](docs/architecture.md) and [docs/recognition-pipeline.md](docs/recognition-pipeline.md).

## 6. Installation

**Requirements:** Python 3.13 or 3.15, Node.js 20.19+ or 22.12+, a webcam, and Chrome, Edge, Firefox or Safari. 4 GB RAM is enough; no GPU is needed.

```bash
git clone https://github.com/vachan18/aarvi-vision.git
cd aarvi-vision
```

Create a virtual environment and install the dependencies.

Windows (PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python scripts/download_models.py
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/download_models.py
```

`download_models.py` checks the four models in `models/` and downloads any that are missing.

Build the web interface once (and again after changing anything in `frontend/`):

```bash
cd frontend
npm ci
npm run build
cd ..
```

Start AARVI with a passcode of your choice, then open **<http://127.0.0.1:5000>**:

```powershell
# Windows PowerShell
$env:ADMIN_PASSCODE = "choose-a-passcode"
python run.py
```

```bash
# macOS / Linux
ADMIN_PASSCODE=choose-a-passcode python run.py
```

> The browser only allows the camera on `localhost` / `127.0.0.1` or over HTTPS.

## 7. Configuration

Every setting has a safe default. Set them as environment variables or in a `.env` file (copy `.env.example`). The ones you are most likely to need:

| Variable | Default | Purpose |
|---|---|---|
| `ADMIN_PASSCODE` | unset | Passcode for signing in. Without it, a local install is open to anyone who can reach it. |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Where the server listens. |
| `DATA_DIR` | `data/` | Where the database and encrypted photos are stored. Use a separate folder for a demo. |
| `SECRET_KEY` | random at each start | Signs sign-in cookies. Set it so you stay signed in across restarts. |
| `RECOGNITION_COSINE_THRESHOLD` | `0.51` | Minimum similarity to name someone (adjusted automatically to the number of people). |
| `RECOGNITION_MIN_FACE_PX` | `48` | Faces smaller than this are never named. |
| `RECOGNITION_CONFIRM_FRAMES` / `RECOGNITION_CONFIRM_WINDOW` | `2` / `3` | Live mode names a person after 2 of the last 3 frames agree. |
| `RECOGNITION_LOG_DEBOUNCE_SECONDS` | `60` | How long before the same person is logged again in the history. |

The full list of settings and the command-line tools are in [docs/configuration.md](docs/configuration.md).

## 8. Usage

**Register a person**
1. Sign in with the passcode, open **Register**, and type the person's name.
2. Add 1–5 clear photos (upload, or capture with the camera's guided poses). Four photos give the best results.
3. Tick the consent box and save.

**Recognise people**
1. Open **Live Vision** ("Who's here"), start the camera and allow access.
2. Press **Who's here?** (or `Space`) for one scan, or turn on **Keep watching**.
3. AARVI speaks the result:
   - Registered person: *"Recognized Alice."*
   - Stranger: *"Person not recognized."*
   - Unclear face: *"I couldn't confirm who this is. Try again with a clearer view."*
   - Several people: *"Detected 2 people: Recognized Alice, 1 person not recognized."*

**Pages**

| Page | Address |
|---|---|
| Home | `/app/` |
| Live Vision | `/app/live` |
| Register a person | `/app/register` |
| People and profiles | `/app/manage`, `/app/person/<id>` |
| History | `/app/history` |
| Insights (analytics) | `/app/analytics` |
| Settings: display and voice, privacy, system health | `/app/accessibility`, `/app/privacy`, `/app/diagnostics` |

`/` opens the app. The older server-rendered pages are still available (for example `/classic`, `/live`).

## 9. Testing and results

**Automated tests** (12 December 2026, Windows 11, laptop CPU, no GPU)

| Suite | Command | Result |
|---|---|---|
| Backend tests | `python -m pytest -q` | 1358 passed, 0 failed (87.9% code coverage) |
| Backend lint | `ruff check .` | No issues |
| Frontend tests (with accessibility checks) | `cd frontend && npm test` | 164 passed |
| Type check, lint, build | `npm run typecheck && npm run lint && npm run build` | No errors |
| Browser end-to-end (real server, Chrome, simulated camera) | `npx playwright test` | 28 passed |
| Live end-to-end check of the running app | `python scripts/eval/live_api_check.py` | 82 passed, plus 5 after a restart |

**Recognition accuracy on LFW** (13,233 public photos of 5,749 people; 4 photos registered per person)

| People registered | Strangers wrongly named | Wrong registered person named | Registered person missed |
|---|---|---|---|
| 10 | 0.01% | 0.00% | 1.35% |
| 50 | 0.07% | 0.00% | 1.85% |
| 200 | 0.23% | 0.03% | 1.46% |

With the threshold commonly used for SFace (0.363), 13.4% of strangers were named in a 50-person gallery. The calibrated policy brings this down to 0.07%.

**End-to-end test of the running app**

| Test | Result |
|---|---|
| 40 new photos of 5 registered people | 40 named correctly, 0 wrong names |
| 80 people never registered | 0 named |
| Registered + stranger + registered in one picture | Both registered people named, the stranger reported unknown |
| Dim, dark, bright, low contrast, tilted up to 30°, blurred | All named correctly |
| Face far away (smaller than 48 px) | Reported uncertain, not named |
| Live camera | Name confirmed on the 2nd frame; a stranger never confirmed |
| Still-image recognition | No identity without a server-verified live challenge |
| Delete a person / withdraw consent | No longer recognised |
| Restart the server | People, history and recognition kept |

The photo-match figures above measure the identity pipeline only; they do not measure PAD accuracy or replay resistance. The public recognition API now requires a liveness proof, so those offline results do not imply that a still-photo upload can identify anyone.

**Speed:** the earlier identity-only pipeline took about 45–79 ms for a 1280×720 frame on a laptop CPU. End-to-end liveness challenge latency and throughput have not yet been measured.

Method, full numbers and how to reproduce them: [docs/project-report.md](docs/project-report.md) §11 and [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md).

## 10. Project structure

```text
.
├── app/                  # Flask server
│   ├── routes/           # api.py (JSON API), pages.py, frontend.py (serves the React app)
│   ├── services/         # detection, recognition, match policy, tracking, expressions,
│   │                     # people, consent, history, analytics, encryption, backup
│   ├── templates/, static/   # older server-rendered pages
│   └── auth.py, security.py, db.py, config.py
├── frontend/             # React + TypeScript interface (Vite)
│   ├── src/features/     # live-vision, people, activity, settings, home
│   └── e2e/              # Playwright browser tests
├── models/               # detection, recognition, expression, and PAD ONNX models
├── scripts/              # model download, evaluation and benchmark scripts
├── tests/                # pytest suite
├── docs/                 # project report, architecture, testing, security
└── run.py                # entry point
```

The database and photos are stored in `data/`, which is not committed to Git.

## 11. Privacy, security and limitations

**Privacy and security**
- Faces are processed on the AARVI server you run; no third-party recognition service is used.
- A person cannot be registered without consent. Withdrawing consent, or deleting the person, erases their photos, face data and history.
- Photos, face data, history thumbnails and backups are encrypted (AES-256-GCM). Photo metadata such as GPS is removed on upload.
- Sign-in uses a hashed passcode, with lockout after repeated failures. Requests from other websites are refused. Uploads are rate limited and checked.
- AARVI does not catalogue strangers. Unknown faces are only used to suggest registering someone, which still needs consent.
- Expressions are estimates, not facts about how someone feels.

Details: [docs/threat-model.md](docs/threat-model.md) and [SECURITY.md](SECURITY.md).

**Limitations**
- Accuracy was measured on LFW press photos, not on webcam frames. Real-world misses will be higher. Lighting, angle and distance were tested by editing photos, not in real rooms.
- Faces smaller than 48 px (roughly 3 m or more from a 720p webcam) are never named.
- There is no liveness check: a printed photo of a registered person will be recognised.
- Twins and close look-alikes are only protected by a margin rule; LFW has no twins to test it on.
- Expression accuracy on webcam faces has not been measured.
- Voice quality depends on the browser and operating system.
- The server is meant to run as a single process.
- No study with blind or low-vision users has been done yet.

## 12. Deployment

For a college demo, run AARVI locally as described in [Installation](#6-installation). To run it with Docker:

```bash
docker build -t aarvi .
docker run -d -p 5000:5000 --env-file prod.env -v aarvi-data:/app/data --name aarvi aarvi
```

In production mode AARVI refuses to start until `SECRET_KEY`, `ENCRYPTION_KEY`, `ADMIN_PASSCODE` and `API_KEY` are set. Before putting it on a network, work through the [production hardening checklist](docs/threat-model.md#6-production-hardening-checklist). Full instructions are in [docs/deployment.md](docs/deployment.md).

## 13. Future enhancements

1. Test with a consented set of real webcam photos, in real rooms.
2. Liveness detection, to reject printed photos.
3. Spoken guidance for pointing the camera ("move left", "come closer").
4. Announce people arriving and leaving instead of repeating names.
5. Run recognition fully in the browser, so frames never leave the device.
6. A simple phone mode and a wearable version (for example on a Raspberry Pi).
7. A usability study with blind and low-vision users.

## 14. Documentation

| Document | Contents |
|---|---|
| [docs/project-report.md](docs/project-report.md) | Full project report: design, algorithms, database, testing, results, demo checklist |
| [docs/architecture.md](docs/architecture.md) | Components, data flow and API |
| [docs/recognition-pipeline.md](docs/recognition-pipeline.md) | Recognition pipeline and timings |
| [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md) | Test results, accuracy evaluation, how to reproduce |
| [docs/configuration.md](docs/configuration.md) | Every setting and command-line tool |
| [docs/deployment.md](docs/deployment.md) | Docker and server deployment |
| [docs/threat-model.md](docs/threat-model.md) | Security threats and protections |
| [docs/photo-encryption.md](docs/photo-encryption.md) | Encryption keys, backup and rotation |

## 15. License and acknowledgements

AARVI was developed for educational purposes as a college mini-project. No open-source license has been chosen yet, so all rights are reserved by the author.

Third-party components keep their own licenses:

- YuNet, SFace and MobileFaceNet expression models: [OpenCV Zoo](https://github.com/opencv/opencv_zoo), under their Apache 2.0 / BSD-style licenses.
- MiniFASNet V2 SE anti-spoof model: [facenox/face-antispoof-onnx](https://github.com/facenox/face-antispoof-onnx), Apache-2.0; AARVI pins the v1.0.0 release asset by SHA-256.
- MediaPipe Tasks Vision runtime and Face Landmarker model (optional blink detection): Apache 2.0 (see [app/static/vendor/mediapipe/LICENSE](app/static/vendor/mediapipe/LICENSE)).
- Accuracy was measured on Labeled Faces in the Wild (Huang et al., UMass Amherst, 2007), used for local evaluation only and not redistributed.
