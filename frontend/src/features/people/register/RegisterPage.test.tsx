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

const AUTH = () => json({ status: 'ok', admin_protection_enabled: false, is_admin: true });
const NO_PEOPLE = () => json({ status: 'ok', count: 0, persons: [] });

function person(overrides: Record<string, unknown> = {}) {
  return {
    id: 12,
    name: 'Asha Rao',
    is_guest: false,
    expires_at: null,
    consent_given_at: '2026-11-23T08:00:00Z',
    consent_version: 'v1.0',
    created_at: '2026-11-23 08:00:00',
    updated_at: null,
    has_image: true,
    image_url: '/api/persons/12/image',
    images_count: 1,
    has_embedding: true,
    embeddings_count: 1,
    images: [],
    ...overrides,
  };
}

const face = () => new File([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], 'asha.jpg', { type: 'image/jpeg' });

function renderRegister(options: Parameters<typeof userEvent.setup>[0] = {}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: ['/register'] });
  render(
    <AppProviders queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { user: userEvent.setup(options), router };
}

async function completeDetails(user: ReturnType<typeof userEvent.setup>, name = 'Asha Rao') {
  await user.type(await screen.findByLabelText(/Full name/), name);
  await user.click(screen.getByLabelText(/I have this person’s consent/));
  await user.click(screen.getByRole('button', { name: 'Continue' }));
  await screen.findByRole('heading', { name: 'Reference photos' });
}

afterEach(() => {
  setAdminPrompt(null);
  vi.unstubAllGlobals();
});

