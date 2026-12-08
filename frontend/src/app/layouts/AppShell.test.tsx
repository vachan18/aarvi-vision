import { QueryClient } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppProviders } from '@/app/providers/AppProviders';
import { routes } from '@/app/router/router';
import { setAdminPrompt } from '@/services/api/client';
import { apiError, json, mockFetch } from '@/test/fetchMock';
import { mockMatchMedia } from '@/test/setup';

const HEALTH = {
  status: 'ok',
  app: 'AI Person Recognition',
  product: 'AARVI',
  brand_descriptor: 'AI-Powered Assistive Vision Technology',
  tagline: 'A smarter way to see the world.',
  version: '1.0.0',
  phase: 7,
  timestamp: '2026-11-22T12:00:00+00:00',
  python: '3.12.7',
  capabilities: { face_recognition: true, speech_feedback: true },
};

const status = (enabled: boolean, isAdmin: boolean) =>
  json({ status: 'ok', admin_protection_enabled: enabled, is_admin: isAdmin });

function renderApp(path = '/') {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const utils = render(
    <AppProviders queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { ...utils, router, user: userEvent.setup() };
}

afterEach(() => {
  setAdminPrompt(null);
  vi.unstubAllGlobals();
});

describe('AppShell', () => {
  it('renders the shell with live server status and no axe violations', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), 'GET /api/health': () => json(HEALTH) });
    const { container } = renderApp('/');

    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument();
    expect(await screen.findByText(/AARVI is running, version/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveAttribute('href', '#main');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main');

    expect(await axe(container)).toHaveNoViolations();
  });

  it('shows the same navigation as the classic sidebar and marks the current page', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), 'GET /api/health': () => json(HEALTH) });
    renderApp('/history');

    const nav = await screen.findByRole('navigation', { name: 'Main' });
    const labels = within(nav)
      .getAllByRole('link')
      .map((link) => link.textContent);
    expect(labels).toEqual([
      'Dashboard',
      'Live Vision',
      'Register person',
      'Manage people',
      'Recognition history',
      'Analytics',
      'Voice & accessibility',
      'System health',
    ]);
    expect(within(nav).getByRole('link', { name: 'Recognition history' })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });

  it('sends a page that has not moved yet to the working classic page', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false) });
    renderApp('/history');
    expect(await screen.findByRole('heading', { level: 1, name: 'Recognition history' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Open Recognition history/ })).toHaveAttribute(
      'href',
      '/history',
    );
  });

  it('shows an error with a retry button when the server cannot be reached', async () => {
    mockFetch({
      'GET /api/auth/status': () => status(false, false),
      'GET /api/health': [() => apiError(503, 'Models are still loading.'), () => json(HEALTH)],
    });
    const { user } = renderApp('/');
    expect(await screen.findByText('Models are still loading.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/AARVI is running/)).toBeInTheDocument();
  });

  it('announces client-side navigation and moves focus to the new heading', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), 'GET /api/health': () => json(HEALTH) });
    const { user } = renderApp('/');
    await screen.findByRole('heading', { level: 1, name: 'Dashboard' });

    await user.click(
      within(screen.getByRole('navigation', { name: 'Main' })).getByRole('link', { name: 'Analytics' }),
    );

    const heading = await screen.findByRole('heading', { level: 1, name: 'Analytics' });
    await waitFor(() => {
      expect(heading).toHaveFocus();
    });
    expect(screen.getByText('Analytics page')).toBeInTheDocument();
    expect(document.title).toBe('Analytics | AARVI');
  });

  it('toggles the theme with an action label, no aria-pressed, and the shared storage key', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), 'GET /api/health': () => json(HEALTH) });
    const { user } = renderApp('/');
    // Day is the default (#190), so the first toggle goes to Night.
    const toggle = await screen.findByRole('button', { name: 'Switch to Night theme' });
    expect(toggle).not.toHaveAttribute('aria-pressed');

    await user.click(toggle);
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(localStorage.getItem('theme-preference')).toBe('dark');
    expect(screen.getByRole('button', { name: 'Switch to Day theme' })).toBeInTheDocument();
  });

  it('collapses the desktop sidebar to a rail and remembers it with the classic key', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), 'GET /api/health': () => json(HEALTH) });
    const { user } = renderApp('/');
    await user.click(await screen.findByRole('button', { name: 'Collapse sidebar' }));
    expect(localStorage.getItem('ai_person_sidebar_collapsed')).toBe('true');
    // Icon-only links keep their accessible names.
    expect(screen.getByRole('link', { name: 'Recognition history' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument();
  });
});

