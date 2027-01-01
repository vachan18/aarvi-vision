import { QueryClient } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppProviders } from '@/app/providers/AppProviders';
import { routes } from '@/app/router/router';
import { setAdminPrompt } from '@/services/api/client';
import { setVoiceServiceForTests } from '@/services/voice/voiceService';
import { json, mockFetch } from '@/test/fetchMock';

const SUGGESTION = {
  cluster_id: 'c1',
  sightings_count: 4,
  first_seen: '2026-11-22 10:00:00',
  last_seen: '2026-11-22 10:05:00',
  thumbnail: null,
};

/** The answer card's photos and the "Earlier today" strip read these alongside recognition. */
const PAGE_DATA = {
  'GET /api/persons': () => json({ status: 'ok', count: 0, persons: [] }),
  'GET /api/history': () => json({ status: 'ok', total: 0, logs: [] }),
};

function renderLive() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: ['/live'] });
  const utils = render(
    <AppProviders queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { ...utils, user: userEvent.setup() };
}

function installCamera() {
  const track = { stop: vi.fn(), onended: null, kind: 'video' };
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] } as unknown as MediaStream;
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: {
      getUserMedia: vi.fn(() => Promise.resolve(stream)),
      enumerateDevices: vi.fn(() => Promise.resolve([])),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    },
  });
  HTMLMediaElement.prototype.play = vi.fn(() => Promise.resolve());
  return track;
}

afterEach(() => {
  setAdminPrompt(null);
  setVoiceServiceForTests(null);
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, 'mediaDevices');
});