describe('Register page', () => {
  it.each([
    ['there is no outside copy', AUTH, /facial image on this device/],
    [
      'an outside copy is kept',
      () => json({ status: 'ok', admin_protection_enabled: false, is_admin: true, offsite_copy: true }),
      /encrypted copy of their name, photos, face data and history with a storage/,
    ],
    [
      'the server has not said',
      () => apiError(500, 'Failed.'),
      /encrypted copy of their name, photos, face data and history with a storage/,
    ],
  ])('asks for the right consent when %s', async (_case, authStatus, text) => {
    mockFetch({ 'GET /api/auth/status': authStatus, 'GET /api/persons': NO_PEOPLE });
    renderRegister();
    expect(await screen.findByLabelText(text)).toBeInTheDocument();
  });

  it('shows step 1 with no axe violations', async () => {
    mockFetch({ 'GET /api/auth/status': AUTH, 'GET /api/persons': NO_PEOPLE });
    renderRegister();
    expect(await screen.findByRole('heading', { level: 1, name: 'Introduce someone' })).toBeInTheDocument();
    expect(screen.getByRole('listitem', { current: 'step' })).toHaveTextContent('Details & consent');
    expect(await axe(document.body)).toHaveNoViolations();
  });

  it('summarises errors, focuses the summary and links each error to its field', async () => {
    mockFetch({ 'GET /api/auth/status': AUTH, 'GET /api/persons': NO_PEOPLE });
    const { user } = renderRegister();
    await user.click(await screen.findByRole('button', { name: 'Continue' }));

    const summary = await screen.findByRole('alert', { name: 'There is a problem' });
    await waitFor(() => {
      expect(summary).toHaveFocus();
    });
    const name = screen.getByLabelText(/Full name/);
    expect(name).toHaveAttribute('aria-invalid', 'true');
    expect(name).toHaveAccessibleDescription(/Enter the person’s name to continue./);

    await user.click(within(summary).getByRole('link', { name: /consent/ }));
    expect(screen.getByLabelText(/I have this person’s consent/)).toHaveFocus();

    // Errors clear as they are fixed, without another Continue.
    await user.type(name, 'Asha');
    expect(name).not.toHaveAttribute('aria-invalid');
    expect(within(summary).queryByRole('link', { name: /name/ })).not.toBeInTheDocument();
  });

  it('asks temporary visitors for a retention period from 1 to 365 days', async () => {
    mockFetch({ 'GET /api/auth/status': AUTH, 'GET /api/persons': NO_PEOPLE });
    const { user } = renderRegister();
    await user.type(await screen.findByLabelText(/Full name/), 'Visitor');
    await user.click(screen.getByLabelText(/I have this person’s consent/));
    await user.click(screen.getByLabelText(/Temporary visitor/));
    const days = screen.getByLabelText(/Delete after/);
    await user.clear(days);
    await user.type(days, '400');
    await user.click(screen.getByRole('button', { name: 'Continue' }));
    expect(days).toHaveAccessibleDescription(/from 1 to 365/);
  });

  it('warns about an existing person with the same name and links to them', async () => {
    mockFetch({
      'GET /api/auth/status': AUTH,
      'GET /api/persons': (_init, url) =>
        url.includes('q=asha%20rao') ? json({ status: 'ok', count: 1, persons: [person()] }) : NO_PEOPLE(),
    });
    const { user } = renderRegister();
    await user.type(await screen.findByLabelText(/Full name/), 'asha rao');
    const warning = await screen.findByText(/is already registered \(ID #12\)/, {}, { timeout: 2000 });
    expect(within(warning.closest('p')!).getByRole('link', { name: 'View their profile' })).toHaveAttribute(
      'href',
      '/person/12',
    );
  });

  it('does not look up names or ask for the passcode while a signed-out carer types', async () => {
    const { calls } = mockFetch({
      'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: true, is_admin: false }),
      'GET /api/persons': () => apiError(403, 'Admin authorization required'),
    });
    const { user } = renderRegister();
    await user.type(await screen.findByLabelText(/Full name/), 'asha rao');
    // Longer than the 400 ms debounce before the lookup would be sent.
    await new Promise((resolve) => setTimeout(resolve, 600));
    expect(calls.some((call) => call.path.startsWith('/api/persons'))).toBe(false);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('needs a photo, then registers with the classic multipart shape', async () => {
    const { calls } = mockFetch({
      'GET /api/auth/status': AUTH,
      'GET /api/persons': NO_PEOPLE,
      'POST /api/persons': () => json({ status: 'ok', message: 'ok', person: person() }, 201),
    });
    const { user } = renderRegister();
    await completeDetails(user);

    await user.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByRole('alert', { name: 'There is a problem' })).toHaveTextContent(
      'Add at least one photo to continue.',
    );

    await user.upload(screen.getByLabelText(/Upload frontal photo/), face());
    expect(await screen.findByRole('img', { name: 'Frontal pose: asha.jpg' })).toBeInTheDocument();
    expect(screen.getByText('1 of 4 poses')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByRole('heading', { name: 'Review & register' })).toHaveFocus();

    await user.click(screen.getByRole('button', { name: 'Register 1 photo' }));
    const done = await screen.findByRole('heading', { name: 'Asha Rao is registered' });
    await waitFor(() => {
      expect(done).toHaveFocus();
    });

    const post = calls.find((call) => call.method === 'POST');
    const body = post?.body as FormData;
    expect(body.get('name')).toBe('Asha Rao');
    expect(body.get('consent')).toBe('true');
    expect(body.get('is_guest')).toBeNull();
    expect(body.getAll('images')).toHaveLength(1);
    expect(body.get('pose_0')).toBe('frontal');

    // Register another starts again at an empty name field.
    await user.click(screen.getByRole('button', { name: 'Register another' }));
    await waitFor(() => {
      expect(screen.getByLabelText(/Full name/)).toHaveFocus();
    });
    expect(screen.getByLabelText(/Full name/)).toHaveValue('');
  });

  it('rejects unsupported files and keeps photos when the server refuses', async () => {
    mockFetch({
      'GET /api/auth/status': AUTH,
      'GET /api/persons': NO_PEOPLE,
      'POST /api/persons': () => apiError(429, 'Too many requests', {}, { 'Retry-After': '30' }),
    });
    // Bypass the accept attribute, as dropping a file does.
    const { user } = renderRegister({ applyAccept: false });
    await completeDetails(user);

    await user.upload(screen.getByLabelText('Choose photos'), [
      new File(['text'], 'notes.txt', { type: 'text/plain' }),
      face(),
    ]);
    expect(await screen.findByRole('alert', { name: 'There is a problem' })).toHaveTextContent(
      '“notes.txt” is not a supported format',
    );
    expect(await screen.findByText('1 of 4 poses')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Continue' }));
    await user.click(await screen.findByRole('button', { name: 'Register 1 photo' }));
    expect(await screen.findByText(/Wait 30 seconds, then select Register again/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Back' }));
    expect(await screen.findByText('1 of 4 poses')).toBeInTheDocument();
  });
});
