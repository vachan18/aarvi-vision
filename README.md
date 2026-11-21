# AI Person and Facial Expression Recognition

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-blue.svg?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/Flask-3.1.3-black.svg?logo=flask&logoColor=white" alt="Flask 3.1.3" />
  <img src="https://img.shields.io/badge/OpenCV-4.13.0-red.svg?logo=opencv&logoColor=white" alt="OpenCV" />
  <img src="https://img.shields.io/badge/Tests-195%20Passed-brightgreen.svg?logo=pytest&logoColor=white" alt="195 Passed Tests" />
  <img src="https://img.shields.io/badge/Accessibility-WCAG%20AA%20%2F%20AAA-blueviolet.svg" alt="WCAG AA/AAA" />
  <img src="https://img.shields.io/badge/Deployment-vachaisoftware.indevs.in-success.svg" alt="Live Deployment" />
</p>

An intelligent, accessible assistive web application designed to help blind and visually impaired individuals recognize familiar people, identify unfamiliar individuals, and perceive visible facial cues in real time through spoken audio feedback.

Everything runs **100% locally on your computer** using lightweight deep learning models on CPU. No camera frames, facial embeddings, or voice outputs are ever transmitted to external cloud services or third-party APIs.

**Current status: Phase 7 (Final Testing, Evaluation, Accessible Design System & Complete Project Documentation).**  
Academic project developed in accordance with the specifications in `MINI PROJECT HCB.pdf`.

---

## 1. Problem Statement & Objectives

### Problem Statement
Visual impairment creates significant barriers in recognizing acquaintances, identifying unknown persons, and interpreting non-verbal facial expressions during everyday social interactions. While commercial cloud solutions exist, they frequently suffer from network latency, ongoing subscription costs, and severe biometric privacy risks.

### Project Objectives
1. **Real-time Face Detection:** Locate human faces in camera frames using a lightweight, locally executed deep learning model (YuNet).
2. **Identity Recognition:** Compare detected facial representations against registered identities using cosine similarity (SFace).
3. **Unknown-Person Handling:** Accurately flag and announce un-registered individuals when matching is below confidence thresholds.
4. **Facial Expression Estimation:** Classify visible facial expressions into 7 universal categories using an independent classifier (MobileFaceNet).
5. **Eye-Blink Detection:** Optionally count closed-to-open eye events from the live camera using a locally bundled browser model. Blink counts stay in memory and are not saved.
6. **Spoken Audio Feedback:** Convert recognition and expression results into natural spoken announcements via browser speech synthesis.
7. **Accessible Profile Management:** Provide accessible web interfaces to register consented individuals, upload/validate photos, and manage profiles.
8. **Accessibility & Visual Design System:** Full keyboard accessibility (visible 3px focus rings), Dark and Light theme toggle, WCAG AA/AAA contrast compliance, polite screen-reader announcements, and graceful hardware error handling.
9. **Rigorous Local Evaluation:** Quantitatively evaluate latency, matching thresholds, memory/CPU footprint, and reliability on CPU.

---

## 2. System Architecture & Model Pipeline

The application combines three pre-trained, open-source computer vision models in ONNX format via OpenCV:

```
[Camera WebRTC Stream]
         │
         ▼ (1200ms cadence)
[YuNet Face Detector] ──────► Bounding box + 5 Facial Landmarks
         │                               │
         ├───────────────────────────────┤
         ▼                               ▼
[SFace Feature Extractor]      [MobileFaceNet Expression Classifier]
  • 128-d L2-normalized vector    • 5-point Affine Warping to 112x112
  • Cosine Match vs SQLite        • Softmax Probabilities (7 Classes)
  • Threshold: ≥ 0.363 Match      • Confidence Threshold: ≥ 0.45
         │                               │
         └───────────────┬───────────────┘
                         ▼
        [Structured Recognition Result]
                         │
                         ▼
        [Web Speech Synthesis Engine]
  "Recognized Alice. Estimated visible expression: smiling."
```

Optional eye-blink detection runs alongside this pipeline in a same-origin browser
worker using a locally bundled MediaPipe model. Its opt-in state and session count
are separate from recognition history; see [eye-blink detection](docs/eye-blink-detection.md).

### Models Used
1. **Face Detection (YuNet):**
   - File: `models/face_detection_yunet_2023mar.onnx` (338 KB)
   - Source: OpenCV Zoo (`cv2.FaceDetectorYN`)
   - Latency: **~14.0 ms** on CPU
