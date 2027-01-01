import { QueryClient } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { AppProviders } from '@/app/providers/AppProviders';
import { routes } from '@/app/router/router';
import { apiRequest, setAdminPrompt } from '@/services/api/client';
import { okMessageSchema } from '@/services/api/schemas';
import { apiError, json, mockFetch } from '@/test/fetchMock';

const HEALTH = {
  status: 'ok',
  app: 'AI Person Recognition',
  product: 'AARVI',
  brand_descriptor: 'AI-Powered Assistive Vision Technology',
  tagline: 'Your vision companion',
  version: '1.0.0',
  phase: 7,
  timestamp: '2026-11-22T12:00:00+00:00',
  python: '3.12.7',
  capabilities: { face_recognition: true, speech_feedback: true },
};

const status = (enabled: boolean, isAdmin: boolean) =>
  json({ status: 'ok', admin_protection_enabled: enabled, is_admin: isAdmin });

const DIAGNOSTICS = {
  status: 'ok',
  environment: { python: '3.12.7', opencv: '4.10', os: 'Linux' },
  models: {
    face_detector: { name: 'YuNet', loaded: true },
    face_recognizer: { name: 'SFace', loaded: true, needs_reindexing: false },
    expression_classifier: { name: 'MobileFaceNet', loaded: true },
  },
  database: { size_bytes: 1024, persons_count: 0, images_count: 0, embeddings_count: 0, logs_count: 0 },
};

/** What Home and the top bar ask for, all empty: a fresh install. */
const HOME_ROUTES = {
  'GET /api/persons': () => json({ status: 'ok', count: 0, persons: [] }),
  'GET /api/history': () => json({ status: 'ok', total: 0, logs: [] }),
  'GET /api/history/stats': () =>
    json({
      status: 'ok',
      stats: {
        total_logs: 0,
        recognized_count: 0,
        unknown_count: 0,
        today_count: 0,
        unique_persons: 0,
        top_expression: 'neutral',
      },
    }),
  'GET /api/diagnostics': () => json(DIAGNOSTICS),
  'GET /api/suggestions/unknown': () => json({ status: 'ok', suggestions: [] }),
  'GET /api/health': () => json(HEALTH),
};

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

/** The carer menu holds sign-in, sign-out, the API key and the theme switch. */
async function openCarerMenu(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: /^Carer/ }));
  return screen.getByRole('region', { name: 'Carer' });
}

// Home is a lazy route; transforming it cold in the test runner can outlast findBy's timeout.
beforeAll(async () => {
  await import('@/features/home/HomePage');
}, 60_000);

afterEach(() => {
  setAdminPrompt(null);
  vi.unstubAllGlobals();
});

