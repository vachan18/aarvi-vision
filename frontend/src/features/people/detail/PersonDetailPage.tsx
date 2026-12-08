import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import {
  ArrowsClockwiseIcon,
  CalendarBlankIcon,
  CaretLeftIcon,
  CaretRightIcon,
  CheckCircleIcon,
  EyeIcon,
  FileTextIcon,
  LockSimpleIcon,
  PaletteIcon,
  PencilSimpleIcon,
  SpeakerHighIcon,
  TrashIcon,
  WarningIcon,
} from '@phosphor-icons/react';
import { useEffect, useId, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';

import { useToast } from '@/app/providers/ToastProvider';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Popover } from '@/components/ui/popover';
import { cn } from '@/lib/cn';
import { saveSignature, SIGNATURE_LABELS, SIGNATURES, signatureColor, useSignature } from '@/lib/signatures';
import { formatShortDate, formatWhen } from '@/lib/time';
import { NotFoundPage } from '@/features/placeholder/NotFoundPage';
import { ApiError } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { HistoryPage, Person, PersonImage } from '@/services/api/schemas';
import { useLivePeopleRefresh } from '@/services/events/useServerEvents';

import { ReplacePhotoDialog } from '../manage/ReplacePhotoDialog';
import { EditNameDialog } from '../shared/EditNameDialog';
import { formatDate, plural } from '../shared/format';
import { PersonAvatar } from '../shared/PersonAvatar';
import { useHearName } from '../shared/useHearName';
import { usePersonMutations } from '../shared/usePersonMutations';
import { ConsentDialog } from './ConsentDialog';

const MAX_PHOTOS = 5;
const card = 'rounded-lg border border-border bg-surface p-5 shadow-card md:p-6';

function parseId(raw: string | undefined): number | null {
  if (!raw || !/^\d+$/.test(raw)) return null;
  const id = Number(raw);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

/** A person's page (#192): who they are, their photos, when they were seen, consent, and removal. */
export function PersonDetailPage() {
  const id = parseId(useParams().personId);
  if (id === null) return <NotFoundPage />;
  return <PersonDetail key={id} id={id} />;
}

function PersonDetail({ id }: { id: number }) {
  useLivePeopleRefresh();
  const person = useQuery({
    queryKey: peopleKeys.detail(id),
    queryFn: ({ signal }) => peopleApi.get(id, signal),
    select: (data) => data.person,
  });

  const name = person.data?.name;
  useEffect(() => {
    if (name) document.title = `${name} | AARVI`;
  }, [name]);

  if (person.isPending) {
    return (
      <p role="status" className="text-text-2">
        Loading profile…
      </p>
    );
  }
  if (person.isError) {
    const notFound = person.error instanceof ApiError && person.error.status === 404;
    return (
      <div className="flex flex-col items-start gap-4">
        <Link to="/manage" className={cn(buttonVariants({ variant: 'ghost', size: 'sm' }), 'self-start')}>
          <CaretLeftIcon aria-hidden="true" />
          All people
        </Link>
        <h1 tabIndex={-1} className="text-3xl font-semibold text-text">
          {notFound ? 'Person not found' : 'Profile unavailable'}
        </h1>
        <p role="alert" className="flex items-center gap-2 text-text-2">
          <WarningIcon aria-hidden="true" className="size-5 text-danger" />
          {notFound
            ? 'This person is not registered. They may have been deleted.'
            : person.error instanceof ApiError
              ? person.error.message
              : 'The profile could not be loaded.'}
        </p>
        {!notFound && <Button onClick={() => void person.refetch()}>Try again</Button>}
      </div>
    );
  }
  return <Profile person={person.data} />;
}

function Breadcrumb({ name }: { name: string }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-4">
      <ol className="flex items-center gap-2 text-text-2">
        <li>
          <Link
            to="/manage"
            className="inline-flex min-h-12 items-center font-semibold text-accent-text underline decoration-2 underline-offset-4"
          >
            People
          </Link>
        </li>
        <li aria-hidden="true">
          <CaretRightIcon className="size-4" />
        </li>
        <li aria-current="page" className="truncate">
          {name}
        </li>
      </ol>
    </nav>
  );
}

