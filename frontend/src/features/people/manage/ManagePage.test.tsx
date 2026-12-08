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

import { VIEW_STORAGE_KEY } from './directory';

const AUTH = () => json({ status: 'ok', admin_protection_enabled: false, is_admin: true });

function summary(id: number, name: string, extra: Record<string, unknown> = {}) {
  return {
    id,
    name,
    is_guest: false,
    expires_at: null,
    consent_given_at: null,
    consent_version: null,
    created_at: `2026-11-2${id} 10:00:00`,
    updated_at: null,
    has_image: false,
    image_url: null,
    images_count: 1,
    has_embedding: true,
    embeddings_count: 1,
    ...extra,
  };
}

const PEOPLE = [
  summary(1, 'Ravi'),
  summary(2, 'asha', { is_guest: true, expires_at: '2026-12-01 00:00:00' }),
  summary(3, 'Meera'),
];
const list = (persons = PEOPLE) => json({ status: 'ok', count: persons.length, persons });

/** Last-seen times and "someone new" suggestions, which the page reads beside the people list. */
const EXTRAS = {
  'GET /api/analytics/presence': () =>
    json({ status: 'ok', total_persons: 3, present_today_count: 0, persons: [] }),
  'GET /api/suggestions/unknown': () => json({ status: 'ok', suggestions: [] }),
};

function renderManage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: ['/manage'] });
  render(
    <AppProviders queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { user: userEvent.setup(), router };
}

const names = () =>
  within(screen.getByRole('list', { name: 'People' }))
    .getAllByRole('heading', { level: 3 })
    .map((heading) => heading.textContent);

afterEach(() => {
  setAdminPrompt(null);
  vi.unstubAllGlobals();
});

