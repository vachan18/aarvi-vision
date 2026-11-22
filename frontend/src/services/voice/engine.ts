/**
 * Text-to-speech engines. The voice service talks to this interface so a local
 * or offline engine (served by the backend) can be added later without touching
 * the UI. Today only the browser's Web Speech engine exists; nothing in the app
 * claims offline speech.
 */

export interface VoiceOption {
  id: string;
  name: string;
  lang: string;
  /** True when the browser says the voice runs on this device (no network). */
  local: boolean;
}

export interface SpeakOptions {
  rate: number;
  volume: number;
  voiceId: string | null;
  onStart: () => void;
  onEnd: () => void;
  onError: () => void;
}

export interface TtsEngine {
  readonly id: string;
  isAvailable(): boolean;
  voices(): VoiceOption[];
  /** Voices often load asynchronously; returns an unsubscribe function. */
  onVoicesChanged(listener: () => void): () => void;
  speak(text: string, options: SpeakOptions): void;
  cancel(): void;
}

export class WebSpeechEngine implements TtsEngine {
  readonly id = 'web-speech';

  isAvailable(): boolean {
    return (
      typeof window !== 'undefined' && 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window
    );
  }

  voices(): VoiceOption[] {
    if (!this.isAvailable()) return [];
    return window.speechSynthesis.getVoices().map((voice) => ({
      id: voice.voiceURI,
      name: voice.name,
      lang: voice.lang,
      local: voice.localService,
    }));
  }

  onVoicesChanged(listener: () => void): () => void {
    if (!this.isAvailable()) return () => undefined;
    window.speechSynthesis.addEventListener('voiceschanged', listener);
    return () => {
      window.speechSynthesis.removeEventListener('voiceschanged', listener);
    };
  }

  speak(text: string, options: SpeakOptions): void {
    const synth = window.speechSynthesis;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = options.rate;
    utterance.volume = options.volume;
    utterance.pitch = 1;
    const voice = options.voiceId ? synth.getVoices().find((v) => v.voiceURI === options.voiceId) : undefined;
    if (voice) {
      utterance.voice = voice;
      utterance.lang = voice.lang;
    } else {
      utterance.lang = 'en-US';
    }
    utterance.onstart = options.onStart;
    utterance.onend = options.onEnd;
    // Cancelling an utterance fires "interrupted"/"canceled": that is not a failure.
    utterance.onerror = (event) => {
      if (event.error === 'interrupted' || event.error === 'canceled') options.onEnd();
      else options.onError();
    };
    synth.speak(utterance);
  }

  cancel(): void {
    if (this.isAvailable()) window.speechSynthesis.cancel();
  }
}
