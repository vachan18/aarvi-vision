import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { peopleKeys } from '@/services/api/people';

import { setServerEventsForTests, type ServerEventHandler, type ServerEventsRelay } from './serverEvents';
import { useLivePeopleRefresh, useServerEvents } from './useServerEvents';

/** A relay whose events the test fires by hand. */
function fakeRelay() {
  const handlers = new Map<string, Set<ServerEventHandler>>();
  const relay = {
    subscribe: vi.fn((type: string, handler: ServerEventHandler) => {
      const set = handlers.get(type) ?? new Set();
      set.add(handler);
      handlers.set(type, set);
      return () => set.delete(handler);
    }),
  };
  setServerEventsForTests(relay as unknown as ServerEventsRelay);
  return {
    relay,
    emit: (type: string, payload: unknown = {}) => {
      for (const handler of handlers.get(type) ?? []) handler(payload);
    },
    count: (type: string) => handlers.get(type)?.size ?? 0,
  };
}

function wrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  setServerEventsForTests(null);
});

describe('useServerEvents', () => {
  it('calls the latest handler and unsubscribes on unmount', () => {
    const { emit, count } = fakeRelay();
    const first = vi.fn();
    const second = vi.fn();
    const { rerender, unmount } = renderHook(
      ({ handler }) => {
        useServerEvents({ alert: handler });
      },
      {
        initialProps: { handler: first },
      },
    );
    rerender({ handler: second });
    emit('alert', { level: 'warning' });
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledWith({ level: 'warning' });
    expect(count('alert')).toBe(1);
    unmount();
    expect(count('alert')).toBe(0);
  });
});

describe('useLivePeopleRefresh', () => {
  it('refreshes people queries once for a burst of events', async () => {
    const { emit } = fakeRelay();
    const client = new QueryClient();
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    renderHook(
      () => {
        useLivePeopleRefresh();
      },
      { wrapper: wrapper(client) },
    );

    emit('person_created', { person_id: 1 });
    emit('database_updated', { action: 'auto_purge' });
    emit('person_created', { person_id: 2 });
    await vi.advanceTimersByTimeAsync(499);
    expect(invalidate).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(invalidate).toHaveBeenCalledOnce();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: peopleKeys.all });
  });

  it('does not refresh after the page has gone', async () => {
    const { emit } = fakeRelay();
    const client = new QueryClient();
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    const { unmount } = renderHook(
      () => {
        useLivePeopleRefresh();
      },
      { wrapper: wrapper(client) },
    );
    emit('person_created');
    unmount();
    await vi.advanceTimersByTimeAsync(1000);
    expect(invalidate).not.toHaveBeenCalled();
  });
});
