import { zodResolver } from '@hookform/resolvers/zod';
import { LockKeyhole } from 'lucide-react';
import { useEffect, useId } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';

const passcodeForm = z.object({
  passcode: z.string().trim().min(1, 'Enter the admin passcode.'),
});
type PasscodeForm = z.infer<typeof passcodeForm>;

interface PasscodeDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Resolves on success; rejects with an Error whose message is shown to the user. */
  onSubmit: (passcode: string) => Promise<void>;
}

export function PasscodeDialog({ open, onOpenChange, onSubmit }: PasscodeDialogProps) {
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
      <DialogContent
        title="Admin sign-in"
        description="This action changes or exports private data. Enter the admin passcode to continue."
      >
        <form onSubmit={(event) => void submit(event)} noValidate className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={inputId} className="text-sm font-medium text-text">
              Admin passcode
            </label>
            <div className="relative">
              <LockKeyhole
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
