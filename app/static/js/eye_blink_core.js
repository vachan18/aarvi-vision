export const MAX_TRACK_DISTANCE = 0.16;
export const TRACK_EXPIRY_MS = 700;

export class BlinkTracker {
  constructor({
    closeThreshold = 0.65,
    openThreshold = 0.35,
    minBlinkDurationMs = 50,
    maxBlinkDurationMs = 600,
    maxSampleGapMs = 300,
  } = {}) {
    this.closeThreshold = closeThreshold;
    this.openThreshold = openThreshold;
    this.minBlinkDurationMs = minBlinkDurationMs;
    this.maxBlinkDurationMs = maxBlinkDurationMs;
    this.maxSampleGapMs = maxSampleGapMs;
    this.reset();
  }

  reset() {
    this.closedAt = null;
    this.lastSampleAt = null;
    // A blink counts only after both eyes have been seen open, so a face that
    // first appears with its eyes closed does not produce a phantom blink.
    this.awaitingOpen = true;
  }

  update(leftScore, rightScore, timestampMs) {
    if (
      !Number.isFinite(leftScore) ||
      !Number.isFinite(rightScore) ||
      !Number.isFinite(timestampMs)
    ) {
      this.closedAt = null;
      this.lastSampleAt = null;
      this.awaitingOpen = true;
      return null;
    }

    if (
      this.lastSampleAt !== null &&
      (timestampMs <= this.lastSampleAt ||
        timestampMs - this.lastSampleAt > this.maxSampleGapMs)
    ) {
      this.closedAt = null;
      this.awaitingOpen = true;
    }
    this.lastSampleAt = timestampMs;

    const bothClosed =
      leftScore >= this.closeThreshold && rightScore >= this.closeThreshold;
    const bothOpen =
      leftScore <= this.openThreshold && rightScore <= this.openThreshold;

    if (this.awaitingOpen) {
      if (bothOpen) this.awaitingOpen = false;
      return null;
    }

    if (this.closedAt === null) {
      if (bothClosed) this.closedAt = timestampMs;
      return null;
    }

    const durationMs = timestampMs - this.closedAt;
    if (durationMs > this.maxBlinkDurationMs) {
      if (bothOpen) this.closedAt = null;
      return null;
    }

    if (!bothOpen) return null;

    this.closedAt = null;
    return durationMs >= this.minBlinkDurationMs ? durationMs : null;
  }
}

export function getFaceCenter(landmarks) {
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

/**
 * Matches face centres to existing tracks by nearest distance, creates tracks
 * for unmatched faces and drops expired ones. Mutates `tracks`; returns the
 * track id for each face and the next free id.
 */
export function assignTracks(tracks, centers, timestampMs, nextTrackId) {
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
      tracks.set(trackId, {
        center,
        lastSeenAt: timestampMs,
        blinkTracker: new BlinkTracker(),
        blinkCount: 0,
      });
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

  return { trackIds, nextTrackId };
}