describe('AppShell', () => {
  it('renders Home inside the Signature shell with no axe violations', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), ...HOME_ROUTES });
    const { container } = renderApp('/');

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Home: Nobody has come by yet today' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('All systems ready')).toBeInTheDocument();
    expect(await screen.findByText('Nothing needs you right now.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveAttribute('href', '#main');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main');
    expect(screen.getAllByRole('link', { name: /Who's here/ })[0]).toHaveAttribute('href', '/live');

    expect(await axe(container)).toHaveNoViolations();
  }, 20_000);

  it('asks a signed-out visitor to sign in instead of loading names and history', async () => {
    const { calls } = mockFetch({ 'GET /api/auth/status': () => status(true, false), ...HOME_ROUTES });
    const { container, user } = renderApp('/');

    expect(await screen.findByRole('heading', { level: 1, name: 'Home: Today' })).toBeInTheDocument();
    expect(await screen.findByText('Sign in as the carer to see who came by today.')).toBeInTheDocument();
    expect(screen.getByText('Sign in as the carer to see who was recognised.')).toBeInTheDocument();
    expect(await screen.findByText('All systems ready')).toBeInTheDocument();
    // Admin-only reads ([I6] #211) are never sent, so no passcode dialog pops up on load.
    expect(calls.some((c) => c.path.startsWith('/api/persons'))).toBe(false);
    expect(calls.some((c) => /^\/api\/history(\?|$)/.test(c.path))).toBe(false);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();

    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('dialog', { name: 'Admin sign-in' })).toBeInTheDocument();
  }, 20_000);

  it('shows four tabs, marks the current one and the section tab', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), ...HOME_ROUTES });
    renderApp('/history');

    const nav = await screen.findByRole('navigation', { name: 'Main' });
    const labels = within(nav)
      .getAllByRole('link')
      .map((link) => link.textContent);
    expect(labels).toEqual(['Home', 'People', 'Activity', 'Settings']);
    expect(within(nav).getByRole('link', { name: 'Activity' })).toHaveAttribute('aria-current', 'page');
    // Phones get the same tabs at the bottom, with Who's here raised in the middle.
    const tabs = screen.getByRole('navigation', { name: 'Tabs' });
    expect(within(tabs).getByRole('link', { name: "Who's here" })).toHaveAttribute('href', '/live');

    const section = screen.getByRole('navigation', { name: 'Activity' });
    expect(within(section).getByRole('link', { name: 'History' })).toHaveAttribute('aria-current', 'page');
    expect(within(section).getByRole('link', { name: 'Insights' })).toHaveAttribute('href', '/analytics');
    expect(await screen.findByRole('heading', { level: 1, name: 'History' })).toBeInTheDocument();
  });

  it('shows an error with a retry button when today cannot be loaded', async () => {
    let todayFailures = 0;
    mockFetch({
      'GET /api/auth/status': () => status(false, false),
      ...HOME_ROUTES,
      // Only today's query fails the first time; "last recognised" reads the same endpoint.
      'GET /api/history': (_init, url) =>
        url.includes('start_date') && todayFailures++ === 0
          ? apiError(503, 'Database is busy.')
          : json({ status: 'ok', total: 0, logs: [] }),
    });
    const { user } = renderApp('/');
    expect(await screen.findByText("Today's sightings could not be loaded.")).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(
      await screen.findByText(/Nobody has come by yet today\. Sightings appear here/),
    ).toBeInTheDocument();
  });

  it('announces client-side navigation and moves focus to the new heading', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), ...HOME_ROUTES });
    const { user } = renderApp('/');
    await screen.findByRole('heading', { level: 1, name: /^Home:/ });

    const nav = screen.getByRole('navigation', { name: 'Main' });
    await user.click(within(nav).getByRole('link', { name: 'Settings' }));

    const heading = await screen.findByRole('heading', { level: 1, name: 'Comfort' });
    await waitFor(() => {
      expect(heading).toHaveFocus();
    });
    expect(screen.getByText('Comfort page')).toBeInTheDocument();
    expect(document.title).toBe('Comfort | AARVI');
  });

  it('opens search with Ctrl K and goes to a page with the keyboard', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), ...HOME_ROUTES });
    const { user } = renderApp('/');
    await screen.findByRole('heading', { level: 1, name: /^Home:/ });

    await user.keyboard('{Control>}k{/Control}');
    const dialog = await screen.findByRole('dialog', { name: 'Search' });
    const box = within(dialog).getByRole('combobox', { name: 'Search people, pages and settings' });
    expect(box).toHaveFocus();
    await user.type(box, 'insights');
    expect(within(dialog).getByRole('option', { name: /Insights/ })).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('heading', { level: 1, name: 'This week' })).toBeInTheDocument();
    expect(document.title).toBe('Insights | AARVI');
  });

  it('warns when a change is saved here but not yet backed up', async () => {
    mockFetch({
      'GET /api/auth/status': () => status(false, false),
      ...HOME_ROUTES,
      'DELETE /api/history': () =>
        new Response(JSON.stringify({ status: 'ok', message: 'Cleared.' }), {
          headers: { 'Content-Type': 'application/json', 'X-AARVI-Backup': 'pending' },
        }),
    });
    renderApp('/');
    await screen.findByRole('heading', { level: 1, name: /^Home:/ });
    await apiRequest('/api/history', { method: 'DELETE', schema: okMessageSchema });
    expect(await screen.findByText(/This change is not yet backed up/)).toBeInTheDocument();
  });

  it('keeps one copy of a repeated backup warning', async () => {
    mockFetch({
      'GET /api/auth/status': () => status(false, false),
      ...HOME_ROUTES,
      'DELETE /api/history': () =>
        new Response(JSON.stringify({ status: 'ok', message: 'Cleared.' }), {
          headers: { 'Content-Type': 'application/json', 'X-AARVI-Backup': 'partial' },
        }),
    });
    renderApp('/');
    await screen.findByRole('heading', { level: 1, name: /^Home:/ });
    for (let i = 0; i < 2; i++)
      await apiRequest('/api/history', { method: 'DELETE', schema: okMessageSchema });
    await waitFor(() => {
      expect(screen.getAllByText(/Some people agreed to the older consent text/)).toHaveLength(1);
    });
  });

  it.each([
    [false, 'AARVI is running on this computer. Faces never leave it.'],
    [true, /^Recognition runs inside AARVI\. An encrypted copy is kept/],
  ])('says on Home where the data is kept (outside copy: %s)', async (offsite, text) => {
    mockFetch({
      'GET /api/auth/status': () =>
        json({ status: 'ok', admin_protection_enabled: false, is_admin: false, offsite_copy: offsite }),
      ...HOME_ROUTES,
    });
    renderApp('/');
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it('toggles the theme from the carer menu with the shared storage key', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), ...HOME_ROUTES });
    const { user } = renderApp('/');
    const menu = await openCarerMenu(user);
    // Day is the default (#190), so the first toggle goes to Night.
    const toggle = within(menu).getByRole('button', { name: 'Switch to Night theme' });
    expect(toggle).not.toHaveAttribute('aria-pressed');

    await user.click(toggle);
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(localStorage.getItem('theme-preference')).toBe('dark');
    expect(within(menu).getByRole('button', { name: 'Switch to Day theme' })).toBeInTheDocument();
  });

  it('changes the text size from the top bar', async () => {
    mockFetch({ 'GET /api/auth/status': () => status(false, false), ...HOME_ROUTES });
    const { user } = renderApp('/');
    await user.click(await screen.findByRole('button', { name: 'Text size' }));
    const panel = screen.getByRole('region', { name: 'Text size' });
    await user.click(within(panel).getByRole('button', { name: 'Largest' }));
    expect(within(panel).getByRole('button', { name: 'Largest' })).toHaveAttribute('aria-pressed', 'true');
    expect(localStorage.getItem('ai_person_text_size')).toBe('larger');
    await user.keyboard('{Escape}');
    expect(screen.getByRole('button', { name: 'Text size' })).toHaveFocus();
  });
});

