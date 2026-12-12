import { zodResolver } from '@hookform/resolvers/zod';
import { LockKeyIcon } from '@phosphor-icons/react';
import { useEffect, useId, useMemo } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import type { SignInKind } from '@/services/api/client';

/**
 * Which form to show. "entry" is the first sign-in on a server that has a carer
 * passcode: the passcode stands in for the API key (#236).
 */
export type PasscodeDialogKind = SignInKind | 'entry';

const COPY: Record<PasscodeDialogKind, { title: string; description: string; label: string; empty: string }> =
  {
    admin: {
      title: 'Admin sign-in',
      description: 'This action changes or exports private data. Enter the admin passcode to continue.',
      label: 'Admin passcode',
      empty: 'Enter the admin passcode.',
    },
    entry: {
      title: 'Sign in',
      description:
        'Enter the carer passcode to use AARVI. This browser stays signed in, so you will not be asked every visit.',
      label: 'Carer passcode',
      empty: 'Enter the carer passcode.',
    },
    key: {
      title: 'API key required',
      description: 'This AARVI server is protected by an API key. Enter it once to use this browser.',
      label: 'API key',
      empty: 'Enter the API key.',
    },
  };

interface PasscodeForm {
  passcode: string;
}

interface PasscodeDialogProps {
  open: boolean;
  /** Which secret to ask for (default: the admin passcode). */
  kind?: PasscodeDialogKind;
  onOpenChange: (open: boolean) => void;
  /** Resolves on success; rejects with an Error whose message is shown to the user. */
  onSubmit: (passcode: string) => Promise<void>;
}

export function PasscodeDialog({ open, kind = 'admin', onOpenChange, onSubmit }: PasscodeDialogProps) {
  const copy = COPY[kind];
  const passcodeForm = useMemo(
    () => z.object({ passcode: z.string().trim().min(1, copy.empty) }),
    [copy.empty],
  );
  const inputId = useId();
  const errorId = useId();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    setFocus,
    formState: { errors, isSubmitting },
  } = useForm<PasscodeForm>({ resolver: zodResolver(passcodeForm), defaultValues: { passcode: '' } });

  useEffect(() => {
    if (!open) reset();
  }, [open, reset]);

  const submit = handleSubmit(async ({ passcode }) => {
    try {
      await onSubmit(passcode);
    } catch (error) {
      setError('passcode', { message: error instanceof Error ? error.message : 'Sign-in failed.' });
      setFocus('passcode');
    }
  });

  const message = errors.passcode?.message;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={copy.title} description={copy.description}>
        <form onSubmit={(event) => void submit(event)} noValidate className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={inputId} className="text-sm font-medium text-text">
              {copy.label}
            </label>
            <div className="relative">
              <LockKeyIcon
                aria-hidden="true"
                className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-text-3"
              />
              <input
                id={inputId}
                type="password"
                autoComplete="current-password"
                // eslint-disable-next-line jsx-a11y/no-autofocus -- the dialog opens for exactly this input
                autoFocus
                aria-invalid={message ? true : undefined}
                aria-describedby={message ? errorId : undefined}
                className="h-12 w-full rounded-md border border-border-2 bg-sunken pr-3 pl-9 text-md text-text placeholder:text-text-3 aria-invalid:border-danger"
                {...register('passcode')}
              />
            </div>
            {message && (
              <p id={errorId} role="alert" className="text-sm text-danger">
                {message}
              </p>
            )}
          </div>
          <div className="flex justify-end gap-2">
            <Button
              variant="ghost"
              onClick={() => {
                onOpenChange(false);
              }}
            >
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={isSubmitting}>
              {isSubmitting ? 'Signing in…' : 'Sign in'}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
