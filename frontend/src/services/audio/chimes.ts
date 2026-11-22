import { readStorage, writeStorage } from '@/lib/preferences';

/**
 * Recognition chimes synthesised with the Web Audio API (port of
 * app/static/js/audio_feedback.js, [C15] #40 and [K1] #98): an ascending C5→G5
 * chime for a recognised person, a soft E♭4 tone for an unknown one, panned
 * left or right by where the face is in the frame. Same storage keys, same
 * 6-second cooldown per person.
 */

export const CHIME_KEYS = { enabled: 'ai_person_chimes_enabled', volume: 'ai_person_chimes_volume' } as const;
export const CHIME_COOLDOWN_MS = 6000;
const MAX_PAN = 0.8;

/** Stereo pan from a face box: P = ((x + w/2) / W - 0.5) * 1.6, clamped to ±0.8. */
export function calculatePan(boxX: number, boxWidth: number, frameWidth: number): number {
  if (!frameWidth || frameWidth <= 0) return 0;
  const raw = ((boxX + boxWidth / 2) / frameWidth - 0.5) * 1.6;
  return Math.max(-MAX_PAN, Math.min(MAX_PAN, raw));
}

export function loadChimeSettings(): { enabled: boolean; volume: number } {
  const storedVolume = Number.parseFloat(readStorage(CHIME_KEYS.volume) ?? '');
  return {
    enabled: readStorage(CHIME_KEYS.enabled) !== 'false',
    volume: Number.isFinite(storedVolume) ? Math.max(0, Math.min(1, storedVolume)) : 0.7,
  };
}

type AudioContextCtor = typeof AudioContext;

export class ChimePlayer {
  private ctx: AudioContext | null = null;
  private readonly lastPlayed = new Map<string, number>();

  constructor(
    private readonly now: () => number = () => Date.now(),
    private readonly createContext: () => AudioContext | null = () => {
      // Missing in some browsers and test runners, whatever the DOM types say.
      const w = window as Window & { AudioContext?: AudioContextCtor; webkitAudioContext?: AudioContextCtor };
      const Ctor = w.AudioContext ?? w.webkitAudioContext;
      return Ctor ? new Ctor() : null;
    },
  ) {}

  /** Browsers start audio suspended until a user gesture; call from a click or key handler. */
  unlock(): void {
    const ctx = this.context();
    if (ctx?.state === 'suspended') void ctx.resume();
  }

  playMatch(personId: number | string | null, pan = 0): boolean {
    return this.play(`person:${personId ?? 'default'}`, pan, 0.35, [
      { freq: 523.25, start: 0, peak: 0.8, end: 0.35 },
      { freq: 783.99, start: 0.09, peak: 1, end: 0.55 },
    ]);
  }

  playUnknown(pan = 0): boolean {
    return this.play('unknown', pan, 0.22, [{ freq: 311.13, start: 0, peak: 0.6, end: 0.38 }]);
  }

  private context(): AudioContext | null {
    this.ctx ??= this.createContext();
    return this.ctx;
  }

  private play(
    key: string,
    pan: number,
    level: number,
    tones: { freq: number; start: number; peak: number; end: number }[],
  ): boolean {
    const { enabled, volume } = loadChimeSettings();
    if (!enabled || volume <= 0) return false;
    const now = this.now();
    const last = this.lastPlayed.get(key);
    if (last !== undefined && now - last < CHIME_COOLDOWN_MS) return false;
    this.lastPlayed.set(key, now);

    const ctx = this.context();
    if (!ctx) return false;
    if (ctx.state === 'suspended') void ctx.resume();
    const t = ctx.currentTime;

    const master = ctx.createGain();
    master.gain.setValueAtTime(volume * level, t);
    if (typeof ctx.createStereoPanner === 'function') {
      const panner = ctx.createStereoPanner();
      panner.pan.setValueAtTime(Math.max(-MAX_PAN, Math.min(MAX_PAN, pan || 0)), t);
      master.connect(panner);
      panner.connect(ctx.destination);
    } else {
      master.connect(ctx.destination);
    }

    for (const tone of tones) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(tone.freq, t + tone.start);
      gain.gain.setValueAtTime(0, t + tone.start);
      gain.gain.linearRampToValueAtTime(tone.peak, t + tone.start + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.001, t + tone.end);
      osc.connect(gain);
      gain.connect(master);
      osc.start(t + tone.start);
      osc.stop(t + tone.end + 0.01);
    }
    return true;
  }
}

export function saveChimeSettings(settings: { enabled?: boolean; volume?: number }): void {
  if (settings.enabled !== undefined) writeStorage(CHIME_KEYS.enabled, String(settings.enabled));
  if (settings.volume !== undefined)
    writeStorage(CHIME_KEYS.volume, String(Math.max(0, Math.min(1, settings.volume))));
}
