import { useQuery } from '@tanstack/react-query';
import {
  ArrowsClockwiseIcon,
  CaretRightIcon,
  DownloadSimpleIcon,
  WarningCircleIcon,
} from '@phosphor-icons/react';
import { useMemo, useState, type ReactNode } from 'react';

import { useToast } from '@/app/providers/ToastProvider';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { NewFace } from '@/components/ui/faces';
import { Segmented } from '@/components/ui/segmented';
import { PersonAvatar } from '@/features/people/shared/PersonAvatar';
import { cn } from '@/lib/cn';
import { signatureColor, useSignature } from '@/lib/signatures';
import { formatShortDate, formatTime, parseTimestamp } from '@/lib/time';
import { activityApi, activityKeys, daysAgo } from '@/services/api/activity';
import { ApiError, saveDownload } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { HistoryLog } from '@/services/api/schemas';

type Range = '24h' | '7d' | '30d';
const RANGES: readonly { value: Range; label: string; days: number; title: string }[] = [
  { value: '24h', label: 'Today', days: 1, title: 'Today' },
  { value: '7d', label: '7 days', days: 7, title: 'This week' },
  { value: '30d', label: '30 days', days: 30, title: 'Last 30 days' },
];
/** The most sightings read per range; the API's own limit. */
const SAMPLE = 500;

const card = 'rounded-lg border border-border bg-surface p-5 shadow-card md:p-6';

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function hourLabel(hour: number): string {
  return formatTime(new Date(2000, 0, 1, hour % 24, 0)).replace(':00', '');
}

function partOfDay(hours: readonly number[]): string {
  if (hours.length === 0) return '';
  const sorted = [...hours].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)] ?? 12;
  if (median < 12) return 'usually in the morning';
  if (median < 18) return 'usually in the afternoon';
  return 'usually in the evening';
}