describe('mobile navigation drawer', () => {
  it('opens as a labelled dialog, closes on Escape and returns focus to the menu button', async () => {
    mockMatchMedia(() => false); // below 1024px
    mockFetch({ 'GET /api/auth/status': () => status(false, false), 'GET /api/health': () => json(HEALTH) });
    const { user } = renderApp('/');

    const menu = await screen.findByRole('button', { name: 'Open navigation menu' });
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument();
    await user.click(menu);

    const drawer = await screen.findByRole('dialog', { name: 'Navigation' });
    expect(within(drawer).getByRole('navigation', { name: 'Main' })).toBeInTheDocument();
    expect(drawer).toContainElement(document.activeElement as HTMLElement);

    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(menu).toHaveFocus();
  });
});

describe('admin session', () => {
  it('signs in with the passcode dialog and signs out again', async () => {
    let signedIn = false;
    const { calls } = mockFetch({
      'GET /api/auth/status': () => status(true, signedIn),
      'GET /api/health': () => json(HEALTH),
      'POST /api/auth/login': (init) => {
        const { passcode } = JSON.parse(init?.body as string) as { passcode: string };
        if (passcode !== 'right-passcode') return apiError(401, 'Invalid admin passcode.');
        signedIn = true;
        return json({ status: 'ok', message: 'Admin authenticated successfully.' });
      },
      'POST /api/auth/logout': () => {
        signedIn = false;
        return json({ status: 'ok', message: 'Logged out successfully.' });
      },
    });
    const { user } = renderApp('/');

    await user.click(await screen.findByRole('button', { name: 'Admin sign-in' }));
    const dialog = await screen.findByRole('dialog', { name: 'Admin sign-in' });
    const input = within(dialog).getByLabelText('Admin passcode');
    expect(input).toHaveFocus();

    // Empty and wrong passcodes are explained and linked to the field.
    await user.click(within(dialog).getByRole('button', { name: 'Sign in' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the admin passcode.');
    expect(input).toHaveAttribute('aria-invalid', 'true');

    await user.type(input, 'wrong');
    await user.click(within(dialog).getByRole('button', { name: 'Sign in' }));
    expect(await within(dialog).findByText('That passcode is not correct.')).toBeInTheDocument();

    await user.clear(input);
    await user.type(input, 'right-passcode{Enter}');
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(await screen.findByText('Signed in as admin.')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Sign out' })).toBeInTheDocument();
    // The session is the HttpOnly cookie: nothing about it is kept in browser storage.
    expect(JSON.stringify(localStorage)).not.toContain('right-passcode');

    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(await screen.findByRole('button', { name: 'Admin sign-in' })).toBeInTheDocument();
    expect(calls.some((call) => call.method === 'POST' && call.path === '/api/auth/logout')).toBe(true);
  });
});

describe('API key session ([H6] #80)', () => {
  it('asks for the API key on load, signs in, and refetches the page data', async () => {
    let keyed = false;
    const { calls } = mockFetch({
      'GET /api/auth/status': () =>
        json({
          status: 'ok',
          admin_protection_enabled: false,
          is_admin: false,
          api_key_required: true,
          api_authenticated: keyed,
        }),
      'GET /api/health': () => json(HEALTH),
      'POST /api/auth/key': (init) => {
        const { api_key: key } = JSON.parse(init?.body as string) as { api_key: string };
        if (key !== 'right-key') return apiError(401, 'Invalid API key.');
        keyed = true;
        return json({ status: 'ok', message: 'API key accepted.' });
      },
    });
    const { user, container } = renderApp('/');

    const dialog = await screen.findByRole('dialog', { name: 'API key required' });
    const input = within(dialog).getByLabelText('API key');
    expect(input).toHaveFocus();
    expect(await axe(container)).toHaveNoViolations();

    await user.click(within(dialog).getByRole('button', { name: 'Sign in' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the API key.');

    await user.type(input, 'wrong');
    await user.click(within(dialog).getByRole('button', { name: 'Sign in' }));
    expect(await within(dialog).findByText('That API key is not correct.')).toBeInTheDocument();

    await user.clear(input);
    await user.type(input, 'right-key{Enter}');
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(await screen.findByText('Signed in with the API key.')).toBeInTheDocument();
    const statusCalls = calls.filter((call) => call.path === '/api/auth/status').length;
    expect(statusCalls).toBeGreaterThanOrEqual(2); // refetched after the key sign-in
    expect(JSON.stringify(localStorage)).not.toContain('right-key');
  });

  it('does not ask again in the same page load after the prompt is cancelled', async () => {
    mockFetch({
      'GET /api/auth/status': () =>
        json({
          status: 'ok',
          admin_protection_enabled: false,
          is_admin: false,
          api_key_required: true,
          api_authenticated: false,
        }),
      'GET /api/health': () => apiError(401, 'Unauthorized.', { reason: 'api_key_required' }),
    });
    const { user } = renderApp('/');
    const dialog = await screen.findByRole('dialog', { name: 'API key required' });
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    // Later 401s fail quietly; the top bar still offers the key sign-in.
    await new Promise((resolve) => setTimeout(resolve, 200));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Enter API key' }));
    expect(await screen.findByRole('dialog', { name: 'API key required' })).toBeInTheDocument();
  });
});
