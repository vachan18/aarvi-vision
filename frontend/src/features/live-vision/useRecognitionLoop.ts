import { useEffect, useState, useSyncExternalStore } from 'react';

import { ApiError } from '@/services/api/client';
import { recognitionApi, type RecognitionResponse, type RecognitionResult } from '@/services/api/recognition';

import type { Frame } from './frames';

/**
 * Sends frames to POST /api/recognize with back-pressure:
 * - single flight: never more than one request in flight;
 * - continuous mode sends the next frame only after the previous answer, at
 *   most every LIVE_INTERVAL_MS, and pauses while the page is hidden;
 * - a 429 pauses scanning for Retry-After seconds (the classic page computed
 *   this delay but never used it);
 * - "dropped" answers (the server shed a frame) are ignored;
 * - stopping aborts the request and ignores any late answer.
 *
 * Continuous mode tags frames with a random stream id and a short-lived liveness proof. The server
 * confirms a name only after liveness and several agreeing frames (#92). Still-image scans have no
 * proof and cannot return an identity.
 */

export const LIVE_INTERVAL_MS = 1200;
export const DROPPED_BACKOFF_MS = 600;
const DEFAULT_BACKOFF_S = 2;
const MAX_BACKOFF_MS = 10_000;
const LIVENESS_RETRY_BACKOFF_MS = 5000;
/** The server starts a proof's clock before its answer arrives, so renew the proof a little early. */
const PROOF_EXPIRY_MARGIN_MS = 1000;

export type ScanState = 'idle' | 'scanning' | 'backoff' | 'error';

export interface ScanOutcome {
  result: RecognitionResult;
  frame: Frame;
}

export interface LoopHandlers {
  /** Returns the current camera frame, or null when there is none yet. */
  captureFrame: () => Frame | null;
  /** Captures fresh, bounded frames while the server's randomized action is performed. */
  captureLivenessFrames: (signal: AbortSignal) => Promise<string[]>;
  onLivenessPrompt: (prompt: string) => void;
  onLivenessStatus: (status: 'checking' | 'verified' | 'rejected', message?: string) => void;
  onResult: (outcome: ScanOutcome) => void;
  onError: (message: string) => void;
}

interface LoopSnapshot {
  scanState: ScanState;
  live: boolean;
}

export class RecognitionLoop {
  private snapshot: LoopSnapshot = { scanState: 'idle', live: false };
  private readonly listeners = new Set<() => void>();
  private inFlight = false;
  private seq = 0;
  private abort: AbortController | null = null;
  private backoffUntil = 0;
  private timer: number | undefined;
  private attached = false;
  private streamId: string | null = null;
  private livenessExpiresAt = 0;
  /** After a failed check, continuous mode waits until then; a scan the user asks for does not. */
  private livenessRetryAt = 0;

  constructor(
    private handlers: LoopHandlers,
    private readonly now: () => number = () => Date.now(),
  ) {}

  /** Start listening for page visibility. Safe to call again after detach (React StrictMode remounts). */
  attach(): void {
    if (this.attached) return;
    this.attached = true;
    document.addEventListener('visibilitychange', this.onVisibility);
  }

  /** Stop scanning, abort the request and stop listening. */
  detach(): void {
    this.stop();
    this.attached = false;
    document.removeEventListener('visibilitychange', this.onVisibility);
  }