function Card({ title, lead, children }: { title: string; lead?: string; children: ReactNode }) {
  return (
    <section className={card} aria-label={title}>
      <h2 className="text-xl font-semibold text-text">{title}</h2>
      {lead && <p className="mt-0.5 text-sm text-text-2">{lead}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

interface Visitor {
  personId: number | null;
  name: string;
  count: number;
  hours: number[];
}

function VisitorBar({ visitor, max, image }: { visitor: Visitor; max: number; image: string | null }) {
  const width = `${String(Math.max(4, (visitor.count / max) * 100))}%`;
  return (
    <li className="grid grid-cols-[minmax(7rem,9rem)_1fr_2.5rem] items-center gap-3 py-1.5">
      <span className="flex min-w-0 items-center gap-2.5 font-semibold text-text">
        {visitor.personId === null ? (
          <NewFace className="size-8" />
        ) : (
          <PersonAvatar src={image} personId={visitor.personId} className="size-7" />
        )}
        <span className="truncate">{visitor.name}</span>
      </span>
      <span aria-hidden="true" className="h-5">
        {visitor.personId === null ? (
          <span
            className="block h-full rounded-xs border-2 border-dashed border-border-3"
            style={{ width }}
          />
        ) : (
          <SignatureFill personId={visitor.personId} width={width} />
        )}
      </span>
      <span className="tabular text-right font-semibold text-text">{visitor.count}</span>
    </li>
  );
}

function SignatureFill({ personId, width }: { personId: number; width: string }) {
  const signature = useSignature(personId);
  return (
    <span
      className="block h-full rounded-xs"
      style={{ width, background: `color-mix(in srgb, ${signatureColor(signature)} 70%, var(--c-text-3))` }}
    />
  );
}

function HourChart({ counts }: { counts: Map<number, number> }) {
  const hours = [...counts.keys()];
  const from = Math.min(8, ...hours);
  const to = Math.max(17, ...hours);
  const slots: { hour: number; count: number }[] = [];
  for (let h = from; h <= to; h++) slots.push({ hour: h, count: counts.get(h) ?? 0 });
  const max = Math.max(1, ...slots.map((s) => s.count));
  const peak = slots.reduce(
    (best, s) => (s.count > best.count ? s : best),
    slots[0] ?? { hour: 0, count: 0 },
  );
  return (
    <>
      <div aria-hidden="true" className="flex h-40 items-end gap-1.5 border-b border-border-2">
        {slots.map((slot) => (
          <span
            key={slot.hour}
            className={cn(
              'flex-1 rounded-t-xs',
              slot.hour === peak.hour && slot.count > 0
                ? 'bg-accent-text'
                : 'bg-[color-mix(in_srgb,var(--c-accent-text)_25%,var(--c-surface))]',
            )}
            style={{ height: `${String(Math.max(2, (slot.count / max) * 100))}%` }}
          />
        ))}
      </div>
      <div aria-hidden="true" className="mt-1.5 flex justify-between text-xs text-text-3">
        <span>{hourLabel(from)}</span>
        <span>{hourLabel(Math.round((from + to) / 2))}</span>
        <span>{hourLabel(to)}</span>
      </div>
      <table className="sr-only">
        <caption>Sightings by hour</caption>
        <thead>
          <tr>
            <th scope="col">Hour</th>
            <th scope="col">Sightings</th>
          </tr>
        </thead>
        <tbody>
          {slots.map((slot) => (
            <tr key={slot.hour}>
              <th scope="row">{hourLabel(slot.hour)}</th>
              <td>{slot.count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Expressions({ range }: { range: Range }) {
  const expressions = useQuery({
    queryKey: activityKeys.expressions(range),
    queryFn: ({ signal }) => activityApi.expressions(range, signal),
  });
  if (expressions.isPending)
    return (
      <Card title="Expressions">
        <p role="status" className="text-text-2">
          Loading…
        </p>
      </Card>
    );
  if (expressions.isError)
    return (
      <Card title="Expressions">
        <p role="alert" className="text-danger">
          {errorText(expressions.error, 'Expressions could not be loaded.')}
        </p>
      </Card>
    );
  const rows = [...expressions.data.distribution].sort((a, b) => b.count - a.count).slice(0, 5);
  const max = Math.max(1, ...rows.map((r) => r.count));
  const top = rows.slice(0, 2).map((r) => r.label.toLowerCase());
  const title = rows.length === 0 ? 'No expressions yet' : `Mostly ${top.join(' or ')}`;
  return (
    <Card title={title} lead="Expressions are estimates and can be wrong">
      {rows.length === 0 ? (
        <p className="text-text-2">Nothing was estimated in this period.</p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.raw_label} className="grid grid-cols-[7rem_1fr_2.5rem] items-center gap-3 py-1.5">
              <span className="text-text">{row.label}</span>
              <span aria-hidden="true" className="h-5">
                <span
                  className="block h-full rounded-xs bg-[color-mix(in_srgb,var(--c-accent-text)_30%,var(--c-surface))]"
                  style={{ width: `${String(Math.max(4, (row.count / max) * 100))}%` }}
                />
              </span>
              <span className="tabular text-right font-semibold text-text">{row.count}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Performance() {
  const [open, setOpen] = useState(false);
  const latency = useQuery({
    queryKey: activityKeys.latency,
    queryFn: ({ signal }) => activityApi.latency(signal),
  });
  const data = latency.data;
  const summary = data
    ? data.samples_count > 0
      ? `AARVI takes about ${String(Math.round(data.avg_total_ms))} ms per photo on this computer`
      : 'No timings yet: they appear once Who’s here has run'
    : latency.isError
      ? 'Timings could not be loaded'
      : 'Loading…';
  return (
    <details
      className="rounded-lg border border-border bg-surface shadow-card"
      open={open}
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 px-5 font-semibold text-text md:px-6 [&::-webkit-details-marker]:hidden">
        <CaretRightIcon
          aria-hidden="true"
          className={cn('size-5 transition-transform', open && 'rotate-90')}
        />
        Performance details
        <span className="font-normal text-text-2">· {summary}</span>
      </summary>
      {data && data.samples_count > 0 && (
        <dl className="grid grid-cols-2 gap-4 px-5 pb-5 sm:grid-cols-5 md:px-6">
          {[
            ['Per photo', `${data.avg_total_ms.toFixed(0)} ms`],
            ['Finding faces', `${data.avg_detection_ms.toFixed(0)} ms`],
            ['Matching', `${data.avg_recognition_ms.toFixed(0)} ms`],
            ['Frames a second', data.current_fps.toFixed(1)],
            ['Slow moments', String(data.spikes_count)],
          ].map(([label, value]) => (
            <div key={label} className="flex flex-col-reverse">
              <dt className="text-sm text-text-2">{label}</dt>
              <dd className="tabular text-xl font-semibold text-text">{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </details>
  );
}

/** Activity › Insights (#193): each card answers one question from real sightings. */
export function InsightsPage() {
  const { notify } = useToast();
  const [range, setRange] = useState<Range>('7d');
  const [exporting, setExporting] = useState(false);
  const current = RANGES.find((r) => r.value === range) ?? RANGES[1];
  const start = useMemo(() => daysAgo(current?.days ?? 7), [current]);
  const filters = { start, limit: SAMPLE };
  const history = useQuery({
    queryKey: activityKeys.history(filters),
    queryFn: ({ signal }) => activityApi.history(filters, signal),
  });
  const people = useQuery({
    queryKey: peopleKeys.list(''),
    queryFn: ({ signal }) => peopleApi.list('', signal),
  });
  const images = useMemo(
    () => new Map((people.data?.persons ?? []).map((p) => [p.id, p.image_url])),
    [people.data],
  );

  const summary = useMemo(() => {
    const logs: readonly HistoryLog[] = history.data?.logs ?? [];
    const visitors = new Map<string, Visitor>();
    const byHour = new Map<number, number>();
    let known = 0;
    for (const log of logs) {
      const at = parseTimestamp(log.timestamp);
      if (!at) continue;
      const recognised = log.status === 'recognized' && log.person_id !== null;
      if (recognised) known += 1;
      const key = recognised ? String(log.person_id) : 'new';
      const visitor = visitors.get(key) ?? {
        personId: recognised ? log.person_id : null,
        name: recognised ? log.person_name : 'Someone new',
        count: 0,
        hours: [],
      };
      visitor.count += 1;
      visitor.hours.push(at.getHours());
      visitors.set(key, visitor);
      byHour.set(at.getHours(), (byHour.get(at.getHours()) ?? 0) + 1);
    }
    const ranked = [...visitors.values()]
      .filter((v) => v.personId !== null)
      .sort((a, b) => b.count - a.count)
      .slice(0, 6);
    const someoneNew = visitors.get('new');
    return { count: logs.length, known, ranked, someoneNew, byHour };
  }, [history.data]);

  const exportPresence = async () => {
    setExporting(true);
    try {
      saveDownload(await activityApi.exportPresence());
    } catch (error) {
      notify(errorText(error, 'The export failed.'), 'error');
    } finally {
      setExporting(false);
    }
  };

  const total = history.data?.total ?? 0;
  const startDate = parseTimestamp(start);
  const dates =
    range === '24h'
      ? formatShortDate(new Date())
      : `${formatShortDate(startDate)} to ${formatShortDate(new Date())}`;
  const lead = history.data ? `${dates} · ${String(total)} sighting${total === 1 ? '' : 's'}` : dates;
  const sampled = total > SAMPLE;

  const top = summary.ranked[0];
  const max = Math.max(1, ...summary.ranked.map((v) => v.count), summary.someoneNew?.count ?? 0);
  const peakHour = [...summary.byHour.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
  const unknown = summary.count - summary.known;
  const knownPct = summary.count ? Math.round((summary.known / summary.count) * 100) : 0;

  return (
    <>
      <PageHeader
        title={current?.title ?? 'Insights'}
        lead={lead}
        actions={
          <>
            <Segmented label="Time range" value={range} options={RANGES} onChange={setRange} />
            <Button disabled={exporting} onClick={() => void exportPresence()}>
              <DownloadSimpleIcon aria-hidden="true" />
              {exporting ? 'Exporting…' : 'Export who was here'}
            </Button>
          </>
        }
      />

      {history.isPending ? (
        <p role="status" className={cn(card, 'text-text-2')}>
          Loading insights…
        </p>
      ) : history.isError ? (
        <div role="alert" className={cn(card, 'flex flex-col items-start gap-3')}>
          <p className="flex items-center gap-2 text-danger">
            <WarningCircleIcon aria-hidden="true" className="size-5" />
            {errorText(history.error, 'Insights could not be loaded.')}
          </p>
          <Button size="sm" onClick={() => void history.refetch()}>
            <ArrowsClockwiseIcon aria-hidden="true" />
            Try again
          </Button>
        </div>
      ) : (
        <div className="flex flex-col gap-5">
          {sampled && (
            <p className="text-sm text-text-2">
              Based on the latest {SAMPLE} of {total} sightings in this period.
            </p>
          )}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <Card
              title={top ? `${top.name} came by most` : 'Nobody known came by'}
              lead={
                top
                  ? `${String(top.count)} time${top.count === 1 ? '' : 's'}, ${partOfDay(top.hours)}`
                  : 'No one AARVI knows was seen in this period.'
              }
            >
              {summary.ranked.length === 0 && !summary.someoneNew ? (
                <p className="text-text-2">No sightings in this period.</p>
              ) : (
                <ul>
                  {summary.ranked.map((visitor) => (
                    <VisitorBar
                      key={visitor.personId}
                      visitor={visitor}
                      max={max}
                      image={images.get(visitor.personId ?? -1) ?? null}
                    />
                  ))}
                  {summary.someoneNew && <VisitorBar visitor={summary.someoneNew} max={max} image={null} />}
                </ul>
              )}
            </Card>
            <Card
              title={
                peakHour === undefined
                  ? 'No visits yet'
                  : `Most visits happen between ${hourLabel(peakHour)} and ${hourLabel(peakHour + 1)}`
              }
              lead="Sightings by hour, your local time"
            >
              <HourChart counts={summary.byHour} />
            </Card>
            <Card
              title={`${String(summary.known)} recognised, ${String(unknown)} not`}
              lead={
                summary.count
                  ? `${String(knownPct)}% of sightings were someone you know`
                  : 'No sightings in this period'
              }
            >
              <div aria-hidden="true" className="flex h-7 overflow-hidden rounded-xs bg-sunken">
                <span className="bg-success" style={{ width: `${String(knownPct)}%` }} />
                <span
                  className="flex-1 bg-[repeating-linear-gradient(135deg,var(--c-warning)_0_6px,color-mix(in_srgb,var(--c-warning)_55%,var(--c-surface))_6px_12px)]"
                  hidden={unknown === 0}
                />
              </div>
              <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-text-2">
                <li className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-3 rounded-full bg-success" />
                  Recognised {summary.known}
                </li>
                <li className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-3 rounded-full bg-warning" />
                  Not recognised {unknown}
                </li>
              </ul>
            </Card>
            <Expressions range={range} />
          </div>
          <Performance />
        </div>
      )}
    </>
  );
}
