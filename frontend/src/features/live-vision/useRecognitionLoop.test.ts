import { act, renderHook } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Frame } from './frames';
import { DROPPED_BACKOFF_MS, LIVE_INTERVAL_MS, useRecognitionLoop } from './useRecognitionLoop';

const FRAME: Frame = { dataUrl: 'data:image/jpeg;base64,AAAA', width: 640, height: 480 };
const OK = { status: 'ok', faces_count: 0, faces: [], processing_time_ms: 12 };
const CHALLENGE = {
  status: 'ok',
  challenge_id: 'a'.repeat(32),
  action: 'turn_head',
  prompt: 'Turn your head.',
  expires_in_seconds: 20,
};
const VERIFIED = { status: 'ok', verified: true, expires_in_seconds: 8 };

/** One matched face whose name is, or is not yet, confirmed over enough frames (#92). */
function faceAnswer(state: 'pending' | 'confirmed') {
  const confirmed = state === 'confirmed';
  return {
    ...OK,
    faces_count: 1,
    faces: [
      {
        box: { x: 0, y: 0, width: 100, height: 100 },
        status: 'recognized',
        person_id: 1,
        name: 'Ada',
        similarity: 0.9,
        confirmation: {
          state,
          person_id: confirmed ? 1 : null,
          name: confirmed ? 'Ada' : null,
          frames_agreeing: confirmed ? 2 : 1,
          frames_required: 2,
        },
      },
    ],
    liveness: { status: 'verified' },
  };
}

