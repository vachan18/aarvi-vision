import { screen, waitFor, within } from '@testing-library/react';
import { axe } from 'jest-axe';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { setAdminPrompt } from '@/services/api/client';
import { json, mockFetch } from '@/test/fetchMock';
import { renderRoute, SHELL_ROUTES } from '@/test/renderRoute';

function person(id: number, name: string) {
  return {
    id,
    name,
    is_guest: false,
    expires_at: null,
    consent_given_at: null,
    consent_version: null,
    created_at: null,
    updated_at: null,
    has_image: false,
    image_url: null,
    images_count: 5,
    has_embedding: true,
    embeddings_count: 5,
  };
}

const PEOPLE = { status: 'ok', count: 2, persons: [person(1, 'Alice'), person(2, 'Ben')] };

/** Today, so the "Today" range and the hour chart both see them. */
function at(hour: number, minute = 0): string {
  const d = new Date();
  d.setHours(hour, minute, 0, 0);
  return `${d.toISOString().slice(0, 19)}+00:00`;
}

function log(id: number, personId: number | null, name: string, hour: number, extra = {}) {
  return {
    id,
    person_id: personId,
    person_name: name,
    timestamp: at(hour),
    confidence: personId ? 0.71 : 0.22,
    expression: 'neutral',
    thumbnail_url: personId ? `/api/history/${String(id)}/thumbnail` : null,
    status: personId ? 'recognized' : 'unknown',
    ...extra,
  };
}

const LOGS = [
  log(4, 1, 'Alice', 14),
  log(3, null, 'Unknown', 13),
  log(2, 2, 'Ben', 11),
  log(1, 1, 'Alice', 9),
];
const HISTORY = { status: 'ok', total: LOGS.length, logs: LOGS };

beforeAll(async () => {
  await import('./HistoryPage');
  await import('./InsightsPage');
}, 60_000);

afterEach(() => {
  setAdminPrompt(null);
  vi.unstubAllGlobals();
});

describe('History', () => {
  it('lists today’s sightings with outcomes and snapshots, with no axe violations', async () => {
    const { calls } = mockFetch({
      ...SHELL_ROUTES,
      'GET /api/persons': () => json(PEOPLE),
      'GET /api/history': () => json(HISTORY),
    });
    const { container } = renderRoute('/history');
    const table = await screen.findByRole('table');
    expect(within(table).getAllByRole('row')).toHaveLength(5);
    expect(within(table).getAllByText('Recognised')).toHaveLength(3);
    // Name cell and outcome badge.
    expect(within(table).getAllByText('Someone new')).toHaveLength(2);
    expect(within(table).getAllByText('Not kept')).toHaveLength(1);
    expect(screen.getByText(/^Today · 4 sightings · 3 recognised · 1 someone new$/)).toBeInTheDocument();
    // "Today" is on by default and is sent as a stored-format lower bound.
    expect(screen.getByRole('button', { name: 'Today' })).toHaveAttribute('aria-pressed', 'true');
    expect(calls.some((c) => c.path.startsWith('/api/history?') && c.path.includes('start_date='))).toBe(
      true,
    );
    expect(await axe(container)).toHaveNoViolations();
  });

  it('removes a row at once, and Undo keeps it without deleting anything', async () => {
    const { calls } = mockFetch({
      ...SHELL_ROUTES,
      'GET /api/persons': () => json(PEOPLE),
      'GET /api/history': () => json(HISTORY),
      'DELETE /api/history/2': () => json({ status: 'ok', message: 'Deleted.' }),
    });
    const { user } = renderRoute('/history');
    await screen.findByRole('table');

    await user.click(screen.getByRole('button', { name: /^Remove: Ben/ }));
    expect(screen.getByText(/Removed the sighting of Ben/)).toBeInTheDocument();
    const undo = screen.getByRole('button', { name: 'Undo' });
    await waitFor(() => {
      expect(undo).toHaveFocus();
    });
    await user.click(undo);
    expect(screen.queryByText(/Removed the sighting of Ben/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Remove: Ben/ })).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);

    // Removing another row commits the one before it.
    await user.click(screen.getByRole('button', { name: /^Remove: Ben/ }));
    await user.click(screen.getByRole('button', { name: /^Remove: Someone new/ }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/history/2')).toBe(true);
    });
  });

  it('opens on one person’s sightings from their page', async () => {
    const { calls } = mockFetch({
      ...SHELL_ROUTES,
      'GET /api/persons': () => json(PEOPLE),
      'GET /api/history': () => json({ status: 'ok', total: 0, logs: [] }),
    });
    renderRoute('/history?person=2');
    expect(await screen.findByRole('button', { name: /^Ben: remove this filter/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Today' })).toHaveAttribute('aria-pressed', 'false');
    expect(calls.some((c) => c.path.includes('person_id=2') && !c.path.includes('start_date'))).toBe(true);
    expect(await screen.findByText('No sightings match these filters.')).toBeInTheDocument();
  });
});

describe('Insights', () => {
  it('answers who came most, when, and how many were known, with no axe violations', async () => {
    mockFetch({
      ...SHELL_ROUTES,
      'GET /api/persons': () => json(PEOPLE),
      'GET /api/history': () => json(HISTORY),
      'GET /api/analytics/expressions': () =>
        json({
          status: 'ok',
          range: '7d',
          total_count: 4,
          distribution: [
            { label: 'Neutral', raw_label: 'neutral', count: 3, percentage: 75 },
            { label: 'Smiling', raw_label: 'happy', count: 1, percentage: 25 },
          ],
        }),
      'GET /api/analytics/latency': () =>
        json({
          status: 'ok',
          samples_count: 10,
          avg_total_ms: 27.4,
          avg_detection_ms: 12,
          avg_recognition_ms: 9,
          current_fps: 8.5,
          spikes_count: 0,
        }),
    });
    const { container } = renderRoute('/analytics');
    expect(await screen.findByRole('heading', { level: 1, name: 'This week' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Alice came by most' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '3 recognised, 1 not' })).toBeInTheDocument();
    expect(screen.getByText('75% of sightings were someone you know')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Mostly neutral or smiling' })).toBeInTheDocument();
    expect(await screen.findByText(/about 27 ms per photo/)).toBeInTheDocument();
    // The hour chart is drawn for sighted users and given as a table to everyone else.
    expect(screen.getByRole('table', { name: 'Sightings by hour' })).toBeInTheDocument();
    expect(screen.getByRole('radiogroup', { name: 'Time range' })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});
