import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowsClockwiseIcon,
  CaretLeftIcon,
  CaretRightIcon,
  DownloadSimpleIcon,
  EyeSlashIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  TrashIcon,
  WarningCircleIcon,
  XIcon,
} from '@phosphor-icons/react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';

import { useToast } from '@/app/providers/ToastProvider';
import { PageHeader } from '@/components/layout/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { NewFace } from '@/components/ui/faces';
import { Popover } from '@/components/ui/popover';
import { PersonAvatar } from '@/features/people/shared/PersonAvatar';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import { cn } from '@/lib/cn';
import { formatShortDate, formatTime, formatWhen, parseTimestamp } from '@/lib/time';
import { activityApi, activityKeys, daysAgo, type HistoryFilters } from '@/services/api/activity';
import { ApiError, saveDownload } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { HistoryLog } from '@/services/api/schemas';

const PAGE_SIZE = 50;
/** How long a removed row can be brought back before it is deleted on the server. */
const UNDO_MS = 6000;

type Range = 'today' | '7d' | '30d' | 'all';
const RANGES: { value: Exclude<Range, 'all'>; label: string; days: number }[] = [
  { value: 'today', label: 'Today', days: 1 },
  { value: '7d', label: 'Last 7 days', days: 7 },
  { value: '30d', label: 'Last 30 days', days: 30 },
];

const pill =
  'inline-flex h-12 items-center gap-2 rounded-full border px-4 font-semibold transition-colors [&_svg]:size-4';
const pillOff = 'border-border-2 bg-surface text-text hover:border-border-3 hover:bg-subtle';
const pillOn = 'border-text bg-text text-surface';

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function MatchBar({ value }: { value: number | null }) {
  if (value === null) return <span className="text-text-3">–</span>;
  const pct = Math.max(0, Math.min(1, value)) * 100;
  return (
    <span className="flex items-center justify-end gap-2.5">
      <span className="tabular">{value.toFixed(2)}</span>
      <span aria-hidden="true" className="h-1.5 w-14 overflow-hidden rounded-full bg-sunken">
        <span className="block h-full rounded-full bg-text" style={{ width: `${String(pct)}%` }} />
      </span>
    </span>
  );
}

function Snapshot({ log }: { log: HistoryLog }) {
  const [failed, setFailed] = useState(false);
  if (!log.thumbnail_url || failed) {
    return (
      <span className="flex items-center gap-1.5 text-sm text-text-3">
        <EyeSlashIcon aria-hidden="true" className="size-4" />
        Not kept
      </span>
    );
  }
  return (
    <img
      src={log.thumbnail_url}
      alt={`Snapshot of ${log.person_name}`}
      loading="lazy"
      decoding="async"
      className="size-11 rounded-sm object-cover"
      onError={() => {
        setFailed(true);
      }}
    />
  );
}

/** The selected person, as a removable pill, or a "+ Person" picker. */
function PersonFilter({
  personId,
  onChange,
}: {
  personId: number | undefined;
  onChange: (id: number | undefined) => void;
}) {
  const people = useQuery({
    queryKey: peopleKeys.list(''),
    queryFn: ({ signal }) => peopleApi.list('', signal),
  });
  const selected = people.data?.persons.find((p) => p.id === personId);
  if (personId !== undefined) {
    return (
      <button
        type="button"
        className={cn(pill, pillOn)}
        onClick={() => {
          onChange(undefined);
        }}
      >
        {selected?.name ?? 'Person'}
        <XIcon aria-hidden="true" />
        <span className="sr-only">: remove this filter</span>
      </button>
    );
  }
  return (
    <Popover
      label="Choose a person"
      align="start"
      className="max-h-96 w-72 overflow-y-auto"
      trigger={(props) => (
        <button type="button" className={cn(pill, pillOff)} {...props}>
          <PlusIcon aria-hidden="true" />
          Person
        </button>
      )}
    >
      {(close) =>
        people.isPending ? (
          <p className="p-2 text-text-2">Loading…</p>
        ) : (people.data?.persons.length ?? 0) === 0 ? (
          <p className="p-2 text-text-2">Nobody is registered yet.</p>
        ) : (
          <ul>
            {people.data?.persons.map((person) => (
              <li key={person.id}>
                <button
                  type="button"
                  className="flex min-h-12 w-full items-center gap-3 rounded-sm px-2 text-left font-semibold text-text hover:bg-hover"
                  onClick={() => {
                    onChange(person.id);
                    close();
                  }}
                >
                  <PersonAvatar src={person.image_url} personId={person.id} className="size-8" />
                  {person.name}
                </button>
              </li>
            ))}
          </ul>
        )
      }
    </Popover>
  );
}