  setHandlers(handlers: LoopHandlers): void {
    this.handlers = handlers;
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  getSnapshot = (): LoopSnapshot => this.snapshot;

  /** One scan of the current camera frame. */
  scanOnce = async (): Promise<void> => {
    const frame = this.handlers.captureFrame();
    if (!frame) {
      this.handlers.onError('The camera is not ready yet. Wait a moment and try again.');
      return;
    }
    this.streamId ??= newStreamId();
    await this.send(frame, this.streamId);
  };

  /** Scan a still image (upload). */
  scanFrame = (frame: Frame): Promise<void> => this.send(frame);

  setLive = (on: boolean): void => {
    if (!on) {
      this.stop();
      return;
    }
    this.streamId ??= newStreamId();
    this.set({ live: true });
    void this.tick();
  };

  stop = (): void => {
    this.clearTimer();
    this.seq++;
    this.abort?.abort();
    this.abort = null;
    this.inFlight = false;
    this.streamId = null;
    this.livenessExpiresAt = 0;
    this.livenessRetryAt = 0;
    this.set({ live: false, scanState: 'idle' });
  };

  private isLive(): boolean {
    return this.snapshot.live && this.attached;
  }

  private async send(frame: Frame, streamId?: string): Promise<void> {
    if (this.inFlight || this.now() < this.backoffUntil) return; // single flight, respect back-off
    this.inFlight = true;
    const seq = ++this.seq;
    const controller = new AbortController();
    this.abort = controller;
    this.set({ scanState: 'scanning' });
    try {
      if (streamId && this.now() >= this.livenessExpiresAt) {
        const verified = await this.ensureLiveness(streamId, controller.signal);
        if (seq !== this.seq || controller.signal.aborted) return;
        if (!verified) {
          this.set({ scanState: 'idle' });
          return;
        }
        frame = this.handlers.captureFrame() ?? frame; // the first one predates the challenge
      }
      let response = await recognitionApi.recognize(frame.dataUrl, controller.signal, streamId);
      if (seq !== this.seq) return; // stopped or superseded while waiting
      // Live mode gathers agreeing frames over its ticks; one scan has to send them itself (#92).
      for (let sent = 1; streamId && !this.isLive() && needsAnotherFrame(response, sent); sent++) {
        frame = this.handlers.captureFrame() ?? frame;
        response = await recognitionApi.recognize(frame.dataUrl, controller.signal, streamId);
        if (seq !== this.seq) return;
      }
      if (response.status === 'ok') {
        if (response.liveness?.status && response.liveness.status !== 'verified') {
          this.livenessExpiresAt = 0;
        } else if (streamId && response.liveness?.expires_in_seconds !== undefined) {
          this.extendLiveness(response.liveness.expires_in_seconds);
        }
        this.handlers.onResult({ result: response, frame });
      } else {
        this.backoffUntil = Math.max(this.backoffUntil, this.now() + DROPPED_BACKOFF_MS);
      }
      this.set({ scanState: 'idle' });
    } catch (error) {
      if (seq !== this.seq || (error instanceof DOMException && error.name === 'AbortError')) return;
      if (error instanceof ApiError && error.isBusy) {
        const seconds = error.options.retryAfter ?? DEFAULT_BACKOFF_S;
        this.backoffUntil = this.now() + Math.min(seconds * 1000, MAX_BACKOFF_MS);
        this.set({ scanState: 'backoff' });
        this.handlers.onError(`AARVI is busy. Scanning resumes in ${Math.ceil(seconds)} seconds.`);
      } else {
        this.set({ scanState: 'error' });
        this.handlers.onError(
          error instanceof ApiError ? error.message : 'AARVI couldn’t complete the scan. Try again.',
        );
      }
    } finally {
      if (seq === this.seq) {
        this.inFlight = false;
        this.abort = null;
      }
    }
  }

  private async ensureLiveness(streamId: string, signal: AbortSignal): Promise<boolean> {
    const challenge = await recognitionApi.startLiveness(streamId, signal);
    signal.throwIfAborted();
    this.handlers.onLivenessStatus('checking');
    this.handlers.onLivenessPrompt(challenge.prompt);
    const frames = await this.handlers.captureLivenessFrames(signal);
    signal.throwIfAborted();
    const result = await recognitionApi.verifyLiveness(streamId, challenge.challenge_id, frames, signal);
    signal.throwIfAborted();
    if (!result.verified) {
      this.livenessExpiresAt = 0;
      this.livenessRetryAt = this.now() + LIVENESS_RETRY_BACKOFF_MS;
      this.handlers.onLivenessStatus('rejected', result.message);
      return false;
    }
    this.livenessRetryAt = 0;
    this.extendLiveness(result.expires_in_seconds ?? 0);
    this.handlers.onLivenessStatus('verified');
    return true;
  }

  private extendLiveness(expiresInSeconds: number): void {
    this.livenessExpiresAt = this.now() + expiresInSeconds * 1000 - PROOF_EXPIRY_MARGIN_MS;
  }

  private async tick(): Promise<void> {
    if (!this.isLive() || document.hidden) return; // hidden: visibilitychange resumes it
    const startedAt = this.now();
    const frame = startedAt < this.livenessRetryAt ? null : this.handlers.captureFrame();
    if (frame) await this.send(frame, this.streamId ?? undefined);
    this.clearTimer();
    if (!this.isLive()) return;
    // The next frame goes only after this answer, at most every LIVE_INTERVAL_MS, never during back-off.
    const wait = Math.max(
      LIVE_INTERVAL_MS - (this.now() - startedAt),
      this.backoffUntil - this.now(),
      this.livenessRetryAt - this.now(),
      0,
    );
    this.timer = window.setTimeout(() => {
      this.timer = undefined;
      void this.tick();
    }, wait);
  }

  private readonly onVisibility = (): void => {
    if (document.hidden) {
      this.clearTimer();
    } else if (this.isLive() && this.timer === undefined && !this.inFlight) {
      void this.tick();
    }
  };

  private clearTimer(): void {
    if (this.timer !== undefined) window.clearTimeout(this.timer);
    this.timer = undefined;
  }

  private set(patch: Partial<LoopSnapshot>): void {
    const next = { ...this.snapshot, ...patch };
    if (next.live === this.snapshot.live && next.scanState === this.snapshot.scanState) return;
    this.snapshot = next;
    for (const listener of this.listeners) listener();
  }
}

/** True while a matched face still lacks agreeing frames, allowing one frame more than required. */
function needsAnotherFrame(response: RecognitionResponse, sent: number): boolean {
  return (
    response.status === 'ok' &&
    response.faces.some((f) => f.status === 'confirming' && sent <= (f.confirmation?.frames_required ?? 0))
  );
}

/** 32 hex characters, within the server's 8-64 `[A-Za-z0-9_-]` rule. */
function newStreamId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/** React binding: one loop per mounted page; unmounting stops it and aborts the request. */
export function useRecognitionLoop(handlers: LoopHandlers) {
  const [loop] = useState(() => new RecognitionLoop(handlers));
  useEffect(() => {
    loop.setHandlers(handlers);
  });
  useEffect(() => {
    loop.attach();
    return () => {
      loop.detach();
    };
  }, [loop]);
  const { scanState, live } = useSyncExternalStore(loop.subscribe, loop.getSnapshot, loop.getSnapshot);
  return {
    scanState,
    live,
    setLive: loop.setLive,
    scanOnce: loop.scanOnce,
    scanFrame: loop.scanFrame,
    stop: loop.stop,
  };
}
