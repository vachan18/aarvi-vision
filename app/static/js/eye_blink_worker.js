import { FaceLandmarker, FilesetResolver } from '../vendor/mediapipe/vision_bundle.mjs';
import { assignTracks, getFaceCenter } from './eye_blink_core.js';

const tracks = new Map();
let faceLandmarker = null;
let nextTrackId = 1;
let blinkCount = 0;
let generation = 0;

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
    const assigned = assignTracks(tracks, centers, message.timestampMs, nextTrackId);
    const trackIds = assigned.trackIds;
    nextTrackId = assigned.nextTrackId;
    for (let index = 0; index < blendshapes.length; index += 1) {
      const categories = blendshapes[index].categories;
      if (!Array.isArray(categories)) {
        throw new Error('Face landmarker did not return blink blendshapes.');
      }

      const track = tracks.get(trackIds[index]);
      const durationMs = track.blinkTracker.update(
        getBlendshapeScore(categories, 'eyeBlinkLeft'),
        getBlendshapeScore(categories, 'eyeBlinkRight'),
        message.timestampMs,
      );
      if (durationMs !== null) {
        blinkCount += 1;
        track.blinkCount += 1;
      }
    }

    self.postMessage({
      type: 'result',
      generation,
      facesCount: landmarks.length,
      blinkCount,
      faces: trackIds.map((trackId, index) => ({
        trackId,
        blinkCount: tracks.get(trackId).blinkCount,
        x: centers[index].x,
      })),
    });
  } catch (error) {
    postError(error instanceof Error ? error.message : 'Blink analysis failed.');
  } finally {
    if (message.bitmap && typeof message.bitmap.close === 'function') {
      message.bitmap.close();
    }
  }
});
