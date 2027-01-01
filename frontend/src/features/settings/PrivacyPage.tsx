import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { DownloadSimpleIcon, UploadSimpleIcon } from '@phosphor-icons/react';
import { useId, useRef, useState, type ReactNode } from 'react';

import { useAuth } from '@/app/providers/AuthProvider';
import { useToast } from '@/app/providers/ToastProvider';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { formatWhen } from '@/lib/time';
import { systemApi, systemKeys } from '@/services/api/activity';
import { ApiError, saveDownload } from '@/services/api/client';
import { peopleApi } from '@/services/api/people';
import { zipProblem } from '@/features/people/shared/validation';

const CONFIRM_WORD = 'RESTORE';

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className="rounded-lg border border-border bg-surface p-5 shadow-card md:p-6"
    >
      <h2 id={id} className="text-xl font-semibold text-text">
        {title}
      </h2>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function count(n: number | undefined, word: string, plural = `${word}s`): string {
  if (n === undefined) return `… ${plural}`;
  return `${String(n)} ${n === 1 ? word : plural}`;
}

function WhatIsKept() {
  const diagnostics = useQuery({
    queryKey: systemKeys.diagnostics,
    queryFn: ({ signal }) => systemApi.diagnostics(signal),
  });
  const db = diagnostics.data?.database;
  const offsite = useAuth().status?.offsite_copy;
  return (
    <Card title="What AARVI keeps">
      {diagnostics.isError ? (
        <p role="alert" className="text-danger">
          {errorText(diagnostics.error, 'The counts could not be loaded.')}
        </p>
      ) : (
        <ul className="divide-y divide-border">
          <li className="py-2.5 text-text">
            {count(db?.persons_count, 'person', 'people')}, {count(db?.images_count, 'photo')}, stored
            encrypted
          </li>
          <li className="py-2.5 text-text">
            {count(db?.logs_count, 'sighting')} in history; photos of people you don&apos;t know are not kept
            by default
          </li>
          {offsite !== undefined && (
            <li className="py-2.5 text-text">
              {offsite
                ? 'An encrypted copy is kept with a storage provider, which cannot read it'
                : 'Nothing is sent to another company'}
            </li>
          )}
        </ul>
      )}
    </Card>
  );
}

function BackUp() {
  const { notify } = useToast();
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      saveDownload(await peopleApi.exportBackup());
      notify('Backup downloaded. Keep it somewhere safe: it contains face data.', 'success');
    } catch (error) {
      notify(errorText(error, 'The backup could not be made.'), 'error');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title="Back up">
      <p className="text-text-2">
        A file with everyone, their photos and history. The photo key is never included; keep it safe
        separately.
      </p>
      <Button variant="primary" size="lg" className="mt-4" disabled={busy} onClick={() => void download()}>
        <DownloadSimpleIcon aria-hidden="true" />
        {busy ? 'Preparing…' : 'Download backup'}
      </Button>
    </Card>
  );
}

