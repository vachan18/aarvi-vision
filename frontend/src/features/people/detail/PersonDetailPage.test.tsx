import { QueryClient } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppProviders } from '@/app/providers/AppProviders';
import { routes } from '@/app/router/router';
import { setAdminPrompt } from '@/services/api/client';
import { peopleKeys } from '@/services/api/people';
import { apiError, json, mockFetch } from '@/test/fetchMock';

const AUTH = () => json({ status: 'ok', admin_protection_enabled: false, is_admin: true });

const PERSON = {
  id: 7,
  name: 'Meera Nair',
  is_guest: true,
  expires_at: '2026-12-24 00:00:00',
  consent_given_at: '2026-11-20T09:00:00Z',
  consent_version: 'v1.0',
  created_at: '2026-11-20 09:00:00',
  updated_at: null,
  has_image: true,
  image_url: '/api/persons/7/image',
  images_count: 2,
  has_embedding: true,
  embeddings_count: 2,
  images: [
    { id: 70, url: '/api/persons/7/images/70', created_at: null, pose: 'frontal', is_primary: true },
    { id: 71, url: '/api/persons/7/images/71', created_at: null, pose: 'smile', is_primary: false },
  ],
};

const ACTIVITY = {
  status: 'ok',
  total: 1,
  limit: 50,
  offset: 0,
  logs: [
    {
      id: 1,
      person_id: 7,
      person_name: 'Meera Nair',
      timestamp: '2026-11-22T10:15:00',
      confidence: 0.82,
      expression: 'happy',
      thumbnail_url: null,
      status: 'recognized',
    },
  ],
};

function renderPerson(
  path = '/person/7',
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <AppProviders queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { user: userEvent.setup(), router };
}

afterEach(() => {
  setAdminPrompt(null);
  vi.unstubAllGlobals();
});

describe('Person profile page', () => {
  it('shows the profile, photos, activity and retention with no axe violations', async () => {
    mockFetch({
      'GET /api/auth/status': AUTH,
      'GET /api/persons/7': () => json({ status: 'ok', person: PERSON }),
      'GET /api/history': () => json(ACTIVITY),
    });
    renderPerson();
    expect(await screen.findByRole('heading', { level: 1, name: 'Meera Nair' })).toBeInTheDocument();
    await waitFor(() => {
      expect(document.title).toBe('Meera Nair | AARVI');
    });
    expect(screen.getByText(/^Visitor until/)).toBeInTheDocument();
    expect(screen.getByText('2 of 5')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Meera Nair, smile pose' })).toHaveAttribute(
      'src',
      '/api/persons/7/images/71',
    );
    expect(await screen.findByText(/82% match/)).toBeInTheDocument();
    expect(screen.getByText('1 time')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /All of Meera Nair's history/ })).toHaveAttribute(
      'href',
      '/history?person=7',
    );
    // The People tab stays current on a person's page.
    const nav = screen.getByRole('navigation', { name: 'Main' });
    expect(within(nav).getByRole('link', { name: 'People' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('navigation', { name: 'Breadcrumb' })).toHaveTextContent('PeopleMeera Nair');
    expect(await axe(document.body)).toHaveNoViolations();
  });

  it("keeps the person's name as the title when the data is already cached (route prefetch)", async () => {
    mockFetch({ 'GET /api/auth/status': AUTH });
    // The router's loader fills the cache before the page mounts, so the profile renders on the
    // same pass as the shell; the shell's generic "Person" title must not overwrite the name.
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, staleTime: Infinity } },
    });
    queryClient.setQueryData(peopleKeys.detail(7), { status: 'ok', person: PERSON });
    queryClient.setQueryData(peopleKeys.activity(7), ACTIVITY);
    renderPerson('/person/7', queryClient);
    expect(await screen.findByRole('heading', { level: 1, name: 'Meera Nair' })).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(document.title).toBe('Meera Nair | AARVI');
  });

  it('deletes one photo after confirmation', async () => {
    const { calls } = mockFetch({
      'GET /api/auth/status': AUTH,
      'GET /api/persons/7': () => json({ status: 'ok', person: PERSON }),
      'GET /api/history': () => json(ACTIVITY),
      'DELETE /api/persons/7/images/71': () => json({ status: 'ok', message: 'Photo deleted successfully.' }),
    });
    const { user } = renderPerson();
    await user.click(await screen.findByRole('button', { name: 'Delete photo 2 of Meera Nair' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete photo 2?' });
    await user.click(within(dialog).getByRole('button', { name: 'Delete photo' }));
    expect(await screen.findByText('Photo deleted.')).toBeInTheDocument();
    expect(calls.filter((call) => call.method === 'DELETE')).toHaveLength(1);
  });

  it('shows the consent certificate', async () => {
    mockFetch({
      'GET /api/auth/status': AUTH,
      'GET /api/persons/7': () => json({ status: 'ok', person: PERSON }),
      'GET /api/history': () => json(ACTIVITY),
      'GET /api/persons/7/consent': () =>
        json({
          status: 'ok',
          person_id: 7,
          consent: {
            certificate_id: 'CERT-BIO-7-20261120',
            person_id: 7,
            person_name: 'Meera Nair',
            consent_status: 'GRANTED',
            consent_version: 'v1.0',
            consent_timestamp_utc: '2026-11-20T09:00:00Z',
            policy_text: 'I hereby give explicit consent.',
            policy_sha256_hash: 'abc123',
            pseudonymized_client_hash: 'local',
            storage_guarantee: '100% on-device local storage.',
            verified: true,
          },
        }),
    });
    const { user } = renderPerson();
    await user.click(await screen.findByRole('button', { name: 'Consent certificate' }));
    const dialog = await screen.findByRole('dialog', { name: 'Consent certificate' });
    expect(await within(dialog).findByText('CERT-BIO-7-20261120')).toBeInTheDocument();
    expect(within(dialog).getByText('Policy hash verified')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Download JSON' })).toBeInTheDocument();
  });

  it('says when the person does not exist', async () => {
    mockFetch({
      'GET /api/auth/status': AUTH,
      'GET /api/persons/99': () => apiError(404, 'Person not found.'),
    });
    renderPerson('/person/99');
    expect(await screen.findByRole('heading', { level: 1, name: 'Person not found' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'All people' })).toHaveAttribute('href', '/manage');
  });

  it('treats a non-numeric id as an unknown page', async () => {
    mockFetch({ 'GET /api/auth/status': AUTH });
    renderPerson('/person/abc');
    expect(await screen.findByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument();
  });
});
