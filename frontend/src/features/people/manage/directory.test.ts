import { describe, expect, it } from 'vitest';

import type { PersonSummary } from '@/services/api/schemas';

import { arrangeDirectory, matchesFilter, readView, VIEW_STORAGE_KEY, writeView } from './directory';

function person(id: number, name: string, created_at: string | null, is_guest = false): PersonSummary {
  return {
    id,
    name,
    is_guest,
    created_at,
    expires_at: null,
    consent_given_at: null,
    consent_version: null,
    updated_at: null,
    has_image: false,
    image_url: null,
    images_count: 1,
    has_embedding: true,
    embeddings_count: 1,
  };
}

const PEOPLE = [
  person(1, 'bob', '2026-11-20 10:00:00'),
  person(2, 'Ásha', '2026-11-22 09:00:00', true),
  person(3, 'Carol', '2026-11-21T08:00:00'),
  person(4, 'alice', null),
];

describe('matchesFilter', () => {
  it('finds people with too few photos', () => {
    const few = { ...person(5, 'Dev', null), images_count: 2 };
    expect(matchesFilter(few, 'needs-photos')).toBe(true);
    expect(matchesFilter({ ...few, images_count: 3 }, 'needs-photos')).toBe(false);
    expect(matchesFilter(person(6, 'Ena', null, true), 'guest')).toBe(true);
    expect(matchesFilter(person(6, 'Ena', null, true), 'standard')).toBe(false);
  });
});

describe('arrangeDirectory', () => {
  it('sorts by name ignoring case and accents', () => {
    expect(arrangeDirectory(PEOPLE, 'all', 'name-asc').map((p) => p.name)).toEqual([
      'alice',
      'Ásha',
      'bob',
      'Carol',
    ]);
    expect(arrangeDirectory(PEOPLE, 'all', 'name-desc').map((p) => p.name)).toEqual([
      'Carol',
      'bob',
      'Ásha',
      'alice',
    ]);
  });

  it('sorts by registration date, with unknown dates oldest', () => {
    expect(arrangeDirectory(PEOPLE, 'all', 'newest').map((p) => p.id)).toEqual([2, 3, 1, 4]);
    expect(arrangeDirectory(PEOPLE, 'all', 'oldest').map((p) => p.id)).toEqual([4, 1, 3, 2]);
  });

  it('filters standard and guest profiles without changing the input', () => {
    const copy = [...PEOPLE];
    expect(arrangeDirectory(PEOPLE, 'guest', 'name-asc').map((p) => p.id)).toEqual([2]);
    expect(arrangeDirectory(PEOPLE, 'standard', 'name-asc').map((p) => p.id)).toEqual([4, 1, 3]);
    expect(PEOPLE).toEqual(copy);
  });
});

describe('directory view preference', () => {
  it('defaults to grid and remembers list under the classic key', () => {
    expect(readView()).toBe('grid');
    writeView('list');
    expect(window.localStorage.getItem(VIEW_STORAGE_KEY)).toBe('list');
    expect(readView()).toBe('list');
  });
});