describe('admin session', () => {
  it('signs in with the passcode dialog and signs out again', async () => {
    let signedIn = false;
    const { calls } = mockFetch({
      ...HOME_ROUTES,
      'GET /api/auth/status': () => status(true, signedIn),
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

    await user.click(within(await openCarerMenu(user)).getByRole('button', { name: 'Admin sign-in' }));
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
    // The session is the HttpOnly cookie: nothing about it is kept in browser storage.
    expect(JSON.stringify(localStorage)).not.toContain('right-passcode');

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Carer/ })).toHaveAccessibleName(/Signed in/);
    });
    await user.click(within(await openCarerMenu(user)).getByRole('button', { name: 'Sign out' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Carer/ })).toHaveAccessibleName(/Not signed in/);
    });
    expect(calls.some((call) => call.method === 'POST' && call.path === '/api/auth/logout')).toBe(true);
  });

  it('signs out on Home without asking for the passcode or reloading names and history', async () => {
    let signedIn = true;
    const adminOnly = (ok: () => Response) => (): Response =>
      signedIn ? ok() : apiError(403, 'Admin authorization required');
    const { calls } = mockFetch({
      ...HOME_ROUTES,
      'GET /api/persons': adminOnly(() => json({ status: 'ok', count: 0, persons: [] })),
      'GET /api/history': adminOnly(() => json({ status: 'ok', total: 0, logs: [] })),
      'GET /api/auth/status': () => status(true, signedIn),
      'POST /api/auth/logout': () => {
        signedIn = false;
        return json({ status: 'ok', message: 'Logged out successfully.' });
      },
    });
    const { user } = renderApp('/');

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Carer/ })).toHaveAccessibleName(/Signed in/);
    });
    await user.click(within(await openCarerMenu(user)).getByRole('button', { name: 'Sign out' }));
    expect(await screen.findByText('Sign in as the carer to see who came by today.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Carer/ })).toHaveAccessibleName(/Not signed in/);

    const loggedOutAt = calls.findIndex((call) => call.path === '/api/auth/logout');
    const after = calls.slice(loggedOutAt + 1).map((call) => call.path);
    expect(after.filter((path) => /^\/api\/(persons|history)(\?|$)/.test(path))).toEqual([]);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('Passcode sign-in instead of the API key (#236)', () => {
  it('asks for the carer passcode on load, never the key, and signs this browser in', async () => {
    let signedIn = false;
    const { calls } = mockFetch({
      'GET /api/auth/status': () =>
        json({
          status: 'ok',
          admin_protection_enabled: true,
          is_admin: signedIn,
          api_key_required: true,
          api_authenticated: signedIn,
        }),
      ...HOME_ROUTES,
      'POST /api/auth/login': (init) => {
        const { passcode } = JSON.parse(init?.body as string) as { passcode: string };
        if (passcode !== '2468') return apiError(401, 'Invalid admin passcode.');
        signedIn = true;
        return json({ status: 'ok', message: 'Admin authenticated successfully.' });
      },
    });
    const { user, container } = renderApp('/');

    const dialog = await screen.findByRole('dialog', { name: 'Sign in' });
    const input = within(dialog).getByLabelText('Carer passcode');
    expect(input).toHaveFocus();
    expect(within(dialog).queryByText(/API key/)).not.toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();

    await user.click(within(dialog).getByRole('button', { name: 'Sign in' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the carer passcode.');

    await user.type(input, '1111{Enter}');
    expect(await within(dialog).findByText('That passcode is not correct.')).toBeInTheDocument();

    await user.clear(input);
    await user.type(input, '2468{Enter}');
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(await screen.findByText('Signed in.')).toBeInTheDocument();
    expect(calls.some((call) => call.path === '/api/auth/key')).toBe(false);
    expect(JSON.stringify(localStorage)).not.toContain('2468');
  });

  it('offers "Sign in" in the carer menu, not "Enter API key", after the prompt is cancelled', async () => {
    mockFetch({
      'GET /api/auth/status': () =>
        json({
          status: 'ok',
          admin_protection_enabled: true,
          is_admin: false,
          api_key_required: true,
          api_authenticated: false,
        }),
      ...Object.fromEntries(
        Object.keys(HOME_ROUTES).map((key) => [
          key,
          () => apiError(401, 'Unauthorized.', { reason: 'api_key_required' }),
        ]),
      ),
    });
    const { user } = renderApp('/');
    const dialog = await screen.findByRole('dialog', { name: 'Sign in' });
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    const menu = await openCarerMenu(user);
    expect(within(menu).queryByRole('button', { name: 'Enter API key' })).not.toBeInTheDocument();
    expect(within(menu).queryByRole('button', { name: 'Admin sign-in' })).not.toBeInTheDocument();
    await user.click(within(menu).getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('dialog', { name: 'Sign in' })).toBeInTheDocument();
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
      ...HOME_ROUTES,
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
      ...Object.fromEntries(
        Object.keys(HOME_ROUTES).map((key) => [
          key,
          () => apiError(401, 'Unauthorized.', { reason: 'api_key_required' }),
        ]),
      ),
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
    await user.click(within(await openCarerMenu(user)).getByRole('button', { name: 'Enter API key' }));
    expect(await screen.findByRole('dialog', { name: 'API key required' })).toBeInTheDocument();
  });
});
