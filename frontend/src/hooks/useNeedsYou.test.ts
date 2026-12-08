import { describe, expect, it } from 'vitest';

import type { PersonSummary } from '@/services/api/schemas';

import { daysLeft, needsFrom } from './useNeedsYou';

const NOW = Date.parse('2026-12-08T12:00:00Z');

function person(id: number, extra: Partial<PersonSummary> = {}): PersonSummary {
  return {
    id,
    name: `Person ${String(id)}`,
    is_guest: false,
    expires_at: null,
    consent_given_at: null,
    consent_version: null,
    created_at: null,
    updated_at: null,
    has_image: true,
    image_url: null,
    images_count: 5,
    has_embedding: true,
    embeddings_count: 5,
    ...extra,
  };
}

describe('needsFrom', () => {
  it('asks for nothing when everyone is ready', () => {
    expect(needsFrom([person(1), person(2)], 0, NOW)).toEqual([]);
  });

  it('warns about a visitor pass ending within three days, but not later ones', () => {
    const needs = needsFrom(
      [
        person(1, { name: 'Ben', is_guest: true, expires_at: '2026-12-10T12:00:00+00:00' }),
        person(2, { is_guest: true, expires_at: '2026-12-20T12:00:00+00:00' }),
      ],
      0,
      NOW,
    );
    expect(needs).toHaveLength(1);
    expect(needs[0]).toMatchObject({
      kind: 'visitor-ending',
      title: "Ben's visitor pass ends in 2 days",
      to: '/person/1',
    });
  });

  it('says "today" when the pass ends today', () => {
    const [need] = needsFrom(
      [person(3, { name: 'Ana', is_guest: true, expires_at: '2026-12-08T11:00:00+00:00' })],
      0,
      NOW,
    );
    expect(need?.title).toBe("Ana's visitor pass ends today");
  });

  it('asks for photos when someone has fewer than three', () => {
    const [need] = needsFrom([person(4, { name: 'Grace', images_count: 1 })], 0, NOW);
    expect(need).toMatchObject({ kind: 'few-photos', title: 'Grace has only 1 photo', action: 'Add photos' });
    expect(need?.detail).toBe('4 more help AARVI recognise them in any light.');
  });

  it('adds one item for unknown faces that keep coming by', () => {
    expect(needsFrom([], 1, NOW)[0]?.title).toBe('Someone new keeps coming by');
    expect(needsFrom([], 3, NOW)[0]?.title).toBe("3 people AARVI doesn't know keep coming by");
  });
});

describe('daysLeft', () => {
  it('rounds up and never goes below zero', () => {
    expect(daysLeft('2026-12-09 13:00:00', NOW)).toBeGreaterThanOrEqual(1);
    expect(daysLeft('2026-12-01T00:00:00+00:00', NOW)).toBe(0);
  });
});
