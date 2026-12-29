import { CheckCircleIcon, QuestionIcon } from '@phosphor-icons/react';

import { NewFace, UnsureFace } from '@/components/ui/faces';
import { PersonAvatar } from '@/features/people/shared/PersonAvatar';
import { cn } from '@/lib/cn';
import { signatureColor, useSignature } from '@/lib/signatures';
import type { Face, RecognitionResult } from '@/services/api/recognition';

/** This far above the server's match threshold the badge says "strong match"; below it, "likely". */
const STRONG_MATCH_ABOVE_CUTOFF = 0.2;
const DEFAULT_MATCH_CUTOFF = 0.4;

interface AnswerCardProps {
  result: RecognitionResult | null;
  cameraOn: boolean;
  scanning: boolean;
  livenessStatus: 'checking' | 'rejected' | null;
  /** Photo for a recognised person, from the people list. */
  imageFor: (personId: number) => string | null;
  onRepeat: () => void;
}

function Known({
  face,
  image,
  cutoff,
  onRepeat,
}: {
  face: Face;
  image: string | null;
  cutoff: number;
  onRepeat: () => void;
}) {
  const personId = face.person_id ?? 0;
  const signature = useSignature(personId);
  const colour = signatureColor(signature);
  const strong = face.similarity >= cutoff + STRONG_MATCH_ABOVE_CUTOFF;
  return (
    <div
      className="rounded-xl p-5 md:p-6"
      style={{
        background: `linear-gradient(170deg, ${colour}, color-mix(in srgb, ${colour} 55%, var(--c-surface)))`,
      }}
    >
      <span className="inline-flex items-center gap-1.5 rounded-full bg-surface px-2.5 py-0.5 text-sm font-bold text-success">
        <CheckCircleIcon weight="fill" aria-hidden="true" className="size-4" />
        Recognised · {strong ? 'strong match' : 'likely match'}
      </span>
      <div className="mt-3 flex items-center gap-5">
        <PersonAvatar src={image} className="size-24 ring-4 md:size-28" />
        <p className="min-w-0 font-heading text-5xl leading-none font-semibold break-words text-on-sig md:text-6xl">
          {face.name ?? 'Someone you know'}
        </p>
      </div>
      <button
        type="button"
        onClick={onRepeat}
        className="mt-4 inline-flex min-h-12 items-center text-left text-on-sig underline-offset-4 hover:underline"
      >
        Just now. Tap here to hear it again.
      </button>
    </div>
  );
}

function Plain({ face, title, detail }: { face: React.ReactNode; title: string; detail: string }) {
  return (
    <div className="rounded-xl border border-border bg-surface p-5 md:p-6">
      <div className="flex items-center gap-5">
        {face}
        <div className="min-w-0">
          <p className="font-heading text-4xl leading-tight font-semibold text-text">{title}</p>
          <p className="mt-1 text-text-2">{detail}</p>
        </div>
      </div>
    </div>
  );
}

/**
 * The one answer to "who's here?" in big type (#192). Known people are shown in their signature
 * colour; someone new is a dashed outline and "not sure" a hatched disc, so shape carries meaning too.
 */
export function AnswerCard({
  result,
  cameraOn,
  scanning,
  livenessStatus,
  imageFor,
  onRepeat,
}: AnswerCardProps) {
  const faces = result?.faces ?? [];
  const known = faces.filter((f) => f.status === 'recognized' && f.person_id !== null);
  const unknown = faces.filter((f) => f.status === 'unknown').length;
  const unsure = faces.filter((f) => f.status === 'uncertain').length;
  const confirming = faces.filter((f) => f.status === 'confirming').length;
  const first = known[0];

  let body: React.ReactNode;
  if (livenessStatus === 'checking') {
    body = (
      <Plain
        face={
          <span
            aria-hidden="true"
            className="grid size-20 place-items-center rounded-full bg-sunken text-text-3"
          >
            <QuestionIcon className="size-9" />
          </span>
        }
        title="Checking live response…"
        detail="Follow the spoken direction to confirm a live person."
      />
    );
  } else if (livenessStatus === 'rejected') {
    body = (
      <Plain
        face={
          <span
            aria-hidden="true"
            className="grid size-20 place-items-center rounded-full bg-sunken text-text-3"
          >
            <QuestionIcon className="size-9" />
          </span>
        }
        title="Live check not confirmed"
        detail="Follow the spoken direction and try the live check again."
      />
    );
  } else if (!result) {
    body = (
      <Plain
        face={
          <span
            aria-hidden="true"
            className="grid size-20 place-items-center rounded-full bg-sunken text-text-3"
          >
            <QuestionIcon className="size-9" />
          </span>
        }
        title={scanning ? 'Looking…' : 'Ready'}
        detail={cameraOn ? 'Press Who’s here? to check.' : 'Start the camera, then press Who’s here?'}
      />
    );
  } else if (result.liveness && result.liveness.status !== 'verified') {
    const required = result.liveness.status === 'required';
    body = (
      <Plain
        face={
          <span
            aria-hidden="true"
            className="grid size-20 place-items-center rounded-full bg-sunken text-text-3"
          >
            <QuestionIcon className="size-9" />
          </span>
        }
        title={required ? 'Live check needed' : 'Live check not confirmed'}
        detail={
          required
            ? 'Turn on the camera and follow the spoken live check.'
            : 'Follow the spoken direction and try the live check again.'
        }
      />
    );
  } else if (first) {
    body = (
      <Known
        face={first}
        image={imageFor(first.person_id ?? 0)}
        cutoff={result.match_threshold ?? DEFAULT_MATCH_CUTOFF}
        onRepeat={onRepeat}
      />
    );
  } else if (confirming > 0) {
    body = (
      <Plain
        face={<UnsureFace className="size-20" />}
        title="Checking who this is…"
        detail="Hold the view for a moment. AARVI names someone only when it is sure."
      />
    );
  } else if (unsure > 0) {
    body = (
      <Plain
        face={<UnsureFace className="size-20" />}
        title="Not sure who this is"
        detail="Try again with a clearer view of their face."
      />
    );
  } else if (unknown > 0) {
    body = (
      <Plain
        face={<NewFace className="size-20" />}
        title="Someone new"
        detail="AARVI doesn’t know them. Their face is not kept."
      />
    );
  } else {
    body = (
      <Plain
        face={<span aria-hidden="true" className="block size-20 rounded-full border-2 border-border-2" />}
        title="Nobody in view"
        detail="No face is in front of the camera right now."
      />
    );
  }

  const others = known.length - 1 + unknown + unsure + confirming;
  return (
    <section aria-label="Answer" className={cn('flex flex-col gap-2', scanning && 'opacity-90')}>
      {body}
      {first && others > 0 && (
        <p className="px-1 text-text-2">
          Also in view:{' '}
          {[
            ...known.slice(1).map((f) => f.name ?? 'someone you know'),
            ...(unknown ? [`${String(unknown)} new`] : []),
            ...(unsure ? [`${String(unsure)} not sure`] : []),
            ...(confirming ? [`${String(confirming)} being checked`] : []),
          ].join(', ')}
        </p>
      )}
    </section>
  );
}
