import { QueryClient } from '@tanstack/react-query';
import type { LoaderFunctionArgs, RouteObject } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { peopleKeys } from '@/services/api/people';

import { createRoutes, routes } from './router';

function personRoute(tree: RouteObject[]): RouteObject | undefined {
  return tree[0]?.children?.find((route) => route.path === 'person/:personId');
}

function runLoader(route: RouteObject | undefined, personId: string): unknown {
  const loader = route?.loader;
  if (typeof loader !== 'function') throw new Error('person route has no loader');
  return loader({ params: { personId } } as unknown as LoaderFunctionArgs);
}

describe('route prefetching', () => {
  it('starts the profile and its sightings while the page code loads, without waiting', async () => {
    const queryClient = new QueryClient();
    const query = vi.spyOn(queryClient, 'query').mockReturnValue(new Promise(() => undefined));

    expect(await runLoader(personRoute(createRoutes(queryClient)), '7')).toBeNull();

    expect(query.mock.calls.map(([options]) => options.queryKey)).toEqual([
      peopleKeys.detail(7),
      peopleKeys.activity(7),
    ]);
  });

  it('fetches nothing for an id the page would reject', async () => {
    const queryClient = new QueryClient();
    const query = vi.spyOn(queryClient, 'query');

    await runLoader(personRoute(createRoutes(queryClient)), 'abc');

    expect(query).not.toHaveBeenCalled();
  });

  it('leaves the plain route tree without loaders', () => {
    expect(personRoute(routes)?.loader).toBeUndefined();
  });
});
