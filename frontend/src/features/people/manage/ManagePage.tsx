import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  FolderPlusIcon,
  ListIcon,
  MagnifyingGlassIcon,
  SquaresFourIcon,
  UserPlusIcon,
  UsersThreeIcon,
  WarningIcon,
} from '@phosphor-icons/react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router';

import { useAuth } from '@/app/providers/AuthProvider';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button, buttonVariants } from '@/components/ui/button';
import { NewFace } from '@/components/ui/faces';
import { UnknownVisitorBanner } from '@/features/live-vision/components/UnknownVisitorBanner';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import { cn } from '@/lib/cn';
import { activityApi, activityKeys } from '@/services/api/activity';
import { ApiError } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import { recognitionApi } from '@/services/api/recognition';
import type { PersonSummary } from '@/services/api/schemas';
import { useLivePeopleRefresh } from '@/services/events/useServerEvents';

import { DeletePersonDialog } from '../shared/DeletePersonDialog';
import { EditNameDialog } from '../shared/EditNameDialog';
import { plural } from '../shared/format';
import { useHearName } from '../shared/useHearName';
import { BatchUploadDialog } from './BatchUploadDialog';
import {
  arrangeDirectory,
  FILTER_OPTIONS,
  isSortOrder,
  matchesFilter,
  readView,
  SORT_OPTIONS,
  writeView,
  type DirectoryView,
  type ProfileFilter,
  type SortOrder,
} from './directory';
import { PersonCard } from './PersonCard';
import { ReplacePhotoDialog } from './ReplacePhotoDialog';

type OpenDialog = { kind: 'rename' | 'replace' | 'delete'; person: PersonSummary } | { kind: 'batch' } | null;

const pill = 'inline-flex h-12 items-center gap-2 rounded-full border px-4 font-semibold transition-colors';

/** Someone AARVI keeps seeing but does not know. Carers only; introducing them needs their consent. */
function SuggestionStrip() {
  const { status } = useAuth();
  const queryClient = useQueryClient();
  const [reviewing, setReviewing] = useState(false);
  const canSee = Boolean(status && (!status.admin_protection_enabled || status.is_admin));
  const suggestions = useQuery({
    queryKey: ['suggestions', 'unknown'],
    queryFn: ({ signal }) => recognitionApi.suggestions(signal),
    enabled: canSee,
    retry: false,
  });
  const top = suggestions.data?.suggestions[0];
  const dismiss = useMutation({
    mutationFn: (clusterId: string) => recognitionApi.dismissSuggestion(clusterId),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['suggestions', 'unknown'] }),
  });
  if (!top) return null;
  return (
    <section
      aria-label="Someone new"
      className="mb-5 rounded-lg bg-[color-mix(in_srgb,var(--sig-lilac)_55%,var(--c-surface))] p-3 pl-4"
    >
      <div className="flex flex-wrap items-center gap-3">
        <NewFace className="size-11" />
        <p className="min-w-0 flex-1 text-text">
          <strong>Someone new came by {plural(top.sightings_count, 'time')} recently.</strong> If they agree,
          you can introduce them. <span className="text-text-2">Only carers see this.</span>
        </p>
        <Button
          variant="ghost"
          aria-expanded={reviewing}
          className="text-accent-text"
          onClick={() => {
            setReviewing((value) => !value);
          }}
        >
          {reviewing ? 'Close' : 'Review'}
        </Button>
        <Button
          variant="ghost"
          disabled={dismiss.isPending}
          className="underline underline-offset-4"
          onClick={() => {
            dismiss.mutate(top.cluster_id);
          }}
        >
          Dismiss
        </Button>
      </div>
      {reviewing && (
        <div className="mt-3">
          <UnknownVisitorBanner
            key={top.cluster_id}
            suggestion={top}
            onRegistered={() => {
              setReviewing(false);
              void queryClient.invalidateQueries({ queryKey: peopleKeys.all });
            }}
          />
        </div>
      )}
    </section>
  );
}

