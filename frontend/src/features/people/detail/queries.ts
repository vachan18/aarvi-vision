import { queryOptions } from '@tanstack/react-query';

import { peopleApi, peopleKeys } from '@/services/api/people';

/**
 * A person's profile data. Shared by the page and the router, which starts both requests while
 * the page's code is still downloading (app/router/router.tsx); this module stays small for that.
 */
export function parsePersonId(raw: string | undefined): number | null {
  if (!raw || !/^\d+$/.test(raw)) return null;
  const id = Number(raw);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

export const personQuery = (id: number) =>
  queryOptions({
    queryKey: peopleKeys.detail(id),
    queryFn: ({ signal }) => peopleApi.get(id, signal),
  });

export const personActivityQuery = (id: number) =>
  queryOptions({
    queryKey: peopleKeys.activity(id),
    queryFn: ({ signal }) => peopleApi.activity(id, signal),
  });
