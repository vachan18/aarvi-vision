import { describe, expect, it } from 'vitest';
import {
  BlinkTracker,
  MAX_TRACK_DISTANCE,
  TRACK_EXPIRY_MS,
  assignTracks,
  type BlinkTrack,
} from '../../../../app/static/js/eye_blink_core.js';

const OPEN = 0.1;
const CLOSED = 0.9;
const MID = 0.5;
const STEP = 33;

/** Feeds [left, right] samples STEP ms apart and returns the non-null blink durations. */
function feed(tracker: BlinkTracker, samples: [number, number][], startMs = 0): number[] {
  const blinks: number[] = [];
  samples.forEach(([left, right], index) => {
    const duration = tracker.update(left, right, startMs + index * STEP);
    if (duration !== null) blinks.push(duration);
  });
  return blinks;
}

const open = (n: number): [number, number][] => Array.from({ length: n }, () => [OPEN, OPEN]);
const closed = (n: number): [number, number][] => Array.from({ length: n }, () => [CLOSED, CLOSED]);

describe('BlinkTracker', () => {
  it('counts a closed-to-open blink and returns its duration', () => {
    const blinks = feed(new BlinkTracker(), [...open(3), ...closed(3), ...open(2)]);
    expect(blinks).toEqual([3 * STEP]);
  });

  it('counts two separate blinks twice', () => {
    const blinks = feed(new BlinkTracker(), [...open(2), ...closed(3), ...open(3), ...closed(3), ...open(2)]);
    expect(blinks).toHaveLength(2);
  });

  it('rejects a closure shorter than the minimum duration', () => {
    const tracker = new BlinkTracker({ minBlinkDurationMs: 50 });
    expect(tracker.update(OPEN, OPEN, 0)).toBeNull();
    expect(tracker.update(CLOSED, CLOSED, 10)).toBeNull();
    expect(tracker.update(OPEN, OPEN, 40)).toBeNull();
  });

  it('ignores a long closure and counts the next normal blink', () => {
    const blinks = feed(new BlinkTracker(), [
      ...open(2),
      ...closed(25),
      ...open(2),
      ...closed(3),
      ...open(1),
    ]);
    expect(blinks).toEqual([3 * STEP]);
  });

  it('does not count a wink', () => {
    const blinks = feed(new BlinkTracker(), [
      ...open(2),
      [CLOSED, OPEN],
      [CLOSED, OPEN],
      [CLOSED, OPEN],
      ...open(2),
    ]);
    expect(blinks).toEqual([]);
  });

  it('holds the closed state through mid-band scores', () => {
    const blinks = feed(new BlinkTracker(), [...open(2), ...closed(2), [MID, MID], ...open(1)]);
    expect(blinks).toEqual([3 * STEP]);
  });

  it('does not count a closure that was not seen starting after a sample gap', () => {
    const tracker = new BlinkTracker({ maxSampleGapMs: 300 });
    feed(tracker, open(2));
    expect(tracker.update(CLOSED, CLOSED, 1000)).toBeNull();
    expect(tracker.update(OPEN, OPEN, 1033)).toBeNull();
  });

  it('resets on a timestamp that goes backwards', () => {
    const tracker = new BlinkTracker();
    feed(tracker, [...open(2), ...closed(2)]);
    expect(tracker.update(OPEN, OPEN, 10)).toBeNull();
  });

  it('waits for open eyes after a non-finite score', () => {
    const tracker = new BlinkTracker();
    feed(tracker, open(2));
    expect(tracker.update(Number.NaN, OPEN, 66)).toBeNull();
    expect(feed(tracker, [...closed(3), ...open(1)], 99)).toEqual([]);
  });

  it('does not count a face that first appears with its eyes closed', () => {
    const blinks = feed(new BlinkTracker(), [...closed(3), ...open(2)]);
    expect(blinks).toEqual([]);
  });
});

describe('assignTracks', () => {
  it('keeps the same id for a face that moves a little', () => {
    const tracks = new Map<number, BlinkTrack>();
    const first = assignTracks(tracks, [{ x: 0.5, y: 0.5 }], 0, 1);
    const second = assignTracks(tracks, [{ x: 0.52, y: 0.5 }], 50, first.nextTrackId);
    expect(second.trackIds).toEqual(first.trackIds);
    expect(tracks.get(first.trackIds[0] ?? -1)?.center).toEqual({ x: 0.52, y: 0.5 });
  });

  it('gives a new face a fresh id and keeps the existing one', () => {
    const tracks = new Map<number, BlinkTrack>();
    const first = assignTracks(tracks, [{ x: 0.2, y: 0.5 }], 0, 1);
    const second = assignTracks(
      tracks,
      [
        { x: 0.8, y: 0.5 },
        { x: 0.21, y: 0.5 },
      ],
      50,
      first.nextTrackId,
    );
    expect(second.trackIds).toEqual([2, 1]);
    expect(second.nextTrackId).toBe(3);
  });

  it('starts new tracks when a face jumps beyond the distance limit', () => {
    const tracks = new Map<number, BlinkTrack>();
    const first = assignTracks(tracks, [{ x: 0.1, y: 0.5 }], 0, 1);
    const second = assignTracks(
      tracks,
      [{ x: 0.1 + MAX_TRACK_DISTANCE + 0.05, y: 0.5 }],
      50,
      first.nextTrackId,
    );
    expect(second.trackIds[0]).not.toBe(first.trackIds[0]);
  });

  it('drops a track that has not been seen for longer than the expiry', () => {
    const tracks = new Map<number, BlinkTrack>();
    const first = assignTracks(tracks, [{ x: 0.5, y: 0.5 }], 0, 1);
    const second = assignTracks(tracks, [], TRACK_EXPIRY_MS + 1, first.nextTrackId);
    expect(second.trackIds).toEqual([]);
    expect(tracks.size).toBe(0);
  });

  it('starts each new track with no blinks', () => {
    const tracks = new Map<number, BlinkTrack>();
    const { trackIds } = assignTracks(tracks, [{ x: 0.5, y: 0.5 }], 0, 1);
    expect(tracks.get(trackIds[0] ?? -1)?.blinkCount).toBe(0);
  });
});
