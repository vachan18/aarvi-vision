import { describe, expect, it, vi } from 'vitest';

import { calculatePan, ChimePlayer, CHIME_COOLDOWN_MS, loadChimeSettings } from './chimes';

function fakeContext() {
  const node = () => ({
    connect: vi.fn(),
    gain: {
      setValueAtTime: vi.fn(),
      linearRampToValueAtTime: vi.fn(),
      exponentialRampToValueAtTime: vi.fn(),
    },
    pan: { setValueAtTime: vi.fn() },
    frequency: { setValueAtTime: vi.fn() },
    start: vi.fn(),
    stop: vi.fn(),
    type: '',
  });
  const panners: ReturnType<typeof node>[] = [];
  const oscillators: ReturnType<typeof node>[] = [];
  const ctx = {
    state: 'running',
    currentTime: 0,
    destination: {},
    resume: vi.fn(() => Promise.resolve()),
    createGain: vi.fn(node),
    createOscillator: vi.fn(() => {
      const o = node();
      oscillators.push(o);
      return o;
    }),
    createStereoPanner: vi.fn(() => {
      const p = node();
      panners.push(p);
      return p;
    }),
  };
  return { ctx: ctx as unknown as AudioContext, panners, oscillators };
}

describe('calculatePan', () => {
  it('maps the face centre to a left/right pan clamped to ±0.8', () => {
    expect(calculatePan(0, 100, 1000)).toBeCloseTo(-0.72);
    expect(calculatePan(450, 100, 1000)).toBeCloseTo(0);
    expect(calculatePan(900, 100, 1000)).toBeCloseTo(0.72);
    expect(calculatePan(-500, 10, 1000)).toBe(-0.8);
    expect(calculatePan(10, 10, 0)).toBe(0);
  });
});

describe('ChimePlayer', () => {
  it('plays a two-tone chime for a match, panned, and respects the per-person cooldown', () => {
    let now = 10_000;
    const { ctx, panners, oscillators } = fakeContext();
    const player = new ChimePlayer(
      () => now,
      () => ctx,
    );

    expect(player.playMatch(7, 0.5)).toBe(true);
    expect(oscillators).toHaveLength(2);
    expect(panners[0]!.pan.setValueAtTime).toHaveBeenCalledWith(0.5, 0);

    now += CHIME_COOLDOWN_MS - 1;
    expect(player.playMatch(7)).toBe(false);
    expect(player.playMatch(8)).toBe(true); // a different person is not throttled
    now += 1;
    expect(player.playMatch(7)).toBe(true);
  });

  it('plays a single soft tone for an unknown person', () => {
    const { ctx, oscillators } = fakeContext();
    const player = new ChimePlayer(
      () => 0,
      () => ctx,
    );
    expect(player.playUnknown(-0.3)).toBe(true);
    expect(oscillators).toHaveLength(1);
  });

  it('stays silent when chimes are turned off with the shared setting', () => {
    localStorage.setItem('ai_person_chimes_enabled', 'false');
    const { ctx, oscillators } = fakeContext();
    expect(
      new ChimePlayer(
        () => 0,
        () => ctx,
      ).playMatch(1),
    ).toBe(false);
    expect(oscillators).toHaveLength(0);
  });

  it('reads the classic volume key and clamps it', () => {
    localStorage.setItem('ai_person_chimes_volume', '3');
    expect(loadChimeSettings()).toEqual({ enabled: true, volume: 1 });
  });
});
