import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowsClockwiseIcon, CheckCircleIcon, DatabaseIcon, WarningCircleIcon } from '@phosphor-icons/react';
import { useId, useState, type ReactNode } from 'react';

import { useToast } from '@/app/providers/ToastProvider';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { formatTime } from '@/lib/time';
import { activityKeys, systemApi, systemKeys } from '@/services/api/activity';
import { ApiError } from '@/services/api/client';
import { api, queryKeys } from '@/services/api/endpoints';

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function bytes(size: number): string {
  if (size < 1024) return `${String(size)} B`;
  if (size < 1024 ** 2) return `${(size / 1024).toFixed(0)} KB`;
  if (size < 1024 ** 3) return `${(size / 1024 ** 2).toFixed(1)} MB`;
  return `${(size / 1024 ** 3).toFixed(2)} GB`;
}

function HealthRow({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-3.5 font-semibold text-text">
      {ok ? (
        <CheckCircleIcon weight="fill" aria-hidden="true" className="size-6 shrink-0 text-success" />
      ) : (
        <WarningCircleIcon weight="fill" aria-hidden="true" className="size-6 shrink-0 text-warning" />
      )}
      <span>
        {children}
        {!ok && <span className="sr-only"> (needs attention)</span>}
      </span>
    </li>
  );
}

interface Task {
  id: string;
  title: string;
  /** Shown in the in-place confirmation. */
  warning: string;
  confirm: string;
  danger?: boolean;
  run: () => Promise<string>;
}

function MaintenanceRow({ task }: { task: Task }) {
  const [asking, setAsking] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const warningId = useId();
  const job = useMutation({
    mutationFn: task.run,
    onSuccess: (message) => {
      setResult(message);
      setAsking(false);
      void queryClient.invalidateQueries({ queryKey: systemKeys.diagnostics });
      void queryClient.invalidateQueries({ queryKey: activityKeys.latency });
    },
    onError: (error) => {
      notify(errorText(error, `${task.title} failed.`), 'error');
    },
  });
  return (
    <li className="border-b border-border py-3 last:border-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="font-semibold text-text">{task.title}</p>
        {!asking && (
          <Button
            size="sm"
            disabled={job.isPending}
            onClick={() => {
              setResult(null);
              setAsking(true);
            }}
          >
            {job.isPending ? 'Running…' : 'Run'}
          </Button>
        )}
      </div>
      {asking && (
        <div
          role="group"
          aria-label={`Confirm: ${task.title}`}
          className="mt-2 flex flex-wrap items-center gap-3"
        >
          <p id={warningId} className="text-sm text-text-2">
            {task.warning}
          </p>
          <Button
            size="sm"
            variant={task.danger ? 'danger' : 'primary'}
            disabled={job.isPending}
            aria-describedby={warningId}
            onClick={() => {
              job.mutate();
            }}
          >
            {job.isPending ? 'Running…' : task.confirm}
          </Button>
          <Button
            size="sm"
            disabled={job.isPending}
            onClick={() => {
              setAsking(false);
            }}
          >
            Cancel
          </Button>
        </div>
      )}
      {result && (
        <p role="status" className="mt-1 text-sm text-success">
          {result}
        </p>
      )}
    </li>
  );
}

const TASKS: readonly Task[] = [
  {
    id: 'benchmark',
    title: 'Measure recognition speed',
    warning: 'Runs a short test on this computer. Recognition may slow for a few seconds.',
    confirm: 'Measure',
    run: async () => {
      const result = await systemApi.benchmark();
      return `About ${result.total_latency.avg_ms.toFixed(0)} ms per photo, ${result.fps.toFixed(1)} frames a second.`;
    },
  },
  {
    id: 'reindex',
    title: 'Rebuild face data from photos',
    warning: 'Takes about a minute. Recognition pauses.',
    confirm: 'Rebuild',
    danger: true,
    run: async () => (await systemApi.reindex()).message ?? 'Face data rebuilt.',
  },
  {
    id: 'recompute',
    title: 'Recompute stored matches',
    warning: 'Works out every face again from the stored photos. Recognition pauses.',
    confirm: 'Recompute',
    danger: true,
    run: async () => (await systemApi.recompute()).message ?? 'Matches recomputed.',
  },
  {
    id: 'cache',
    title: 'Clear cached data',
    warning: 'Frees memory. Nothing you saved is removed.',
    confirm: 'Clear',
    run: async () => (await systemApi.clearCache()).message ?? 'Cache cleared.',
  },
];

