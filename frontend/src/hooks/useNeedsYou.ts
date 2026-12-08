import { useQuery } from '@tanstack/react-query';

import { useAuth } from '@/app/providers/AuthProvider';
import { peopleApi, peopleKeys } from '@/services/api/people';
import { recognitionApi } from '@/services/api/recognition';
import type { PersonSummary } from '@/services/api/schemas';

export type NeedKind = 'visitor-ending' | 'few-photos' | 'someone-new';

export interface Need {
  kind: NeedKind;
  id: string;
  title: string;
  detail: string;
  /** Where the action goes. */
  to: string;
  action: string;
}

/** A visitor's profile is removed when the pass ends; warn this many days ahead. */
export const VISITOR_WARNING_DAYS = 3;
/** Fewer photos than this recognises less reliably (the classic wizard asks for 4 to 5). */
export const FEW_PHOTOS = 3;

const DAY_MS = 86_400_000;

export function daysLeft(expiresAt: string, now = Date.now()): number {
  const end = new Date(expiresAt.includes('T') ? expiresAt : expiresAt.replace(' ', 'T')).getTime();
  return Math.max(0, Math.ceil((end - now) / DAY_MS));
}

/** Items that need the carer, worked out from real data only (people and unknown-face suggestions). */
export function needsFrom(persons: readonly PersonSummary[], suggestions: number, now = Date.now()): Need[] {
  const needs: Need[] = [];
  for (const person of persons) {
    if (person.is_guest && person.expires_at) {
      const left = daysLeft(person.expires_at, now);
      if (left <= VISITOR_WARNING_DAYS) {
        needs.push({
          kind: 'visitor-ending',
          id: `visitor-${person.id}`,
          title:
            left === 0
              ? `${person.name}'s visitor pass ends today`
              : `${person.name}'s visitor pass ends in ${left} day${left === 1 ? '' : 's'}`,
          detail: 'Their profile and photos are removed when it ends.',
          to: `/person/${person.id}`,
          action: 'Open',
        });
      }
    }
  }
  for (const person of persons) {
    if (person.images_count < FEW_PHOTOS) {
      const more = FEW_PHOTOS + 2 - person.images_count;
      needs.push({
        kind: 'few-photos',
        id: `photos-${person.id}`,
        title: `${person.name} has only ${person.images_count} photo${person.images_count === 1 ? '' : 's'}`,
        detail: `${more} more help AARVI recognise them in any light.`,
        to: `/person/${person.id}`,
        action: 'Add photos',
      });
    }
  }
  if (suggestions > 0) {
    needs.push({
      kind: 'someone-new',
      id: 'someone-new',
      title:
        suggestions === 1
          ? 'Someone new keeps coming by'
          : `${suggestions} people AARVI doesn't know keep coming by`,
      detail: 'Introduce them only with their consent.',
      to: '/manage',
      action: 'Review',
    });
  }
  return needs;
}

/** "Needs you" for the bell and Home. Suggestions are carer-only, so they are skipped without admin. */
export function useNeedsYou() {
  const { status } = useAuth();
  const canSeeSuggestions = Boolean(status && (!status.admin_protection_enabled || status.is_admin));
  const people = useQuery({
    queryKey: peopleKeys.list(''),
    queryFn: ({ signal }) => peopleApi.list('', signal),
    enabled: status?.api_authenticated ?? true,
  });
  const suggestions = useQuery({
    queryKey: ['suggestions', 'unknown'],
    queryFn: ({ signal }) => recognitionApi.suggestions(signal),
    enabled: canSeeSuggestions,
    retry: false,
  });
  const needs = needsFrom(people.data?.persons ?? [], suggestions.data?.suggestions.length ?? 0);
  return { needs, isLoading: people.isLoading, isError: people.isError };
}
