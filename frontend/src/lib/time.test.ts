import { describe, expect, it } from 'vitest';

import { formatWhen, greeting, hourOfDay, parseTimestamp } from './time';

describe('time helpers', () => {
  it('reads stored UTC timestamps and SQLite ones', () => {
    expect(parseTimestamp('2026-12-08T15:22:03+00:00')?.toISOString()).toBe('2026-12-08T15:22:03.000Z');
    expect(parseTimestamp('2026-12-08 15:22:03')?.toISOString()).toBe('2026-12-08T15:22:03.000Z');
    expect(parseTimestamp('not a date')).toBeNull();
    expect(parseTimestamp(null)).toBeNull();
  });

  it('says today, yesterday, a weekday or a date', () => {
    const now = new Date(2026, 11, 8, 18, 0);
    const at = (d: Date) => d.toISOString();
    expect(formatWhen(at(new Date(2026, 11, 8, 16, 30)), now)).toMatch(/^Today, /);
    expect(formatWhen(at(new Date(2026, 11, 7, 9, 15)), now)).toMatch(/^Yesterday, /);
    expect(formatWhen(at(new Date(2026, 11, 4, 10, 2)), now)).not.toMatch(/^(Today|Yesterday)/);
    expect(formatWhen(null, now)).toBe('Not seen yet');
  });

  it('greets by the time of day', () => {
    expect(greeting(new Date(2026, 0, 1, 9))).toBe('Good morning');
    expect(greeting(new Date(2026, 0, 1, 14))).toBe('Good afternoon');
    expect(greeting(new Date(2026, 0, 1, 20))).toBe('Good evening');
    expect(hourOfDay(new Date(2026, 0, 1, 13, 30))).toBe(13.5);
  });
});
