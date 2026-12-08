import { ImageSquareIcon, PencilSimpleIcon, SpeakerHighIcon, TrashIcon } from '@phosphor-icons/react';
import { Link } from 'react-router';

import { Badge } from '@/components/ui/badge';
import { IconButton } from '@/components/ui/button';
import { cn } from '@/lib/cn';
import type { PersonSummary } from '@/services/api/schemas';

import { formatDate, plural } from '../shared/format';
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
}

/** One person in the directory: photo, name (links to the profile), status and actions. */
export function PersonCard({ person, view, onHear, onRename, onReplacePhoto, onDelete }: PersonCardProps) {
  const headingId = `person-${person.id}-name`;
  const grid = view === 'grid';
  return (
    <article
      aria-labelledby={headingId}
      className={cn(
        'flex h-full gap-4 rounded-lg border border-border bg-surface p-4',
        grid ? 'flex-col' : 'flex-col sm:flex-row sm:items-center',
      )}
    >
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <PersonAvatar src={person.image_url} personId={person.id} className={grid ? 'size-16' : 'size-12'} />
        <div className="min-w-0">
          <h3 id={headingId} className="truncate text-md font-semibold text-text">
            <Link to={`/person/${person.id}`} className="hover:underline">
              {person.name}
            </Link>
          </h3>
          <p className="text-sm text-text-2">
            Registered {formatDate(person.created_at)} · {plural(person.images_count, 'photo')}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {person.is_guest ? (
          <Badge tone="warning">
            Visitor{person.expires_at ? ` · deleted ${formatDate(person.expires_at)}` : ''}
          </Badge>
        ) : (
          <Badge tone="accent">Standard</Badge>
        )}
        {!person.has_embedding && <Badge tone="danger">No face data</Badge>}
      </div>

      <div
        className={cn(
          'flex gap-1',
          grid ? 'mt-auto justify-end border-t border-border pt-3' : 'sm:justify-end',
        )}
      >
        <IconButton
          label={`Hear ${person.name}’s name`}
          icon={<SpeakerHighIcon />}
          onClick={() => {
            onHear(person);
          }}
        />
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
