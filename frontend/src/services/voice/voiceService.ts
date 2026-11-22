import { readStorage, writeStorage } from '@/lib/preferences';

import { WebSpeechEngine, type TtsEngine, type VoiceOption } from './engine';

/**
 * Spoken feedback for AARVI.
 *
 * Priorities decide what happens when a new announcement arrives while one is
 * being spoken:
 * - urgent (someone new entered the view, a repeat the user asked for):
 *   interrupts whatever is playing;
 * - normal (the result of a scan): interrupts another normal announcement,
 *   so the latest result wins, but waits behind an urgent one;
 * - low (status chatter such as "Camera ready"): dropped while anything plays.
 *
 * In "aria" mode nothing is spoken; the page puts the text in a polite live
 * region for the user's screen reader instead.
 */

export type SpeechPriority = 'low' | 'normal' | 'urgent';
export type FeedbackMode = 'webspeech' | 'aria';
export type VoiceStatus = 'ready' | 'speaking' | 'muted' | 'aria' | 'unavailable' | 'error';

export interface VoiceSettings {
  mode: FeedbackMode;
  rate: number;
  volume: number;
  voiceId: string | null;
  /** Minimum gap before the same message is spoken again (recognition policy). */
  cooldownMs: number;
}

export interface VoiceState {
  status: VoiceStatus;
  muted: boolean;
  settings: VoiceSettings;
  /** Last announcement (spoken or not): shown as "Latest update" and used by Repeat. */
  lastMessage: string;
  /** Increments for every announcement, so live regions re-announce identical text. */
  messageId: number;
  voices: VoiceOption[];
  available: boolean;
}

export const VOICE_KEYS = {
  mode: 'ai_person_audio_mode',
  rate: 'ai_person_speech_rate',
  cooldown: 'ai_person_speech_cooldown',
  volume: 'ai_person_speech_volume',
  voice: 'ai_person_speech_voice',
} as const;

/** Same option values as the classic page, so the stored strings stay compatible. */
export const RATE_OPTIONS = [0.8, 1.0, 1.2, 1.5] as const;
export const COOLDOWN_OPTIONS = [4000, 6000, 10000] as const;

const RANK: Record<SpeechPriority, number> = { low: 0, normal: 1, urgent: 2 };

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

export function loadVoiceSettings(): VoiceSettings {
  const rate = Number.parseFloat(readStorage(VOICE_KEYS.rate) ?? '');
  const cooldown = Number.parseInt(readStorage(VOICE_KEYS.cooldown) ?? '', 10);
  const volume = Number.parseFloat(readStorage(VOICE_KEYS.volume) ?? '');
  return {
    mode: readStorage(VOICE_KEYS.mode) === 'aria' ? 'aria' : 'webspeech',
    rate: Number.isFinite(rate) ? clamp(rate, 0.5, 2) : 1,
    cooldownMs: (COOLDOWN_OPTIONS as readonly number[]).includes(cooldown) ? cooldown : 6000,
    volume: Number.isFinite(volume) ? clamp(volume, 0, 1) : 1,
    voiceId: readStorage(VOICE_KEYS.voice) ?? null,
  };
}

export class VoiceService {
  private state: VoiceState;
  private readonly listeners = new Set<() => void>();
  private speakingPriority: SpeechPriority | null = null;
  private pending: { text: string; priority: SpeechPriority } | null = null;
  /** Ignores callbacks from utterances that were cancelled and replaced. */
  private utteranceSeq = 0;

  constructor(private readonly engine: TtsEngine = new WebSpeechEngine()) {
    const available = engine.isAvailable();
    const settings = loadVoiceSettings();
    this.state = {
      status: 'ready',
      muted: false,
      settings,
      lastMessage: '',
      messageId: 0,
      voices: available ? engine.voices() : [],
      available,
    };
    this.state = { ...this.state, status: this.idleStatus() };
    engine.onVoicesChanged(() => {
      this.update({ voices: engine.voices() });
    });
  }

  // ---- React integration (useSyncExternalStore) -----------------------------------------------
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  getSnapshot = (): VoiceState => this.state;

  // ---- Announcements --------------------------------------------------------------------------

