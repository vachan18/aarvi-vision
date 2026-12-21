import {
  EyeIcon,
  PulseIcon,
  UserCheckIcon,
  UserCircleDashedIcon,
  UsersThreeIcon,
} from '@phosphor-icons/react';
import { AnimatePresence, motion } from 'motion/react';
import { useId } from 'react';

import { Badge } from '@/components/ui/badge';
import { Switch } from '@/components/ui/switch';
import { cn } from '@/lib/cn';
import type { Face, RecognitionResult } from '@/services/api/recognition';

import type { FaceBlinks } from '../useEyeBlink';

/** Shown only until the first answer arrives: the server sends its own cutoff (match_threshold). */
export const DEFAULT_MATCH_CUTOFF = 0.4;

const pct = (value: number, digits = 0) => `${(value * 100).toFixed(digits)}%`;

function primaryFace(result: RecognitionResult): Face | undefined {
  return (
    result.faces.find((f) => f.status === 'recognized') ??
    result.faces.find((f) => f.status === 'confirming') ??
    result.faces.find((f) => f.status === 'uncertain') ??
    result.faces[0]
  );
}

function ConfidenceDial({ face, cutoff }: { face: Face | undefined; cutoff: number }) {
  const value = face ? Math.max(0, Math.min(1, face.similarity)) : null;
  const circumference = 2 * Math.PI * 48;
  const tone = !face
    ? 'neutral'
    : face.status === 'recognized'
      ? 'success'
      : face.status === 'uncertain' || face.status === 'confirming'
        ? 'warning'
        : 'danger';
  const zone = !face
    ? 'Waiting for a scan'
    : face.status === 'recognized'
      ? 'Person matched'
      : face.status === 'confirming'
        ? 'Confirming'
        : face.status === 'uncertain'
          ? 'Could not confirm'
          : 'No registered match';
  return (
    <div className="flex items-center gap-4 rounded-lg border border-border bg-raised p-4">
      <svg viewBox="0 0 120 120" className="size-24 shrink-0" aria-hidden="true" focusable="false">
        <circle cx="60" cy="60" r="48" fill="none" strokeWidth="9" className="stroke-border-2" />
        {/* The cutoff mark at the server's match threshold. */}
        <circle
          cx="60"
          cy="60"
          r="48"
          fill="none"
          strokeWidth="9"
          className="stroke-text-3"
          strokeDasharray={`3 ${circumference - 3}`}
          strokeDashoffset={-circumference * cutoff + 1.5}
          transform="rotate(-90 60 60)"
        />
        <circle
          cx="60"
          cy="60"
          r="48"
          fill="none"
          strokeWidth="9"
          strokeLinecap="round"
          transform="rotate(-90 60 60)"
          className={cn(
            'transition-[stroke-dashoffset] duration-300',
            tone === 'success' && 'stroke-success',
            tone === 'warning' && 'stroke-warning',
            tone === 'danger' && 'stroke-danger',
            tone === 'neutral' && 'stroke-transparent',
          )}
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - (value ?? 0))}
        />
        <text x="60" y="64" textAnchor="middle" className="tabular fill-text text-xl font-semibold">
          {value === null ? '—' : pct(value)}
        </text>
      </svg>
      <div className="min-w-0">
        <p className="text-sm font-semibold text-text-3">Match score</p>
        <p className="mt-1">
          <Badge tone={tone === 'neutral' ? 'neutral' : tone}>
            {zone}
            {value !== null && <span className="sr-only">, similarity {pct(value)}</span>}
          </Badge>
        </p>
        <p className="mt-2 text-sm text-text-2">
          Similarity compares this face with registered people. It isn’t a probability. Cutoff{' '}
          {pct(cutoff, 1)}.
        </p>
      </div>
    </div>
  );
}

function expressionText(face: Face): { text: string; tone: 'neutral' | 'warning' | 'accent' } {
  const expression = face.expression;
  if (expression?.status === 'classified' && expression.label) {
    const name = expression.label.charAt(0).toUpperCase() + expression.label.slice(1);
    return { text: `${name} (${pct(expression.confidence ?? 0)})`, tone: 'accent' };
  }
  if (expression?.status === 'uncertain') {
    return { text: `Uncertain${expression.candidate ? ` (${expression.candidate})` : ''}`, tone: 'warning' };
  }
  return { text: 'Face too small or unclear to estimate', tone: 'neutral' };
}

