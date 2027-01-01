# Eye-blink detection

AARVI offers optional, browser-side blink detection on the live page (**Count eye blinks**, below
**Keep watching**, or **Recognize continuously** on the classic page; off until switched on). It uses the
MediaPipe Face Landmarker model to estimate left- and right-eye blink blendshape
scores, then counts a blink only after a short closed-to-open transition.

## How a blink is counted

`BlinkTracker` in `app/static/js/eye_blink_core.js` counts a blink when both
eyes' scores go from closed (0.65 or above) to open (0.35 or below), and the
closure lasted 50–600 ms. A wink, a longer closure, a gap of more than 300 ms
between frames, or a face whose eyes were already closed when it first appeared
is not counted: each face must be seen with open eyes before its first blink
counts.

Each face in view is tracked by the centre of its landmarks, and its blinks are
counted separately. With two or more faces in view the Live page lists the
count for each face, left to right. Face numbers in that list are positions,
not identities, and are not linked to recognition. A face that leaves the view
for more than 0.7 s starts again from zero; the session total keeps counting.

## Privacy and lifecycle

- Detection is opt-in and starts only while the camera is on.
- Camera frames are passed to a same-origin Web Worker for local inference; this
  feature does not send frames to Flask or an external service.
- Blink counts and tracking state are kept in memory only, reset when detection
  stops, and are not written to recognition history or snapshots.
- Detection pauses when the page is hidden.

## Runtime assets

The browser runtime and model are bundled locally so inference can work without
loading code or model weights from a CDN:

- MediaPipe Tasks Vision Web 1.2.3, Apache-2.0:
  `app/static/vendor/mediapipe/`
- Face Landmarker model:
  `app/static/models/face_landmarker.task`

## Measuring accuracy

The thresholds above are heuristics and have not yet been measured on webcam
video. To measure them:

1. Record short clips (30–60 s) of people who agreed to it, one person per clip,
   across lighting, glasses and distance. Keep them out of the repository.
2. Serve the repository root (`python -m http.server 8000`), open
   `http://localhost:8000/scripts/eval/blink_capture.html`, and pick each clip.
   It saves `<clip>.trace.json`, the per-frame blink scores (numbers only).
   Move it to `data/eval/blink/`, which git ignores.
3. Write `data/eval/blink/<clip>.labels.json`: a JSON array of the times, in ms
   of video time, at which the eyes were fully closed for each blink.
4. Run `node scripts/eval/evaluate_blink.mjs`. It replays every trace through the
   production `BlinkTracker` at the clip's frame rate and at 20, 15 and 10 fps,
   over a grid of thresholds, and prints precision, recall and F1 for each (a
   detection within ±150 ms of a label is a hit). The report is written to
   `data/eval/reports/<UTC time>/blink.json`.

Record the results here before changing a default.

The Face Landmarker model is a general facial landmark/blendshape estimator,
not a blink-specific or anti-spoof model. The blink thresholds and minimum
sampling interval are heuristics and must be evaluated on representative webcam
video before treating counts as authoritative. This feature does not establish
that a face is live and must not be used as an anti-spoofing decision.

## Live identity checks

Before returning any name, the server now issues a randomized spoken challenge
and verifies a short camera sequence with YuNet landmarks, facial-expression
change, SFace face continuity, and the pinned MiniFASNet PAD model.
The person is not asked to blink. The optional browser blink count
is not sent to Flask and is not trusted as proof; the server does not claim to
verify eyelid closure. Still-image uploads, expired proofs and failed checks
return no identity and do not create recognition history or unknown-face
suggestions.

The PAD model and the motion heuristics have not yet been evaluated on a
representative, consented AARVI live/spoof dataset. A matching prerecorded
challenge sequence may still succeed; do not treat this as a certified
biometric authentication system.
