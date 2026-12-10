# Testing, Benchmark Evaluation, and Verification Report

This document records the empirical testing, quantitative benchmarks, and evaluation procedures conducted for **Phase 7** of the **AI-Based Person and Facial Expression Recognition** project.

---

## 1. Test Environment Specification

All benchmarks and automated tests were executed locally on the primary development workstation without GPU acceleration or cloud offloading.

| Attribute | Specification |
| :--- | :--- |
| **Operating System** | Windows 11 Enterprise / Pro (Build 10.0.26340) |
| **Processor (CPU)** | Intel64 Family 6 Model 186 (Intel Core CPU, 64-bit architecture) |
| **System Memory (RAM)**| 16 GB |
| **Python Runtime** | Python 3.12.7 (64-bit) |
| **Computer Vision Engine** | OpenCV (`cv2`) version 4.13.0 |
| **Web Framework** | Flask 3.1.3 |
| **Numerical Processing** | NumPy 2.2.6 |
| **Database** | SQLite 3 (embedded, Python standard library) |
| **Test Framework** | Pytest 9.0.3 |

---

## 2. Automated Test Suite Results

The automated test suite covers the complete application across all 7 phases, executing 115 independent tests:

```
============================= test session starts =============================
platform win32 -- Python 3.12.7, pytest-9.0.3, pluggy-1.6.0
rootdir: C:\Users\vacha\Downloads\ai-person-recognition-phase1\ai-person-recognition
configfile: pytest.ini
testpaths: tests
collected 115 items

tests\test_app.py ........................                               [ 20%]
tests\test_database.py ....                                              [ 24%]
tests\test_evaluation_benchmarks.py .....                                [ 28%]
tests\test_expressions.py ...........                                    [ 38%]
tests\test_face_pipeline.py .............                                [ 49%]
tests\test_person_api.py ...................                             [ 66%]
tests\test_phase6_refinements.py ......                                  [ 71%]
tests\test_speech_and_live.py .....                                      [ 75%]
tests\test_validators.py ............................                    [100%]

============================= 115 passed in 5.43s =============================
```

### Breakdown by Test Module:
1. **`test_app.py` (24 tests):** Application factory, security headers (CSP, Permissions-Policy), static asset serving, error handlers, and `/api/health` Phase 7 capabilities.
2. **`test_database.py` (4 tests):** SQLite schema initialization, foreign key enforcement, cascading deletes across images and embeddings, and idempotent reinitialization.
3. **`test_evaluation_benchmarks.py` (5 tests):** Model initialization timings, YuNet & SFace latencies, cosine threshold discrimination, Softmax expression probability calibration, and end-to-end recognition service latency.
4. **`test_expressions.py` (11 tests):** MobileFaceNet FER ONNX initialization, 7 universal expression labels, crop alignment, uncertainty handling (< 0.45 threshold), unusable crop rejection, and structured score outputs.
5. **`test_face_pipeline.py` (13 tests):** YuNet face detection on valid/empty/invalid inputs, SFace embedding properties (shape, L2-norm, finite float32), multi-face composites, and threshold boundary classification.
6. **`test_person_api.py` (19 tests):** Person registration CRUD, validation of names and photos, photo serving with `no-store` headers, search query filtering, and photo replacement cleanup.
7. **`test_phase6_refinements.py` (6 tests):** UI mode badges, processing indicators, multi-face detail breakdown cards, `AbortController` cancellation guards, and `camera.js` hardware isolation invariant.
8. **`test_speech_and_live.py` (5 tests):** Web Speech controls rendering, duplicate announcement suppression policy, repeat button, and cooldown handling.
9. **`test_validators.py` (28 tests):** Person name sanitization, informed consent validation, image file extension validation, corrupt image rejection, and dimension boundaries.

---

### Code coverage

