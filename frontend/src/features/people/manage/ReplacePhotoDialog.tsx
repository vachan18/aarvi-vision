import { useRef, useState } from 'react';

import { useToast } from '@/app/providers/ToastProvider';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { TextField } from '@/components/ui/form-field';
import { ApiError } from '@/services/api/client';

import { readAsDataUrl } from '../shared/dataUrl';
import { preparePhoto } from '../shared/preparePhoto';
import { usePersonMutations } from '../shared/usePersonMutations';
import { photoProblem } from '../shared/validation';

interface ReplacePhotoDialogProps {
  person: { id: number; name: string } | null;
  onClose: () => void;
}

/** Replace a person's main photo and rebuild their face data (POST /api/persons/:id/image). */
export function ReplacePhotoDialog({ person, onClose }: ReplacePhotoDialogProps) {
  const { notify } = useToast();
  const { replacePhoto } = usePersonMutations();
  const [choice, setChoice] = useState<{ file: File; preview: string } | null>(null);
  const [error, setError] = useState<string | undefined>();
  const latestPick = useRef<File | null>(null);

  const pick = (chosen: File | null) => {
    latestPick.current = chosen;
    const problem = chosen ? photoProblem(chosen) : null;
    setError(problem ?? undefined);
    setChoice(null);
    if (!chosen || problem) return;
    const load = async () => {
      const photo = await preparePhoto(chosen, chosen.name);
      const file = new File([photo.blob], photo.filename, { type: photo.blob.type });
      return { file, preview: await readAsDataUrl(file) };
    };
    load().then(
      (loaded) => {
        if (latestPick.current === chosen) setChoice(loaded);
      },
      () => {
        setError(`“${chosen.name}” could not be read. Try another photo.`);
      },
    );
  };

  const close = () => {
    if (replacePhoto.isPending) return;
    latestPick.current = null;
    setChoice(null);
    setError(undefined);
    onClose();
  };

  const submit = async () => {
    if (!person) return;
    if (!choice) {
      setError('Choose a photo to upload.');
      return;
    }
    try {
      await replacePhoto.mutateAsync({ id: person.id, file: choice.file });
      notify(`Photo updated for ${person.name}.`, 'success');
      close();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The photo could not be updated. Try again.');
    }
  };

  return (
    <Dialog
      open={person !== null}
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      {person && (
        <DialogContent
          title="Replace photo"
          description={`Upload a clear, front-facing photo of ${person.name}. Their face data is rebuilt from it.`}
        >
          <form
            noValidate
            className="flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            <TextField
              id="replace-photo-input"
              label="New photo"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              hint="JPEG, PNG or WEBP, up to 25 MB, exactly one face."
              error={error}
              onChange={(event) => {
                pick(event.target.files?.[0] ?? null);
              }}
            />
            {choice && (
              <img
                src={choice.preview}
                alt="Preview of the new upload"
                className="mx-auto max-h-48 rounded-md object-contain"
              />
            )}
            <div className="flex justify-end gap-2">
              <Button variant="ghost" disabled={replacePhoto.isPending} onClick={close}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={replacePhoto.isPending}>
                {replacePhoto.isPending ? 'Uploading…' : 'Replace photo'}
              </Button>
            </div>
          </form>
        </DialogContent>
      )}
    </Dialog>
  );
}