  /** Record an announcement and speak it if the mode, mute state and priority allow. */
  announce(text: string, priority: SpeechPriority = 'normal'): void {
    const message = text.trim();
    if (!message) return;
    this.update({ lastMessage: message, messageId: this.state.messageId + 1 });
    if (!this.canSpeak()) return;

    if (this.speakingPriority !== null) {
      if (priority === 'low') return;
      if (RANK[priority] < RANK[this.speakingPriority]) {
        this.pending = { text: message, priority }; // wait behind the more important announcement
        return;
      }
    }
    this.pending = null;
    this.startSpeaking(message, priority);
  }

  /** Say the last announcement again, now. */
  repeat(): void {
    if (this.state.lastMessage) this.announce(this.state.lastMessage, 'urgent');
  }

  setMuted(muted: boolean): void {
    if (muted === this.state.muted) return;
    this.update({ muted });
    if (muted) this.stop();
    else {
      this.update({ status: this.idleStatus() });
      // Unmuting replays the latest result, as the classic page did.
      if (this.state.lastMessage && this.canSpeak()) this.startSpeaking(this.state.lastMessage, 'normal');
    }
  }

  /** Stop speaking and drop anything queued. */
  stop(): void {
    this.utteranceSeq++;
    this.pending = null;
    this.speakingPriority = null;
    this.engine.cancel();
    this.update({ status: this.idleStatus() });
  }

  // ---- Settings (persisted with the classic keys where they exist) -----------------------------

  setMode(mode: FeedbackMode): void {
    writeStorage(VOICE_KEYS.mode, mode);
    this.update({ settings: { ...this.state.settings, mode } });
    this.stop();
  }

  setRate(rate: number): void {
    const value = clamp(rate, 0.5, 2);
    writeStorage(VOICE_KEYS.rate, value.toFixed(1));
    this.update({ settings: { ...this.state.settings, rate: value } });
  }

  setVolume(volume: number): void {
    const value = clamp(volume, 0, 1);
    writeStorage(VOICE_KEYS.volume, String(value));
    this.update({ settings: { ...this.state.settings, volume: value } });
  }

  setVoice(voiceId: string | null): void {
    writeStorage(VOICE_KEYS.voice, voiceId ?? '');
    this.update({ settings: { ...this.state.settings, voiceId: voiceId === '' ? null : voiceId } });
  }

  setCooldown(cooldownMs: number): void {
    writeStorage(VOICE_KEYS.cooldown, String(cooldownMs));
    this.update({ settings: { ...this.state.settings, cooldownMs } });
  }

  // ---- Internals -------------------------------------------------------------------------------

  private canSpeak(): boolean {
    return this.state.available && !this.state.muted && this.state.settings.mode === 'webspeech';
  }

  private idleStatus(): VoiceStatus {
    if (this.state.settings.mode === 'aria') return 'aria';
    if (!this.state.available) return 'unavailable';
    if (this.state.muted) return 'muted';
    return 'ready';
  }

  private startSpeaking(text: string, priority: SpeechPriority): void {
    const seq = ++this.utteranceSeq;
    this.engine.cancel(); // one utterance at a time
    this.speakingPriority = priority;
    const { rate, volume, voiceId } = this.state.settings;
    const finish = (status: VoiceStatus) => {
      if (seq !== this.utteranceSeq) return;
      this.speakingPriority = null;
      this.update({ status });
      const next = this.pending;
      this.pending = null;
      if (next && this.canSpeak()) this.startSpeaking(next.text, next.priority);
    };
    try {
      this.engine.speak(text, {
        rate,
        volume,
        voiceId,
        onStart: () => {
          if (seq === this.utteranceSeq) this.update({ status: 'speaking' });
        },
        onEnd: () => {
          finish(this.idleStatus());
        },
        onError: () => {
          finish('error');
        },
      });
    } catch {
      finish('error');
    }
  }

  private update(patch: Partial<VoiceState>): void {
    this.state = { ...this.state, ...patch };
    for (const listener of this.listeners) listener();
  }
}

let shared: VoiceService | null = null;

/** One voice for the whole app, so two pages never talk over each other. */
export function getVoiceService(): VoiceService {
  shared ??= new VoiceService();
  return shared;
}

/** Tests only: replace the shared service. */
export function setVoiceServiceForTests(service: VoiceService | null): void {
  shared = service;
}