2. **Face Feature Extraction & Recognition (SFace):**
   - File: `models/face_recognition_sface_2021dec.onnx` (37.0 MB)
   - Source: OpenCV Zoo (`cv2.FaceRecognizerSF`)
   - Output: 128-dimensional L2-normalized float32 embedding
   - Latency: **~9.0 ms** on CPU
   - Cosine threshold: $\ge 0.363$ = Recognized, $0.300 \dots 0.363$ = Uncertain, $< 0.300$ = Unknown
3. **Facial Expression Classification (MobileFaceNet):**
   - File: `models/facial_expression_recognition_mobilefacenet_2022july.onnx` (4.79 MB)
   - Source: OpenCV Zoo Progressive Teacher (Jiang et al., 2021; trained on RAF-DB)
   - Classes: `angry`, `disgust`, `fearful`, `happy`, `neutral`, `sad`, `surprised`
   - Latency: **~3.7 ms** on CPU
   - Minimum face crop: 24 px; Uncertainty threshold: $< 0.45$ top confidence

---

## 3. Technology Stack

- **Backend:** Python 3.12, Flask 3.1.3, SQLite 3
- **Computer Vision & ML:** OpenCV 4.13.0 (`cv2.FaceDetectorYN`, `cv2.FaceRecognizerSF`, `cv2.dnn`), NumPy 2.2.6, Pillow 11.1.0
- **Frontend Architecture:** 
  - Vanilla HTML5 semantic structure with a strict Content Security Policy, same-origin workers, and narrowly scoped WebAssembly support.
  - Optional on-device eye-blink detection with the locally bundled MediaPipe Tasks Vision Web runtime and Face Landmarker model.
  - Accessible CSS3 design system with full Dark/Light theme custom property tokens.
  - Client-side theme manager with `localStorage` persistence, OS `prefers-color-scheme` auto-detection, and cross-tab synchronization.
  - Smooth page transition animations with CSS View Transitions API (`@view-transition`), enter/exit CSS keyframes, top viewport navigation progress bar, and comprehensive `prefers-reduced-motion` accessibility support.
  - Dedicated Recognition History & Activity Log (`/history`) with debounced local audit tracking, face thumbnail generation, date/identity filters, telemetry summary, and CSV export.
  - Multi-Photo Registration Wizard (`/register`) supporting 1 to 5 guided poses (frontal, slight left, slight right, smile), live webcam snapshot studio, drag-and-drop batch assignment, and multi-embedding centroid & nearest-exemplar similarity matching.
  - Live face count telemetry HUD with recognized vs. unknown breakdown and dynamic entry voice announcements ([C3] #28).
  - Secure SQLite and face photo backup export and restore with SHA-256 verification and zip-slip protection ([C4] #29).
  - Accessible global keyboard shortcuts (`Space`, `C`, `M`, `R`, `?`, `Esc`) with ARIA live announcements ([C5] #30).
  - Live webcam device selector dropdown with in-memory switching without page reloads ([C6] #31).
  - SVG radial confidence gauge meter with 36.3% threshold cutoff indicator and color-coded certainty bands ([C7] #32).
  - Individual profile dossier page (`/person/<id>`) with multi-pose gallery, per-photo deletion, and activity timeline ([C8] #33).
  - Single-click annotated snapshot capture and debounced auto-save on high confidence matches ([C9] #34).
  - System diagnostics and model telemetry dashboard (`/diagnostics`) with embedding recomputation ([C10] #35).
  - Progressive Web App (PWA) with service worker offline fallback and installation banner ([C11] #36).
  - Interactive onboarding tutorial walkthrough with persistent completion status ([C12] #37).
  - Batch identity registration via folder and ZIP archive upload with automated face extraction ([C13] #38).
  - Recurrent unknown face grouping with clustering and one-click enrollment recommendation banner ([C14] #39).
  - Procedural Web Audio API chimes and discrete sound effects for face match and unknown visitor detection ([C15] #40).
- **Audio Feedback:** Web Speech Synthesis API and Web Audio API synthesizer
- **Automated Testing:** Pytest 9.0.3 (**171 automated tests** covering security, computer vision, database, backup/restore, batch enrollment, unknown clustering, diagnostics, PWA, accessibility, and audio feedback)

---

## 4. Hardware and System Requirements

| Component | Minimum Specification | Recommended Specification |
| :--- | :--- | :--- |
| **Processor** | Intel Core i3 / AMD Ryzen 3 or equivalent | Intel Core i5 / i7 / Ryzen 5 or equivalent |
| **RAM** | 4 GB | 8 GB or 16 GB |
| **Storage** | 500 MB free disk space | 2 GB free disk space |
| **Camera** | Built-in or USB webcam | 720p or 1080p webcam |
| **Audio** | Internal speaker or headphones | Internal speaker or headphones |
| **Operating System** | Windows 10/11, macOS, or Linux | Windows 11 / Ubuntu 22.04+ |

---

## 5. Installation and Setup Guide

### 1. Clone the Repository
```powershell
git clone https://github.com/vachan18/ai-person-recognition.git
cd ai-person-recognition
```

### 2. Set Up Python Virtual Environment
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell restricts execution scripts, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first).*

### 3. Install Dependencies
```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

### 4. Verify Model Weights
Model weights are stored locally in `models/` (and excluded from Git by `.gitignore`):
- `models/face_detection_yunet_2023mar.onnx`
- `models/face_recognition_sface_2021dec.onnx`
- `models/facial_expression_recognition_mobilefacenet_2022july.onnx`

If weights are missing, download them from the official OpenCV Zoo repository:
- [YuNet 2023mar](https://github.com/opencv/opencv_zoo/tree/master/models/face_detection_yunet)
- [SFace 2021dec](https://github.com/opencv/opencv_zoo/tree/master/models/face_recognition_sface)
- [MobileFaceNet FER 2022july](https://github.com/opencv/opencv_zoo/tree/master/models/facial_expression_recognition)

---

## 6. Running the Application

Start the local Flask development server:
```powershell
python run.py
```

- **Dashboard:** Open [http://127.0.0.1:5000](http://127.0.0.1:5000)
- **Register Person:** [http://127.0.0.1:5000/register](http://127.0.0.1:5000/register)
- **Manage People:** [http://127.0.0.1:5000/manage](http://127.0.0.1:5000/manage)
- **System Health:** [http://127.0.0.1:5000/api/health](http://127.0.0.1:5000/api/health)

> **Important:** Always access via `http://127.0.0.1:5000` or `http://localhost:5000`. Browsers block webcam access on unencrypted non-localhost IP addresses.

---

## 7. How to Use the System

### 1. Dark/Light Theme Switching
- Click the **Theme Toggle** button in the top navigation bar at any time to switch between Dark mode (Midnight-Navy & Slate) and Light mode (Crisp Slate & Porcelain).
- Your preference is automatically stored in `localStorage` and respects system-level OS preferences (`prefers-color-scheme`).

### 2. Register a Person
1. Navigate to **Register Person** (`/register`).
2. Enter the person's name (e.g., "Alice").
3. Upload a clear, front-facing reference photo (JPEG, PNG, or WebP).
4. Review and check the **Informed Biometric Consent** checkbox.
5. Select **Save Person**. The system computes and stores the 128-dimensional embedding in the local SQLite database.

### 3. Live Face Recognition & Spoken Feedback
1. On the **Dashboard** (`/`), select **Start Camera**.
2. Allow camera permissions when prompted by your browser.
3. Click **Recognize Face** for single-frame recognition, or toggle **Continuous mode (1.2s)** for live automated announcements.
4. Spoken audio feedback will announce:
   - Recognized person: *"Recognized Alice. Estimated visible expression: smiling."*
   - Unknown person: *"An unrecognized person is in front of you. Estimated visible expression: neutral."*
   - Uncertain match: *"Person not identified with confidence. Please try again."*
   - Multi-face scenes: *"Detected 2 people: Recognized Alice, 1 unrecognized person."*
5. Use the **Voice Controls** to mute, change speech speed (0.8x to 1.2x), adjust repeat cooldown (4s, 6s, 10s), or manually replay the announcement.

### 4. Testing Without a Physical Webcam
If no webcam is attached or camera access is blocked in your environment, use the **"Test photo upload"** button on the dashboard. Select any photo with faces to test the full pipeline offline.

---

## 8. Reproducible Final Demonstration Sequence

Follow this 10-step sequence for a complete college or project demonstration:
1. **Start Application:** Execute `python run.py` and open `http://127.0.0.1:5000/api/health` to confirm Phase 7 status.
2. **Open Dashboard:** Navigate to `http://127.0.0.1:5000`.
3. **Toggle Theme:** Select the sun/moon icon in the navigation header to show instant, flash-free transition between Dark and Light mode.
4. **Register Consenting Participant:** Go to `/register`, enter name "Test Participant", upload a clear reference photo, check the consent box, and submit.
5. **Verify Database Record:** Go to `/manage` to confirm the profile is listed, its thumbnail is visible, and the embedding count is updated.
6. **Start Camera Preview:** Return to the Dashboard and select "Start camera".
7. **Demonstrate Registered Recognition:** Stand in front of the camera (or upload the participant photo). Select "Recognize Face". The system displays a green badge and speaks: *"Recognized Test Participant."*
8. **Demonstrate Expression Analysis:** Smile or show an expression; confirm the audio announcements updates: *"Estimated visible expression: smiling."*
9. **Demonstrate Unknown Person:** Have an unregistered person face the camera. The system draws a red bounding box and announces: *"An unrecognized person is in front of you."*
10. **Demonstrate Voice Controls & Duplicate Suppression:** Enable continuous mode (1.2s). Show that identical frames are suppressed during the cooldown window. Click **Mute voice** to immediately cancel audio; click **Repeat announcement** to replay.

---

## 9. Automated Testing and Benchmarks

Run the full automated test suite:
```powershell
pytest -v
```

**Results:** **131 passed tests in ~5.6s** (100% pass rate).

### Measured Latency & Footprint on Local CPU:
- **YuNet Face Detection:** 13.95 ms
- **SFace Embedding Extraction:** 9.00 ms
- **MobileFaceNet Expression Analysis:** 3.71 ms
- **Cosine Gallery Matching:** 0.028 ms
- **Total Pipeline Inference:** **26.68 ms (~37.5 FPS potential on CPU)**
- **Process Memory Footprint:** 159.48 MB RSS post-inference
- **Process CPU Load:** ~16.6% during active recognition

### Accessibility Contrast Audit (WCAG 2.1 AA / AAA):
- **Light Theme Primary Text on White:** `15.9:1` (Exceeds WCAG AAA `7.0:1`)
- **Light Theme Secondary Text on White:** `9.6:1` (Exceeds WCAG AAA `7.0:1`)
- **Light Theme Semantic Status Inks:** `7.3:1` to `8.1:1` (Exceeds WCAG AAA `7.0:1`)
- **Dark Theme Primary Text on Surface:** `15.2:1` (Exceeds WCAG AAA `7.0:1`)
- **Keyboard Navigation:** High-visibility `3px` solid focus rings with offset (`outline-offset: 2px`)

---

## 10. Privacy, Ethics, and Security Architecture

- **100% Local Execution:** No video frames, face embeddings, or speech synthesis are sent outside the local machine.
- **Biometric Data Protection:** Reference photos are stored outside the public web root (`data/faces/`) and served only via protected endpoints with `Cache-Control: private, no-store`.
- **Informed Consent Enforcement:** The database enforces consent logging; profiles cannot be created without explicit consent affirmation.
- **Cascade Deletion:** Deleting a person profile deletes all associated database rows, binary embeddings, and disk photo files.
- **Probabilistic Assistance Guardrail:** The system explicitly frames expression predictions as probabilistic visual cues, not definitive psychological or emotional truth.
- **Non-Surveillance Designation:** The system does not attempt to catalog, identify, or track un-registered individuals.
- **Optional Admin Passcode:** Set `ADMIN_PASSCODE` to require it for every action that changes data or bulk-exports it: editing or deleting people, backup export and import, clearing or exporting history, presence CSV exports, benchmarks and maintenance actions. The browser asks for the passcode when it is needed. Login, logout and live recognition stay open. Leave it unset for open local use. A route-inventory test stops new endpoints from skipping the check. Full list and rules: [docs/admin-access-policy.md](docs/admin-access-policy.md).

---

## 11. Cloud Deployment & Custom Domain Setup

### Live Production Domain
- **Configured Custom Domain:** [https://vachaisoftware.indevs.in](https://vachaisoftware.indevs.in)

### Option A: 1-Click Deployment on Render
1. Push this repository to GitHub.
2. Sign in to [Render](https://render.com) and click **New +** -> **Blueprint** (or **Web Service**).
3. Connect `https://github.com/vachan18/ai-person-recognition`.
4. Render will automatically detect `render.yaml` or you can configure:
   - **Environment:** Python
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn --bind 0.0.0.0:$PORT run:app`
5. Once deployed, note your service URL (e.g., `ai-person-recognition.onrender.com`).

### Option B: Docker Container Deployment
Run the pre-configured production Docker container:
```bash
docker build -t ai-person-recognition .
docker run -d -p 5000:5000 --name ai-recognition ai-person-recognition
```

### Linking the Custom Domain (`vachaisoftware.indevs.in`)
To connect your `vachaisoftware.indevs.in` domain:
1. Open your DNS management portal for `indevs.in` (e.g. Stackryze / Cloudflare).
2. Add a **CNAME** DNS record:
   - **Type:** `CNAME`
   - **Name / Host:** `vachaisoftware`
   - **Target / Value:** `<your-render-or-cloud-app-url>` (e.g. `ai-person-recognition.onrender.com`)
   - **Proxy status:** DNS Only (or Proxied if using Cloudflare SSL)
3. In your Render / hosting dashboard:
   - Navigate to **Settings** -> **Custom Domains**.
   - Add `vachaisoftware.indevs.in`.
   - Verify DNS and SSL certificate auto-generation.

---

## 12. Phase 8: Backend & Architecture Improvements (Category D)

Implemented under Parent Epic [#41](https://github.com/vachan18/ai-person-recognition/issues/41):

- **[D1] WebSocket Real-Time Video Streaming Pipeline (#42):** Dedicated bidirectional WebSocket server (`ws://<host>:5001`) accepting raw binary or JSON frames with immediate inference push, plus automatic client fallback to HTTP POST polling.
- **[D2] Server-Sent Events (SSE) for System Status Updates (#43):** Real-time server push over `/api/events` with automatic reconnect backoff, heartbeats, and live event broadcasting (`person_created`, `database_updated`, `system_status`, `alert`).
- **[D3] API Rate Limiting & DoS Protection (#44):** In-memory sliding-window rate limiter on `/api/recognize` and `/api/persons` returning standard `429 Too Many Requests` with `Retry-After` headers and client exponential backoff.
- **[D4] Backend Request Queuing & Backpressure Throttling (#45):** Bounded worker queue with latest-frame priority (conflation) that drops stale unstarted frames under load and exports telemetry metrics to `/api/diagnostics`.
- **[D5] Automated Database Migration System (#46):** Self-healing versioned migration runner tracking applied migrations in `schema_version`, auto-executing on startup with an inspection API (`/api/database/migrations`).
- **[D6] Model Embedding Versioning & Automatic Re-indexing (#47):** Cryptographic SHA-256 model signature tracking in `face_embeddings`, startup mismatch detection, UI re-indexing alerts, and one-click vector regeneration (`/api/diagnostics/reindex-embeddings`).
- **[D7] Optional API Key Authentication for Remote Deployments (#48):** Configurable `API_KEY` supporting `X-API-Key` and `Authorization: Bearer` headers, verification endpoint (`/api/auth/verify`), and zero-config open mode for local use.
- **[D8] Configurable Cross-Origin Resource Sharing (CORS) (#49):** Flask-CORS integration supporting `ALLOWED_ORIGINS` environment configuration and preflight `OPTIONS` caching headers (`Access-Control-Max-Age`).
- **[D9] Structured JSON Logging & Observability (#50):** Structured single-line JSON log formatting (`JSONLogFormatter`) with `X-Correlation-ID` request tracing, duration telemetry, and automatic redaction of biometric embeddings and image data URLs.
- **[D10] Automated Performance Benchmarking Endpoint (#51):** Real-time inference profiler (`/api/benchmark`) profiling detection, alignment, embedding, and expression classification across iterations, calculating FPS, and recommending hardware acceleration (CUDA, OpenVINO, OpenCL).

---

## 13. Documentation Index

- [docs/mixpanel-modern.md](docs/mixpanel-modern.md): Current Mixpanel Modern visual tokens, typography, spacing, shapes, and component specifications.
- [docs/design.md](docs/design.md): Project-specific accessibility, assistive interaction, and AI feedback design standards.
- [docs/architecture.md](docs/architecture.md): Complete system architecture, component breakdown, data flow, API endpoints, and Mermaid diagrams.
- [docs/admin-access-policy.md](docs/admin-access-policy.md): Which endpoints the admin passcode protects, rate limits, and how to add new endpoints safely.
- [docs/testing-and-evaluation.md](docs/testing-and-evaluation.md): Quantitative benchmark data, test environment, threshold analysis, and accessibility audit.
- [docs/project-report-outline.md](docs/project-report-outline.md): Comprehensive academic project report outline structured according to `MINI PROJECT HCB.pdf`.

---

## 14. License & Academic Attribution

This project is developed for educational and academic research purposes as part of the College Mini-Project curriculum.
- Models: SFace, YuNet, and MobileFaceNet are provided by OpenCV Zoo under Apache 2.0 / BSD licensing.