/** Settings › System (#194): health first, maintenance apart and behind a confirmation. */
export function SystemPage() {
  const diagnostics = useQuery({
    queryKey: systemKeys.diagnostics,
    queryFn: ({ signal }) => systemApi.diagnostics(signal),
  });
  const migrations = useQuery({
    queryKey: systemKeys.migrations,
    queryFn: ({ signal }) => systemApi.migrations(signal),
  });
  const health = useQuery({ queryKey: queryKeys.health, queryFn: ({ signal }) => api.health(signal) });

  const data = diagnostics.data;
  const models = data?.models;
  const allReady = Boolean(
    models &&
    models.face_detector.loaded &&
    models.face_recognizer.loaded &&
    models.expression_classifier.loaded,
  );
  const needsReindex = Boolean(models?.face_recognizer.needs_reindexing);
  const title = diagnostics.isPending
    ? 'Checking AARVI…'
    : diagnostics.isError
      ? 'AARVI did not respond'
      : allReady && !needsReindex
        ? 'AARVI is healthy'
        : 'AARVI needs attention';
  const lead = [
    health.data ? `Version ${health.data.version}` : null,
    data ? `checked ${formatTime(new Date(diagnostics.dataUpdatedAt))}` : null,
  ]
    .filter(Boolean)
    .join(' · ');
  const migrationCount = migrations.data?.current_version;

  return (
    <>
      <PageHeader
        title={title}
        // Reserve the lead line while it loads so the cards below do not jump.
        lead={lead || <span aria-hidden="true">&nbsp;</span>}
        actions={
          <Button disabled={diagnostics.isFetching} onClick={() => void diagnostics.refetch()}>
            <ArrowsClockwiseIcon
              aria-hidden="true"
              className={diagnostics.isFetching ? 'animate-spin' : undefined}
            />
            Check again
          </Button>
        }
      />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <section
          aria-label="Health"
          className="rounded-lg border border-border bg-surface px-5 py-2 shadow-card md:px-6"
        >
          {diagnostics.isPending ? (
            // Same rows as the result, so the page does not shift when it arrives.
            <ul className="divide-y divide-border">
              {['detector', 'matcher', 'expression', 'database', 'storage'].map((row, index) => (
                <li key={row} className="flex items-center gap-3 py-3.5 font-semibold text-text-2">
                  <span aria-hidden="true" className="size-6 shrink-0 rounded-full bg-border" />
                  {index === 0 ? (
                    <span role="status">Checking…</span>
                  ) : (
                    <span aria-hidden="true">&nbsp;</span>
                  )}
                </li>
              ))}
            </ul>
          ) : diagnostics.isError ? (
            <div role="alert" className="flex flex-col items-start gap-3 py-4">
              <p className="text-danger">
                {errorText(diagnostics.error, 'Diagnostics could not be loaded.')}
              </p>
              <Button size="sm" onClick={() => void diagnostics.refetch()}>
                Try again
              </Button>
            </div>
          ) : (
            <ul className="divide-y divide-border">
              <HealthRow ok={models?.face_detector.loaded ?? false}>
                Face finder {models?.face_detector.loaded ? 'ready' : 'not loaded'}
              </HealthRow>
              <HealthRow ok={(models?.face_recognizer.loaded ?? false) && !needsReindex}>
                Face matcher{' '}
                {!models?.face_recognizer.loaded
                  ? 'not loaded'
                  : needsReindex
                    ? `ready; ${String(models.face_recognizer.legacy_embeddings_count ?? 0)} faces need rebuilding`
                    : 'ready'}
              </HealthRow>
              <HealthRow ok={models?.expression_classifier.loaded ?? false}>
                Expression estimator {models?.expression_classifier.loaded ? 'ready' : 'not loaded'}
              </HealthRow>
              <HealthRow ok={!migrations.isError}>
                {migrations.isError
                  ? 'Database version could not be read'
                  : `Database up to date${migrationCount !== undefined ? ` (migration ${String(migrationCount)})` : ''}`}
              </HealthRow>
              {data && (
                <li className="flex items-center gap-3 py-3.5 font-semibold text-text">
                  <DatabaseIcon aria-hidden="true" className="size-6 shrink-0 text-text-2" />
                  Storage: {bytes(
                    data.database.size_bytes + (data.database.upload_assets?.size_bytes ?? 0),
                  )}{' '}
                  used
                </li>
              )}
            </ul>
          )}
        </section>
        <section
          aria-labelledby="maintenance-title"
          className="rounded-lg border border-border bg-surface p-5 shadow-card md:p-6"
        >
          <h2 id="maintenance-title" className="text-xl font-semibold text-text">
            Maintenance
          </h2>
          <p className="mt-0.5 text-text-2">Rarely needed. Each one asks before it runs.</p>
          <ul className="mt-2">
            {TASKS.map((task) => (
              <MaintenanceRow key={task.id} task={task} />
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}
