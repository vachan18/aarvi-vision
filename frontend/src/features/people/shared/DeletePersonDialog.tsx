import { useToast } from '@/app/providers/ToastProvider';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';

import { usePersonMutations } from './usePersonMutations';

interface DeletePersonDialogProps {
  person: { id: number; name: string } | null;
  onClose: () => void;
  onDeleted?: () => void;
}

/** Delete a person with their photos and face data (DELETE /api/persons/:id). */
export function DeletePersonDialog({ person, onClose, onDeleted }: DeletePersonDialogProps) {
  const { notify } = useToast();
  const { remove } = usePersonMutations();
  return (
    <ConfirmDialog
      open={person !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={`Delete ${person?.name ?? 'person'}?`}
      description="This permanently removes their profile, reference photos and face data. AARVI will no longer recognise them. This cannot be undone."
      confirmLabel="Delete person"
      onConfirm={async () => {
        if (!person) return;
        await remove.mutateAsync(person.id);
        notify(`${person.name} was deleted.`, 'success');
        onDeleted?.();
      }}
    />
  );
}