function ExpressionBars({ face }: { face: Face }) {
  const scores = Object.entries(face.expression?.scores ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 4);
  if (scores.length === 0) return null;
  const top = face.expression?.label?.toLowerCase();
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold text-text-3">Expression estimate details</h3>
      <ul className="flex flex-col gap-2">
        {scores.map(([label, score]) => (
          <li key={label} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-3 text-sm">
            <span className="truncate text-text-2 capitalize">{label}</span>
            <span className="h-2 overflow-hidden rounded-full bg-sunken" aria-hidden="true">
              <span
                className={cn(
                  'block h-full rounded-full',
                  label.toLowerCase() === top ? 'bg-accent' : 'bg-text-3',
                )}
                style={{ width: pct(score) }}
              />
            </span>
            <span className="tabular text-right text-text">{pct(score)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function FaceCards({ faces }: { faces: Face[] }) {
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold text-text-3">People in view</h3>
      <ul className="flex flex-col gap-2">
        {faces.map((face, index) => {
          const expression = expressionText(face);
          return (
            <li
              key={`${face.person_id ?? 'face'}-${index}`}
              className="rounded-md border border-border bg-raised p-3"
            >
              <p className="flex flex-wrap items-center gap-2 text-sm">
                <span className="text-text-2">Face {index + 1}:</span>
                {face.status === 'recognized' ? (
                  <Badge tone="success">
                    {face.name ?? 'Registered person'} ({pct(face.similarity, 1)})
                  </Badge>
                ) : face.status === 'confirming' ? (
                  <Badge tone="warning">Confirming who this is…</Badge>
                ) : face.status === 'uncertain' ? (
                  <Badge tone="warning">Uncertain match ({pct(face.similarity, 1)})</Badge>
                ) : (
                  <Badge tone="danger">Not recognized</Badge>
                )}
              </p>
              <p className="mt-1.5 text-sm text-text-2">Expression estimate: {expression.text}</p>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

interface ResultsPanelProps {
  result: RecognitionResult | null;
  cameraOn: boolean;
  scanning: boolean;
  blink: {
    enabled: boolean;
    onToggle: (on: boolean) => void;
    count: number;
    faces: FaceBlinks[];
    status: string;
  };
}

export function ResultsPanel({ result, cameraOn, scanning, blink }: ResultsPanelProps) {
  const blinkFacesHeadingId = useId();
  const faces = result?.faces ?? [];
  const known = faces.filter((f) => f.status === 'recognized');
  const notKnown = faces.length - known.length;
  const face = result ? primaryFace(result) : undefined;
  const cutoff = result?.match_threshold ?? DEFAULT_MATCH_CUTOFF;

  let hero: React.ReactNode;
  if (!result) {
    hero = (
      <Badge>
        {cameraOn ? 'Choose Recognize faces or turn on continuous recognition' : 'Start the camera to begin'}
      </Badge>
    );
  } else if (faces.length === 0) {
    hero = <Badge>No face in view. Move into view and try again.</Badge>;
  } else if (known.length > 0) {
    hero = (
      <span className="flex flex-wrap gap-2">
        {known.map((f, i) => (
          <Badge key={`${f.person_id ?? i}`} tone="success" className="text-md">
            {f.name ?? 'Registered person'} ({pct(f.similarity)})
          </Badge>
        ))}
      </span>
    );
  } else if (faces.some((f) => f.status === 'confirming')) {
    hero = <Badge tone="warning">Confirming who this is… Hold the view for a moment.</Badge>;
  } else if (faces.some((f) => f.status === 'uncertain')) {
    hero = <Badge tone="warning">We couldn’t confirm this person. Try a clearer view.</Badge>;
  } else {
    hero = <Badge tone="danger">No registered person matched</Badge>;
  }

  return (
    <section aria-labelledby="results-heading" className="rounded-lg border border-border bg-surface">
      <header className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div>
          <h2 id="results-heading" className="text-lg font-semibold text-text">
            Recognition
          </h2>
          <p className="text-sm text-text-2">{scanning ? 'Checking this view…' : 'Latest scan'}</p>
        </div>
        <Badge>
          <UsersThreeIcon aria-hidden="true" />
          <span className="tabular">{faces.length}</span> in view
        </Badge>
      </header>

      <div className="flex flex-col gap-5 px-5 py-4">
        <div>
          <p className="mb-2 text-sm font-semibold text-text-3">Identified person</p>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={result ? `${known.map((f) => f.person_id).join('-')}|${faces.length}` : 'none'}
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18 }}
            >
              {hero}
            </motion.div>
          </AnimatePresence>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <p className="flex items-center gap-2 rounded-md border border-border bg-raised px-3 py-2.5 text-sm text-text-2">
            <UserCheckIcon aria-hidden="true" className="size-5 text-success" />
            <span>
              <strong className="tabular text-lg text-text">{known.length}</strong> recognized
            </span>
          </p>
          <p className="flex items-center gap-2 rounded-md border border-border bg-raised px-3 py-2.5 text-sm text-text-2">
            <UserCircleDashedIcon aria-hidden="true" className="size-5 text-warning" />
            <span>
              <strong className="tabular text-lg text-text">{notKnown}</strong> not recognized
            </span>
          </p>
        </div>

        <ConfidenceDial face={face} cutoff={cutoff} />

        <div>
          <p className="mb-2 text-sm font-semibold text-text-3">Visible expression estimate</p>
          {face ? (
            <Badge tone={expressionText(face).tone}>{expressionText(face).text}</Badge>
          ) : (
            <Badge>Awaiting scan</Badge>
          )}
        </div>

        {face && <ExpressionBars face={face} />}
        {faces.length > 1 && <FaceCards faces={faces} />}

        <details className="group rounded-md border border-border bg-raised">
          <summary className="flex cursor-pointer items-center gap-2 px-3 py-2.5 text-sm font-medium text-text">
            <PulseIcon aria-hidden="true" className="size-4 text-text-3" />
            Technical details
          </summary>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 px-3 pb-3 text-sm">
            <dt className="text-text-2">Match score</dt>
            <dd className="tabular text-text">{face ? pct(face.similarity, 1) : '—'}</dd>
            <dt className="text-text-2">Processing time</dt>
            <dd className="tabular text-text">
              {result ? `${Math.round(result.processing_time_ms)} ms` : '—'}
            </dd>
          </dl>
          <p className="px-3 pb-3 text-sm text-text-2">
            SFace cosine threshold ≥ {cutoff} for an identity match. On continuous recognition a name is shown
            only after several frames agree. Expressions are probabilistic visual cues, not proof of how
            someone feels.
          </p>
        </details>

        <details className="rounded-md border border-border bg-raised">
          <summary className="flex cursor-pointer items-center gap-2 px-3 py-2.5 text-sm font-medium text-text">
            <EyeIcon aria-hidden="true" className="size-4 text-text-3" />
            Eye blink detection
          </summary>
          <div className="flex flex-col gap-2 px-3 pb-3">
            <Switch
              label="Detect blinks on this device"
              checked={blink.enabled}
              onChange={(event) => {
                blink.onToggle(event.target.checked);
              }}
            />
            <p className="text-sm text-text">
              <strong className="tabular">{blink.count}</strong> {blink.count === 1 ? 'blink' : 'blinks'} this
              camera session
            </p>
            {blink.faces.length > 1 && (
              <div>
                <h3 id={blinkFacesHeadingId} className="mb-2 text-sm font-semibold text-text-3">
                  Blinks per face, left to right
                </h3>
                <ul aria-labelledby={blinkFacesHeadingId} className="flex flex-col gap-2 text-sm text-text">
                  {blink.faces.map((face, index) => (
                    <li key={face.trackId}>
                      <span className="text-text-2">Face {index + 1}:</span>{' '}
                      <strong className="tabular">{face.count}</strong>{' '}
                      {face.count === 1 ? 'blink' : 'blinks'}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p className="text-sm text-text-2" role="status" aria-live="polite">
              {blink.status}
            </p>
            <p className="text-sm text-text-2">Optional. Blink counts stay in memory and are not saved.</p>
          </div>
        </details>
      </div>
    </section>
  );
}
