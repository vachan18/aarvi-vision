import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';

import { peopleKeys } from '@/services/api/people';

import { getServerEvents, type ServerEventHandler, type ServerEventType } from './serverEvents';

type Handlers = Partial<Record<ServerEventType, ServerEventHandler>>;

/**
 * Run handlers for live server events while the component is mounted. Handlers
 * may change between renders; the subscription only changes with the event types.
 */
export function useServerEvents(handlers: Handlers): void {
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });

  const types = (Object.keys(handlers) as ServerEventType[]).sort().join(',');
  useEffect(() => {
    if (!types) return undefined;
    const relay = getServerEvents();
    const unsubscribers = (types.split(',') as ServerEventType[]).map((type) =>
      relay.subscribe(type, (payload) => latest.current[type]?.(payload)),
    );
    return () => {
      for (const unsubscribe of unsubscribers) unsubscribe();
    };
  }, [types]);
}

const REFRESH_DEBOUNCE_MS = 500;

/**
 * Refresh every people query when someone is registered or the database changes,
 * in this tab or another (manage.js scheduleLiveRefresh). Debounced so a burst
 * of events, such as a batch enrolment, causes one refetch.
 */
export function useLivePeopleRefresh(): void {
  const queryClient = useQueryClient();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  const schedule = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      timer.current = null;
      void queryClient.invalidateQueries({ queryKey: peopleKeys.all });
    }, REFRESH_DEBOUNCE_MS);
  };

  useServerEvents({ person_created: schedule, database_updated: schedule });
}