function SignatureMenu({ personId }: { personId: number }) {
  const current = useSignature(personId);
  const name = useId();
  return (
    <Popover
      label="Signature colour"
      className="w-72"
      trigger={(props) => (
        <button type="button" className={buttonVariants({ variant: 'secondary' })} {...props}>
          <PaletteIcon aria-hidden="true" />
          Signature
        </button>
      )}
    >
      {() => (
        <fieldset className="p-2">
          <legend className="mb-1 font-semibold text-text">Signature colour</legend>
          <p className="mb-3 text-sm text-text-2">
            Shown round their face and behind their name. Saved on this device.
          </p>
          <div className="grid grid-cols-4 gap-2">
            {SIGNATURES.map((signature) => (
              <label
                key={signature}
                className="flex cursor-pointer flex-col items-center gap-1 rounded-sm p-1 text-xs font-semibold text-text-2 has-checked:text-text has-focus-visible:outline-3 has-focus-visible:outline-(--c-focus)"
              >
                <input
                  type="radio"
                  name={name}
                  value={signature}
                  checked={current === signature}
                  onChange={() => {
                    saveSignature(personId, signature);
                  }}
                  className="peer sr-only"
                />
                <span
                  aria-hidden="true"
                  className="grid size-11 place-items-center rounded-full border-2 border-transparent peer-checked:border-text"
                  style={{ background: signatureColor(signature) }}
                >
                  {current === signature && <CheckCircleIcon weight="fill" className="size-5 text-text" />}
                </span>
                {SIGNATURE_LABELS[signature]}
              </label>
            ))}
          </div>
        </fieldset>
      )}
    </Popover>
  );
}

function Profile({ person }: { person: Person }) {
  const hearName = useHearName();
  const signature = useSignature(person.id);
  const [editing, setEditing] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const [consentOpen, setConsentOpen] = useState(false);
  const activity = useQuery({
    queryKey: peopleKeys.activity(person.id),
    queryFn: ({ signal }) => peopleApi.activity(person.id, signal),
  });
  const latest = activity.data?.logs[0];

  return (
    <div>
      <Breadcrumb name={person.name} />
      <header className="relative overflow-hidden rounded-lg border border-border bg-surface p-5 shadow-card md:p-6">
        <span
          aria-hidden="true"
          className="absolute inset-x-0 top-0 h-2"
          style={{ background: signatureColor(signature) }}
        />
        <div className="flex flex-wrap items-center gap-5">
          <PersonAvatar src={person.image_url} personId={person.id} className="size-24 md:size-28" />
          <div className="min-w-0 flex-1">
            {person.is_guest ? (
              <Badge tone="warning">
                {person.expires_at ? `Visitor until ${formatShortDate(person.expires_at)}` : 'Visitor'}
              </Badge>
            ) : (
              <Badge tone="success">
                <CheckCircleIcon weight="fill" aria-hidden="true" />
                Everyday person
              </Badge>
            )}
            <h1 tabIndex={-1} className="mt-1 text-4xl leading-tight font-semibold wrap-break-word text-text">
              {person.name}
            </h1>
            <ul className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-sm text-text-2 [&_svg]:size-4">
              <li className="flex items-center gap-1.5">
                <CalendarBlankIcon aria-hidden="true" />
                Introduced {formatShortDate(person.created_at) || 'on an unknown date'}
              </li>
              <li className="flex items-center gap-1.5">
                <EyeIcon aria-hidden="true" />
                {activity.isPending
                  ? 'Checking when last seen…'
                  : latest
                    ? `Last seen: ${formatWhen(latest.timestamp)}`
                    : 'Not seen yet'}
              </li>
              <li className="flex items-center gap-1.5">
                <PaletteIcon aria-hidden="true" />
                {SIGNATURE_LABELS[signature]}
              </li>
            </ul>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="ghost"
              className="bg-accent-soft text-accent-text hover:bg-active"
              onClick={() => {
                hearName(person.name);
              }}
            >
              <SpeakerHighIcon aria-hidden="true" />
              Hear name
            </Button>
            <Button
              onClick={() => {
                setEditing(true);
              }}
            >
              <PencilSimpleIcon aria-hidden="true" />
              Edit name
            </Button>
            <SignatureMenu personId={person.id} />
          </div>
        </div>
      </header>

      <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)]">
        <Gallery
          person={person}
          onReplace={() => {
            setReplacing(true);
          }}
        />
        <Seen person={person} activity={activity} />
        <Consent
          person={person}
          onCertificate={() => {
            setConsentOpen(true);
          }}
        />
      </div>

      <DangerZone person={person} />

      <EditNameDialog
        person={editing ? person : null}
        onClose={() => {
          setEditing(false);
        }}
      />
      <ReplacePhotoDialog
        person={replacing ? person : null}
        onClose={() => {
          setReplacing(false);
        }}
      />
      <ConsentDialog personId={person.id} open={consentOpen} onOpenChange={setConsentOpen} />
    </div>
  );
}

