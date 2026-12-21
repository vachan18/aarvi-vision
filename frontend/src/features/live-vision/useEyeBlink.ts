import { useEffect, useState, useSyncExternalStore, type RefObject } from 'react';

/**
 * Optional on-device blink counting (port of app/static/js/eye_blink.js). Reuses
 * the classic module worker, which runs MediaPipe from the bundled files. Frames
 * go only to the worker in this tab; counts stay in memory and are never sent.
 */

const WORKER_URL = '/static/js/eye_blink_worker.js';
const MODEL_PATH = '/static/models/face_landmarker.task';
const WASM_BASE_PATH = '/static/vendor/mediapipe/wasm';
const FRAME_INTERVAL_MS = 50;

interface WorkerFace {
  trackId: number;
  blinkCount: number;
  x: number;
}

/** Blink count for one face in view, ordered left to right in the snapshot. */
export interface FaceBlinks {
  trackId: number;
  count: number;
}

type WorkerMessage =
  | { type: 'ready'; generation: number }
  | { type: 'result'; generation: number; blinkCount: number; facesCount: number; faces?: WorkerFace[] }
  | { type: 'error'; generation: number; message?: string };

interface BlinkSnapshot {
  count: number;
  faces: FaceBlinks[];
  status: string;
  failed: boolean;
}

const NO_FACES: FaceBlinks[] = [];

const LOADING: BlinkSnapshot = {
  count: 0,
  faces: NO_FACES,
  status: 'Loading the on-device face-landmark model…',
  failed: false,
};

export class BlinkDetector {
  private snapshot: BlinkSnapshot = LOADING;
  private readonly listeners = new Set<() => void>();
  private generation = 0;
  private stopSession: (() => void) | null = null;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  getSnapshot = (): BlinkSnapshot => this.snapshot;

  start(video: HTMLVideoElement): void {
    this.stop();
    const active = ++this.generation;
    this.set(LOADING);
    let worker: Worker | null = null;
    let ready = false;
    let busy = false;
    let running = true;
    let lastFrameAt = 0;
    let lastVideoTime = -1;
    let lastTimestamp = 0;
    let rafId = 0;
    let videoFrameId = 0;

    const end = () => {
      running = false;
      if (rafId) cancelAnimationFrame(rafId);
      if (videoFrameId) video.cancelVideoFrameCallback(videoFrameId);
      worker?.terminate();
      worker = null;
    };
    const fail = () => {
      end();
      if (active === this.generation) {
        this.set({
          count: 0,
          faces: NO_FACES,
          failed: true,
          status:
            'On-device blink detection is unavailable. Check that the bundled model files are present, then reload.',
        });
      }
    };

    const processFrame = (timestamp: number) => {
      if (!running || !ready || busy || !worker) return;
      if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || video.currentTime === lastVideoTime)
        return;
      if (timestamp - lastFrameAt < FRAME_INTERVAL_MS || document.hidden) return;
      lastVideoTime = video.currentTime;
      lastFrameAt = timestamp;
      lastTimestamp = Math.max(Math.round(timestamp), lastTimestamp + 1);
      busy = true;
      createImageBitmap(video)
        .then((bitmap) => {
          if (!running || !worker) {
            bitmap.close();
            busy = false;
            return;
          }
          worker.postMessage({ type: 'frame', generation: active, timestampMs: lastTimestamp, bitmap }, [
            bitmap,
          ]);
        })
        .catch(fail);
    };

    const schedule = () => {
      if (!running) return;
      if (typeof video.requestVideoFrameCallback === 'function') {
        videoFrameId = video.requestVideoFrameCallback((now) => {
          processFrame(now);
          schedule();
        });
      } else {
        rafId = requestAnimationFrame((now) => {
          processFrame(now);
          schedule();
        });
      }
    };

    try {
      worker = new Worker(WORKER_URL, { type: 'module' });
      worker.addEventListener('message', (event: MessageEvent<WorkerMessage>) => {
        const message = event.data;
        if (message.generation !== active) return;
        if (message.type === 'ready') {
          ready = true;
          this.set({
            ...this.snapshot,
            status: 'Blink detection is active on this device. Blink counts are not sent or saved.',
          });
          schedule();
        } else if (message.type === 'result') {
          busy = false;
          this.set({
            failed: false,
            count: message.blinkCount,
            faces: [...(message.faces ?? [])]
              .sort((a, b) => a.x - b.x)
              .map((face) => ({ trackId: face.trackId, count: face.blinkCount })),
            status:
              message.facesCount > 0
                ? `Detecting on this device. ${message.facesCount} face${message.facesCount === 1 ? '' : 's'} in view.`
                : 'No face in view. Blink detection stays on this device.',
          });
        } else {
          fail();
        }
      });
      worker.addEventListener('error', fail);
      worker.postMessage({
        type: 'initialize',
        generation: active,
        modelPath: MODEL_PATH,
        wasmBasePath: WASM_BASE_PATH,
      });
    } catch {
      fail();
    }
    this.stopSession = end;
  }

  stop(): void {
    this.generation++;
    this.stopSession?.();
    this.stopSession = null;
  }

  private set(next: BlinkSnapshot): void {
    this.snapshot = next;
    for (const listener of this.listeners) listener();
  }
}

export function useEyeBlink(
  videoRef: RefObject<HTMLVideoElement | null>,
  cameraOn: boolean,
  enabled: boolean,
) {
  const [detector] = useState(() => new BlinkDetector());
  const snapshot = useSyncExternalStore(detector.subscribe, detector.getSnapshot, detector.getSnapshot);

  useEffect(() => {
    const video = videoRef.current;
    if (!enabled || !cameraOn || !video) return;
    detector.start(video);
    return () => {
      detector.stop();
    };
  }, [cameraOn, detector, enabled, videoRef]);

  if (!enabled) return { count: 0, faces: NO_FACES, status: 'Blink detection is off.', failed: false };
  if (!cameraOn)
    return {
      count: 0,
      faces: NO_FACES,
      status: 'On. Start the camera to detect blinks on this device.',
      failed: false,
    };
  return snapshot;
}
