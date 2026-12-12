import { useEffect, useState, useSyncExternalStore } from 'react';

import { ApiError } from '@/services/api/client';
import { recognitionApi, type RecognitionResult } from '@/services/api/recognition';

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
 * Continuous mode tags its frames with one random stream id per session, so the server confirms a
 * name only after several agreeing frames (#92). Single scans and uploads go without one and are
 * answered from their one frame.
 */

export const LIVE_INTERVAL_MS = 1200;
export const DROPPED_BACKOFF_MS = 600;
const DEFAULT_BACKOFF_S = 2;
const MAX_BACKOFF_MS = 10_000;

export type ScanState = 'idle' | 'scanning' | 'backoff' | 'error';

export interface ScanOutcome {
  result: RecognitionResult;
  frame: Frame;
}

export interface LoopHandlers {
  /** Returns the current camera frame, or null when there is none yet. */
  captureFrame: () => Frame | null;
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
    await this.send(frame);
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
      const response = await recognitionApi.recognize(frame.dataUrl, controller.signal, streamId);
      if (seq !== this.seq) return; // stopped or superseded while waiting
      if (response.status === 'ok') {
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

  private async tick(): Promise<void> {
    if (!this.isLive() || document.hidden) return; // hidden: visibilitychange resumes it
    const startedAt = this.now();
    const frame = this.handlers.captureFrame();
    if (frame) await this.send(frame, this.streamId ?? undefined);
    this.clearTimer();
    if (!this.isLive()) return;
    // The next frame goes only after this answer, at most every LIVE_INTERVAL_MS, never during back-off.
    const wait = Math.max(LIVE_INTERVAL_MS - (this.now() - startedAt), this.backoffUntil - this.now(), 0);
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
