// Types for eye_blink_core.js, so the React app and its tests can import it.

export declare const MAX_TRACK_DISTANCE: number;
export declare const TRACK_EXPIRY_MS: number;

export interface BlinkTrackerOptions {
  closeThreshold?: number;
  openThreshold?: number;
  minBlinkDurationMs?: number;
  maxBlinkDurationMs?: number;
  maxSampleGapMs?: number;
}

export declare class BlinkTracker {
  constructor(options?: BlinkTrackerOptions);
  reset(): void;
  /** Returns the blink duration in ms when a blink completes, otherwise null. */
  update(
    leftScore: number,
    rightScore: number,
    timestampMs: number,
  ): number | null;
}

export interface FaceCenter {
  x: number;
  y: number;
}

export interface BlinkTrack {
  center: FaceCenter;
  lastSeenAt: number;
  blinkTracker: BlinkTracker;
  blinkCount: number;
}

export declare function getFaceCenter(landmarks: FaceCenter[]): FaceCenter;

export declare function assignTracks(
  tracks: Map<number, BlinkTrack>,
  centers: FaceCenter[],
  timestampMs: number,
  nextTrackId: number,
): { trackIds: number[]; nextTrackId: number };