describe('Live Vision page', () => {
  it('renders the camera, the answer and the Who’s here button with no axe violations', async () => {
    mockFetch({
      ...PAGE_DATA,
      'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: false, is_admin: false }),
      'GET /api/suggestions/unknown': () => json({ status: 'ok', suggestions: [] }),
    });
    const { container, user } = renderLive();
    expect(await screen.findByRole('heading', { level: 1, name: "Who's here" })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Answer' })).toHaveTextContent('Ready');
    expect(screen.getByText('Camera is off', { selector: 'p[role="status"]' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Care' })).toHaveAttribute('href', '/');
    // Scanning needs a running camera.
    expect(screen.getByRole('button', { name: "Who's here?" })).toBeDisabled();
    expect(screen.getByRole('switch', { name: /Keep watching/ })).toBeDisabled();

    // The optional blink counter is in plain view and starts off.
    expect(screen.getByRole('switch', { name: 'Count eye blinks' })).not.toBeChecked();

    // Details and voice settings sit behind More.
    expect(screen.queryByRole('heading', { name: 'Recognition' })).not.toBeInTheDocument();
    const more = screen.getByRole('button', { name: 'More' });
    await user.click(more);
    expect(more).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('heading', { name: 'Recognition' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Voice feedback' })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });

  it('never asks a signed-out kiosk user for names or history, so no passcode dialog opens', async () => {
    const { calls } = mockFetch({
      ...PAGE_DATA,
      'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: true, is_admin: false }),
    });
    renderLive();
    expect(await screen.findByRole('heading', { level: 1, name: "Who's here" })).toBeInTheDocument();
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/api/auth/status')).toBe(true);
    });
    // Admin-only reads ([I6] #211) are never sent for a kiosk user.
    expect(calls.some((c) => c.path.startsWith('/api/persons'))).toBe(false);
    expect(calls.some((c) => c.path.startsWith('/api/history'))).toBe(false);
    await expect(screen.findByRole('dialog', {}, { timeout: 1000 })).rejects.toThrow();
    expect(screen.getByRole('region', { name: 'Answer' })).toHaveTextContent('Ready');
  });

  it('never requests admin-only visitor suggestions for a signed-out kiosk user', async () => {
    const { calls } = mockFetch({
      ...PAGE_DATA,
      'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: true, is_admin: false }),
    });
    renderLive();
    expect(await screen.findByRole('heading', { level: 1, name: "Who's here" })).toBeInTheDocument();
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/api/auth/status')).toBe(true);
    });
    expect(calls.some((c) => c.path === '/api/suggestions/unknown')).toBe(false);
    expect(screen.queryByRole('complementary', { name: 'Registration suggestion' })).not.toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('starts the camera and enables scanning; Stop releases it', async () => {
    mockFetch({
      ...PAGE_DATA,
      'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: false, is_admin: false }),
      'GET /api/suggestions/unknown': () => json({ status: 'ok', suggestions: [] }),
    });
    const track = installCamera();
    const { user } = renderLive();
    await user.click(await screen.findByRole('button', { name: 'Start camera' }));
    expect(await screen.findByText('Camera is on', { selector: 'p[role="status"]' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: "Who's here?" })).toBeEnabled();

    await user.click(screen.getByRole('button', { name: 'Stop camera' }));
    expect(track.stop).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: "Who's here?" })).toBeDisabled();
  });

  it('only registers a frequent visitor after their consent is confirmed', async () => {
    const { calls } = mockFetch({
      ...PAGE_DATA,
      'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: false, is_admin: false }),
      'GET /api/suggestions/unknown': [
        () => json({ status: 'ok', suggestions: [SUGGESTION] }),
        () => json({ status: 'ok', suggestions: [] }),
      ],
      'POST /api/suggestions/unknown/c1/enroll': () =>
        json({ status: 'ok', message: 'Successfully enrolled Dana.', person: { id: 9, name: 'Dana' } }, 201),
    });
    const { user } = renderLive();
    const banner = await screen.findByRole('complementary', { name: 'Registration suggestion' });
    expect(within(banner).getByText(/Seen 4 times recently/)).toBeInTheDocument();

    await user.type(within(banner).getByLabelText('Person’s name'), 'Dana');
    await user.click(within(banner).getByRole('button', { name: 'Register' }));
    expect(await within(banner).findByRole('alert')).toHaveTextContent(/agreed to be registered/);
    expect(calls.some((c) => c.path.endsWith('/enroll'))).toBe(false);

    await user.click(within(banner).getByLabelText(/has agreed to have their face stored/));
    await user.click(within(banner).getByRole('button', { name: 'Register' }));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/api/suggestions/unknown/c1/enroll')).toBe(true);
    });
    expect(calls.find((c) => c.path.endsWith('/enroll'))?.body).toEqual({ name: 'Dana', consent: true });
    // Confirmed twice on purpose: a toast, and the voice panel's latest update.
    expect(await screen.findAllByText('Registered Dana.')).toHaveLength(2);
  });

  it('keeps the classic voice settings keys and uses a fixed-label mute toggle', async () => {
    vi.stubGlobal('speechSynthesis', {
      speak: vi.fn(),
      cancel: vi.fn(),
      getVoices: () => [],
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });
    vi.stubGlobal('SpeechSynthesisUtterance', vi.fn());
    mockFetch({
      ...PAGE_DATA,
      'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: false, is_admin: false }),
      'GET /api/suggestions/unknown': () => json({ status: 'ok', suggestions: [] }),
    });
    const { user } = renderLive();
    const mute = await screen.findByRole('button', { name: 'Mute voice' });
    expect(mute).toHaveAttribute('aria-pressed', 'false');
    await user.click(mute);
    expect(screen.getByRole('button', { name: 'Mute voice' })).toHaveAttribute('aria-pressed', 'true');

    await user.click(screen.getByRole('button', { name: 'More' }));
    await user.selectOptions(screen.getByLabelText('Feedback mode'), 'aria');
    expect(localStorage.getItem('ai_person_audio_mode')).toBe('aria');
    await user.selectOptions(screen.getByLabelText('Repeat cooldown'), '10000');
    expect(localStorage.getItem('ai_person_speech_cooldown')).toBe('10000');
  });
});
