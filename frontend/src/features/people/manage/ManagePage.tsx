import { keepPreviousData, useQuery } from '@tanstack/react-query';
import {
  ArchiveIcon,
  ArrowCounterClockwiseIcon,
  DownloadSimpleIcon,
  ListIcon,
  MagnifyingGlassIcon,
  SquaresFourIcon,
  UserPlusIcon,
  UsersThreeIcon,
  WarningIcon,
} from '@phosphor-icons/react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router';

import { useToast } from '@/app/providers/ToastProvider';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button, buttonVariants } from '@/components/ui/button';
import { TextField } from '@/components/ui/form-field';
import { SelectField } from '@/components/ui/select-field';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import { cn } from '@/lib/cn';
import { ApiError, saveDownload } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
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
  isProfileFilter,
  isSortOrder,
  readView,
  SORT_OPTIONS,
  writeView,
  type DirectoryView,
  type ProfileFilter,
  type SortOrder,
} from './directory';
import { PersonCard } from './PersonCard';
import { ReplacePhotoDialog } from './ReplacePhotoDialog';
import { RestoreBackupDialog } from './RestoreBackupDialog';

type OpenDialog =
  { kind: 'rename' | 'replace' | 'delete'; person: PersonSummary } | { kind: 'restore' | 'batch' } | null;

/** The people directory (port of manage.js), refreshed live when people change in any tab. */
export function ManagePage() {
  const { notify } = useToast();
  const hearName = useHearName();
  const [search, setSearch] = useState('');
  const query = useDebouncedValue(search.trim(), 300);
  const [filter, setFilter] = useState<ProfileFilter>('all');
  const [sort, setSort] = useState<SortOrder>('name-asc');
  const [view, setView] = useState<DirectoryView>(readView);
  const [dialog, setDialog] = useState<OpenDialog>(null);
  const [exporting, setExporting] = useState(false);

  useLivePeopleRefresh();

  const people = useQuery({
    queryKey: peopleKeys.list(query),
    queryFn: ({ signal }) => peopleApi.list(query, signal),
    placeholderData: keepPreviousData,
  });

  const all = useMemo(() => people.data?.persons ?? [], [people.data]);
  const shown = useMemo(() => arrangeDirectory(all, filter, sort), [all, filter, sort]);
  const guests = all.filter((person) => person.is_guest).length;
  const narrowed = query !== '' || filter !== 'all';

  const chooseView = (next: DirectoryView) => {
    setView(next);
    writeView(next);
  };

  const exportBackup = async () => {
    setExporting(true);
    try {
      saveDownload(await peopleApi.exportBackup());
      notify('Backup downloaded. Keep it somewhere safe: it contains face data.', 'success');
    } catch (error) {
      notify(
        error instanceof ApiError ? error.message : 'The backup could not be created. Try again.',
        'error',
      );
    } finally {
      setExporting(false);
    }
  };

  const personDialog = (kind: 'rename' | 'replace' | 'delete') =>
    dialog && 'person' in dialog && dialog.kind === kind ? dialog.person : null;
  const close = () => {
    setDialog(null);
  };

  return (
    <div>
      <PageHeader
        eyebrow="Workspace"
        title="Manage people"
        icon={UsersThreeIcon}
        lead="Search, rename, update photos, back up or remove the people AARVI recognises."
        actions={
          <>
            <Link to="/register" className={buttonVariants({ variant: 'primary' })}>
              <UserPlusIcon aria-hidden="true" />
              Register person
            </Link>
            <Button
              onClick={() => {
                setDialog({ kind: 'batch' });
              }}
            >
              <ArchiveIcon aria-hidden="true" />
              Batch upload
            </Button>
            <Button disabled={exporting} onClick={() => void exportBackup()}>
              <DownloadSimpleIcon aria-hidden="true" />
              {exporting ? 'Exporting…' : 'Export backup'}
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setDialog({ kind: 'restore' });
              }}
            >
              <ArrowCounterClockwiseIcon aria-hidden="true" />
              Restore
            </Button>
          </>
        }
      />

      <dl className="mb-6 grid grid-cols-3 gap-3">
        <Metric label={query ? 'Matching people' : 'Registered people'} value={all.length} />
        <Metric label="Standard profiles" value={all.length - guests} />
        <Metric label="Temporary visitors" value={guests} />
      </dl>

      <div
        role="search"
        className="mb-4 grid grid-cols-1 items-end gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,2fr)_1fr_1fr_auto]"
      >
        <div className="relative">
          <TextField
            id="people-search"
            label="Search by name"
            type="search"
            autoComplete="off"
            value={search}
            inputClassName="pl-9"
            onChange={(event) => {
              setSearch(event.target.value);
            }}
          />
          <MagnifyingGlassIcon
            aria-hidden="true"
            className="pointer-events-none absolute bottom-3.5 left-3 size-4 text-text-3"
          />
        </div>
        <SelectField
          label="Profile type"
          value={filter}
          options={FILTER_OPTIONS}
          onChange={(event) => {
            if (isProfileFilter(event.target.value)) setFilter(event.target.value);
          }}
        />
        <SelectField
          label="Sort by"
          value={sort}
          options={SORT_OPTIONS}
          onChange={(event) => {
            if (isSortOrder(event.target.value)) setSort(event.target.value);
          }}
        />
        <div
          role="group"
          aria-label="Layout"
          className="flex w-fit gap-1 rounded-md border border-border-2 bg-surface p-1"
        >
          <ViewButton
            current={view}
            value="grid"
            label="Grid"
            icon={<SquaresFourIcon />}
            onSelect={chooseView}
          />
          <ViewButton current={view} value="list" label="List" icon={<ListIcon />} onSelect={chooseView} />
        </div>
      </div>

      {/* Cards use h3 names; this keeps the heading outline h1 > h2 > h3. */}
      <h2 id="people-list-heading" className="sr-only">
        People
      </h2>
      <p role="status" className="sr-only">
        {people.isSuccess ? `${plural(shown.length, 'person', 'people')} shown` : ''}
      </p>

      {people.isPending ? (
        <div aria-busy="true" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <span className="sr-only">Loading people…</span>
          {[0, 1, 2].map((key) => (
            <div key={key} className="h-40 animate-pulse rounded-lg bg-sunken motion-reduce:animate-none" />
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
        <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border-2 px-4 py-12 text-center">
          <UsersThreeIcon aria-hidden="true" className="size-10 text-text-3" />
          {narrowed ? (
            <>
              <p className="text-md text-text">
                {query ? `No people match “${query}”.` : 'No people match the selected profile type.'}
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
                Register the first person
              </Link>
            </>
          )}
        </div>
      ) : (
        <ul
          aria-labelledby="people-list-heading"
          className={cn(
            'grid gap-4',
            view === 'grid' ? 'grid-cols-1 sm:grid-cols-2 xl:grid-cols-3' : 'grid-cols-1',
          )}
        >
          {shown.map((person) => (
            <li key={person.id}>
              <PersonCard
                person={person}
                view={view}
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

      <EditNameDialog person={personDialog('rename')} onClose={close} />
      <ReplacePhotoDialog person={personDialog('replace')} onClose={close} />
      <DeletePersonDialog person={personDialog('delete')} onClose={close} />
      <RestoreBackupDialog open={dialog?.kind === 'restore'} onClose={close} />
      <BatchUploadDialog open={dialog?.kind === 'batch'} onClose={close} />
    </div>
  );
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-border bg-surface px-4 py-3">
      <dt className="text-sm text-text-2">{label}</dt>
      <dd className="text-2xl font-semibold text-text tabular-nums">{value}</dd>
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