function Restore() {
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const inputId = useId();
  const file = useRef<HTMLInputElement>(null);
  const [word, setWord] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const ready = word.trim().toUpperCase() === CONFIRM_WORD;
  const restore = useMutation({
    mutationFn: (backup: File) => peopleApi.restoreBackup(backup),
    onSuccess: (result) => {
      notify(
        `Backup restored: ${String(result.persons_restored)} people and ${String(result.images_restored)} photos.`,
        'success',
      );
      setWord('');
      void queryClient.invalidateQueries();
    },
  });
  return (
    <Card title="Restore from a backup">
      <p className="text-text-2">Replaces everyone and all history here.</p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <label htmlFor={inputId} className="text-text">
          Type <strong>{CONFIRM_WORD}</strong> to confirm
        </label>
        <input
          id={inputId}
          value={word}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => {
            setWord(event.target.value);
          }}
          className="h-12 w-40 rounded-md border border-border-3 bg-surface px-3 text-text"
        />
      </div>
      <input
        ref={file}
        type="file"
        accept=".zip,application/zip"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          const chosen = event.target.files?.[0];
          event.target.value = '';
          if (!chosen) return;
          const issue = zipProblem(chosen);
          setProblem(issue);
          if (!issue) restore.mutate(chosen);
        }}
      />
      <Button
        className="mt-4"
        disabled={!ready || restore.isPending}
        aria-describedby={ready ? undefined : `${inputId}-hint`}
        onClick={() => file.current?.click()}
      >
        <UploadSimpleIcon aria-hidden="true" />
        {restore.isPending ? 'Restoring…' : 'Choose backup file'}
      </Button>
      {!ready && (
        <p id={`${inputId}-hint`} className="mt-2 text-sm text-text-2">
          The button works once you have typed {CONFIRM_WORD}.
        </p>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-danger">
          {problem}
        </p>
      )}
      {restore.isError && (
        <p role="alert" className="mt-2 text-danger">
          {errorText(restore.error, 'The backup could not be restored.')}
        </p>
      )}
    </Card>
  );
}

function KeepHistory() {
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const diagnostics = useQuery({
    queryKey: systemKeys.diagnostics,
    queryFn: ({ signal }) => systemApi.diagnostics(signal),
  });
  const retention = diagnostics.data?.retention;
  const days = retention?.history_retention_days;
  const purge = useMutation({
    mutationFn: () => systemApi.purgeExpired(),
    onSuccess: () => {
      notify('Clean-up finished.', 'success');
      void queryClient.invalidateQueries();
    },
    onError: (error) => {
      notify(errorText(error, 'The clean-up failed.'), 'error');
    },
  });
  return (
    <Card title="Keep history for">
      <p className="text-2xl font-semibold text-text">
        {days === undefined ? '…' : days > 0 ? `${String(days)} days` : 'Always'}
      </p>
      <p className="mt-1 text-text-2">
        Set by whoever runs AARVI (DATA_RETENTION_DAYS). Visitors are removed when their pass ends.
      </p>
      {retention?.last_purge_at && (
        <p className="mt-1 text-sm text-text-2">Last clean-up: {formatWhen(retention.last_purge_at)}</p>
      )}
      <button
        type="button"
        disabled={purge.isPending}
        onClick={() => {
          purge.mutate();
        }}
        className="mt-2 inline-flex min-h-12 items-center font-bold text-accent-text underline decoration-2 underline-offset-4 disabled:opacity-50"
      >
        {purge.isPending ? 'Cleaning up…' : 'Clean up now'}
      </button>
    </Card>
  );
}

function Passcode() {
  const { status, requestSignIn, signOut } = useAuth();
  const protectedMode = status?.admin_protection_enabled ?? false;
  const signedIn = Boolean(status?.is_admin);
  return (
    <Card title="Passcode">
      <p className="text-text">
        {!status
          ? 'Checking…'
          : !protectedMode
            ? 'Off · anyone using this computer can change people and history'
            : signedIn
              ? 'On · you are signed in as the carer'
              : 'On · sign in to change people, history and backups'}
      </p>
      {protectedMode && (
        <Button
          className="mt-4"
          onClick={() => {
            if (signedIn) void signOut();
            else void requestSignIn('admin');
          }}
        >
          {signedIn ? 'Sign out' : 'Sign in'}
        </Button>
      )}
    </Card>
  );
}

/** Settings › Privacy & data (#194): what is kept, backups, retention and the passcode. */
export function PrivacyPage() {
  const offsite = useAuth().status?.offsite_copy;
  return (
    <>
      <PageHeader
        title="Privacy & data"
        lead={
          offsite === false
            ? 'Everything AARVI keeps stays on this computer.'
            : 'What AARVI keeps, where it is kept, and how to remove it.'
        }
      />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <WhatIsKept />
        <BackUp />
        <Restore />
        <KeepHistory />
        <Passcode />
      </div>
    </>
  );
}
