import { FaceLandmarker, FilesetResolver } from '../vendor/mediapipe/vision_bundle.mjs';
import { BlinkTracker } from './eye_blink_core.js';

const tracks = new Map();
const MAX_TRACK_DISTANCE = 0.16;
const TRACK_EXPIRY_MS = 700;
let faceLandmarker = null;
let nextTrackId = 1;
let blinkCount = 0;
let generation = 0;

function getFaceCenter(landmarks) {
  if (!Array.isArray(landmarks) || landmarks.length === 0) {
    throw new Error('Face landmarker returned an empty landmark set.');
  }

  let x = 0;
  let y = 0;
  for (const point of landmarks) {
    x += point.x;
    y += point.y;
  }
  return { x: x / landmarks.length, y: y / landmarks.length };
}

function assignTracks(centers, timestampMs) {
  const pairs = [];
  for (let faceIndex = 0; faceIndex < centers.length; faceIndex += 1) {
    for (const [trackId, track] of tracks) {
      if (timestampMs - track.lastSeenAt <= TRACK_EXPIRY_MS) {
        const distance = Math.hypot(
          centers[faceIndex].x - track.center.x,
          centers[faceIndex].y - track.center.y,
        );
        pairs.push({ faceIndex, trackId, distance });
      }
    }
  }
  pairs.sort((a, b) => a.distance - b.distance);

  const assignedFaces = new Set();
  const assignedTracks = new Set();
  const trackIds = new Array(centers.length);
  for (const pair of pairs) {
    if (
      pair.distance > MAX_TRACK_DISTANCE ||
      assignedFaces.has(pair.faceIndex) ||
      assignedTracks.has(pair.trackId)
    ) {
      continue;
    }
    trackIds[pair.faceIndex] = pair.trackId;
    assignedFaces.add(pair.faceIndex);
    assignedTracks.add(pair.trackId);
  }

  centers.forEach((center, faceIndex) => {
    if (!assignedFaces.has(faceIndex)) {
      const trackId = nextTrackId;
      nextTrackId += 1;
      tracks.set(trackId, { center, lastSeenAt: timestampMs, blinkTracker: new BlinkTracker() });
      trackIds[faceIndex] = trackId;
    }
  });

  for (const [trackId, track] of tracks) {
    if (timestampMs - track.lastSeenAt > TRACK_EXPIRY_MS) {
      tracks.delete(trackId);
      continue;
    }
    const faceIndex = trackIds.indexOf(trackId);
    if (faceIndex >= 0) {
      track.center = centers[faceIndex];
      track.lastSeenAt = timestampMs;
    }
  }

  return trackIds;
}

function getBlendshapeScore(categories, categoryName) {
  const category = categories.find((item) => item.categoryName === categoryName);
  if (!category || !Number.isFinite(category.score)) {
    throw new Error(`Face landmarker did not return ${categoryName}.`);
  }
  return category.score;
}

function postError(message) {
  self.postMessage({ type: 'error', generation, message });
}

self.addEventListener('message', async (event) => {
  const message = event.data;
  if (!message || typeof message.type !== 'string') return;

  if (message.type === 'initialize') {
    generation = message.generation;
    try {
      const vision = await FilesetResolver.forVisionTasks(message.wasmBasePath, true);
      faceLandmarker = await FaceLandmarker.createFromOptions(vision, {
        baseOptions: { modelAssetPath: message.modelPath },
        runningMode: 'VIDEO',
        numFaces: 5,
        outputFaceBlendshapes: true,
      });
      self.postMessage({ type: 'ready', generation });
    } catch (error) {
      postError(error instanceof Error ? error.message : 'Model initialization failed.');
    }
    return;
  }

  if (message.type !== 'frame') return;

  try {
    if (!faceLandmarker) {
      throw new Error('Face landmarker is not initialized.');
    }

    const result = faceLandmarker.detectForVideo(message.bitmap, message.timestampMs);
    const landmarks = result.faceLandmarks || [];
    const blendshapes = result.faceBlendshapes || [];
    if (landmarks.length !== blendshapes.length) {
      throw new Error('Face landmarks and blink scores were not aligned.');
    }

    const centers = landmarks.map(getFaceCenter);
    const trackIds = assignTracks(centers, message.timestampMs);
    for (let index = 0; index < blendshapes.length; index += 1) {
      const categories = blendshapes[index].categories;
      if (!Array.isArray(categories)) {
        throw new Error('Face landmarker did not return blink blendshapes.');
      }

      const tracker = tracks.get(trackIds[index]).blinkTracker;
      const durationMs = tracker.update(
        getBlendshapeScore(categories, 'eyeBlinkLeft'),
        getBlendshapeScore(categories, 'eyeBlinkRight'),
        message.timestampMs,
      );
      if (durationMs !== null) blinkCount += 1;
    }

    self.postMessage({
      type: 'result',
      generation,
      facesCount: landmarks.length,
      blinkCount,
    });
  } catch (error) {
    postError(error instanceof Error ? error.message : 'Blink analysis failed.');
  } finally {
    if (message.bitmap && typeof message.bitmap.close === 'function') {
      message.bitmap.close();
    }
  }
});
