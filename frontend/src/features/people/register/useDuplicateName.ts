import { useQuery } from '@tanstack/react-query';

import { useAuth } from '@/app/providers/AuthProvider';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { PersonSummary } from '@/services/api/schemas';

/**
 * Someone already registered with exactly this name (case-insensitive), if any
 * (register.js checkDuplicatePerson). A warning only: two people may share a name.
 */
export function useDuplicateName(name: string): PersonSummary | null {
  const trimmed = useDebouncedValue(name.trim(), 400);
  // Names are admin-only ([I6] #211): a signed-out carer gets no warning and no passcode prompt.
  const { canSeeAdminData } = useAuth();
  const { data } = useQuery({
    queryKey: peopleKeys.duplicate(trimmed),
    queryFn: ({ signal }) => peopleApi.list(trimmed, signal),
    enabled: canSeeAdminData && trimmed.length >= 2,
    staleTime: 30_000,
    retry: false,
  });
  if (trimmed.length < 2 || !data) return null;
  const wanted = trimmed.toLowerCase();
  return data.persons.find((person) => person.name.trim().toLowerCase() === wanted) ?? null;
}
