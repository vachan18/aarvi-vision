import type { ComponentType } from 'react';
import { createBrowserRouter, type RouteObject } from 'react-router';

import { AppShell } from '@/app/layouts/AppShell';

import { NAV_ITEMS } from './navigation';

/** Pages already moved to React (epic #138). Each loads on demand. */
const MIGRATED_PAGES: Partial<Record<string, () => Promise<ComponentType>>> = {
  '/live': async () => (await import('@/features/live-vision/LiveVisionPage')).LiveVisionPage,
  '/register': async () => (await import('@/features/people/register/RegisterPage')).RegisterPage,
  '/manage': async () => (await import('@/features/people/manage/ManagePage')).ManagePage,
};

// Pages load on demand so the shell (navigation, auth, preferences) starts fast.
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    children: [
      {
        index: true,
        lazy: async () => ({ Component: (await import('@/features/home/HomePage')).HomePage }),
      },
      ...NAV_ITEMS.filter((item) => item.path !== '/').map((item): RouteObject => {
        const load = MIGRATED_PAGES[item.path];
        return {
          path: item.path.slice(1),
          lazy: load
            ? async () => ({ Component: await load() })
            : async () => {
                // Still served by the classic interface; a later phase of #138 replaces it.
                const { NotMigratedPage } = await import('@/features/placeholder/NotMigratedPage');
                return { Component: () => <NotMigratedPage item={item} /> };
              },
        };
      }),
      {
        // A person's profile ([O3] #142); same path as the classic /person/<id>.
        path: 'person/:personId',
        lazy: async () => ({
          Component: (await import('@/features/people/detail/PersonDetailPage')).PersonDetailPage,
        }),
      },
      {
        path: '*',
        lazy: async () => ({
          Component: (await import('@/features/placeholder/NotFoundPage')).NotFoundPage,
        }),
      },
    ],
  },
];

export const MIGRATED_PATHS = new Set(Object.keys(MIGRATED_PAGES));

/** Flask serves the app at /app/*; deep links fall back to index.html (app/routes/frontend.py). */
export function createAppRouter() {
  return createBrowserRouter(routes, { basename: '/app' });
}
