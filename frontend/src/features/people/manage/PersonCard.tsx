import {
  DotsThreeIcon,
  ImageSquareIcon,
  PencilSimpleIcon,
  SpeakerHighIcon,
  TrashIcon,
  UserIcon,
} from '@phosphor-icons/react';
import { useState } from 'react';
import { Link } from 'react-router';

import { Badge } from '@/components/ui/badge';
import { IconButton } from '@/components/ui/button';
import { Popover } from '@/components/ui/popover';
import { FEW_PHOTOS } from '@/hooks/useNeedsYou';
import { cn } from '@/lib/cn';
import { signatureColor, useSignature } from '@/lib/signatures';
import { formatShortDate, formatWhen } from '@/lib/time';
import type { PersonSummary } from '@/services/api/schemas';

import { plural } from '../shared/format';
import { PersonAvatar } from '../shared/PersonAvatar';
import type { DirectoryView } from './directory';

export interface PersonActions {
  onHear: (person: PersonSummary) => void;
  onRename: (person: PersonSummary) => void;
  onReplacePhoto: (person: PersonSummary) => void;
  onDelete: (person: PersonSummary) => void;
}

interface PersonCardProps extends PersonActions {
  person: PersonSummary;
  view: DirectoryView;
  /** From /api/analytics/presence; undefined while it loads. */
  lastSeen?: string | null | undefined;
}

function StatusBadges({ person }: { person: PersonSummary }) {
  return (
    <>
      {person.is_guest && (
        <Badge tone="warning" className="border-transparent">
          {person.expires_at ? `Visitor until ${formatShortDate(person.expires_at)}` : 'Visitor'}
        </Badge>
      )}
      {person.images_count < FEW_PHOTOS && (
        <Badge tone="accent" className="border-transparent">
          Needs photos
        </Badge>
      )}
      {!person.has_embedding && <Badge tone="danger">No face data</Badge>}
    </>
  );
}

function MoreMenu({ person, onRename, onReplacePhoto, onDelete }: Omit<PersonCardProps, 'view' | 'onHear'>) {
  const item =
    'flex min-h-12 w-full items-center gap-3 rounded-sm px-3 text-left font-semibold text-text hover:bg-hover [&_svg]:size-5';
  return (
    <Popover
      label={`Actions for ${person.name}`}
      className="w-60"
      trigger={(props) => (
        <button
          type="button"
          aria-label={`More for ${person.name}`}
          title="More"
          className="inline-grid size-12 place-items-center rounded-md text-text-2 hover:bg-hover hover:text-text [&_svg]:size-6"
          {...props}
        >
          <DotsThreeIcon weight="bold" />
        </button>
      )}
    >
      {(close) => (
        <div className="flex flex-col">
          <button
            type="button"
            className={item}
            onClick={() => {
              close();
              onRename(person);
            }}
          >
            <PencilSimpleIcon aria-hidden="true" />
            Edit name <span className="sr-only">of {person.name}</span>
          </button>
          <button
            type="button"
            className={item}
            onClick={() => {
              close();
              onReplacePhoto(person);
            }}
          >
            <ImageSquareIcon aria-hidden="true" />
            Replace photo <span className="sr-only">of {person.name}</span>
          </button>
          <button
            type="button"
            className={cn(item, 'text-danger')}
            onClick={() => {
              close();
              onDelete(person);
            }}
          >
            <TrashIcon aria-hidden="true" />
            Delete <span className="sr-only">{person.name}</span>
          </button>
        </div>
      )}
    </Popover>
  );
}

function Portrait({ person }: { person: PersonSummary }) {
  const signature = useSignature(person.id);
  const [failed, setFailed] = useState(false);
  const colour = signatureColor(signature);
  return (
    <div
      className="relative aspect-[4/3] overflow-hidden rounded-t-lg"
      style={{
        background: `linear-gradient(160deg, ${colour}, color-mix(in srgb, ${colour} 70%, var(--c-surface)))`,
      }}
    >
      {person.image_url && !failed ? (
        <img
          src={person.image_url}
          alt=""
          loading="lazy"
          decoding="async"
          className="size-full object-cover"
          onError={() => {
            setFailed(true);
          }}
        />
      ) : (
        <span className="grid size-full place-items-center text-on-sig">
          <UserIcon aria-hidden="true" className="size-1/3 opacity-60" />
        </span>
      )}
      <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-1.5" style={{ background: colour }} />
    </div>
  );
}

/** One person in the directory: in Faces view a portrait card, in List view a row with every action. */
export function PersonCard({
  person,
  view,
  lastSeen,
  onHear,
  onRename,
  onReplacePhoto,
  onDelete,
}: PersonCardProps) {
  const headingId = `person-${String(person.id)}-name`;
  const seen = lastSeen === undefined ? null : lastSeen ? formatWhen(lastSeen) : 'Not seen yet';
  const meta = [plural(person.images_count, 'photo'), seen].filter(Boolean).join(' · ');
  const hear = (
    <IconButton
      label={`Hear ${person.name}’s name`}
      icon={<SpeakerHighIcon />}
      className="text-accent-text"
      onClick={() => {
        onHear(person);
      }}
    />
  );

  if (view === 'grid') {
    return (
      <article
        aria-labelledby={headingId}
        className="group relative flex h-full flex-col rounded-lg border border-border bg-surface shadow-card transition-shadow hover:shadow-raised"
      >
        <Portrait person={person} />
        <div className="absolute top-3 left-3 flex flex-wrap gap-1.5">
          <StatusBadges person={person} />
        </div>
        <div className="flex items-start gap-1 px-4 pt-3 pb-3">
          <div className="min-w-0 flex-1">
            <h3 id={headingId} className="truncate text-lg font-semibold text-text">
              {/* The whole card is clickable through this link's ::after. */}
              <Link
                to={`/person/${String(person.id)}`}
                className="after:absolute after:inset-0 after:rounded-lg hover:underline"
              >
                {person.name}
              </Link>
            </h3>
            <p className="text-sm text-text-2">{meta}</p>
          </div>
          <div className="relative z-10 -mr-2 flex">
            {hear}
            <MoreMenu
              person={person}
              onRename={onRename}
              onReplacePhoto={onReplacePhoto}
              onDelete={onDelete}
            />
          </div>
        </div>
      </article>
    );
  }

  return (
    <article
      aria-labelledby={headingId}
      className="flex flex-col gap-3 rounded-lg border border-border bg-surface p-3 shadow-card sm:flex-row sm:items-center"
    >
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <PersonAvatar src={person.image_url} personId={person.id} className="size-12" />
        <div className="min-w-0">
          <h3 id={headingId} className="truncate text-md font-semibold text-text">
            <Link to={`/person/${String(person.id)}`} className="hover:underline">
              {person.name}
            </Link>
          </h3>
          <p className="text-sm text-text-2">{meta}</p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadges person={person} />
      </div>
      <div className="flex gap-1 sm:justify-end">
        {hear}
        <IconButton
          label={`Edit name of ${person.name}`}
          icon={<PencilSimpleIcon />}
          onClick={() => {
            onRename(person);
          }}
        />
        <IconButton
          label={`Replace photo of ${person.name}`}
          icon={<ImageSquareIcon />}
          onClick={() => {
            onReplacePhoto(person);
          }}
        />
        <IconButton
          label={`Delete ${person.name}`}
          icon={<TrashIcon />}
          className="text-danger hover:text-danger"
          onClick={() => {
            onDelete(person);
          }}
        />
      </div>
    </article>
  );
}
