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

The per-stage costs, throughput, memory and ranked bottlenecks of the recognition pipeline are in [recognition-pipeline.md](recognition-pipeline.md) §2–§4 ([#221](https://github.com/vachan18/aarvi-vision/issues/221)). Reproduce them with `python scripts/eval/benchmark_pipeline.py`.

The numbers below come from that document. They were measured on 2026-12-11 with OpenCV 5.1.0 and Python 3.13.12, not the older versions listed in §1. Times are p50 over two runs, for a 1280×720 frame with one face:

| Stage | p50 latency |
|---|---|
| YuNet detection at full resolution | 32–56 ms; 10–19 ms with the input capped at 640 px |
| SFace align + embed | 12–28 ms |
| Expression net | 7–13 ms |
| Base64 + JPEG decode | 5–7 ms |
| Gallery match | < 1 ms, even at 10 000 exemplars |
| Full `recognize_faces` call | 45–79 ms |

Throughput is about 15–20 frames/s per process, and more threads do not raise it. Resident memory is 113 MiB after the models load.

These replace the single-sample figures that were here before, which were measured with OpenCV 4.13 (about 27 ms per face). No script recorded how they were produced, and the YuNet file size listed with them was wrong: it was given as 338 KB, but the file is 227 KiB.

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
  - **FRR**: genuine probes not named as themselves (includes misidentification, uncertain, unknown and failures to acquire).
  - **FTA** (Failure-to-Acquire, [#222](https://github.com/vachan18/aarvi-vision/issues/222)): probes where YuNet found no face or SFace gave no embedding. They are reported separately for genuine and impostor probes. A genuine one is also a false rejection; an impostor one is never a false acceptance. Photos with no face are never enrolled.
- **Confidence intervals.** Every FAR, misidentification, FRR and FTA in the #222 report carries a 95% percentile interval from a seeded bootstrap (1,000 replicates). The bootstrap resamples **identities**, not photos, because one person's photos are not independent. When no error was seen the interval is [0, 0], and the report also gives the rule-of-three bound (3/n), the approximate 95% upper limit for an event never observed.
- **Gallery scaling.** Galleries of 10, 50, 200 and 400 people (LFW has 423 people with at least 5 photos, enough for k = 4 at 400), reported as FAR and FRR against gallery size.
- **Look-alikes.** LFW has no twins, so the proxy is the people in the closest 2% of enrolled centroid pairs. Their genuine probes are scored against the full gallery, and `min_margin` is swept over 0, 0.02, 0.03, 0.05, 0.08 and 0.10 with everything else held.
- **Yaw bins.** Real LFW probes are grouped by head yaw *estimated* from the 5 YuNet landmarks: the nose tip's offset from the eye midpoint along the eye line, as a fraction of half the eye distance, taken as sin(yaw). It is an estimate, not ground truth.
- **SYNTHETIC condition slices.** One enrolment (k = 4, 50 people, seed 0) is kept clean, and its probes are perturbed one condition at a time, then detected and embedded again (`app/services/eval_conditions.py`). Each perturbation is deterministic for a given seed, condition and image. Results are labelled SYNTHETIC and reported apart from real data: they model webcam conditions, they do not measure them.

  | Family | Conditions |
  |---|---|
  | Lighting | gamma 0.5 and 2.0; contrast scaled to 40% |
  | Blur | Gaussian, sigma 2 px; motion, 9 px in a random direction |
  | Distance / low resolution | face downscaled to 96, 48 and 24 px, then back up |
  | Rotation | in-plane 15° and 30°, random direction |
  | Occlusion | dark band across the eyes (glasses); box below the nose (mask, hand) |
  | Noise | JPEG quality 30 |
- **No demographic results.** LFW has no demographic labels, so no result is reported by age, sex or skin tone. The local set records an age band only, self-reported (§7.1).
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
- **Large galleries use an adaptive threshold.** With `RECOGNITION_ADAPTIVE_THRESHOLD=true` (the default, [#223](https://github.com/vachan18/aarvi-vision/issues/223)), `match_policy.threshold_for_gallery` interpolates in `log10(gallery_size)` across the measured anchors (**0.44** at 10, **0.51** at 50, **0.57** at 200) whenever `RECOGNITION_COSINE_THRESHOLD` is left at its `0.51` default. Setting `RECOGNITION_COSINE_THRESHOLD` to another value or `RECOGNITION_ADAPTIVE_THRESHOLD=false` pins a fixed threshold.
- **Uncertain band.** With 50 people (k = 4), a lower bound of 0.30 reported 66% of strangers as "uncertain"; 0.40 reports 3.8%, while 0.7% of genuine probes fall in the band.
- **Margin.** LFW contains no look-alikes, so the 0.05 margin made no measurable difference to FAR or FRR here. It is kept, at no measured cost, for twins and siblings, which a family gallery is likely to contain.
- **Face-quality gate.** `RECOGNITION_MIN_FACE_PX` defaults to **48** px (shorter side of the face box) and `RECOGNITION_MIN_SHARPNESS` (Laplacian variance of the face crop, default `0.0` / off unless configured) allows rejecting blurry frames as `uncertain` ([#223](https://github.com/vachan18/aarvi-vision/issues/223)).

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

The first run after #222 extracts LFW once more, now storing the face box and landmarks, which takes about 15 minutes on a laptop CPU. The SYNTHETIC slices re-detect about 3,700 probes per condition, and each condition is cached under `data/eval/cache/slices/`, so later runs take minutes. `--no-slices` skips them, `--conditions jpeg_q30,rot_15` picks some, and `--slice-gallery` / `--slice-k` / `--slice-seed` choose the enrolment they perturb.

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
3. **Look-alikes and small faces only approximated.** LFW has neither twins nor small faces. The #222 report approximates them with the closest-centroid-pair slice and the SYNTHETIC distance slices (§4.6); real twins and real distant faces still need the local set.
4. **Expression accuracy unmeasured** on webcam faces (§5.3).

### 7.1 Local consented set: capture and consent protocol

LFW cannot answer how AARVI does with *its* users, cameras and rooms. A small local set can, but it holds biometric data of real people, so it is collected only like this:

1. **Consent first, in writing.** Each person (or a parent or guardian for a minor) signs a consent note before any photo is taken. It says what is captured (face photos), why (to measure recognition errors on this machine), where it stays (this computer only), for how long, and how to withdraw. Each note gets a reference such as `C-001`; the manifest's `consent_ref` column must name it, and the loader rejects any photo without one. Keep the signed notes outside the repository.
2. **Withdrawal.** When someone withdraws, delete their photos and their manifest rows, then delete `data/eval/cache/local-*`, which holds their embeddings. Reports from before the withdrawal contain only aggregate rates.
3. **Storage.** Photos live under `data/eval/local/` only. `data/` is git-ignored: never commit, upload, share or attach these photos, their embeddings or the manifest, and never copy them into issues or pull requests.
4. **What to capture.** Per person: 4 enrolment photos like the register flow takes (frontal, good light), then probe photos from the webcam AARVI actually uses, covering, where the person agrees:

   | Column | Suggested values |
   |---|---|
   | `lighting` | bright, normal, dim, backlit |
   | `angle` | frontal, turned 15–30°, turned 30–45°, looking down |
   | `distance` | 0.5 m, 1 m, 2 m, 3 m |
   | `glasses` | none, clear, sunglasses |
   | `occlusion` | none, mask, hand, hat |
   | `age_group` | a self-reported band, for example 18–29, 30–44, 45–64, 65+ |

   Add people who are never enrolled (role `impostor`): they measure false acceptance. Relatives who look alike are the most useful impostors and genuine probes the set can have, because LFW has none.
5. **Demographics are not inferred.** Only the self-reported age band is recorded, and only if the person agrees. Nothing is estimated from the photo. With a handful of people, per-group rates are anecdotes, not measurements: report them with their intervals and their counts.
6. **Manifest.** `data/eval/local/manifest.csv`, UTF-8:

   ```csv
   path,person,role,lighting,angle,distance,glasses,occlusion,age_group,consent_ref
   ann/enroll_1.jpg,ann,enroll,normal,frontal,1 m,none,none,30-44,C-001
   ann/cam_dim_2m.jpg,ann,probe,dim,frontal,2 m,none,none,30-44,C-001
   ben/cam_1.jpg,ben,impostor,normal,turned 15-30,1 m,clear,none,45-64,C-002
   ```

   Paths are relative to `data/eval/local/` and must stay inside it. `role` is `enroll`, `probe` or `impostor`. Empty condition values become `unspecified`. A manifest with any bad row is rejected as a whole, with every problem listed by line, so results never come from a silently partial set.
7. **Run.** `python scripts/eval/evaluate_recognition.py --lfw data/eval/lfw --local data/eval/local`. The report gives overall rates with intervals, then each manifest column's values as slices. Without a manifest the report says the local set was **not measured**.

---

## 8. Model Comparison (Benchmark Only, #225)

`scripts/eval/benchmark_models.py` compares SFace `fp32` vs `int8` and OpenCV DNN vs ONNX Runtime on identical `112×112` aligned crops, measuring latency (`mean`, `p50`, `p95`, `cpu_ms_per_call`), traced peak memory, and cosine similarity against OpenCV DNN `fp32`.

```sh
python scripts/eval/benchmark_models.py --runs 50 [--sface-int8 data/eval/models/sface_int8.onnx]
```

`onnxruntime` and `int8` weights are optional benchmark-only inputs (never added to `requirements.txt` or `models/`). Any arm whose runtime or model file is missing is reported honestly as `not available` in `report.json` and `report.md`.
