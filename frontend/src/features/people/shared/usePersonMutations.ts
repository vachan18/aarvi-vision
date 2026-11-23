import { useMutation, useQueryClient } from '@tanstack/react-query';

import { peopleApi, peopleKeys } from '@/services/api/people';

/** Changes to a person. Every success refreshes the people queries in this tab. */
export function usePersonMutations() {
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: peopleKeys.all });

  const rename = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => peopleApi.rename(id, name),
    onSuccess: refresh,
  });

  const replacePhoto = useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => peopleApi.replacePhoto(id, file),
    onSuccess: refresh,
  });

  const remove = useMutation({
    mutationFn: (id: number) => peopleApi.remove(id),
    onSuccess: async (_data, id) => {
      // The profile is gone: drop its queries instead of refetching them into a 404.
      queryClient.removeQueries({ queryKey: peopleKeys.detail(id) });
      queryClient.removeQueries({ queryKey: peopleKeys.activity(id) });
      queryClient.removeQueries({ queryKey: peopleKeys.consent(id) });
      await refresh();
    },
  });

  const removePhoto = useMutation({
    mutationFn: ({ id, imageId }: { id: number; imageId: number }) => peopleApi.removePhoto(id, imageId),
    onSuccess: refresh,
  });

  return { rename, replacePhoto, remove, removePhoto };
}
