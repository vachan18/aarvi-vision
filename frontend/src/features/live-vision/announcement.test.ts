import { describe, expect, it } from 'vitest';

import type { Face, RecognitionResult } from '@/services/api/recognition';

import {
  CHANGE_GAP_MS,
  decideAnnouncement,
  generateAnnouncement,
  INITIAL_ANNOUNCEMENT_STATE,
} from './announcement';

const box = { x: 10, y: 10, width: 100, height: 100 };
const face = (overrides: Partial<Face>): Face => ({
  box,
  status: 'unknown',
  person_id: null,
  name: 'Unknown',
  similarity: 0.1,
  expression: { status: 'classified', label: 'happy', confidence: 0.8, scores: {} },
  ...overrides,
});
const result = (faces: Face[]): RecognitionResult => ({
  status: 'ok',
  faces_count: faces.length,
  faces,
  processing_time_ms: 42,
});

const alice = face({ status: 'recognized', person_id: 1, name: 'Alice', similarity: 0.62 });
const bob = face({ status: 'recognized', person_id: 2, name: 'Bob', similarity: 0.55, expression: null });

describe('generateAnnouncement (same wording as recognition.js)', () => {
  it('names a recognized person with an honest expression estimate', () => {
    expect(generateAnnouncement(result([alice]), false)).toBe(
      'Recognized Alice. Estimated visible expression: smiling.',
    );
  });

  it('says when a person is not recognized or uncertain', () => {
    expect(generateAnnouncement(result([face({ expression: null })]), false)).toBe('Person not recognized.');
    expect(generateAnnouncement(result([face({ status: 'uncertain', similarity: 0.33 })]), false)).toBe(
      'I couldn’t confirm who this is. Try again with a clearer view.',
    );
  });

  it('summarises several people', () => {
    expect(generateAnnouncement(result([alice, bob, face({}), face({})]), false)).toBe(
      'Detected 4 people: Recognized Alice and Bob, 2 people not recognized.',
    );
  });

  it('only reports an empty view after someone was there', () => {
    expect(generateAnnouncement(result([]), false)).toBeNull();
    expect(generateAnnouncement(result([]), true)).toBe('No face is in view right now.');
  });

  it('ignores expressions that are not confidently classified', () => {
    const blurry = face({
      status: 'recognized',
      name: 'Alice',
      person_id: 1,
      expression: { status: 'uncertain', candidate: 'sad' },
    });
    expect(generateAnnouncement(result([blurry]), false)).toBe('Recognized Alice.');
  });
});

describe('decideAnnouncement (repeat policy)', () => {
  it('speaks the first detection immediately', () => {
    const d = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([alice]), 1000, 6000);
    expect(d.speak).toBe('Recognized Alice. Estimated visible expression: smiling.');
    expect(d.urgent).toBe(false);
  });

  it('does not repeat the same message before the cooldown, then repeats it', () => {
    const first = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([alice]), 1000, 6000);
    expect(decideAnnouncement(first.next, result([alice]), 4000, 6000).speak).toBeNull();
    expect(decideAnnouncement(first.next, result([alice]), 7000, 6000).speak).not.toBeNull();
  });

  it('announces a newcomer at once, marked urgent, and names them', () => {
    const first = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([alice]), 1000, 6000);
    const d = decideAnnouncement(first.next, result([alice, bob]), 1200, 6000);
    expect(d.urgent).toBe(true);
    expect(d.speak).toBe('Bob entered the view. Detected 2 people: Recognized Alice and Bob.');
  });

  it('announces a new unrecognized visitor', () => {
    const first = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([alice]), 1000, 6000);
    const d = decideAnnouncement(first.next, result([alice, face({ expression: null })]), 1200, 6000);
    expect(d.speak).toMatch(/^A new visitor entered the view\./);
  });

  it('waits at least the change gap before speaking a different message for the same people', () => {
    const first = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([alice]), 1000, 6000);
    const sad = face({
      ...alice,
      expression: { status: 'classified', label: 'sad', confidence: 0.7, scores: {} },
    });
    expect(decideAnnouncement(first.next, result([sad]), 1000 + CHANGE_GAP_MS - 1, 6000).speak).toBeNull();
    expect(decideAnnouncement(first.next, result([sad]), 1000 + CHANGE_GAP_MS, 6000).speak).toMatch(/sad/);
  });

  it('keeps the latest message even when it is not spoken', () => {
    const first = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([alice]), 1000, 6000);
    const d = decideAnnouncement(first.next, result([alice]), 2000, 6000);
    expect(d.speak).toBeNull();
    expect(d.message).toBe('Recognized Alice. Estimated visible expression: smiling.');
  });
});

describe('multi-frame confirmation (#92)', () => {
  const confirming = face({ status: 'confirming', person_id: null, name: null, similarity: 0.6 });

  it('stays quiet while the only face is still being confirmed', () => {
    expect(generateAnnouncement(result([confirming]), false)).toBeNull();
    const d = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([confirming]), 1000, 6000);
    expect(d.speak).toBeNull();
  });

  it('speaks the name once it is confirmed', () => {
    const quiet = decideAnnouncement(INITIAL_ANNOUNCEMENT_STATE, result([confirming]), 1000, 6000);
    expect(decideAnnouncement(quiet.next, result([alice]), 2200, 6000).speak).toBe(
      'Recognized Alice. Estimated visible expression: smiling.',
    );
  });

  it('never names a face that is still being confirmed among others', () => {
    expect(generateAnnouncement(result([alice, confirming]), false)).toBe(
      'Detected 2 people: Recognized Alice, 1 person still being identified.',
    );
  });

  it('speaks the stable expression and nothing while it flickers', () => {
    const steady = face({
      status: 'recognized',
      person_id: 1,
      name: 'Alice',
      expression: { status: 'classified', label: 'sad', stable_label: 'happy' },
    });
    const flickering = face({
      status: 'recognized',
      person_id: 1,
      name: 'Alice',
      expression: { status: 'classified', label: 'sad', stable_label: null },
    });
    expect(generateAnnouncement(result([steady]), false)).toBe(
      'Recognized Alice. Estimated visible expression: smiling.',
    );
    expect(generateAnnouncement(result([flickering]), false)).toBe('Recognized Alice.');
  });
});