/** A fake /api/recognize whose answers the test releases one by one. */
function fakeServer() {
  const pending: { resolve: (r: Response) => void; signal: AbortSignal | null; url: string }[] = [];
  let inFlight = 0;
  let maxInFlight = 0;
  let calls = 0;
  const fetchMock = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    calls++;
    inFlight++;
    maxInFlight = Math.max(maxInFlight, inFlight);
    return new Promise<Response>((resolve, reject) => {
      const signal = init?.signal ?? null;
      signal?.addEventListener('abort', () => {
        inFlight--;
        reject(new DOMException('aborted', 'AbortError'));
      });
      pending.push({
        resolve: (r) => {
          inFlight--;
          resolve(r);
        },
        signal,
        url: typeof url === 'string' ? url : url instanceof Request ? url.url : url.href,
      });
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return {
    get calls() {
      return calls;
    },
    get maxInFlight() {
      return maxInFlight;
    },
    get lastUrl() {
      return pending.at(-1)?.url;
    },
    get pendingCount() {
      return pending.length;
    },
    async answer(body?: unknown, status = 200, headers: Record<string, string> = {}) {
      const next = pending.shift();
      if (!next) throw new Error('no request pending');
      const responseBody =
        body ??
        (next.url.includes('/api/liveness/challenge')
          ? CHALLENGE
          : next.url.includes('/api/liveness/verify')
            ? VERIFIED
            : OK);
      await act(async () => {
        next.resolve(
          new Response(JSON.stringify(responseBody), {
            status,
            headers: { 'Content-Type': 'application/json', ...headers },
          }),
        );
        await Promise.resolve();
      });
    },
  };
}

function setup(captureFrame: () => Frame | null = () => FRAME) {
  const onResult = vi.fn();
  const onError = vi.fn();
  const onLivenessPrompt = vi.fn();
  const onLivenessStatus = vi.fn();
  const hook = renderHook(() =>
    useRecognitionLoop({
      captureFrame,
      captureLivenessFrames: () => Promise.resolve(Array<string>(16).fill(FRAME.dataUrl)),
      onLivenessPrompt,
      onLivenessStatus,
      onResult,
      onError,
    }),
  );
  return { hook, onResult, onError, onLivenessStatus };
}

async function answerLiveness(server: ReturnType<typeof fakeServer>) {
  await server.answer();
  await act(async () => {
    for (let index = 0; index < 5; index++) await Promise.resolve();
  });
  await server.answer();
  await act(async () => {
    for (let index = 0; index < 5; index++) await Promise.resolve();
  });
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('useRecognitionLoop', () => {
  it('scans once and reports the result', async () => {
    const server = fakeServer();
    const { hook, onResult } = setup();
    await act(async () => {
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    expect(hook.result.current.scanState).toBe('scanning');
    await answerLiveness(server);
    await server.answer();
    expect(onResult).toHaveBeenCalledWith({ result: OK, frame: FRAME });
    expect(hook.result.current.scanState).toBe('idle');
  });

  it('never has two requests in flight, even when asked twice', async () => {
    const server = fakeServer();
    const { hook } = setup();
    await act(async () => {
      void hook.result.current.scanOnce();
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    expect(server.calls).toBe(1);
    await answerLiveness(server);
    expect(server.calls).toBe(3);
    await server.answer();
  });

  it('in continuous mode sends the next frame only after the answer, paced by the interval', async () => {
    const server = fakeServer();
    const { hook } = setup();
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    expect(server.calls).toBe(1);

    await advance(LIVE_INTERVAL_MS * 3); // no answer yet: nothing else is sent
    expect(server.calls).toBe(1);

    await answerLiveness(server);
    expect(server.calls).toBe(3);
    await server.answer();
    await advance(0);
    expect(server.calls).toBe(4); // the interval already elapsed while waiting
    await server.answer();
    await advance(LIVE_INTERVAL_MS - 10);
    expect(server.calls).toBe(4);
    await advance(10);
    expect(server.calls).toBe(5);
    expect(server.maxInFlight).toBe(1);

    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('honours Retry-After on 429 before scanning again', async () => {
    const server = fakeServer();
    const { hook, onError } = setup();
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await answerLiveness(server);
    await server.answer({ status: 'error', error: { code: 429, message: 'Too many requests' } }, 429, {
      'Retry-After': '3',
    });
    expect(onError).toHaveBeenCalledWith('AARVI is busy. Scanning resumes in 3 seconds.');
    expect(hook.result.current.scanState).toBe('backoff');

    await advance(2900);
    expect(server.calls).toBe(3);
    await advance(200);
    expect(server.calls).toBe(4);
    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('backs off on 503 recognition_busy like a 429 (#148)', async () => {
    const server = fakeServer();
    const { hook, onError } = setup();
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await answerLiveness(server);
    await server.answer(
      { status: 'error', error: { code: 503, reason: 'recognition_busy', message: 'AARVI is busy.' } },
      503,
      { 'Retry-After': '3' },
    );
    expect(onError).toHaveBeenCalledWith('AARVI is busy. Scanning resumes in 3 seconds.');
    expect(hook.result.current.scanState).toBe('backoff');

    await advance(2900);
    expect(server.calls).toBe(3);
    await advance(200);
    expect(server.calls).toBe(4);
    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('ignores frames the server dropped', async () => {
    const server = fakeServer();
    const { hook, onResult } = setup();
    await act(async () => {
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    await answerLiveness(server);
    await server.answer({ status: 'dropped', message: 'Frame dropped due to backpressure.' });
    expect(onResult).not.toHaveBeenCalled();
  });

  it('does not recognize after the server rejects the randomized action', async () => {
    const server = fakeServer();
    const { hook, onResult } = setup();
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await server.answer();
    await act(async () => {
      for (let index = 0; index < 5; index++) await Promise.resolve();
    });
    await server.answer({ status: 'ok', verified: false });
    expect(server.calls).toBe(2);
    expect(onResult).not.toHaveBeenCalled();
    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('passes on why the check failed, and lets the user retry at once', async () => {
    const server = fakeServer();
    const { hook, onLivenessStatus } = setup();
    const scan = () =>
      act(async () => {
        void hook.result.current.scanOnce();
        await Promise.resolve();
      });
    await scan();
    await server.answer();
    await advance(0);
    await server.answer({ status: 'ok', verified: false, reason: 'too_far', message: 'Please move closer.' });
    expect(onLivenessStatus).toHaveBeenLastCalledWith('rejected', 'Please move closer.');

    await scan();
    expect(server.calls).toBe(3);
    expect(server.lastUrl).toContain('/api/liveness/challenge');
  });

  it('continuous mode waits 5 s after a failed check, also when the page becomes visible', async () => {
    const server = fakeServer();
    const { hook } = setup();
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await server.answer();
    await advance(0);
    await server.answer({ status: 'ok', verified: false });
    await advance(4000);
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await advance(900);
    expect(server.calls).toBe(2);
    await advance(200);
    expect(server.calls).toBe(3);
    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('asks for no new live check while the server keeps renewing the proof', async () => {
    const server = fakeServer();
    const { hook } = setup();
    const renewed = { ...OK, liveness: { status: 'verified', expires_in_seconds: 8 } };
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await answerLiveness(server);
    await server.answer(renewed);
    for (let index = 0; index < 10; index++) {
      await advance(LIVE_INTERVAL_MS); // 12 s in all, longer than one proof
      expect(server.lastUrl).toContain('/api/recognize');
      await server.answer(renewed);
    }
    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('one scan keeps sending fresh frames until the server confirms the name', async () => {
    const server = fakeServer();
    const { hook, onResult } = setup();
    await act(async () => {
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    await answerLiveness(server);
    await server.answer(faceAnswer('pending'));
    expect(onResult).not.toHaveBeenCalled();
    expect(server.calls).toBe(4);
    await server.answer(faceAnswer('confirmed'));

    expect(onResult).toHaveBeenCalledTimes(1);
    expect(onResult.mock.calls[0]?.[0]).toMatchObject({
      result: { faces: [{ status: 'recognized', name: 'Ada' }] },
    });
    expect(hook.result.current.scanState).toBe('idle');
  });

  it('one scan stops after a bounded number of frames when no name is confirmed', async () => {
    const server = fakeServer();
    const { hook, onResult } = setup();
    await act(async () => {
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    await answerLiveness(server);
    for (let index = 0; index < 3; index++) await server.answer(faceAnswer('pending'));

    expect(server.calls).toBe(5); // challenge, verify, then frames_required + 1 frames
    expect(server.pendingCount).toBe(0);
    expect(onResult).toHaveBeenCalledTimes(1);
  });

  it('recognizes a frame captured after the live check, not the one from before it', async () => {
    const server = fakeServer();
    const fresh: Frame = { ...FRAME, dataUrl: 'data:image/jpeg;base64,BBBB' };
    const captureFrame = vi.fn(() => fresh).mockReturnValueOnce(FRAME);
    const { hook, onResult } = setup(captureFrame);
    await act(async () => {
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    await answerLiveness(server);
    await server.answer();
    expect(onResult).toHaveBeenCalledWith({ result: OK, frame: fresh });
  });

  it('renews the live check shortly before the server proof expires', async () => {
    const server = fakeServer();
    const { hook } = setup();
    await act(async () => {
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    await answerLiveness(server);
    await server.answer();
    await advance(7500); // the proof lasts 8 s on the server, whose clock started earlier
    await act(async () => {
      void hook.result.current.scanOnce();
      await Promise.resolve();
    });
    expect(server.lastUrl).toContain('/api/liveness/challenge');
    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('stopping aborts the request and ignores any late answer', async () => {
    const server = fakeServer();
    const { hook, onResult } = setup();
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await answerLiveness(server);
    act(() => {
      hook.result.current.setLive(false);
    });
    await advance(LIVE_INTERVAL_MS * 5);
    expect(server.calls).toBe(3);
    expect(onResult).not.toHaveBeenCalled();
    expect(hook.result.current.live).toBe(false);
  });

  it('pauses while the page is hidden and resumes when it is visible again', async () => {
    const server = fakeServer();
    const { hook } = setup();
    const hidden = vi.spyOn(document, 'hidden', 'get');
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    hidden.mockReturnValue(true);
    document.dispatchEvent(new Event('visibilitychange'));
    await answerLiveness(server);
    await server.answer();
    await advance(LIVE_INTERVAL_MS * 4);
    expect(server.calls).toBe(3);

    hidden.mockReturnValue(false);
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'));
      await Promise.resolve();
    });
    expect(server.calls).toBe(4);
    act(() => {
      hook.result.current.setLive(false);
    });
  });

  it('keeps working after a StrictMode-style unmount and remount', async () => {
    const server = fakeServer();
    const onResult = vi.fn();
    const hook = renderHook(
      () =>
        useRecognitionLoop({
          captureFrame: () => FRAME,
          captureLivenessFrames: () => Promise.resolve(Array<string>(16).fill(FRAME.dataUrl)),
          onLivenessPrompt: vi.fn(),
          onLivenessStatus: vi.fn(),
          onResult,
          onError: vi.fn(),
        }),
      {
        wrapper: StrictMode,
      },
    );
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await answerLiveness(server);
    expect(server.calls).toBe(3);
    await server.answer();
    await advance(LIVE_INTERVAL_MS);
    expect(server.calls).toBe(4);
    act(() => {
      hook.result.current.setLive(false);
    });
    hook.unmount();
  });

  it('backs off briefly when the server drops a frame under backpressure', async () => {
    const server = fakeServer();
    const { hook, onResult } = setup();
    await act(async () => {
      hook.result.current.setLive(true);
      await Promise.resolve();
    });
    await answerLiveness(server);
    expect(server.calls).toBe(3);

    // Server sheds the frame after 1000ms; next tick waits DROPPED_BACKOFF_MS rather than 200ms.
    await advance(1000);
    await server.answer({ status: 'dropped', message: 'busy' });
    expect(onResult).not.toHaveBeenCalled();

    await advance(DROPPED_BACKOFF_MS - 50);
    expect(server.calls).toBe(3);
    await advance(50);
    expect(server.calls).toBe(4);

    await server.answer();
    act(() => {
      hook.result.current.setLive(false);
    });
  });
});
