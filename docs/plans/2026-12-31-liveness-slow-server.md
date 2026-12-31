# Fix: live check rejects registered people on the slow live server

Status: approved by the owner on 2026-12-31; implemented; webcam and live-site checks are still open.

## Context

https://vachaisoftware.indevs.in often fails to name a registered person. Matching works: with the same code on a laptop, an enrolled face was confirmed on the second frame. The fault is in the live check added in #247:

| Problem | Evidence |
|---|---|
| Server processing time counts against the 20 s challenge limit, and a timeout is reported as "not a live person" | Reproduced twice at 0.1 CPU with default OpenCV threads: answered after 37 s and 39 s, a genuine face rejected. With one thread: 14.4 s (turn), 15.6 s (smile), too little margin |
| One bad frame of 16 fails the whole check | `verify_challenge` returns failure when `len(faces) != 1` on any frame |
| Someone already smiling can fail the smile check | `_smiled` uses the first 3 frames as the neutral baseline |
| Voice says "Blink once", which the server never checks | `LiveVisionPage.tsx`, `recognition.js` |
| "Who's here?" silently does nothing for 5 s after a failure | `send()` returns during `backoffUntil` |
| Live mode repeats the check about every 7 s and clears the name | Proof lasts a fixed 8 s |

**Outcome:** a genuine registered person is named on a slow server, and a failed check says what to do. Photos, uploads and replays still never return a name.

Assumption: Render free gives about 0.1 CPU (not confirmed). The fix does not depend on that number.

## Owner decisions

- **Stay on Render's free plan.** This plan does NOT stop registrations being erased on each sleep (15 min idle), restart or deploy. After every one, register people again or restore a backup.
- **Extend a passed check** while the same face keeps passing, at most 60 s.
- **No ticket created.** Branch `fix/liveness-slow-server` from `origin/main`, following the existing `fix/harden-blink-detection` naming. If you open an issue, its number goes in the PR.

## Fixed values

| Value | Now | New |
|---|---|---|
| Challenge limit | 20 s, including processing | 20 s until the frames are **fully received** |
| Browser frames | 16 every 400 ms | 10 every 640 ms (same 6.4 s) |
| Server frame range | 8-24 | unchanged |
| Skipped bad frames | 0 | up to 20% (2 of 10), with at least 8 usable |
| Anti-spoof rule | 80% of frames, logit >= 0 | unchanged, over usable frames |
| Proof | 8 s fixed | 8 s sliding, hard cap 60 s from verification |
| OpenCV threads | default | 1 |

Model thresholds, the match policy and 2-frame name confirmation do not change.

## Tasks (test first, one commit each)

### 0. Branch
`git switch -c fix/liveness-slow-server origin/main`. The existing uncommitted `CLAUDE.md` and `docs/synopsis/` stay untouched and are never staged. Copy this plan to `docs/plans/2026-12-31-liveness-slow-server.md`.

### 1. Do not count processing time (backend)
Files: `app/services/liveness_service.py`, `app/routes/api.py`, `app/__init__.py`, `tests/test_liveness_service.py`, `tests/test_liveness_api.py`

- [x] Failing tests, using the existing fake `Clock`:
  - a detector that advances the clock 5 s per frame still gives `verified: True`, including when another stream calls `issue_challenge` (which runs `_purge`) during processing;
  - frames received at 20 s or later are rejected;
  - a new challenge for the same stream issued during processing still invalidates the old one.
- [x] `verify_challenge(..., received_at: Optional[float] = None)`: test expiry against `received_at`, or the clock if None. Remove the `completed_at >= challenge.expires_at` condition; keep the epoch and newer-challenge checks.
- [x] When verification starts, move that stream's `_challenge_epochs` deadline to now + 120 s (the gunicorn timeout). Otherwise `_purge` deletes it mid-check and verification still fails.
- [x] In `liveness_verify`, take `time.monotonic()` immediately **after** `request.get_json()` and before decoding. Taking it earlier would let a client hold the upload open to gain time.
- [x] `create_app`: `cv2.setNumThreads(1)`, with a comment that the frame queue already runs two workers. Test: `cv2.getNumThreads() == 1` after app creation.

### 2. Tolerate a few bad frames and give a reason (backend)
Files: `app/services/liveness_service.py`, `tests/test_liveness_service.py`

- [x] Failing tests: 10 frames with 2 empty pass; 3 empty fail; a second person in every frame fails; smile -> neutral -> smile passes; constant smile and static photo fail; each failure has the right `reason`.
- [x] Skip a frame with no face, several faces, or a face under `MIN_FACE_SIZE`. Fail if more than 20% are skipped or fewer than 8 remain. Several faces are skipped, never "pick the largest", so a live person cannot vouch for a photo held beside them.
- [x] `_smiled`: some frame has happy >= 0.5 and is >= 0.2 above the mean of the two lowest **earlier** frames.
- [x] `_failed_verification(reason)` adds `reason` and a matching message. Additive, so older clients keep working:

