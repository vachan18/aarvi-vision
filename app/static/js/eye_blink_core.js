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
    this.awaitingOpen = false;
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