CI measures line and branch coverage of `app/` on every push and pull request ([#111](https://github.com/vachan18/aarvi-vision/issues/111)). Run the same measurement locally:

```bash
python -m pytest -q --cov --cov-report=term --cov-report=json:coverage.json
python scripts/coverage_gate.py report coverage.json
```

Plain `python -m pytest -q` does not measure coverage, so running a subset of tests never trips a threshold.

| Floor | Scope | Set in `.coveragerc` | Enforced by |
|---|---|---|---|
| Overall | All of `app/` | `[report] fail_under` | pytest-cov (`--cov`) |
| Critical | `app/services/` and `app/auth.py` | `[aarvi:critical] fail_under` | `scripts/coverage_gate.py report` |

Both floors are the combined line + branch percentage, the same figure coverage.py prints as `TOTAL`. The test job writes a table with line, branch and combined coverage for both scopes to the run's summary page.

**The floors only go up.** They started at the measured baseline, rounded down (recorded on #111). When a change raises coverage, raise the floor in the same PR. On pull requests, the lint job runs `scripts/coverage_gate.py ratchet`, which fails if either floor is lower than on `main`. Lowering a floor is the repository owner's decision, made consciously on a red check, never a way to get a PR green.

The critical code is currently covered less than the rest of `app/`, so its floor sits below the overall one. Its target is 90%; raise the critical floor as tests for the services and authentication land.

## 3. Empirical Performance Measurements

Measurements were collected using high-resolution timers (`time.perf_counter()`) over multiple iterations on local CPU:

### 3.1 Model Initialization Time
| Model Subsystem | ONNX Weight File | File Size | Initialization Latency |
| :--- | :--- | :--- | :--- |
| **YuNet Face Detector** | `face_detection_yunet_2023mar.onnx` | 338 KB | **4.94 ms** |
| **SFace Recognizer** | `face_recognition_sface_2021dec.onnx` | 37.0 MB | **66.08 ms** |
| **MobileFaceNet FER** | `facial_expression_recognition_mobilefacenet_2022july.onnx` | 4.79 MB | **10.15 ms** |
| **Total Cold Startup** | All 3 Models | 42.1 MB | **81.17 ms** |

### 3.2 Single-Component Inference Latencies (Sample Face Frame)
| Processing Stage | Iterations | Mean Latency | Min Latency | Max Latency | Std Dev |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **YuNet Face Detection** | 30 runs | **13.95 ms** | 12.92 ms | 16.16 ms | 0.76 ms |
| **SFace Alignment & Extraction** | 30 runs | **9.00 ms** | 8.44 ms | 10.31 ms | 0.47 ms |
| **Cosine Similarity Match** | 200 runs | **0.028 ms** | 0.021 ms | 0.054 ms | 0.008 ms |
| **MobileFaceNet FER Inference** | 30 runs | **3.71 ms** | 3.26 ms | 4.57 ms | 0.33 ms |
| **Total Pipeline Sum** | Combined | **26.68 ms** | — | — | — |

*Key finding:* A single-face inference pipeline executes in approximately **26.7 ms** on CPU, equivalent to a theoretical maximum throughput of **~37.5 frames per second (FPS)**. This comfortably operates within the live application's 1200 ms polling cadence with zero CPU saturation.

### 3.3 End-to-End API Response Time
- **`/api/recognize` POST (base64 image decode + detection + recognition + FER + JSON serialization):** **31.26 ms** average per frame.

### 3.4 Resource Consumption (Representative 50-Frame Session)
| Metric | Baseline (Pre-Inference) | Post-Inference (50 frames) | Delta |
| :--- | :--- | :--- | :--- |
| **Process Memory (RSS)** | 54.93 MB | 159.48 MB | +104.55 MB |
| **CPU Utilization** | Idle | ~16.6% | Moderate, efficient load |

---

## 4. Face Recognition Evaluation

Recognition decisions are made by one function, `classify` in `app/services/match_policy.py`. Live recognition and the evaluation harness both call it, so the rates below are those of the code that runs ([#91](https://github.com/vachan18/aarvi-vision/issues/91)).

### 4.1 Decision policy

Every face is scored against **every** enrolled person (`GallerySnapshot.match`): per person, the better of the cosine similarity to their nearest photo and to the mean of their photos. Then:

| Check | Setting | Default | If it fails |
|---|---|---|---|
| Best person's score reaches the threshold | `RECOGNITION_COSINE_THRESHOLD` | **0.51** | uncertain, or unknown below the lower bound |
| Lower edge of the uncertain band | `RECOGNITION_UNCERTAIN_LOWER` | **0.40** | unknown |
| Best person beats the runner-up by the margin (look-alikes, [#95](https://github.com/vachan18/aarvi-vision/issues/95)) | `RECOGNITION_MIN_MARGIN` | **0.05** | uncertain |
| Face's shorter side is at least this many pixels | `RECOGNITION_MIN_FACE_PX` | **0** (off) | uncertain |

An uncertain face's name is never shown or spoken. On live streams a name must also be **confirmed** on 2 of the last 3 frames of the same face, with no other person named in them (`RECOGNITION_CONFIRM_FRAMES` / `RECOGNITION_CONFIRM_WINDOW`, [#92](https://github.com/vachan18/aarvi-vision/issues/92)); only confirmed names are shown, spoken and written to the history.

The previous defaults (0.363 and 0.30) were OpenCV Zoo's SFace threshold, tuned for comparing *two* photos. Matching against a whole gallery gives an unknown face one chance per enrolled person, and two chances (nearest photo and mean) per person, so the same threshold lets far more strangers through, as the measurements show.

### 4.2 Protocol

`scripts/eval/evaluate_recognition.py` (library: `app/services/recognition_eval.py`, tests: `tests/test_recognition_eval.py`):

- **Data.** Labeled Faces in the Wild (LFW): 13,233 photos of 5,749 people, fetched by `scripts/eval/fetch_lfw.py` into `data/eval/` (git-ignored) and checked against a pinned SHA-256. YuNet found a face in all 13,233. An optional local set of consented, webcam-style photos (`data/eval/local/`) is evaluated the same way.
- **Open set.** *G* people are enrolled with *k* photos each (k = 4 is what the register flow asks for; k = 1 is a single-photo enrolment). Their other photos, at most 10 per person, are **genuine** probes. Up to 3,000 photos of people who are *not* enrolled (at most 2 each) are **impostor** probes. Three random enrolments (seeds 0–2) are pooled.
- **Rates.** Only `recognized` counts as naming someone.
  - **FAR**: impostor probes named as anyone.
  - **Misidentification**: genuine probes named as the wrong enrolled person.
  - **FRR**: genuine probes not named as themselves (includes misidentification, uncertain and unknown).
- **Selection rule.** The lowest threshold whose FAR and misidentification are both ≤ 0.1% with k = 4 and a 50-person gallery (a household and its regular visitors, with room to spare). FRR is the price, checked for the other gallery sizes. A lower uncertain bound is chosen so that few strangers are reported as "uncertain". The margin and face-size gates are adopted only if they do not cost FRR or if the harness shows a benefit.

### 4.3 Results (2026-12-09, model `sface-2021dec-0ba9fbfa01b5270c`)

| Photos per person (k) | Gallery | Genuine / impostor probes | Old defaults (0.363, no margin): FAR / misid / FRR | **New defaults**: FAR / misid / FRR |
|---|---|---|---|---|
| 4 | 10 | 148 / 9,000 | 3.00% / 0.00% / 0.00% | **0.01% / 0.00% / 1.35%** |
| 4 | 50 | 704 / 9,000 | 13.43% / 0.14% / 1.14% | **0.07% / 0.00% / 1.85%** |
| 4 | 200 | 2,873 / 9,000 | 43.51% / 0.31% / 0.77% | **0.23% / 0.03% / 1.46%** |
| 1 | 10 | 81 / 9,000 | 0.93% / 0.00% / 1.23% | **0.00% / 0.00% / 6.17%** |
| 1 | 50 | 409 / 9,000 | 4.76% / 0.00% / 5.13% | **0.01% / 0.00% / 12.71%** |
| 1 | 200 | 1,703 / 9,000 | 15.94% / 0.70% / 3.05% | **0.11% / 0.06% / 10.86%** |

Lowest threshold meeting FAR and misidentification ≤ 0.1%, k = 4: **0.44** (10 people), **0.51** (50), **0.57** (200). Equal error rates (k = 4): 0.01%, 1.44% and 1.13%.

What this means:

- With the old threshold, **13% of strangers were named as someone** in a 50-person gallery, and 43% in a 200-person one. The new threshold brings this to 0.07% and 0.23%.
- **Enrol 4 photos.** With a single photo, about 1 in 8 genuine sightings is not named. The register flow's four poses keep that under 2%.
- **Large galleries need a higher threshold.** Above about 100 people, set `RECOGNITION_COSINE_THRESHOLD` to 0.57.
- **Uncertain band.** With 50 people (k = 4), a lower bound of 0.30 reported 66% of strangers as "uncertain"; 0.40 reports 3.8%, while 0.7% of genuine probes fall in the band.
- **Margin.** LFW contains no look-alikes, so the 0.05 margin made no measurable difference to FAR or FRR here. It is kept, at no measured cost, for twins and siblings, which a family gallery is likely to contain.
- **Face-size gate.** LFW faces are all large (about 100 px), so the gate could not be evaluated and stays off.

Pair statistics: same-person cosine median 0.668 (1st percentile 0.143), different-people median 0.085 (99.9th percentile 0.357). The tracker joins two frames' faces only above 0.35 (`RECOGNITION_TRACK_COSINE`), about the 99.9th percentile for different people.

### 4.4 Multi-frame confirmation

`simulate_tracks` builds tracks of *M* frames drawn from one person's probes and votes them with the production `vote`. Impostors have one or two photos, so their tracks repeat the same frame: the pessimistic case, because a repeated error is not voted away. Per track, new defaults:

| k | Gallery | 1 of 1 (no voting): FAR / FRR | **2 of 3**: FAR / FRR | 2 of 2: FAR / FRR |
|---|---|---|---|---|
| 4 | 10 | 0.03% / 0.73% | **0.03% / 0.27%** | 0.01% / 1.54% |
| 4 | 50 | 0.04% / 1.67% | **0.04% / 1.34%** | 0.02% / 2.75% |
| 4 | 200 | 0.24% / 1.17% | **0.24% / 0.86%** | 0.20% / 2.11% |

2 of 3 is the default: it never raises FAR and it lowers FRR, because one bad frame no longer loses the name. Its main value is against the *random* single-frame errors of a live camera (motion blur, a turned head), which independent photo draws understate. Confirmed names cost one extra frame (about 1.2 s) before the first announcement.

### 4.5 Reproduce

```sh
python scripts/eval/fetch_lfw.py
python scripts/eval/evaluate_recognition.py --lfw data/eval/lfw [--local data/eval/local]
```

The report (`report.md`, `report.json`) is written to `data/eval/reports/<UTC time>/`. Never commit anything under `data/`.

---

## 5. Facial Expression Evaluation

### 5.1 Model Specifications
- **Architecture:** MobileFaceNet (Progressive Teacher framework, Jiang et al., 2021).
- **Training Baseline:** Trained on RAF-DB (Real-world Affective Faces Database) with an 88.27% benchmark accuracy on static images.
- **Classes:** the model outputs 7 categories (`angry`, `disgust`, `fearful`, `happy`, `neutral`, `sad`, `surprised`). AARVI reports 6: `disgust` is never reported ([#70](https://github.com/vachan18/aarvi-vision/issues/70)). It is rare in everyday scenes, easily confused with anger in poor light, and an unkind thing to announce about someone by mistake. A face whose top class is disgust gets the best remaining class with its own, unboosted probability, so it is usually reported as uncertain.

### 5.2 Confidence Calibration & Uncertainty Handling
- Logits are passed through a numerical Softmax function ($P(c) = \frac{e^{z_c}}{\sum_k e^{z_k}}$).
- The reported probabilities are the 7-class ones without `disgust`, not renormalised, so they sum to at most 1.
- Any prediction whose top class confidence is $< 0.45$ is categorized as `"uncertain"`.
- Any face crop smaller than $24 \times 24$ pixels is flagged as `"unusable"` without classification.
- On live streams only an expression that is the majority of the last 3 frames of a face (`expression.stable_label`) is spoken, so a flickering estimate stays silent.

### 5.3 Accuracy on webcam faces: not measured yet

There is no labelled, consented set of webcam faces yet, so the RAF-DB figure above has not been confirmed for AARVI's conditions, and `FER_CONFIDENCE_THRESHOLD` (0.45) and `FER_MIN_FACE_SIZE` (24) have not been retuned. `scripts/eval/evaluate_expressions.py` measures per-class recall, the confusion matrix and, for several confidence thresholds, how often an expression would be spoken and how often it would be right, from `data/eval/local_expr/<label>/*.jpg`. Run it once such a set exists and record the results here.

---

## 6. Manual Accessibility Audit

| Test Case | Description | Method | Result |
| :--- | :--- | :--- | :--- |
| **A11Y-01** | Full keyboard tab navigation across all buttons, inputs, and links | Manual Tab / Shift+Tab traversal | **Passed:** Clear 3px focus ring visible on every interactive element. |
| **A11Y-02** | Screen-reader live status updates | `aria-live="polite"` on `#recognition-announcement` and `#faces-detail-container` | **Passed:** Non-intrusive announcements rendered without interrupting ongoing speech. |
| **A11Y-03** | Color contrast ratio | WCAG AA / AAA evaluation on background vs text | **Passed:** Dark slate on off-white body satisfies $\ge 4.5:1$ contrast ratio. |
| **A11Y-04** | Camera permission denial handling | Simulate `NotAllowedError` | **Passed:** Clear banner displays instruction to enable camera in browser settings. |
| **A11Y-05** | Fallback without webcam | Use "Test photo upload" | **Passed:** File upload allows complete offline evaluation without physical webcam. |
| **A11Y-06** | Audio speech controls | Mute, repeat, rate selection (0.8x - 1.2x), and cooldown | **Passed:** Instant muting stops speech synthesis; repeat re-announces previous message. |

---

## 7. Known Limitations and Pending Evaluations

1. **Benchmark data is not webcam data.** Recognition was calibrated on LFW (§4): press photos of public figures, mostly frontal, well lit and large. Webcam frames are smaller, blurrier and at harder angles, so real FRR will be higher than measured. Collect a local consented set (`data/eval/local/`) and re-run the harness before trusting the numbers for a deployment. LFW is a research dataset (Huang et al., *Labeled Faces in the Wild*, UMass Amherst, 2007); it is downloaded for local evaluation only and never redistributed.
2. **Dynamic Lighting & Extreme Angles:** Faces turned beyond 45 degrees or in extreme low light (< 20 lux) may drop detection confidence below the YuNet threshold (0.6), which is reported honestly as "No faces detected" rather than misclassifying.
3. **Look-alikes and small faces untested.** LFW has neither twins nor small faces, so the look-alike margin and the face-size gate (§4.1) could not be measured.
4. **Expression accuracy unmeasured** on webcam faces (§5.3).