| reason | message |
|---|---|
| `expired` | The live check ran out of time. Please try again. |
| `no_face` | I could not see a face clearly. Face the camera in good light and try again. |
| `multiple_faces` | I can see more than one person. Please try with one person in view. |
| `too_far` | Please move closer to the camera and try again. |
| `action_not_seen` | I did not see the movement. Follow the spoken direction and try again. |
| `not_live` (anti-spoof or face continuity) | the current "could not confirm a live person" text |

For skipped frames, use the most common skip cause.

### 3. Keep a passed check valid up to 60 s (backend)
Files: `app/services/liveness_service.py`, `app/services/recognition_service.py`, `tests/test_liveness_service.py`, `tests/test_liveness_api.py`

- [x] Failing tests: passing frames every 5 s stay verified past 8 s with the same `proof_id`; at 60 s the status is `required`; a gap over 8 s expires it; a spoof frame or different face still ends it at once.
- [x] `_Proof` gains `hard_expires_at`. A passing `verify_frame` sets `expires_at = min(now + 8, hard_expires_at)` under the lock. Keep `proof_id`, because the name tracker is keyed on it.
- [x] `FrameLivenessResult.expires_in_seconds: Optional[int] = None`; `/api/recognize` returns it inside `liveness` when set. The default keeps the `verified_liveness` test fixture working.

### 4. React live page
Files, in `frontend/src/`: `features/live-vision/useRecognitionLoop.ts`, `features/live-vision/LiveVisionPage.tsx`, `services/api/recognition.ts`, and `useRecognitionLoop.test.ts`

- [x] Failing tests: pressing scan right after a rejection starts a new challenge; live mode still waits 5 s; an extended proof causes no new challenge; the server's rejection message reaches the page.
- [x] Schemas: optional `reason` on verification, optional `expires_in_seconds` on `liveness`.
- [x] Put the 5 s wait in `livenessRetryAt`, respected only by live `tick()`. `backoffUntil` remains for 429/503/dropped and still blocks everything.
- [x] After a verified recognition with `expires_in_seconds`, extend `livenessExpiresAt`, minus the existing `PROOF_EXPIRY_MARGIN_MS`.
- [x] `onLivenessStatus(status, message?)`: show and speak the server's message, falling back to the current text.
- [x] Capture 10 frames every 640 ms. Speak only the prompt, without "Blink once."
- [x] For `required` on a camera frame (`frame.image` unset), say the live check ran out, not "still image".

### 5. Classic live page
File: `app/static/js/recognition.js`

- [x] Same frame count and pace, no "Blink once", extend `liveProofExpiresAt` from the response, show the server's message, same "ran out" wording for camera frames. Its button already clears the retry wait.
- [x] Covered by the classic-page test in `frontend/e2e/live.spec.ts`; add an assertion for 10 frames and the spoken prompt.

### 6. Docs
Update the limits and behaviour in `docs/recognition-pipeline.md`, `docs/architecture.md`, `docs/threat-model.md` (record the 60 s extension and its tradeoff) and `docs/eye-blink-detection.md` (blink no longer requested).

## Verification

1. Backend: `.venv/Scripts/python.exe -m pytest -q`, `ruff check .`, `python scripts/check_doc_references.py`
2. Frontend, in `frontend/`: `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`, `npm run build`, `npx playwright test`
3. Slow-server reproduction: rerun the scratch script (enrol -> challenge -> verify -> recognise, real models, CPU capped at 0.1) with 10 frames. Before: rejected. After: verified, and named by the second frame. Also run with 4 OpenCV threads forced, so the time-limit fix is proven on its own.
4. Negative cases with real models: static photo, upload, and a different face after verification return no name.
5. Your webcam, locally: head turn, smile, already smiling, glasses, dim light, second person in view, phone photo held up. Automated tests cannot prove this, and I will report it as not run until you do it.
6. After you merge and Render deploys: register again (the deploy erases data), then scan straight away.

Delivery: push and open a PR only when you say so. Only you merge.

## Risks

- A 60 s proof gives a longer window than 8 s. Anti-spoof and same-face checks still run on every frame, and any failure ends it.
- Ten frames sample motion less often, so a very quick head turn could be missed; the message then asks to try again.
- Anti-spoof accuracy on real webcams is still unmeasured. If `not_live` appears for genuine people, that needs its own evaluation, not a guessed threshold.

## Not included

- Persistent storage (your decision above).
- The failing Security check on `main`: `pillow 13.0.0`, CVE-2026-137940. The audit listed no fixed version.

## Progress log

| Task | Result | Commit | Deviations |
|---|---|---|---|
| 1 | Done | 216a71b | None |
| 2 | Done | ada5905 | None |
| 3 | Done | 780fc70 | None |
| 4-6 | Done | a68f084 | One commit instead of three: both pages, their tests and the docs change together |
| Verification 1-4 | See the pull request | | Real models at 0.1 CPU with 16 OpenCV threads: rejected after 39 s before, verified after 38.9 s now; 13.1 s with the new single thread |
| Verification 5-6 | Not run | | Need the owner's webcam and a deploy |
