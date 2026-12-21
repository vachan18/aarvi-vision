import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ResultsPanel } from './components/ResultsPanel';
import { BlinkDetector, type FaceBlinks } from './useEyeBlink';

class FakeWorker {
  static last: FakeWorker | null = null;
  private readonly listeners = new Map<string, ((event: MessageEvent) => void)[]>();
  posted: unknown[] = [];

  constructor() {
    FakeWorker.last = this;
  }

  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  postMessage(message: unknown) {
    this.posted.push(message);
  }

  terminate = vi.fn();

  /** The generation the detector sent with `initialize`; replies must echo it. */
  get generation(): number {
    return (this.posted[0] as { generation: number }).generation;
  }

  emit(data: Record<string, unknown>) {
    data = { generation: this.generation, ...data };
    for (const listener of this.listeners.get('message') ?? []) listener({ data } as MessageEvent);
  }
}

afterEach(() => {
  vi.unstubAllGlobals();
  FakeWorker.last = null;
});

describe('BlinkDetector', () => {
  it('orders per-face blink counts left to right and keeps the session total', () => {
    vi.stubGlobal('Worker', FakeWorker);
    const detector = new BlinkDetector();
    detector.start(document.createElement('video'));
    const worker = FakeWorker.last;
    expect(worker).not.toBeNull();

    worker?.emit({ type: 'ready' });
    worker?.emit({
      type: 'result',
      facesCount: 2,
      blinkCount: 7,
      faces: [
        { trackId: 4, blinkCount: 2, x: 0.8 },
        { trackId: 9, blinkCount: 5, x: 0.2 },
      ],
    });

    const snapshot = detector.getSnapshot();
    expect(snapshot.count).toBe(7);
    expect(snapshot.faces).toEqual([
      { trackId: 9, count: 5 },
      { trackId: 4, count: 2 },
    ]);
    detector.stop();
  });

  it('accepts a result without per-face counts', () => {
    vi.stubGlobal('Worker', FakeWorker);
    const detector = new BlinkDetector();
    detector.start(document.createElement('video'));
    FakeWorker.last?.emit({ type: 'ready' });
    FakeWorker.last?.emit({ type: 'result', facesCount: 1, blinkCount: 3 });

    expect(detector.getSnapshot()).toMatchObject({ count: 3, faces: [] });
    detector.stop();
  });
});

describe('ResultsPanel blink section', () => {
  const renderPanel = (faces: FaceBlinks[], count = 4) =>
    render(
      <ResultsPanel
        result={null}
        cameraOn
        scanning={false}
        blink={{ enabled: true, onToggle: vi.fn(), count, faces, status: 'Detecting.' }}
      />,
    );

  it('lists blinks per face when two or more faces are in view', () => {
    renderPanel([
      { trackId: 2, count: 1 },
      { trackId: 1, count: 3 },
    ]);
    const items = screen.getAllByRole('listitem', { hidden: true }).map((item) => item.textContent);
    expect(items).toEqual(['Face 1: 1 blink', 'Face 2: 3 blinks']);
  });

  it('shows only the total for a single face', () => {
    renderPanel([{ trackId: 1, count: 4 }]);
    expect(screen.queryByText('Blinks per face, left to right')).toBeNull();
  });

  it('uses the singular for a total of one blink', () => {
    renderPanel([], 1);
    expect(screen.getByText(/this camera session/).textContent).toBe('1 blink this camera session');
  });

  it('uses the plural for other totals', () => {
    renderPanel([], 0);
    expect(screen.getByText(/this camera session/).textContent).toBe('0 blinks this camera session');
  });
});
