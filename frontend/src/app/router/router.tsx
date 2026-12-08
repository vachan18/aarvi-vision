import type { ComponentType } from 'react';
import { createBrowserRouter, type RouteObject } from 'react-router';

import { AppShell } from '@/app/layouts/AppShell';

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

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    children: [
      {
        index: true,
        lazy: async () => ({ Component: (await import('@/features/home/HomePage')).HomePage }),
      },
      ...Object.entries(PAGE_LOADERS).map(([path, load]): RouteObject => ({
        path,
        lazy: async () => ({ Component: await load() }),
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
