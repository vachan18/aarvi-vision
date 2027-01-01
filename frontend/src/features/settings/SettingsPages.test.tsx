import { screen, waitFor, within } from '@testing-library/react';
import { axe } from 'jest-axe';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { setAdminPrompt } from '@/services/api/client';
import { setVoiceServiceForTests } from '@/services/voice/voiceService';
import { json, mockFetch } from '@/test/fetchMock';
import { renderRoute, SHELL_ROUTES } from '@/test/renderRoute';

const NO_PEOPLE = () => json({ status: 'ok', count: 0, persons: [] });

const DIAGNOSTICS = {
  status: 'ok',
  environment: { python: '3.12.7' },
  models: {
    face_detector: { name: 'YuNet', loaded: true },
    face_recognizer: { name: 'SFace', loaded: true, needs_reindexing: false },
    expression_classifier: { name: 'MobileFaceNet', loaded: true },
  },
  database: {
    size_bytes: 2_097_152,
    persons_count: 8,
    images_count: 29,
    embeddings_count: 29,
    logs_count: 120,
    upload_assets: { file_count: 29, size_bytes: 1_048_576 },
  },
  retention: {
    scheduler_enabled: true,
    interval_seconds: 3600,
    history_retention_days: 90,
    last_purge_at: null,
    expired_pending_count: 0,
  },
};

beforeAll(async () => {
  await import('./ComfortPage');
  await import('./PrivacyPage');
  await import('./SystemPage');
}, 60_000);

afterEach(() => {
  setAdminPrompt(null);
  setVoiceServiceForTests(null);
  vi.unstubAllGlobals();
});

describe('Comfort', () => {
  it('changes text size, theme and colour intensity straight away, with no axe violations', async () => {
    mockFetch({ ...SHELL_ROUTES, 'GET /api/persons': NO_PEOPLE });
    const { container, user } = renderRoute('/accessibility');
    const size = await screen.findByRole('radiogroup', { name: 'Text size' });
    await user.click(within(size).getByRole('radio', { name: 'Largest' }));
    expect(localStorage.getItem('ai_person_text_size')).toBe('larger');
    expect(within(size).getByRole('radio', { name: 'Largest' })).toBeChecked();

    await user.click(
      within(screen.getByRole('radiogroup', { name: 'Theme' })).getByRole('radio', { name: 'Night' }),
    );
    expect(document.documentElement.dataset.theme).toBe('dark');

    await user.click(
      within(screen.getByRole('radiogroup', { name: 'Colour intensity' })).getByRole('radio', {
        name: 'Calm',
      }),
    );
    expect(localStorage.getItem('aarvi_color_intensity')).toBe('calm');

    await user.click(
      within(screen.getByRole('radiogroup', { name: 'How results are given' })).getByRole('radio', {
        name: 'My screen reader',
      }),
    );
    expect(localStorage.getItem('ai_person_audio_mode')).toBe('aria');

    await user.click(screen.getByRole('switch', { name: 'Chimes' }));
    expect(localStorage.getItem('ai_person_chimes_enabled')).toBe('false');
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe('Privacy & data', () => {
  it('shows what is kept and only restores after RESTORE is typed, with no axe violations', async () => {
    mockFetch({
      ...SHELL_ROUTES,
      'GET /api/persons': NO_PEOPLE,
      'GET /api/diagnostics': () => json(DIAGNOSTICS),
    });
    const { container, user } = renderRoute('/privacy');
    expect(await screen.findByText(/8 people, 29 photos, stored encrypted/)).toBeInTheDocument();
    expect(screen.getByText('Nothing is sent to another company')).toBeInTheDocument();
    expect(screen.getByText('90 days')).toBeInTheDocument();

    const choose = screen.getByRole('button', { name: 'Choose backup file' });
    expect(choose).toBeDisabled();
    await user.type(screen.getByLabelText(/to confirm/), 'restore');
    expect(choose).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Download backup' })).toBeEnabled();
    expect(await axe(container)).toHaveNoViolations();
  });

  it('says so when an encrypted copy is kept with a storage provider', async () => {
    mockFetch({
      ...SHELL_ROUTES,
      'GET /api/auth/status': () =>
        json({ status: 'ok', admin_protection_enabled: false, is_admin: false, offsite_copy: true }),
      'GET /api/persons': NO_PEOPLE,
      'GET /api/diagnostics': () => json(DIAGNOSTICS),
    });
    renderRoute('/privacy');
    expect(
      await screen.findByText('An encrypted copy is kept with a storage provider, which cannot read it'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Nothing is sent to another company|stays on this computer/)).toBeNull();
  });
});

describe('System', () => {
  it('shows health first and asks in place before maintenance runs', async () => {
    const { calls } = mockFetch({
      ...SHELL_ROUTES,
      'GET /api/persons': NO_PEOPLE,
      'GET /api/diagnostics': () => json(DIAGNOSTICS),
      'GET /api/database/migrations': () => json({ status: 'ok', current_version: 12, migrations: [] }),
      'GET /api/health': () =>
        json({
          status: 'ok',
          product: 'AARVI',
          brand_descriptor: '',
          tagline: '',
          version: '1.0.0',
          timestamp: '2026-12-08T12:00:00+00:00',
          capabilities: {},
        }),
      'POST /api/diagnostics/clear-cache': () => json({ status: 'ok', message: 'Caches cleared.' }),
    });
    const { container, user } = renderRoute('/diagnostics');
    expect(await screen.findByRole('heading', { level: 1, name: 'AARVI is healthy' })).toBeInTheDocument();
    expect(await screen.findByText('Database up to date (migration 12)')).toBeInTheDocument();
    expect(screen.getByText('Storage: 3.0 MB used')).toBeInTheDocument();
    expect(await screen.findByText(/Version 1\.0\.0/)).toBeInTheDocument();

    const runs = screen.getAllByRole('button', { name: 'Run' });
    await user.click(runs[3]!);
    const confirm = screen.getByRole('group', { name: 'Confirm: Clear cached data' });
    await user.click(within(confirm).getByRole('button', { name: 'Cancel' }));
    expect(calls.some((c) => c.method === 'POST')).toBe(false);

    await user.click(screen.getAllByRole('button', { name: 'Run' })[3]!);
    await user.click(screen.getByRole('button', { name: 'Clear' }));
    expect(await screen.findByText('Caches cleared.')).toBeInTheDocument();
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/api/diagnostics/clear-cache')).toBe(true);
    });
    expect(await axe(container)).toHaveNoViolations();
  });
});
