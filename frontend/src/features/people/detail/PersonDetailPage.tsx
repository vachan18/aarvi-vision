import { useQuery } from '@tanstack/react-query';
import {
  CaretLeftIcon,
  FileTextIcon,
  PencilSimpleIcon,
  SpeakerHighIcon,
  TrashIcon,
  UserIcon,
  WarningIcon,
} from '@phosphor-icons/react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';

import { useToast } from '@/app/providers/ToastProvider';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants, IconButton } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Panel } from '@/components/ui/panel';
import { cn } from '@/lib/cn';
import { NotFoundPage } from '@/features/placeholder/NotFoundPage';
import { ApiError } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { Person, PersonImage } from '@/services/api/schemas';
import { useLivePeopleRefresh } from '@/services/events/useServerEvents';

import { DeletePersonDialog } from '../shared/DeletePersonDialog';
import { EditNameDialog } from '../shared/EditNameDialog';
import { formatDate, plural } from '../shared/format';
import { PersonAvatar } from '../shared/PersonAvatar';
import { useHearName } from '../shared/useHearName';
import { usePersonMutations } from '../shared/usePersonMutations';
import { ConsentDialog } from './ConsentDialog';

const MAX_PHOTOS = 5;

function parseId(raw: string | undefined): number | null {
  if (!raw || !/^\d+$/.test(raw)) return null;
  const id = Number(raw);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

/** A person's profile (port of person_detail.html / person_detail.js). */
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
        <BackLink />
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

function BackLink() {
  return (
    <Link to="/manage" className={cn(buttonVariants({ variant: 'ghost', size: 'sm' }), 'self-start')}>
      <CaretLeftIcon aria-hidden="true" />
      All people
    </Link>
  );
}

function Profile({ person }: { person: Person }) {
  const navigate = useNavigate();
  const hearName = useHearName();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [consentOpen, setConsentOpen] = useState(false);

  return (
    <div className="flex flex-col gap-6">
      <BackLink />
      <header className="flex flex-wrap items-center gap-5 rounded-lg border border-border bg-surface p-5">
        <PersonAvatar src={person.image_url} personId={person.id} className="size-20" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-accent-text">Profile · ID #{person.id}</p>
          <h1 tabIndex={-1} className="mt-1 text-3xl font-semibold wrap-break-word text-text">
            {person.name}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {person.is_guest ? (
              <Badge tone="warning">Temporary visitor</Badge>
            ) : (
              <Badge tone="accent">Standard profile</Badge>
            )}
            <span className="text-sm text-text-2">Registered {formatDate(person.created_at)}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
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
          <Button
            variant="danger"
            onClick={() => {
              setDeleting(true);
            }}
          >
            <TrashIcon aria-hidden="true" />
            Delete
          </Button>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          <Gallery person={person} />
          <Activity personId={person.id} name={person.name} />
        </div>
        <aside className="flex min-w-0 flex-col gap-6" aria-label="Profile details">
          <Panel title="Face data" actions={<Badge tone="success">SFace 128-D</Badge>}>
            <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-sm">
              <dt className="text-text-2">Face embeddings</dt>
              <dd className="text-text">{person.embeddings_count}</dd>
              <dt className="text-text-2">Reference photos</dt>
              <dd className="text-text">{person.images_count}</dd>
              <dt className="text-text-2">Status</dt>
              <dd className="text-text">
                {person.has_embedding ? 'Ready for recognition' : 'No face data: add a photo'}
              </dd>
            </dl>
          </Panel>
          <Panel title="Privacy & retention">
            <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-sm">
              <dt className="text-text-2">Consent</dt>
              <dd>
                {person.consent_given_at ? (
                  <Badge tone="success">Verified {person.consent_version ?? 'v1.0'}</Badge>
                ) : (
                  <span className="text-text">Recorded at registration</span>
                )}
              </dd>
              <dt className="text-text-2">Deleted on</dt>
              <dd>
                {person.expires_at ? (
                  <Badge tone="warning">{formatDate(person.expires_at)}</Badge>
                ) : (
                  <span className="text-text">Never (permanent)</span>
                )}
              </dd>
            </dl>
            <Button
              size="sm"
              className="mt-4"
              onClick={() => {
                setConsentOpen(true);
              }}
            >
              <FileTextIcon aria-hidden="true" />
              Consent certificate
            </Button>
          </Panel>
        </aside>
      </div>

      <EditNameDialog
        person={editing ? person : null}
        onClose={() => {
          setEditing(false);
        }}
      />
      <DeletePersonDialog
        person={deleting ? person : null}
        onClose={() => {
          setDeleting(false);
        }}
        onDeleted={() => {
          void navigate('/manage');
        }}
      />
      <ConsentDialog personId={person.id} open={consentOpen} onOpenChange={setConsentOpen} />
    </div>
  );
}

function Gallery({ person }: { person: Person }) {
  const { notify } = useToast();
  const { removePhoto } = usePersonMutations();
  const [pending, setPending] = useState<{ image: PersonImage; position: number } | null>(null);

  return (
    <Panel
      title="Reference photos"
      description={`Used to recognise ${person.name}`}
      actions={<Badge>{`${person.images.length} of ${MAX_PHOTOS}`}</Badge>}
    >
      {person.images.length === 0 ? (
        <p className="text-text-2">No reference photos. Replace the photo from Manage people to add one.</p>
      ) : (
        <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          {person.images.map((image, index) => (
            <li key={image.id}>
              <figure className="flex flex-col gap-2">
                <img
                  src={image.url}
                  alt={`${person.name}, ${image.pose ?? 'unspecified'} pose`}
                  loading="lazy"
                  className="aspect-square w-full rounded-md bg-sunken object-cover"
                />
                <figcaption className="flex items-center justify-between gap-2">
                  <span className="flex flex-wrap items-center gap-1">
                    <Badge className="capitalize">{image.pose ?? 'Unspecified'}</Badge>
                    {image.is_primary && <Badge tone="success">Primary</Badge>}
                  </span>
                  <IconButton
                    label={`Delete photo ${index + 1} of ${person.name}`}
                    icon={<TrashIcon />}
                    className="size-8 text-danger hover:text-danger"
                    onClick={() => {
                      setPending({ image, position: index + 1 });
                    }}
                  />
                </figcaption>
              </figure>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) setPending(null);
        }}
        title={`Delete photo ${pending?.position ?? ''}?`}
        description={`This removes the photo and its face data. ${person.name} stays registered with their other photos.`}
        confirmLabel="Delete photo"
        onConfirm={async () => {
          if (!pending) return;
          await removePhoto.mutateAsync({ id: person.id, imageId: pending.image.id });
          notify('Photo deleted.', 'success');
        }}
      />
    </Panel>
  );
}

function Activity({ personId, name }: { personId: number; name: string }) {
  const activity = useQuery({
    queryKey: peopleKeys.activity(personId),
    queryFn: ({ signal }) => peopleApi.activity(personId, signal),
  });
  const logs = activity.data?.logs ?? [];
  const latest = logs[0];

  return (
    <Panel
      title="Recognition activity"
      description={`Most recent sightings of ${name}`}
      actions={
        activity.data ? <Badge tone="accent">{plural(activity.data.total, 'event')}</Badge> : undefined
      }
    >
      {activity.isPending ? (
        <p role="status" className="text-text-2">
          Loading activity…
        </p>
      ) : activity.isError ? (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-danger">
            {activity.error instanceof ApiError ? activity.error.message : 'Activity could not be loaded.'}
          </p>
          <Button size="sm" onClick={() => void activity.refetch()}>
            Try again
          </Button>
        </div>
      ) : (
        <>
          <dl className="mb-4 grid grid-cols-2 gap-3">
            <div className="rounded-md bg-sunken px-3 py-2">
              <dt className="text-xs text-text-2">Total sightings</dt>
              <dd className="text-xl font-semibold text-text tabular-nums">{activity.data.total}</dd>
            </div>
            <div className="rounded-md bg-sunken px-3 py-2">
              <dt className="text-xs text-text-2">Latest sighting</dt>
              <dd className="font-semibold text-text">
                {latest ? formatDate(latest.timestamp, true) : 'Never'}
              </dd>
            </div>
          </dl>
          {logs.length === 0 ? (
            <p className="text-text-2">No recognition events logged yet for {name}.</p>
          ) : (
            <ol className="flex flex-col divide-y divide-border">
              {logs.map((log) => (
                <li key={log.id} className="flex items-center gap-3 py-2">
                  <span className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-md bg-sunken">
                    {log.thumbnail_url ? (
                      <img src={log.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" />
                    ) : (
                      <UserIcon aria-hidden="true" className="size-5 text-text-3" />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <time dateTime={log.timestamp} className="block text-text">
                      {formatDate(log.timestamp, true)}
                    </time>
                    <span className="text-sm text-text-2 capitalize">
                      Expression: {log.expression ?? 'neutral'}
                    </span>
                  </span>
                  {log.confidence !== null && (
                    <Badge tone="success">{Math.round(log.confidence * 100)}% match</Badge>
                  )}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </Panel>
  );
}
