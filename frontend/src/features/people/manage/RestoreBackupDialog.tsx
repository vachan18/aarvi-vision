import { useMutation, useQueryClient } from '@tanstack/react-query';
import { WarningIcon } from '@phosphor-icons/react';
import { useState } from 'react';

import { useToast } from '@/app/providers/ToastProvider';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { TextField } from '@/components/ui/form-field';
import { ApiError } from '@/services/api/client';
import { peopleApi } from '@/services/api/people';

import { plural } from '../shared/format';
import { zipProblem } from '../shared/validation';

interface RestoreBackupDialogProps {
  open: boolean;
  onClose: () => void;
}

/** Restore people, face data and photos from a backup ZIP (POST /api/database/import, mode=restore). */
export function RestoreBackupDialog({ open, onClose }: RestoreBackupDialogProps) {
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | undefined>();
  const restore = useMutation({
    mutationFn: peopleApi.restoreBackup,
    // The whole database changed: refresh everything, not only people.
    onSuccess: () => queryClient.invalidateQueries(),
  });

  const close = () => {
    if (restore.isPending) return;
    setFile(null);
    setError(undefined);
    onClose();
  };

  const submit = async () => {
    if (!file) {
      setError('Choose a backup ZIP file.');
      return;
    }
    try {
      const result = await restore.mutateAsync(file);
      notify(
        `Backup restored: ${plural(result.persons_restored, 'person', 'people')} and ${plural(result.images_restored, 'photo')}.`,
        'success',
      );
      close();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The backup could not be restored. Try again.');
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
      }}
    >
      <DialogContent
        title="Restore backup"
        description="Upload a backup ZIP to restore registered people, their face data and photos."
      >
        <form
          noValidate
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <p className="flex gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-text">
            <WarningIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
            Restoring replaces every profile registered now with the ones in the backup. Export a backup first
            if you may need the current data.
          </p>
          <TextField
            id="restore-backup-input"
            label="Backup ZIP"
            type="file"
            accept=".zip,application/zip"
            hint="A file exported from AARVI, up to 50 MB."
            error={error}
            onChange={(event) => {
              const chosen = event.target.files?.[0] ?? null;
              const problem = chosen ? zipProblem(chosen) : null;
              setError(problem ?? undefined);
              setFile(problem ? null : chosen);
            }}
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" disabled={restore.isPending} onClick={close}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" disabled={restore.isPending}>
              {restore.isPending ? 'Restoring…' : 'Restore backup'}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