/** People (#192): a wall of faces, each in their signature colour, refreshed live from any tab. */
export function ManagePage() {
  const hearName = useHearName();
  const [search, setSearch] = useState('');
  const query = useDebouncedValue(search.trim(), 300);
  const [filter, setFilter] = useState<ProfileFilter>('all');
  const [sort, setSort] = useState<SortOrder>('name-asc');
  const [view, setView] = useState<DirectoryView>(readView);
  const [dialog, setDialog] = useState<OpenDialog>(null);

  useLivePeopleRefresh();

  const people = useQuery({
    queryKey: peopleKeys.list(query),
    queryFn: ({ signal }) => peopleApi.list(query, signal),
    placeholderData: keepPreviousData,
  });
  const presence = useQuery({
    queryKey: activityKeys.presence,
    queryFn: ({ signal }) => activityApi.presence(signal),
    retry: false,
  });
  const lastSeen = useMemo(
    () => new Map((presence.data?.persons ?? []).map((p) => [p.person_id, p.last_seen])),
    [presence.data],
  );

  const all = useMemo(() => people.data?.persons ?? [], [people.data]);
  const shown = useMemo(() => arrangeDirectory(all, filter, sort), [all, filter, sort]);
  const guests = all.filter((person) => person.is_guest).length;
  const narrowed = query !== '' || filter !== 'all';

  const chooseView = (next: DirectoryView) => {
    setView(next);
    writeView(next);
  };

  const personDialog = (kind: 'rename' | 'replace' | 'delete') =>
    dialog && 'person' in dialog && dialog.kind === kind ? dialog.person : null;
  const close = () => {
    setDialog(null);
  };

  const lead = people.data
    ? `${plural(all.length, 'person', 'people')} ${query ? `match “${query}”` : 'AARVI can recognise'} · ${plural(guests, 'visitor')}`
    : 'Everyone AARVI can recognise';

  return (
    <div>
      <PageHeader
        title="People"
        lead={lead}
        actions={
          <>
            <Button
              onClick={() => {
                setDialog({ kind: 'batch' });
              }}
            >
              <FolderPlusIcon aria-hidden="true" />
              Add many people
            </Button>
            <Link to="/register" className={buttonVariants({ variant: 'primary' })}>
              <UserPlusIcon aria-hidden="true" />
              Introduce someone
            </Link>
          </>
        }
      />

      <div role="search" className="mb-5 flex flex-wrap items-center gap-2.5">
        <label className="relative flex min-w-64 flex-1 items-center lg:max-w-md">
          <span className="sr-only">Search by name</span>
          <MagnifyingGlassIcon
            aria-hidden="true"
            className="pointer-events-none absolute left-4 size-5 text-text-3"
          />
          <input
            id="people-search"
            type="search"
            autoComplete="off"
            value={search}
            placeholder="Search by name"
            onChange={(event) => {
              setSearch(event.target.value);
            }}
            className="h-12 w-full rounded-md border border-border-2 bg-surface pr-4 pl-11 text-text placeholder:text-text-3 hover:border-border-3"
          />
        </label>
        <div role="group" aria-label="Show" className="flex flex-wrap gap-2">
          {FILTER_OPTIONS.map((option) => {
            const on = filter === option.value;
            const count = all.filter((person) => matchesFilter(person, option.value)).length;
            return (
              <button
                key={option.value}
                type="button"
                aria-pressed={on}
                onClick={() => {
                  setFilter(option.value);
                }}
                className={cn(
                  pill,
                  on
                    ? 'border-text bg-text text-surface'
                    : 'border-border-2 bg-surface text-text hover:bg-subtle',
                )}
              >
                {option.label}{' '}
                <span className={cn('tabular font-medium', on ? 'text-surface/75' : 'text-text-2')}>
                  {count}
                </span>
              </button>
            );
          })}
        </div>
        <label className={cn(pill, 'relative border-border-2 bg-surface pr-2 text-text hover:bg-subtle')}>
          <span>Sort:</span>
          <select
            aria-label="Sort by"
            value={sort}
            onChange={(event) => {
              if (isSortOrder(event.target.value)) setSort(event.target.value);
            }}
            className="h-11 cursor-pointer rounded-full bg-transparent pr-1 font-semibold text-text"
          >
            {SORT_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <div
          role="group"
          aria-label="Layout"
          className="ml-auto flex gap-1 rounded-md border border-border-2 bg-surface p-1"
        >
          <ViewButton
            current={view}
            value="grid"
            label="Faces"
            icon={<SquaresFourIcon />}
            onSelect={chooseView}
          />
          <ViewButton current={view} value="list" label="List" icon={<ListIcon />} onSelect={chooseView} />
        </div>
      </div>

      <SuggestionStrip />

      {/* Cards use h3 names; this keeps the heading outline h1 > h2 > h3. */}
      <h2 id="people-list-heading" className="sr-only">
        People
      </h2>
      <p role="status" className="sr-only">
        {people.isSuccess ? `${plural(shown.length, 'person', 'people')} shown` : ''}
      </p>

      {people.isPending ? (
        <div aria-busy="true" className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          <span className="sr-only">Loading people…</span>
          {[0, 1, 2, 3].map((key) => (
            <div
              key={key}
              className="aspect-[4/4] animate-pulse rounded-lg bg-sunken motion-reduce:animate-none"
            />
          ))}
        </div>
      ) : people.isError && !people.data ? (
        <div
          role="alert"
          className="flex flex-col items-start gap-3 rounded-lg border-2 border-danger bg-danger-soft p-4"
        >
          <p className="flex items-center gap-2 font-medium text-danger">
            <WarningIcon aria-hidden="true" className="size-5" />
            {people.error instanceof ApiError ? people.error.message : 'People could not be loaded.'}
          </p>
          <Button onClick={() => void people.refetch()}>Try again</Button>
        </div>
      ) : shown.length === 0 ? (
        <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border-3 bg-surface px-4 py-14 text-center">
          <UsersThreeIcon aria-hidden="true" className="size-10 text-text-3" />
          {narrowed ? (
            <>
              <p className="text-md text-text">
                {query ? `No people match “${query}”.` : 'Nobody matches this filter.'}
              </p>
              <Button
                onClick={() => {
                  setSearch('');
                  setFilter('all');
                }}
              >
                Clear search and filter
              </Button>
            </>
          ) : (
            <>
              <p className="text-md text-text">No one is registered yet.</p>
              <Link to="/register" className={buttonVariants({ variant: 'primary' })}>
                Introduce the first person
              </Link>
            </>
          )}
        </div>
      ) : (
        <ul
          aria-labelledby="people-list-heading"
          className={cn(
            'grid gap-4',
            view === 'grid' ? 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4' : 'grid-cols-1',
          )}
        >
          {shown.map((person) => (
            <li key={person.id}>
              <PersonCard
                person={person}
                view={view}
                lastSeen={presence.isSuccess ? (lastSeen.get(person.id) ?? null) : undefined}
                onHear={(p) => {
                  hearName(p.name);
                }}
                onRename={(p) => {
                  setDialog({ kind: 'rename', person: p });
                }}
                onReplacePhoto={(p) => {
                  setDialog({ kind: 'replace', person: p });
                }}
                onDelete={(p) => {
                  setDialog({ kind: 'delete', person: p });
                }}
              />
            </li>
          ))}
        </ul>
      )}

      <p className="mt-6 text-sm text-text-2">
        Backups and restore are in{' '}
        <Link to="/privacy" className="font-semibold text-accent-text underline underline-offset-4">
          Settings › Privacy &amp; data
        </Link>
        .
      </p>

      <EditNameDialog person={personDialog('rename')} onClose={close} />
      <ReplacePhotoDialog person={personDialog('replace')} onClose={close} />
      <DeletePersonDialog person={personDialog('delete')} onClose={close} />
      <BatchUploadDialog open={dialog?.kind === 'batch'} onClose={close} />
    </div>
  );
}

function ViewButton({
  current,
  value,
  label,
  icon,
  onSelect,
}: {
  current: DirectoryView;
  value: DirectoryView;
  label: string;
  icon: React.ReactNode;
  onSelect: (view: DirectoryView) => void;
}) {
  const active = current === value;
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={() => {
        onSelect(value);
      }}
      className={cn(
        'inline-flex h-12 items-center gap-1.5 rounded-sm px-3.5 text-sm font-semibold [&_svg]:size-5',
        active ? 'bg-text text-surface' : 'text-text-2 hover:text-text',
      )}
    >
      <span aria-hidden="true" className="contents">
        {icon}
      </span>
      {label}
    </button>
  );
}
