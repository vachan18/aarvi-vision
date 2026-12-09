import type { QueryClient } from '@tanstack/react-query';
import type { ComponentType } from 'react';
import { createBrowserRouter, type Params, type RouteObject } from 'react-router';

import { AppShell } from '@/app/layouts/AppShell';
import { parsePersonId, personActivityQuery, personQuery } from '@/features/people/detail/queries';

/** Every page, loaded on demand so the shell (navigation, auth, preferences) starts fast. */
const PAGE_LOADERS: Record<string, () => Promise<ComponentType>> = {
  live: async () => (await import('@/features/live-vision/LiveVisionPage')).LiveVisionPage,
  manage: async () => (await import('@/features/people/manage/ManagePage')).ManagePage,
  register: async () => (await import('@/features/people/register/RegisterPage')).RegisterPage,
  // A person's profile; same path as the classic /person/<id>.
  'person/:personId': async () =>
    (await import('@/features/people/detail/PersonDetailPage')).PersonDetailPage,
  history: async () => (await import('@/features/activity/HistoryPage')).HistoryPage,
  analytics: async () => (await import('@/features/activity/InsightsPage')).InsightsPage,
  accessibility: async () => (await import('@/features/settings/ComfortPage')).ComfortPage,
  privacy: async () => (await import('@/features/settings/PrivacyPage')).PrivacyPage,
  diagnostics: async () => (await import('@/features/settings/SystemPage')).SystemPage,
};

/**
 * Starts a page's data while its code downloads, not after it renders: one round trip less
 * before the content paints. The loader does not wait, so navigation is never held up.
 */
const PREFETCH: Partial<Record<string, (queryClient: QueryClient, params: Params) => void>> = {
  'person/:personId': (queryClient, params) => {
    const id = parsePersonId(params.personId);
    if (id === null) return;
    // Errors are left to the page, which shows them with a retry.
    queryClient.query(personQuery(id)).catch(() => undefined);
    queryClient.query(personActivityQuery(id)).catch(() => undefined);
  },
};

/** The route tree; with a query client, pages that can prefetch their data do. */
export function createRoutes(queryClient?: QueryClient): RouteObject[] {
  return [
    {
      path: '/',
      element: <AppShell />,
      children: [
        {
          index: true,
          lazy: async () => ({ Component: (await import('@/features/home/HomePage')).HomePage }),
        },
        ...Object.entries(PAGE_LOADERS).map(([path, load]): RouteObject => {
          const prefetch = PREFETCH[path];
          return {
            path,
            lazy: async () => ({ Component: await load() }),
            ...(queryClient && prefetch
              ? {
                  loader: ({ params }) => {
                    prefetch(queryClient, params);
                    return null;
                  },
                }
              : {}),
          };
        }),
        {
          path: '*',
          lazy: async () => ({
            Component: (await import('@/features/placeholder/NotFoundPage')).NotFoundPage,
          }),
        },
      ],
    },
  ];
}

export const routes: RouteObject[] = createRoutes();

/** Flask serves the app at /app/*; deep links fall back to index.html (app/routes/frontend.py). */
export function createAppRouter(queryClient: QueryClient) {
  return createBrowserRouter(createRoutes(queryClient), { basename: '/app' });
}
