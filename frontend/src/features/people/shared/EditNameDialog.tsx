import { zodResolver } from '@hookform/resolvers/zod';
import { useEffect } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { useToast } from '@/app/providers/ToastProvider';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { TextField } from '@/components/ui/form-field';
import { ApiError } from '@/services/api/client';

import { usePersonMutations } from './usePersonMutations';
import { personNameSchema } from './validation';

const nameForm = z.object({ name: personNameSchema });
type NameForm = z.infer<typeof nameForm>;

interface EditNameDialogProps {
  person: { id: number; name: string } | null;
  onClose: () => void;
}

/** Rename a person (PUT /api/persons/:id). Announcements use the new name straight away. */
export function EditNameDialog({ person, onClose }: EditNameDialogProps) {
  const { notify } = useToast();
  const { rename } = usePersonMutations();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<NameForm>({ resolver: zodResolver(nameForm), defaultValues: { name: '' } });

  useEffect(() => {
    if (person) reset({ name: person.name });
  }, [person, reset]);

  const submit = handleSubmit(async ({ name }) => {
    if (!person) return;
    try {
      const { person: updated } = await rename.mutateAsync({ id: person.id, name });
      notify(`Renamed to ${updated.name}.`, 'success');
      onClose();
    } catch (error) {
      setError('name', {
        message: error instanceof ApiError ? error.message : 'The name could not be saved. Try again.',
      });
    }
  });

  return (
    <Dialog
      open={person !== null}
      onOpenChange={(open) => {
        if (!open && !isSubmitting) onClose();
      }}
    >
      {person && (
        <DialogContent title="Edit name" description={`Change how AARVI names ${person.name}.`}>
          <form noValidate onSubmit={(event) => void submit(event)} className="flex flex-col gap-4">
            <TextField
              id="edit-person-name"
              label="Full name"
              required
              maxLength={100}
              autoComplete="off"
              error={errors.name?.message}
              {...register('name')}
            />
            <div className="flex justify-end gap-2">
              <Button variant="ghost" disabled={isSubmitting} onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={isSubmitting}>
                {isSubmitting ? 'Saving…' : 'Save name'}
              </Button>
            </div>
          </form>
        </DialogContent>
      )}
    </Dialog>
  );
}