function Gallery({ person, onReplace }: { person: Person; onReplace: () => void }) {
  const { notify } = useToast();
  const { removePhoto } = usePersonMutations();
  const [pending, setPending] = useState<{ image: PersonImage; position: number } | null>(null);

  return (
    <section aria-labelledby="photos-title" className={card}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="photos-title" className="text-xl font-semibold text-text">
          Reference photos{' '}
          <span className="font-normal text-text-2">{`${String(person.images.length)} of ${String(MAX_PHOTOS)}`}</span>
        </h2>
        <Button
          variant="ghost"
          size="sm"
          className="bg-accent-soft text-accent-text hover:bg-active"
          onClick={onReplace}
        >
          <ArrowsClockwiseIcon aria-hidden="true" />
          Replace
        </Button>
      </div>
      {person.images.length === 0 ? (
        <p className="mt-3 text-text-2">No reference photos yet. Replace adds one.</p>
      ) : (
        <ul className="mt-4 grid grid-cols-3 gap-2.5 sm:grid-cols-5 lg:grid-cols-3 xl:grid-cols-5">
          {person.images.map((image, index) => (
            <li key={image.id} className="relative">
              <img
                src={image.url}
                alt={`${person.name}, ${image.pose ?? 'unspecified'} pose`}
                loading="lazy"
                className="aspect-square w-full rounded-md bg-sunken object-cover"
              />
              <span className="absolute bottom-1 left-1 rounded-xs bg-deep/85 px-1.5 text-xs font-bold text-on-deep capitalize">
                {image.pose ?? 'Photo'}
                {image.is_primary && <span className="sr-only"> (primary)</span>}
              </span>
              <button
                type="button"
                aria-label={`Delete photo ${String(index + 1)} of ${person.name}`}
                title="Delete photo"
                className="absolute top-1 right-1 grid size-8 place-items-center rounded-full bg-surface/90 text-danger shadow-card hover:bg-surface [&_svg]:size-4"
                onClick={() => {
                  setPending({ image, position: index + 1 });
                }}
              >
                <TrashIcon aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 flex items-center gap-1.5 text-sm text-text-2">
        <LockSimpleIcon aria-hidden="true" className="size-4" />
        Encrypted on this computer.
      </p>
      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) setPending(null);
        }}
        title={`Delete photo ${String(pending?.position ?? '')}?`}
        description={`This removes the photo and its face data. ${person.name} stays registered with their other photos.`}
        confirmLabel="Delete photo"
        onConfirm={async () => {
          if (!pending) return;
          await removePhoto.mutateAsync({ id: person.id, imageId: pending.image.id });
          notify('Photo deleted.', 'success');
        }}
      />
    </section>
  );
}

function Seen({ person, activity }: { person: Person; activity: UseQueryResult<HistoryPage> }) {
  const signature = useSignature(person.id);
  const logs = activity.data?.logs.slice(0, 5) ?? [];
  return (
    <section aria-labelledby="seen-title" className={card}>
      <h2 id="seen-title" className="text-xl font-semibold text-text">
        Seen
        {activity.data && (
          <span className="ml-2 text-base font-normal text-text-2">
            {plural(activity.data.total, 'time')}
          </span>
        )}
      </h2>
      {activity.isPending ? (
        <p role="status" className="mt-3 text-text-2">
          Loading…
        </p>
      ) : activity.isError ? (
        <div role="alert" className="mt-3 flex flex-col items-start gap-2">
          <p className="text-danger">
            {activity.error instanceof ApiError ? activity.error.message : 'Sightings could not be loaded.'}
          </p>
          <Button size="sm" onClick={() => void activity.refetch()}>
            Try again
          </Button>
        </div>
      ) : logs.length === 0 ? (
        <p className="mt-3 text-text-2">{person.name} has not been seen yet.</p>
      ) : (
        <ol className="mt-3">
          {logs.map((log) => (
            <li key={log.id} className="relative pb-3 pl-5 last:pb-0">
              <span
                aria-hidden="true"
                className="absolute top-2 left-0 size-2.5 rounded-full"
                style={{ background: signatureColor(signature) }}
              />
              <span aria-hidden="true" className="absolute top-5 bottom-0 left-[4px] w-0.5 bg-border" />
              <time dateTime={log.timestamp} className="block font-semibold text-text">
                {formatWhen(log.timestamp)}
              </time>
              <span className="text-sm text-text-2">
                {log.confidence !== null
                  ? `${String(Math.round(log.confidence * 100))}% match`
                  : 'Recognised'}
                {log.expression ? ` · looked ${log.expression.toLowerCase()}` : ''}
              </span>
            </li>
          ))}
        </ol>
      )}
      <Link
        to={`/history?person=${String(person.id)}`}
        className="mt-3 inline-flex min-h-12 items-center font-bold text-accent-text underline decoration-2 underline-offset-4"
      >
        All of {person.name}&apos;s history
      </Link>
    </section>
  );
}

function Consent({ person, onCertificate }: { person: Person; onCertificate: () => void }) {
  return (
    <section aria-labelledby="consent-title" className={card}>
      <h2 id="consent-title" className="text-xl font-semibold text-text">
        Consent
      </h2>
      <Badge tone="success" className="mt-2">
        <CheckCircleIcon weight="fill" aria-hidden="true" />
        Recorded
      </Badge>
      <dl className="mt-3 flex flex-col gap-2.5">
        <div>
          <dt className="text-sm text-text-2">Given</dt>
          <dd className="font-semibold text-text">
            {person.consent_given_at ? formatDate(person.consent_given_at) : 'At registration'}
            {person.consent_version ? ` · policy ${person.consent_version}` : ''}
          </dd>
        </div>
        <div>
          <dt className="text-sm text-text-2">Covers</dt>
          <dd className="font-semibold text-text">Storing their photos here to recognise them</dd>
        </div>
        <div>
          <dt className="text-sm text-text-2">{person.is_guest ? 'Removed on' : 'Kept until'}</dt>
          <dd className="font-semibold text-text">
            {person.expires_at ? formatDate(person.expires_at) : 'They ask for it to be removed'}
          </dd>
        </div>
      </dl>
      <p className="mt-3 text-sm text-text-2">They can ask for everything to be removed at any time.</p>
      <Button size="sm" className="mt-3" onClick={onCertificate}>
        <FileTextIcon aria-hidden="true" />
        Consent certificate
      </Button>
    </section>
  );
}

/** Removal asks in place, beside the button, rather than in a dialog over the page. */
function DangerZone({ person }: { person: Person }) {
  const navigate = useNavigate();
  const { notify } = useToast();
  const { remove } = usePersonMutations();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const keepButton = useRef<HTMLButtonElement>(null);
  // Safer choice first: when the question appears, focus moves to Keep.
  useEffect(() => {
    if (asking) keepButton.current?.focus();
  }, [asking]);
  const photos = plural(person.images_count, 'photo');

  const confirm = async () => {
    setError(null);
    try {
      await remove.mutateAsync(person.id);
      notify(`${person.name} was deleted.`, 'success');
      void navigate('/manage');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'They could not be removed. Try again.');
    }
  };

  return (
    <section
      aria-labelledby="remove-title"
      className="mt-5 flex flex-wrap items-center justify-between gap-4 rounded-lg border border-danger/40 bg-danger-soft p-5 md:p-6"
    >
      <div className="max-w-xl">
        <h2 id="remove-title" className="text-xl font-semibold text-text">
          Remove {person.name}
        </h2>
        <p className="mt-0.5 text-text-2">
          Deletes their profile, {photos} and face data from this computer. Their past sightings stay in
          history unless you delete them too.
        </p>
        {error && (
          <p role="alert" className="mt-2 text-danger">
            {error}
          </p>
        )}
      </div>
      {asking ? (
        <div
          role="group"
          aria-label={`Confirm removing ${person.name}`}
          className="flex flex-wrap items-center gap-3"
        >
          <p className="font-semibold text-text">
            Remove {person.name} and their {photos}?
          </p>
          <Button variant="danger" disabled={remove.isPending} onClick={() => void confirm()}>
            <TrashIcon aria-hidden="true" />
            {remove.isPending ? 'Removing…' : 'Remove'}
          </Button>
          <Button
            ref={keepButton}
            disabled={remove.isPending}
            onClick={() => {
              setAsking(false);
            }}
          >
            Keep
          </Button>
        </div>
      ) : (
        <Button
          variant="danger"
          onClick={() => {
            setAsking(true);
          }}
        >
          <TrashIcon aria-hidden="true" />
          Remove {person.name}
        </Button>
      )}
    </section>
  );
}