function ClearAllMenu({ disabled }: { disabled: boolean }) {
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const clear = useMutation({
    mutationFn: () => activityApi.clearHistory(),
    onSuccess: (result) => {
      notify(result.message || 'History cleared.', 'success');
      void queryClient.invalidateQueries({ queryKey: activityKeys.all });
    },
  });
  return (
    <Popover
      label="Delete history"
      className="w-80"
      trigger={(props) => (
        <button
          type="button"
          disabled={disabled}
          className={cn(
            'inline-flex h-12 items-center gap-2 rounded-md border border-border-2 bg-raised px-4 font-semibold text-text hover:border-border-3 hover:bg-subtle disabled:opacity-50 [&_svg]:size-5',
          )}
          {...props}
        >
          <TrashIcon aria-hidden="true" />
          Delete…
        </button>
      )}
    >
      {(close) => (
        <div className="p-2">
          <p className="font-semibold text-text">Delete all history?</p>
          <p className="mt-1 text-sm text-text-2">
            Every sighting and snapshot is removed. People and their photos are kept. This cannot be undone.
          </p>
          {clear.isError && (
            <p role="alert" className="mt-2 text-sm text-danger">
              {errorText(clear.error, 'History could not be deleted.')}
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" onClick={close}>
              Keep history
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={clear.isPending}
              onClick={() => {
                clear.mutate(undefined, { onSuccess: close });
              }}
            >
              {clear.isPending ? 'Deleting…' : 'Delete all history'}
            </Button>
          </div>
        </div>
      )}
    </Popover>
  );
}

/** Activity › History (#193): filters, relaxed rows, and remove with Undo. */
export function HistoryPage() {
  const queryClient = useQueryClient();
  const { notify } = useToast();
  // A person page links here with ?person=<id>: show all of their sightings.
  const [params] = useSearchParams();
  const linkedPerson = /^\d+$/.test(params.get('person') ?? '') ? Number(params.get('person')) : undefined;
  const [range, setRangeState] = useState<Range>(linkedPerson === undefined ? 'today' : 'all');
  const [personId, setPersonIdState] = useState<number | undefined>(linkedPerson);
  const [search, setSearchState] = useState('');
  const q = useDebouncedValue(search, 300);
  const [page, setPage] = useState(0);
  // Any filter change starts again from the newest page.
  const setRange = (value: Range) => {
    setRangeState(value);
    setPage(0);
  };
  const setPersonId = (value: number | undefined) => {
    setPersonIdState(value);
    setPage(0);
  };
  const setSearch = (value: string) => {
    setSearchState(value);
    setPage(0);
  };
  const [exporting, setExporting] = useState(false);

  // Dates are worked out once per range choice, so the query key stays stable.
  const filters = useMemo<HistoryFilters>(() => {
    const days = RANGES.find((r) => r.value === range)?.days;
    return {
      ...(days ? { start: daysAgo(days) } : {}),
      ...(personId !== undefined ? { personId } : {}),
      ...(q.trim() ? { q: q.trim() } : {}),
    };
  }, [range, personId, q]);

  const paged = { ...filters, limit: PAGE_SIZE, offset: page * PAGE_SIZE };
  const history = useQuery({
    queryKey: activityKeys.history(paged),
    queryFn: ({ signal }) => activityApi.history(paged, signal),
    placeholderData: (previous) => previous,
  });
  const people = useQuery({
    queryKey: peopleKeys.list(''),
    queryFn: ({ signal }) => peopleApi.list('', signal),
  });
  const images = useMemo(
    () => new Map((people.data?.persons ?? []).map((p) => [p.id, p.image_url])),
    [people.data],
  );

  // ---- Remove with Undo: the row hides at once; the server delete waits for the undo window.
  const [pending, setPendingState] = useState<HistoryLog | null>(null);
  const pendingRef = useRef<HistoryLog | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const timer = useRef<number | null>(null);
  const undoButton = useRef<HTMLButtonElement>(null);

  const setPending = (log: HistoryLog | null) => {
    pendingRef.current = log;
    setPendingState(log);
  };

  const stopTimer = () => {
    if (timer.current !== null) window.clearInterval(timer.current);
    timer.current = null;
  };

  const commit = async (log: HistoryLog) => {
    try {
      await activityApi.removeLog(log.id);
    } catch (error) {
      notify(errorText(error, 'The sighting could not be removed.'), 'error');
    } finally {
      void queryClient.invalidateQueries({ queryKey: activityKeys.all });
    }
  };

  const finishPending = () => {
    stopTimer();
    const current = pendingRef.current;
    setPending(null);
    if (current) void commit(current);
  };

  const remove = (log: HistoryLog) => {
    finishPending();
    setPending(log);
    setSecondsLeft(Math.round(UNDO_MS / 1000));
    const startedAt = Date.now();
    timer.current = window.setInterval(() => {
      const left = Math.ceil((UNDO_MS - (Date.now() - startedAt)) / 1000);
      if (left <= 0) finishPending();
      else setSecondsLeft(left);
    }, 250);
    window.setTimeout(() => undoButton.current?.focus(), 0);
  };

  const undo = () => {
    stopTimer();
    setPending(null);
    notify('Sighting kept.', 'success');
  };

  // Leaving the page commits a pending removal rather than dropping it silently.
  useEffect(
    () => () => {
      if (timer.current !== null) window.clearInterval(timer.current);
      const current = pendingRef.current;
      pendingRef.current = null;
      if (current) void activityApi.removeLog(current.id).catch(() => undefined);
    },
    [],
  );

  const exportCsv = async () => {
    setExporting(true);
    try {
      saveDownload(await activityApi.exportHistory(filters));
    } catch (error) {
      notify(errorText(error, 'The export failed.'), 'error');
    } finally {
      setExporting(false);
    }
  };

  const logs = history.data?.logs ?? [];
  const total = history.data?.total ?? 0;
  const known = logs.filter((log) => log.status === 'recognized').length;
  const rangeLabel = RANGES.find((r) => r.value === range)?.label ?? 'All time';
  const lead = history.data
    ? `${rangeLabel} · ${String(total)} sighting${total === 1 ? '' : 's'}${
        total <= PAGE_SIZE
          ? ` · ${String(known)} recognised · ${String(logs.length - known)} someone new`
          : ''
      }`
    : rangeLabel;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtered = range !== 'all' || personId !== undefined || q.trim() !== '';

  return (
    <>
      <PageHeader
        title="History"
        lead={lead}
        actions={
          <>
            <Button disabled={exporting || total === 0} onClick={() => void exportCsv()}>
              <DownloadSimpleIcon aria-hidden="true" />
              {exporting ? 'Exporting…' : 'Export CSV'}
            </Button>
            <ClearAllMenu disabled={total === 0 && !filtered} />
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2.5">
        <div role="group" aria-label="When" className="flex flex-wrap gap-2.5">
          {RANGES.map((r) => {
            const on = range === r.value;
            return (
              <button
                key={r.value}
                type="button"
                aria-pressed={on}
                className={cn(pill, on ? pillOn : pillOff)}
                onClick={() => {
                  setRange(on ? 'all' : r.value);
                }}
              >
                {r.label}
                {on && <XIcon aria-hidden="true" />}
              </button>
            );
          })}
        </div>
        <PersonFilter personId={personId} onChange={setPersonId} />
        <label className="relative flex h-12 items-center">
          <span className="sr-only">Search by name</span>
          <MagnifyingGlassIcon
            aria-hidden="true"
            className="pointer-events-none absolute left-3.5 size-5 text-text-3"
          />
          <input
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
            }}
            placeholder="Search by name"
            className="h-12 w-56 rounded-full border border-border-2 bg-surface pr-4 pl-10 text-text placeholder:text-text-3 hover:border-border-3"
          />
        </label>
        {filtered && (
          <button
            type="button"
            className="inline-flex min-h-12 items-center px-1 font-bold text-accent-text underline decoration-2 underline-offset-4"
            onClick={() => {
              setRange('all');
              setPersonId(undefined);
              setSearch('');
            }}
          >
            Clear all
          </button>
        )}
        <p className="ml-auto text-sm text-text-2">Times in your local time</p>
      </div>

      {history.isPending ? (
        <p role="status" className="rounded-lg border border-border bg-surface p-8 text-text-2 shadow-card">
          Loading history…
        </p>
      ) : history.isError ? (
        <div
          role="alert"
          className="flex flex-col items-start gap-3 rounded-lg border border-border bg-surface p-6 shadow-card"
        >
          <p className="flex items-center gap-2 text-danger">
            <WarningCircleIcon aria-hidden="true" className="size-5" />
            {errorText(history.error, 'History could not be loaded.')}
          </p>
          <Button size="sm" onClick={() => void history.refetch()}>
            <ArrowsClockwiseIcon aria-hidden="true" />
            Try again
          </Button>
        </div>
      ) : logs.length === 0 ? (
        <div className="rounded-lg border border-border bg-surface p-8 shadow-card">
          <p className="font-semibold text-text">No sightings {filtered ? 'match these filters' : 'yet'}.</p>
          <p className="mt-1 text-text-2">
            {filtered
              ? 'Try a longer time range or clear the filters.'
              : 'Sightings appear here once Who’s here recognises someone.'}
          </p>
        </div>
      ) : (
        // relative: the sr-only text inside is absolutely positioned and must not escape the scroller.
        <div className="relative overflow-x-auto rounded-lg border border-border bg-surface shadow-card">
          <table className="w-full min-w-[46rem] border-collapse text-left">
            <caption className="sr-only">Sightings, newest first. {lead}</caption>
            <thead>
              <tr className="border-b border-border text-sm text-text-2">
                <th scope="col" className="px-4 py-3 font-semibold">
                  Who
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Outcome
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Time
                </th>
                <th scope="col" className="px-4 py-3 text-right font-semibold">
                  Match
                </th>
                <th scope="col" className="px-4 py-3 font-semibold">
                  Snapshot
                </th>
                <th scope="col" className="px-4 py-3">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {logs.map((log) => {
                const recognised = log.status === 'recognized' && log.person_id !== null;
                const name = recognised ? log.person_name : 'Someone new';
                const at = parseTimestamp(log.timestamp);
                if (pending?.id === log.id) {
                  return (
                    <tr key={log.id} className="bg-deep text-on-deep">
                      <td colSpan={6} className="px-4 py-3">
                        <p role="status" className="flex flex-wrap items-center gap-2 font-semibold">
                          <TrashIcon aria-hidden="true" className="size-5" />
                          Removed the sighting of {name} from {formatTime(at)}.
                          <button
                            ref={undoButton}
                            type="button"
                            onClick={undo}
                            className="inline-flex min-h-12 items-center px-1 font-bold text-accent underline decoration-2 underline-offset-4"
                          >
                            Undo
                          </button>
                          <span aria-hidden="true" className="tabular text-on-deep-2">
                            · {secondsLeft} s
                          </span>
                        </p>
                      </td>
                    </tr>
                  );
                }
                return (
                  <tr key={log.id} className="border-b border-border last:border-0">
                    <th scope="row" className="px-4 py-2.5 font-semibold text-text">
                      <span className="flex items-center gap-3">
                        {recognised ? (
                          <PersonAvatar
                            src={images.get(log.person_id ?? -1) ?? null}
                            personId={log.person_id ?? undefined}
                            className="size-10"
                          />
                        ) : (
                          <NewFace className="size-11" />
                        )}
                        {name}
                      </span>
                    </th>
                    <td className="px-4 py-2.5">
                      {recognised ? (
                        <Badge tone="success">Recognised</Badge>
                      ) : (
                        <Badge tone="warning">Someone new</Badge>
                      )}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-text">
                      {range === 'today' ? formatTime(at) : formatWhen(log.timestamp)}
                    </td>
                    <td className="px-4 py-2.5 text-right text-text">
                      <MatchBar value={log.confidence} />
                    </td>
                    <td className="px-4 py-2.5">
                      <Snapshot log={log} />
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => {
                          remove(log);
                        }}
                        className="inline-flex min-h-12 items-center rounded-sm px-3 text-text-2 hover:bg-hover hover:text-text"
                      >
                        Remove
                        <span className="sr-only">
                          : {name}, {formatShortDate(at)} {formatTime(at)}
                        </span>
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-text-2">
          By default, snapshots are kept only for people you know. Sightings of the same person within a
          minute are combined.
        </p>
        {pages > 1 && (
          <nav aria-label="Pages" className="flex items-center gap-2">
            <Button
              size="sm"
              disabled={page === 0}
              onClick={() => {
                setPage((p) => p - 1);
              }}
            >
              <CaretLeftIcon aria-hidden="true" />
              Newer
            </Button>
            <span className="tabular text-sm text-text-2">
              Page {page + 1} of {pages}
            </span>
            <Button
              size="sm"
              disabled={page + 1 >= pages}
              onClick={() => {
                setPage((p) => p + 1);
              }}
            >
              Older
              <CaretRightIcon aria-hidden="true" />
            </Button>
          </nav>
        )}
      </div>
    </>
  );
}