describe('Manage people page', () => {
  it('lists people A–Z with totals and has no axe violations', async () => {
    mockFetch({ ...EXTRAS, 'GET /api/auth/status': AUTH, 'GET /api/persons': () => list() });
    renderManage();
    await screen.findByRole('list', { name: 'People' });
    expect(names()).toEqual(['asha', 'Meera', 'Ravi']);
    expect(screen.getByText('3 people AARVI can recognise · 1 visitor')).toBeInTheDocument();
    const show = screen.getByRole('group', { name: 'Show' });
    expect(within(show).getByRole('button', { name: 'All 3' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(show).getByRole('button', { name: 'Visitors 1' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Meera' })).toHaveAttribute('href', '/person/3');
    expect(await axe(document.body)).toHaveNoViolations();
  });

  it('searches on the server, filters and sorts on the client', async () => {
    const { calls } = mockFetch({
      ...EXTRAS,
      'GET /api/auth/status': AUTH,
      'GET /api/persons': (_init, url) => (url.includes('q=me') ? list([PEOPLE[2]!]) : list()),
    });
    const { user } = renderManage();
    await screen.findByRole('list', { name: 'People' });

    await user.click(screen.getByRole('button', { name: 'Visitors 1' }));
    expect(names()).toEqual(['asha']);
    await user.click(screen.getByRole('button', { name: 'All 3' }));
    await user.selectOptions(screen.getByLabelText('Sort by'), 'newest');
    expect(names()).toEqual(['Meera', 'asha', 'Ravi']);

    await user.type(screen.getByLabelText('Search by name'), 'me');
    await waitFor(() => {
      expect(names()).toEqual(['Meera']);
    });
    expect(calls.some((call) => call.path === '/api/persons?q=me')).toBe(true);
    expect(screen.getByText(/1 person match “me”/)).toBeInTheDocument();
  });

  it('remembers the list layout under the classic key', async () => {
    mockFetch({ ...EXTRAS, 'GET /api/auth/status': AUTH, 'GET /api/persons': () => list() });
    const { user } = renderManage();
    await screen.findByRole('list', { name: 'People' });
    expect(screen.getByRole('button', { name: 'Faces' })).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByRole('button', { name: 'List' }));
    expect(screen.getByRole('button', { name: 'List' })).toHaveAttribute('aria-pressed', 'true');
    expect(window.localStorage.getItem(VIEW_STORAGE_KEY)).toBe('list');
  });

  it('shows the empty state with a link to register', async () => {
    mockFetch({ ...EXTRAS, 'GET /api/auth/status': AUTH, 'GET /api/persons': () => list([]) });
    renderManage();
    expect(await screen.findByText('No one is registered yet.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Introduce the first person' })).toHaveAttribute(
      'href',
      '/register',
    );
  });

  it('shows a load error with a retry', async () => {
    mockFetch({
      ...EXTRAS,
      'GET /api/auth/status': AUTH,
      'GET /api/persons': [() => apiError(500, 'Database is busy.'), () => list()],
    });
    const { user } = renderManage();
    // The toast region is also an alert, so find the message and check its container.
    expect((await screen.findByText('Database is busy.')).closest('[role="alert"]')).not.toBeNull();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('list', { name: 'People' })).toBeInTheDocument();
  });

  it('deletes a person after confirmation and refreshes the list', async () => {
    const { calls } = mockFetch({
      ...EXTRAS,
      'GET /api/auth/status': AUTH,
      'GET /api/persons': [() => list(), () => list([PEOPLE[0]!, PEOPLE[1]!])],
      'DELETE /api/persons/3': () => json({ status: 'ok', message: 'Person deleted successfully.' }),
    });
    const { user } = renderManage();
    await user.click(await screen.findByRole('button', { name: 'More for Meera' }));
    await user.click(screen.getByRole('button', { name: 'Delete Meera' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete Meera?' });
    // Cancel is focused first so Enter never deletes by accident.
    await waitFor(() => {
      expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus();
    });
    await user.click(within(dialog).getByRole('button', { name: 'Delete person' }));
    expect(await screen.findByText('Meera was deleted.')).toBeInTheDocument();
    await waitFor(() => {
      expect(names()).toEqual(['asha', 'Ravi']);
    });
    expect(calls.some((call) => call.method === 'DELETE')).toBe(true);
  });

  it('batch upload sends nothing until consent for everyone in the archive is confirmed', async () => {
    const { calls } = mockFetch({
      ...EXTRAS,
      'GET /api/auth/status': AUTH,
      'GET /api/persons': () => list(),
      'POST /api/people/batch': () =>
        json({
          status: 'success',
          summary: {
            total_files: 1,
            persons_created: 1,
            persons_updated: 0,
            images_enrolled: 1,
            skipped_files: 0,
          },
          results: [{ person: 'Asha', person_id: 9, action: 'created', images_enrolled: 1, errors: [] }],
          skipped: [],
        }),
    });
    const { user } = renderManage();
    await user.click(await screen.findByRole('button', { name: /Add many people/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Batch registration' });
    const zip = new File(['zip'], 'people.zip', { type: 'application/zip' });
    await user.upload(within(dialog).getByLabelText('ZIP archive'), zip);

    await user.click(within(dialog).getByRole('button', { name: 'Process batch' }));
    expect(
      await within(dialog).findByText(/Confirm that everyone in the archive has consented/),
    ).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/Everyone in this archive has consented/)).toHaveFocus();
    expect(calls.some((call) => call.path === '/api/people/batch')).toBe(false);

    await user.click(within(dialog).getByLabelText(/Everyone in this archive has consented/));
    await user.click(within(dialog).getByRole('button', { name: 'Process batch' }));
    await waitFor(() => {
      expect(calls.some((call) => call.path === '/api/people/batch')).toBe(true);
    });
    const body = calls.find((call) => call.path === '/api/people/batch')?.body as FormData;
    expect(body.get('consent')).toBe('true');
  });

  it('renames a person and shows the server error in the field', async () => {
    mockFetch({
      ...EXTRAS,
      'GET /api/auth/status': AUTH,
      'GET /api/persons': () => list(),
      'PUT /api/persons/1': [
        () => apiError(400, 'Person name must not exceed 100 characters.'),
        () => json({ status: 'ok', message: 'ok', person: { ...summary(1, 'Ravi K'), images: [] } }),
      ],
    });
    const { user } = renderManage();
    await user.click(await screen.findByRole('button', { name: 'More for Ravi' }));
    await user.click(screen.getByRole('button', { name: 'Edit name of Ravi' }));
    const field = within(await screen.findByRole('dialog', { name: 'Edit name' })).getByLabelText(
      /Full name/,
    );
    await user.clear(field);
    await user.type(field, 'Ravi K');
    await user.click(screen.getByRole('button', { name: 'Save name' }));
    expect(field).toHaveAccessibleDescription('Person name must not exceed 100 characters.');
    await user.click(screen.getByRole('button', { name: 'Save name' }));
    expect(await screen.findByText('Renamed to Ravi K.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});
