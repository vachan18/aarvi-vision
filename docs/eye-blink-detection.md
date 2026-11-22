# Eye-blink detection

AARVI offers optional, browser-side blink detection on the Dashboard. It uses the
MediaPipe Face Landmarker model to estimate left- and right-eye blink blendshape
scores, then counts a blink only after a short closed-to-open transition.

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

The Face Landmarker model is a general facial landmark/blendshape estimator,
not a blink-specific or anti-spoof model. The blink thresholds and minimum
sampling interval are heuristics and must be evaluated on representative webcam
video before treating counts as authoritative. This feature does not establish
that a face is live and must not be used as an anti-spoofing decision.
