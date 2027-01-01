import { useMutation, useQueryClient } from '@tanstack/react-query';
import { UserIcon, XIcon } from '@phosphor-icons/react';
import { useId, useState } from 'react';

import { useAuth } from '@/app/providers/AuthProvider';
import { useToast } from '@/app/providers/ToastProvider';
import { Button, IconButton } from '@/components/ui/button';
import { ApiError } from '@/services/api/client';
import { recognitionApi, type Suggestion } from '@/services/api/recognition';

interface Props {
  suggestion: Suggestion;
  onRegistered: (name: string, personId: number) => void;
}

/**
 * Suggests registering someone AARVI keeps seeing but does not know ([C14] #39).
 * Registration needs that person's consent, so the user must confirm it first.
 */
export function UnknownVisitorBanner({ suggestion, onRegistered }: Props) {
  // Until the server has answered, ask for the wider consent: it covers both cases.
  const offsite = useAuth().status?.offsite_copy ?? true;
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const [name, setName] = useState('');
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nameId = useId();
  const consentId = useId();
  const errorId = useId();

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['suggestions', 'unknown'] });

  const enroll = useMutation({
    mutationFn: () => recognitionApi.enrollSuggestion(suggestion.cluster_id, name.trim(), consent),
    onSuccess: async (data) => {
      setName('');
      setConsent(false);
      notify(`Registered ${data.person.name}.`, 'success');
      onRegistered(data.person.name, data.person.id);
      await refresh();
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : 'Registration failed. Try again.');
    },
  });

  const dismiss = useMutation({
    mutationFn: () => recognitionApi.dismissSuggestion(suggestion.cluster_id),
    onSettled: refresh,
  });

  const submit = (event: React.SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!name.trim()) {
      setError('Enter the person’s name.');
      return;
    }
    if (!consent) {
      setError('Confirm that this person has agreed to be registered.');
      return;
    }
    setError(null);
    enroll.mutate();
  };

  return (
    <aside
      aria-label="Registration suggestion"
      className="rounded-lg border border-warning bg-warning-soft p-4"
    >
      <div className="flex items-start gap-3">
        {suggestion.thumbnail ? (
          <img
            src={suggestion.thumbnail}
            alt="The person AARVI keeps seeing"
            className="size-14 shrink-0 rounded-md border border-border-2 object-cover"
          />
        ) : (
          <span className="flex size-14 shrink-0 items-center justify-center rounded-md border border-border-2 bg-raised">
            <UserIcon aria-hidden="true" className="size-6 text-text-3" />
          </span>
        )}
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-text">Frequent unrecognized visitor</p>
          <p className="text-sm text-text-2">
            Seen {suggestion.sightings_count} times recently. Would you like to register this person?
          </p>
        </div>
        <IconButton
          label="Dismiss this suggestion"
          icon={<XIcon />}
          disabled={dismiss.isPending}
          onClick={() => {
            dismiss.mutate();
          }}
        />
      </div>

      <form onSubmit={submit} noValidate className="mt-3 flex flex-col gap-3">
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex min-w-48 flex-1 flex-col gap-1">
            <label htmlFor={nameId} className="text-sm font-medium text-text">
              Person’s name
            </label>
            <input
              id={nameId}
              value={name}
              maxLength={100}
              autoComplete="off"
              aria-invalid={error && !name.trim() ? true : undefined}
              aria-describedby={error ? errorId : undefined}
              onChange={(e) => {
                setName(e.target.value);
              }}
              className="h-10 rounded-md border border-border-2 bg-sunken px-3 text-base text-text"
            />
          </div>
          <Button type="submit" variant="primary" disabled={enroll.isPending}>
            {enroll.isPending ? 'Registering…' : 'Register'}
          </Button>
        </div>
        <div className="flex items-start gap-2">
          <input
            id={consentId}
            type="checkbox"
            checked={consent}
            aria-describedby={error ? errorId : undefined}
            onChange={(e) => {
              setConsent(e.target.checked);
            }}
            className="mt-1 size-4 accent-[var(--c-accent)]"
          />
          <label htmlFor={consentId} className="text-sm text-text">
            This person has agreed to have their face stored and recognised by AARVI
            {offsite
              ? ', and to an encrypted copy of their name, photos, face data and history being kept with a storage provider that cannot read it.'
              : '.'}
          </label>
        </div>
        {error && (
          <p id={errorId} role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
      </form>
    </aside>
  );
}
