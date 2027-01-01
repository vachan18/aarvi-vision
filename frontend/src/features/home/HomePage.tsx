import { useQuery } from '@tanstack/react-query';
import {
  ArrowsClockwiseIcon,
  CheckCircleIcon,
  HourglassMediumIcon,
  ImagesIcon,
  QuestionIcon,
  ScanIcon,
  ShieldCheckIcon,
  UserPlusIcon,
  WarningCircleIcon,
} from '@phosphor-icons/react';
import { useMemo } from 'react';
import { Link } from 'react-router';

import { useAuth } from '@/app/providers/AuthProvider';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import { NewFace } from '@/components/ui/faces';
import { PersonAvatar } from '@/features/people/shared/PersonAvatar';
import { useNeedsYou, type Need, type NeedKind } from '@/hooks/useNeedsYou';
import { cn } from '@/lib/cn';
import {
  formatLongDate,
  formatShortDate,
  formatTime,
  formatWhen,
  greeting,
  hourOfDay,
  parseTimestamp,
} from '@/lib/time';
import { activityApi, activityKeys, startOfToday, systemApi, systemKeys } from '@/services/api/activity';
import { ApiError } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { HistoryLog, PersonSummary } from '@/services/api/schemas';

const card = 'rounded-lg border border-border bg-surface shadow-card';
const linkStyle =
  'font-bold text-accent-text underline decoration-2 underline-offset-4 hover:decoration-accent';

/** One row of Today: a known person with all their sightings, or everyone AARVI did not know. */
interface Visit {
  key: string;
  person: PersonSummary | null;
  name: string;
  times: Date[];
}

function groupVisits(logs: readonly HistoryLog[], people: ReadonlyMap<number, PersonSummary>): Visit[] {
  const groups = new Map<string, Visit>();
  for (const log of logs) {
    const at = parseTimestamp(log.timestamp);
    if (!at) continue;
    const known = log.status === 'recognized' && log.person_id !== null;
    const key = known ? `person-${String(log.person_id)}` : 'someone-new';
    const visit = groups.get(key) ?? {
      key,
      person: known ? (people.get(log.person_id ?? -1) ?? null) : null,
      name: known ? log.person_name : 'Someone new',
      times: [],
    };
    visit.times.push(at);
    groups.set(key, visit);
  }
  for (const visit of groups.values()) visit.times.sort((a, b) => a.getTime() - b.getTime());
  // Most recent first, so the list reads like the ribbon from the right.
  return [...groups.values()].sort(
    (a, b) => (b.times.at(-1)?.getTime() ?? 0) - (a.times.at(-1)?.getTime() ?? 0),
  );
}

const listFormat = new Intl.ListFormat(undefined, { style: 'long', type: 'conjunction' });

function timesText(times: readonly Date[]): string {
  const shown = times.map((t) => formatTime(t));
  if (shown.length <= 3) return listFormat.format(shown);
  return `${shown[0] ?? ''} to ${shown.at(-1) ?? ''}`;
}

function plural(count: number, word: string): string {
  return `${String(count)} ${word}${count === 1 ? '' : 's'}`;
}

// ---- The deep band: today in one sentence and four numbers ----------------------------------

