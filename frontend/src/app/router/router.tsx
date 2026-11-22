import { createBrowserRouter, type RouteObject } from 'react-router';

import { AppShell } from '@/app/layouts/AppShell';

import { NAV_ITEMS } from './navigation';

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
      // Pages still served by the classic interface; each phase of #138 replaces one of these.
      ...NAV_ITEMS.filter((item) => item.path !== '/').map((item): RouteObject => ({
        path: item.path.slice(1),
        lazy: async () => {
          const { NotMigratedPage } = await import('@/features/placeholder/NotMigratedPage');
          return { Component: () => <NotMigratedPage item={item} /> };
        },
      })),
      {
        path: '*',
        lazy: async () => ({
          Component: (await import('@/features/placeholder/NotFoundPage')).NotFoundPage,
        }),
      },
    ],
  },
];

/** Flask serves the app at /app/*; deep links fall back to index.html (app/routes/frontend.py). */
export function createAppRouter() {
  return createBrowserRouter(routes, { basename: '/app' });
}
