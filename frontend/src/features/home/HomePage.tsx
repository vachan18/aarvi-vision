import { useQuery } from '@tanstack/react-query';
import {
  ArrowRightIcon,
  ArrowsClockwiseIcon,
  CheckCircleIcon,
  HouseIcon,
  WarningCircleIcon,
} from '@phosphor-icons/react';
import { Link } from 'react-router';

import { NAV_ITEMS } from '@/app/router/navigation';
import { PageHeader } from '@/components/layout/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';
import { ApiError } from '@/services/api/client';
import { api, queryKeys } from '@/services/api/endpoints';

const CAPABILITY_LABELS: Record<string, string> = {
  camera_preview: 'Camera preview',
  face_detection: 'Face detection',
  face_recognition: 'Face recognition',
  expression_analysis: 'Expression estimates',
  speech_feedback: 'Spoken feedback',
  database: 'Local database',
};

function ServerStatus() {
  const health = useQuery({ queryKey: queryKeys.health, queryFn: ({ signal }) => api.health(signal) });

  if (health.isPending) {
    return (
      <p role="status" className="flex items-center gap-2 text-text-2">
        <ArrowsClockwiseIcon aria-hidden="true" className="size-4 animate-spin" />
        Checking AARVI…
      </p>
    );
  }

  if (health.isError) {
    const message = health.error instanceof ApiError ? health.error.message : 'AARVI did not respond.';
    return (
      <div role="alert" className="flex flex-col items-start gap-3">
        <p className="flex items-center gap-2 text-danger">
          <WarningCircleIcon aria-hidden="true" className="size-5" />
          {message}
        </p>
        <Button size="sm" onClick={() => void health.refetch()}>
          <ArrowsClockwiseIcon aria-hidden="true" />
          Try again
        </Button>
      </div>
    );
  }

  const { data } = health;
  return (
    <div className="flex flex-col gap-4">
      <p className="flex flex-wrap items-center gap-2 text-text">
        <CheckCircleIcon aria-hidden="true" className="size-5 text-success" />
        <span>
          {data.product} is running, version <span className="tabular">{data.version}</span>.
        </span>
      </p>
      <ul className="flex flex-wrap gap-2" aria-label="Capabilities">
        {Object.entries(data.capabilities).map(([key, enabled]) => (
          <li key={key}>
            <Badge tone={enabled ? 'success' : 'neutral'}>
              {CAPABILITY_LABELS[key] ?? key}
              <span className="sr-only">{enabled ? ': available' : ': unavailable'}</span>
            </Badge>
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Entry page of the new interface during the migration (epic #138). It shows
 * live server status and where each feature lives today; nothing here is
 * placeholder data.
 */
export function HomePage() {
  return (
    <>
      <PageHeader
        eyebrow="New interface · preview"
        title="Dashboard"
        icon={HouseIcon}
        lead="AARVI's new interface is being built page by page. Until a page moves here, its link opens the current version, which keeps working exactly as before."
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Panel title="Server status" description="Read live from AARVI.">
          <ServerStatus />
        </Panel>

        <Panel title="Pages" description="Where each part of AARVI lives during the move.">
          <ul className="flex flex-col divide-y divide-border">
            {NAV_ITEMS.filter((item) => item.path !== '/').map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.path} className="flex items-center gap-3 py-3">
                  <Icon aria-hidden="true" className="size-5 shrink-0 text-text-3" />
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-text">{item.label}</p>
                    <p className="text-sm text-text-2">{item.summary}</p>
                  </div>
                  <Link
                    to={item.path}
                    className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-sm font-medium text-accent-text hover:bg-hover"
                  >
                    Open<span className="sr-only"> {item.label}</span>
                    <ArrowRightIcon aria-hidden="true" className="size-4" />
                  </Link>
                </li>
              );
            })}
          </ul>
        </Panel>
      </div>
    </>
  );
}