function TodayBand({
  knownToday,
  newToday,
  sightings,
  people,
}: {
  /** Null when who came by is not known: names and history are admin-only ([I6] #211). */
  knownToday: number | null;
  newToday: boolean;
  sightings: number | null;
  people: readonly PersonSummary[] | null;
}) {
  const offsite = useAuth().status?.offsite_copy;
  const now = new Date();
  const came = knownToday === null ? null : knownToday + (newToday ? 1 : 0);
  const headline =
    came === null
      ? 'Today'
      : came === 0
        ? 'Nobody has come by yet today'
        : came === 1
          ? '1 person came by today'
          : `${String(came)} people came by today`;
  const photos = people?.reduce((sum, p) => sum + p.images_count, 0);
  const visitors = people?.filter((p) => p.is_guest).length;
  const kpis: { value: string; label: string }[] = [
    {
      value: sightings === null ? '–' : String(sightings),
      label: sightings === 1 ? 'sighting today' : 'sightings today',
    },
    { value: people ? String(people.length) : '–', label: 'people AARVI knows' },
    { value: photos === undefined ? '–' : String(photos), label: 'reference photos' },
    {
      value: visitors === undefined ? '–' : String(visitors),
      label: visitors === 1 ? 'visitor' : 'visitors',
    },
  ];
  return (
    <section aria-labelledby="home-title" className="rounded-lg bg-deep p-6 text-on-deep md:p-7">
      <p className="text-on-deep-2">
        {formatLongDate(now)} · {greeting(now)}
      </p>
      <h1
        id="home-title"
        tabIndex={-1}
        className="mt-2 text-3xl leading-tight font-semibold text-on-deep md:text-[2.125rem]"
      >
        <span className="sr-only">Home:</span> {headline}
      </h1>
      <p className="mt-1 text-on-deep-2">
        {offsite === false
          ? 'AARVI is running on this computer. Faces never leave it.'
          : 'Recognition runs inside AARVI.'}
        {offsite && ' An encrypted copy is kept with a storage provider, which cannot read it.'}
      </p>
      <dl className="mt-6 grid grid-cols-2 gap-y-5 border-t border-white/15 pt-5 sm:grid-cols-4">
        {kpis.map((kpi, i) => (
          <div
            key={kpi.label}
            className={cn(
              'flex flex-col-reverse gap-1 px-0 sm:px-5',
              i > 0 && 'sm:border-l sm:border-white/15',
              i === 0 && 'sm:pl-0',
            )}
          >
            <dt className="text-sm text-on-deep-2">{kpi.label}</dt>
            <dd className="tabular font-heading text-[2rem] leading-none font-semibold text-on-deep">
              {kpi.value}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

// ---- Last recognised ---------------------------------------------------------------------

function LastRecognised({
  log,
  person,
  isLoading,
  signedOut,
}: {
  log: HistoryLog | null;
  person: PersonSummary | null;
  isLoading: boolean;
  /** Names and history are admin-only ([I6] #211). */
  signedOut: boolean;
}) {
  return (
    <section aria-labelledby="last-title" className={cn(card, 'flex flex-col p-5 md:p-6')}>
      <h2 id="last-title" className="text-base font-medium text-text-2">
        Last recognised
      </h2>
      {signedOut ? (
        <p className="mt-3 text-text-2">Sign in as the carer to see who was recognised.</p>
      ) : isLoading ? (
        <p role="status" className="mt-4 text-text-2">
          Loading…
        </p>
      ) : log ? (
        <div className="mt-3 flex items-center gap-4">
          <PersonAvatar
            src={person?.image_url ?? null}
            personId={log.person_id ?? undefined}
            className="size-20"
          />
          <div className="min-w-0">
            <Badge tone="success">
              <CheckCircleIcon weight="fill" aria-hidden="true" />
              Recognised
            </Badge>
            <p className="mt-1 truncate font-heading text-3xl leading-tight font-semibold text-text">
              {log.person_name}
            </p>
            <p className="text-text-2">{formatWhen(log.timestamp)}</p>
          </div>
        </div>
      ) : (
        <p className="mt-3 text-text-2">
          Nobody has been recognised yet. Open Who&apos;s here to start the camera.
        </p>
      )}
      <div className="mt-5 flex flex-wrap gap-3">
        <Link to="/register" className={buttonVariants({ variant: 'primary' })}>
          <UserPlusIcon aria-hidden="true" />
          Introduce someone
        </Link>
        <Link to="/live" className={buttonVariants({ variant: 'secondary' })}>
          <ScanIcon aria-hidden="true" />
          Open Who&apos;s here
        </Link>
      </div>
    </section>
  );
}

// ---- Today: the ribbon and the list -----------------------------------------------------

function Ribbon({ visits }: { visits: readonly Visit[] }) {
  const now = new Date();
  const hours = visits.flatMap((v) => v.times.map(hourOfDay));
  const from = Math.min(8, Math.floor(Math.min(...hours, 8)));
  const to = Math.max(20, Math.ceil(Math.max(...hours, hourOfDay(now) + 0.5, 20)));
  const span = to - from;
  const at = (hour: number) => `${String(((hour - from) / span) * 100)}%`;
  const ticks: number[] = [];
  for (let h = from; h <= to; h += 2) ticks.push(h);
  const nowHour = hourOfDay(now);
  const dots = visits.flatMap((visit) => visit.times.map((time) => ({ visit, time, hour: hourOfDay(time) })));
  return (
    // The list below says the same thing in words; the ribbon is a picture of it.
    <div aria-hidden="true" className="relative mx-2 mt-2 mb-1 h-24">
      <div className="absolute top-10 right-0 left-0 h-px bg-border-2" />
      {dots.map(({ visit, time, hour }) => (
        <span
          key={`${visit.key}-${String(time.getTime())}`}
          className="absolute top-10 -translate-x-1/2 -translate-y-1/2"
          style={{ left: at(hour) }}
        >
          {visit.person ? (
            <PersonAvatar src={visit.person.image_url} personId={visit.person.id} className="size-9" />
          ) : (
            <NewFace className="size-10" />
          )}
        </span>
      ))}
      {nowHour >= from && nowHour <= to && (
        <span
          className="absolute top-0 flex -translate-x-1/2 flex-col items-center"
          style={{ left: at(nowHour) }}
        >
          <span className="rounded-xs bg-accent px-1.5 text-xs font-bold text-on-accent">Now</span>
          <span className="h-14 w-0.5 bg-accent" />
        </span>
      )}
      {ticks.map((h) => (
        <span
          key={h}
          className="absolute bottom-0 -translate-x-1/2 text-xs whitespace-nowrap text-text-3"
          style={{ left: at(h) }}
        >
          {formatTime(new Date(2000, 0, 1, h % 24, 0)).replace(':00', '')}
        </span>
      ))}
    </div>
  );
}

function TodayCard({
  visits,
  isLoading,
  isError,
  onRetry,
  onSignIn,
}: {
  visits: readonly Visit[];
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
  /** Set when names and history need a carer sign-in first ([I6] #211). */
  onSignIn?: (() => void) | undefined;
}) {
  return (
    <section aria-labelledby="today-title" className={cn(card, 'p-5 md:p-6')}>
      <div className="flex items-center justify-between gap-3">
        <h2 id="today-title" className="text-xl font-semibold text-text">
          Today
        </h2>
        <Link to="/history" className={linkStyle}>
          See all history
        </Link>
      </div>
      {onSignIn ? (
        <div className="flex flex-col items-start gap-3 py-6">
          <p className="text-text-2">Sign in as the carer to see who came by today.</p>
          <Button size="sm" onClick={onSignIn}>
            Sign in
          </Button>
        </div>
      ) : isLoading ? (
        <p role="status" className="py-8 text-text-2">
          Loading today…
        </p>
      ) : isError ? (
        <div role="alert" className="flex flex-col items-start gap-3 py-6">
          <p className="flex items-center gap-2 text-danger">
            <WarningCircleIcon aria-hidden="true" className="size-5" />
            Today&apos;s sightings could not be loaded.
          </p>
          <Button size="sm" onClick={onRetry}>
            <ArrowsClockwiseIcon aria-hidden="true" />
            Try again
          </Button>
        </div>
      ) : visits.length === 0 ? (
        <p className="py-8 text-text-2">
          Nobody has come by yet today. Sightings appear here as AARVI sees people.
        </p>
      ) : (
        <>
          <Ribbon visits={visits} />
          <ul className="mt-3">
            {visits.map((visit) => (
              <li
                key={visit.key}
                className="flex items-center gap-3 border-t border-border py-3 first:border-0"
              >
                {visit.person ? (
                  <PersonAvatar src={visit.person.image_url} personId={visit.person.id} className="size-11" />
                ) : (
                  <NewFace className="size-12" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-text">{visit.name}</p>
                  <p className="text-sm text-text-2">
                    {timesText(visit.times)}
                    {!visit.person && ' · face not kept'}
                  </p>
                </div>
                <p className="shrink-0 text-right text-sm text-text-2">
                  {!visit.person
                    ? 'Not saved'
                    : visit.person.is_guest && visit.person.expires_at
                      ? `Visitor until ${formatShortDate(visit.person.expires_at)}`
                      : plural(visit.times.length, 'sighting')}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

// ---- Needs you and system --------------------------------------------------------------

const NEED_ICON: Record<NeedKind, typeof HourglassMediumIcon> = {
  'visitor-ending': HourglassMediumIcon,
  'few-photos': ImagesIcon,
  'someone-new': QuestionIcon,
};

const NEED_TILE: Record<NeedKind, string> = {
  'visitor-ending': 'bg-warning-soft text-warning',
  'few-photos': 'bg-accent-soft text-accent-text',
  'someone-new': 'bg-sunken text-text-2',
};

function NeedRow({ need }: { need: Need }) {
  const Icon = NEED_ICON[need.kind];
  return (
    <li className={cn(card, 'flex items-center gap-4 p-4')}>
      <span
        aria-hidden="true"
        className={cn(
          'grid size-11 shrink-0 place-items-center rounded-md [&_svg]:size-6',
          NEED_TILE[need.kind],
        )}
      >
        <Icon />
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-semibold [overflow-wrap:anywhere] text-text">{need.title}</p>
        <p className="text-sm text-text-2">{need.detail}</p>
      </div>
      <Link
        to={need.to}
        className="inline-flex h-12 shrink-0 items-center rounded-md bg-accent-soft px-4 font-bold text-accent-text hover:bg-active"
      >
        {need.action}
        <span className="sr-only">: {need.title}</span>
      </Link>
    </li>
  );
}

function NeedsYou() {
  const { needs, isLoading } = useNeedsYou();
  return (
    <section aria-labelledby="needs-title">
      <h2 id="needs-title" className="flex items-center gap-2 text-xl font-semibold text-text">
        Needs you
        {needs.length > 0 && (
          <span className="grid h-6 min-w-6 place-items-center rounded-full bg-danger-soft px-1.5 text-sm font-bold text-danger">
            <span className="sr-only">(</span>
            {needs.length}
            <span className="sr-only"> items)</span>
          </span>
        )}
      </h2>
      {isLoading ? (
        <p role="status" className="mt-3 text-text-2">
          Checking…
        </p>
      ) : needs.length === 0 ? (
        <p className={cn(card, 'mt-3 flex items-center gap-3 p-4 text-text-2')}>
          <CheckCircleIcon aria-hidden="true" className="size-6 text-success" weight="fill" />
          Nothing needs you right now.
        </p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2.5">
          {needs.map((need) => (
            <NeedRow key={need.id} need={need} />
          ))}
        </ul>
      )}
    </section>
  );
}

const MODEL_NAMES = {
  face_detector: 'face finder',
  face_recognizer: 'matcher',
  expression_classifier: 'expression estimate',
} as const;

function SystemCard() {
  const diagnostics = useQuery({
    queryKey: systemKeys.diagnostics,
    queryFn: ({ signal }) => systemApi.diagnostics(signal),
  });
  let icon = <ArrowsClockwiseIcon aria-hidden="true" className="size-6 animate-spin text-text-3" />;
  let title = 'Checking AARVI…';
  let detail = '';
  if (diagnostics.isError) {
    icon = <WarningCircleIcon aria-hidden="true" weight="fill" className="size-6 text-danger" />;
    title = 'AARVI did not respond';
    detail = diagnostics.error instanceof ApiError ? diagnostics.error.message : 'Try again in a moment.';
  } else if (diagnostics.data) {
    const models = diagnostics.data.models;
    const missing = (Object.keys(MODEL_NAMES) as (keyof typeof MODEL_NAMES)[]).filter(
      (key) => !models[key].loaded,
    );
    const checked = formatTime(new Date(diagnostics.dataUpdatedAt));
    if (missing.length === 0) {
      icon = <ShieldCheckIcon aria-hidden="true" weight="fill" className="size-6 text-success" />;
      title = 'All systems ready';
      detail = `Face finder, matcher and expression estimate · checked ${checked}`;
    } else {
      icon = <WarningCircleIcon aria-hidden="true" weight="fill" className="size-6 text-warning" />;
      title = 'Something is not ready';
      detail = `Not loaded: ${missing.map((key) => MODEL_NAMES[key]).join(', ')} · checked ${checked}`;
    }
  }
  return (
    <section aria-label="System status" className={cn(card, 'flex items-center gap-4 p-4')}>
      {icon}
      <div className="min-w-0 flex-1" role={diagnostics.isPending ? 'status' : undefined}>
        <p className="font-semibold text-text">{title}</p>
        {detail && <p className="text-sm text-text-2">{detail}</p>}
      </div>
      <Link to="/diagnostics" className={cn(linkStyle, 'inline-flex min-h-12 items-center')}>
        System
      </Link>
    </section>
  );
}

// ---- Page -----------------------------------------------------------------------------

/** Home (#192): what needs the carer, then who came by today. Every number comes from the API. */
export function HomePage() {
  const today = useMemo(() => startOfToday(), []);
  // Names, faces and history are admin-only ([I6] #211): ask for them only when they
  // will be returned, so a signed-out visitor sees a sign-in hint, not a passcode dialog.
  const { status, requestSignIn, canSeeAdminData: canSee } = useAuth();
  const signedOut = status !== undefined && !canSee;
  const people = useQuery({
    queryKey: peopleKeys.list(''),
    queryFn: ({ signal }) => peopleApi.list('', signal),
    enabled: canSee,
  });
  const stats = useQuery({
    queryKey: activityKeys.stats,
    queryFn: ({ signal }) => activityApi.stats(signal),
  });
  const todayLogs = useQuery({
    queryKey: activityKeys.history({ start: today, limit: 500 }),
    queryFn: ({ signal }) => activityApi.history({ start: today, limit: 500 }, signal),
    enabled: canSee,
  });
  const recent = useQuery({
    queryKey: activityKeys.history({ limit: 50 }),
    queryFn: ({ signal }) => activityApi.history({ limit: 50 }, signal),
    enabled: canSee,
  });

  const byId = useMemo(
    () => new Map((people.data?.persons ?? []).map((person) => [person.id, person])),
    [people.data],
  );
  const visits = useMemo(() => groupVisits(todayLogs.data?.logs ?? [], byId), [todayLogs.data, byId]);
  const lastLog =
    recent.data?.logs.find((log) => log.status === 'recognized' && log.person_id !== null) ?? null;

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:gap-6">
      <div className="flex flex-col gap-5 lg:gap-6">
        <TodayBand
          knownToday={signedOut ? null : visits.filter((v) => v.key !== 'someone-new').length}
          newToday={visits.some((v) => v.key === 'someone-new')}
          sightings={stats.data?.stats.today_count ?? null}
          people={people.data?.persons ?? null}
        />
        <TodayCard
          visits={visits}
          isLoading={todayLogs.isPending}
          isError={todayLogs.isError}
          onRetry={() => void todayLogs.refetch()}
          onSignIn={signedOut ? () => void requestSignIn() : undefined}
        />
      </div>
      <div className="flex flex-col gap-5 lg:gap-6">
        <LastRecognised
          log={lastLog}
          person={lastLog?.person_id ? (byId.get(lastLog.person_id) ?? null) : null}
          isLoading={recent.isPending}
          signedOut={signedOut}
        />
        <NeedsYou />
        <SystemCard />
      </div>
    </div>
  );
}
