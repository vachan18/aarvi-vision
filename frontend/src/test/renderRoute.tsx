import { QueryClient } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router';

import { AppProviders } from '@/app/providers/AppProviders';
import { routes } from '@/app/router/router';

import { json } from './fetchMock';

/** Render the whole app (shell included) at a path, with retries off. */
export function renderRoute(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const utils = render(
    <AppProviders queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { ...utils, router, user: userEvent.setup() };
}

/** What the Care top bar asks for on every page: the people list and "someone new" suggestions. */
export const SHELL_ROUTES = {
  'GET /api/auth/status': () => json({ status: 'ok', admin_protection_enabled: false, is_admin: false }),
  'GET /api/suggestions/unknown': () => json({ status: 'ok', suggestions: [] }),
};
