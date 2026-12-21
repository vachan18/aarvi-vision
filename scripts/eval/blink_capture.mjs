// Development-only capture for scripts/eval/evaluate_blink.mjs. Serve the
// repository root (python -m http.server 8000) and open
// http://localhost:8000/scripts/eval/blink_capture.html.
//
// Plays a local clip slowly so inference keeps up with every frame, runs the
// same Face Landmarker model and options as app/static/js/eye_blink_worker.js,
// and downloads { clip, samples: [{ t, faces: [{ left, right, x, y }] }] },
// where t is the frame's media time in ms.
import { FaceLandmarker, FilesetResolver } from '../../app/static/vendor/mediapipe/vision_bundle.mjs';
import { getFaceCenter } from '../../app/static/js/eye_blink_core.js';

const PLAYBACK_RATE = 0.25;
const fileInput = document.getElementById('file');
const video = document.getElementById('video');
const status = document.getElementById('status');

function score(categories, name) {
  const category = categories.find((item) => item.categoryName === name);
  if (!category || !Number.isFinite(category.score)) throw new Error(`Model did not return ${name}.`);
  return category.score;
}

function download(name, data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

const vision = await FilesetResolver.forVisionTasks('../../app/static/vendor/mediapipe/wasm', true);
const landmarker = await FaceLandmarker.createFromOptions(vision, {
  baseOptions: { modelAssetPath: '../../app/static/models/face_landmarker.task' },
  runningMode: 'VIDEO',
  numFaces: 5,
  outputFaceBlendshapes: true,
});
status.textContent = 'Model ready. Choose a clip.';

fileInput.addEventListener('change', () => {
  const file = fileInput.files?.[0];
  if (!file) return;
  const clip = file.name.replace(/\.[^.]+$/, '');
  const samples = [];
  let lastT = -1;

  video.src = URL.createObjectURL(file);
  video.playbackRate = PLAYBACK_RATE;

  const onFrame = (_now, metadata) => {
    const t = Math.round(metadata.mediaTime * 1000);
    if (t > lastT) {
      lastT = t;
      const result = landmarker.detectForVideo(video, t);
      const faces = (result.faceLandmarks || []).map((landmarks, index) => {
        const categories = result.faceBlendshapes[index].categories;
        const center = getFaceCenter(landmarks);
        return {
          left: score(categories, 'eyeBlinkLeft'),
          right: score(categories, 'eyeBlinkRight'),
          x: center.x,
          y: center.y,
        };
      });
      samples.push({ t, faces });
      status.textContent = `Capturing ${clip}: ${samples.length} frames, ${(t / 1000).toFixed(1)} s.`;
    }
    if (!video.ended) video.requestVideoFrameCallback(onFrame);
  };

  video.onended = () => {
    download(`${clip}.trace.json`, { clip, samples });
    status.textContent = `Done: ${samples.length} frames. Saved ${clip}.trace.json.`;
    URL.revokeObjectURL(video.src);
  };
  video.requestVideoFrameCallback(onFrame);
  video.play().catch((error) => {
    status.textContent = `Could not play the clip: ${error.message}`;
  });
});
