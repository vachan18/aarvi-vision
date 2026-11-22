import { describe, expect, it, vi } from 'vitest';

import type { SpeakOptions, TtsEngine } from './engine';
import { VoiceService } from './voiceService';

/** An engine that records utterances and lets the test decide when each one ends. */
class FakeEngine implements TtsEngine {
  readonly id = 'fake';
  spoken: { text: string; options: SpeakOptions }[] = [];
  cancel = vi.fn();
  constructor(private readonly available = true) {}
  isAvailable() {
    return this.available;
  }
  voices() {
    return [{ id: 'v1', name: 'Test voice', lang: 'en-GB', local: true }];
  }
  onVoicesChanged() {
    return () => undefined;
  }
  speak(text: string, options: SpeakOptions) {
    this.spoken.push({ text, options });
    options.onStart();
  }
  finishLast() {
    this.spoken.at(-1)!.options.onEnd();
  }
  texts() {
    return this.spoken.map((s) => s.text);
  }
}

describe('VoiceService', () => {
  it('speaks an announcement with the saved rate, volume and voice', () => {
    localStorage.setItem('ai_person_speech_rate', '1.2');
    localStorage.setItem('ai_person_speech_volume', '0.5');
    localStorage.setItem('ai_person_speech_voice', 'v1');
    const engine = new FakeEngine();
    const voice = new VoiceService(engine);
    voice.announce('Recognized Alice.');
    expect(engine.texts()).toEqual(['Recognized Alice.']);
    expect(engine.spoken[0]!.options).toMatchObject({ rate: 1.2, volume: 0.5, voiceId: 'v1' });
    expect(voice.getSnapshot().status).toBe('speaking');
    engine.finishLast();
    expect(voice.getSnapshot().status).toBe('ready');
  });

  it('lets the latest scan result interrupt the previous one (normal over normal)', () => {
    const engine = new FakeEngine();
    const voice = new VoiceService(engine);
    voice.announce('Person not recognized.');
    voice.announce('Recognized Alice.');
    expect(engine.texts()).toEqual(['Person not recognized.', 'Recognized Alice.']);
    expect(engine.cancel).toHaveBeenCalled();
  });

  it('queues a normal result behind an urgent announcement, then plays it', () => {
    const engine = new FakeEngine();
    const voice = new VoiceService(engine);
    voice.announce('Bob entered the view.', 'urgent');
    voice.announce('Recognized Bob.', 'normal');
    expect(engine.texts()).toEqual(['Bob entered the view.']);
    engine.finishLast();
    expect(engine.texts()).toEqual(['Bob entered the view.', 'Recognized Bob.']);
  });

  it('drops low-priority chatter while something is being said', () => {
    const engine = new FakeEngine();
    const voice = new VoiceService(engine);
    voice.announce('Recognized Alice.');
    voice.announce('Camera ready.', 'low');
    expect(engine.texts()).toEqual(['Recognized Alice.']);
    expect(voice.getSnapshot().lastMessage).toBe('Camera ready.');
  });

  it('repeats the last message on request, interrupting', () => {
    const engine = new FakeEngine();
    const voice = new VoiceService(engine);
    voice.announce('Recognized Alice.');
    voice.repeat();
    expect(engine.texts()).toEqual(['Recognized Alice.', 'Recognized Alice.']);
  });

  it('stays silent while muted but keeps the message, and replays it when unmuted', () => {
    const engine = new FakeEngine();
    const voice = new VoiceService(engine);
    voice.setMuted(true);
    voice.announce('Recognized Alice.');
    expect(engine.texts()).toEqual([]);
    expect(voice.getSnapshot()).toMatchObject({ status: 'muted', lastMessage: 'Recognized Alice.' });
    voice.setMuted(false);
    expect(engine.texts()).toEqual(['Recognized Alice.']);
  });

  it('never speaks in screen-reader (aria) mode and stores the classic key', () => {
    const engine = new FakeEngine();
    const voice = new VoiceService(engine);
    voice.setMode('aria');
    voice.announce('Recognized Alice.');
    expect(engine.texts()).toEqual([]);
    expect(voice.getSnapshot().status).toBe('aria');
    expect(localStorage.getItem('ai_person_audio_mode')).toBe('aria');
  });

  it('reports speech as unavailable when the browser has no engine', () => {
    const voice = new VoiceService(new FakeEngine(false));
    voice.announce('Recognized Alice.');
    expect(voice.getSnapshot()).toMatchObject({ status: 'unavailable', available: false });
  });

  it('bumps messageId even for identical text so live regions re-announce it', () => {
    const voice = new VoiceService(new FakeEngine());
    voice.announce('Recognized Alice.');
    const first = voice.getSnapshot().messageId;
    voice.announce('Recognized Alice.');
    expect(voice.getSnapshot().messageId).toBe(first + 1);
  });

  it('persists the rate as the same strings the classic select uses', () => {
    const voice = new VoiceService(new FakeEngine());
    voice.setRate(1);
    expect(localStorage.getItem('ai_person_speech_rate')).toBe('1.0');
    voice.setCooldown(10000);
    expect(localStorage.getItem('ai_person_speech_cooldown')).toBe('10000');
  });
});
