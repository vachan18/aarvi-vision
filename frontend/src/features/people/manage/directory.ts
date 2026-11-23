import type { PersonSummary } from '@/services/api/schemas';

export type ProfileFilter = 'all' | 'standard' | 'guest';
export type SortOrder = 'name-asc' | 'name-desc' | 'newest' | 'oldest';
export type DirectoryView = 'grid' | 'list';

export const FILTER_OPTIONS = [
  { value: 'all', label: 'All profiles' },
  { value: 'standard', label: 'Standard' },
  { value: 'guest', label: 'Temporary visitors' },
] as const satisfies readonly { value: ProfileFilter; label: string }[];

export const SORT_OPTIONS = [
  { value: 'name-asc', label: 'Name A–Z' },
  { value: 'name-desc', label: 'Name Z–A' },
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
] as const satisfies readonly { value: SortOrder; label: string }[];

const collator = new Intl.Collator(undefined, { sensitivity: 'base', numeric: true });

function timeOf(person: PersonSummary): number {
  const value = person.created_at;
  if (!value) return 0;
  const time = Date.parse(value.includes('T') ? value : value.replace(' ', 'T'));
  return Number.isNaN(time) ? 0 : time;
}

/** Filter by profile type and sort, like manage.js getFilteredPersons. Never mutates the input. */
export function arrangeDirectory(
  persons: readonly PersonSummary[],
  filter: ProfileFilter,
  sort: SortOrder,
): PersonSummary[] {
  const visible = persons.filter(
    (person) => filter === 'all' || (filter === 'guest' ? person.is_guest : !person.is_guest),
  );
  return visible.sort((a, b) => {
    switch (sort) {
      case 'name-desc':
        return collator.compare(b.name, a.name);
      case 'newest':
        return timeOf(b) - timeOf(a) || b.id - a.id;
      case 'oldest':
        return timeOf(a) - timeOf(b) || a.id - b.id;
      default:
        return collator.compare(a.name, b.name);
    }
  });
}

export function isProfileFilter(value: string): value is ProfileFilter {
  return FILTER_OPTIONS.some((option) => option.value === value);
}

export function isSortOrder(value: string): value is SortOrder {
  return SORT_OPTIONS.some((option) => option.value === value);
}

/** Same key as the classic page's grid/list switch (view_switch.js), so the choice carries over. */
export const VIEW_STORAGE_KEY = 'ai_person_people_view';

export function readView(): DirectoryView {
  try {
    return window.localStorage.getItem(VIEW_STORAGE_KEY) === 'list' ? 'list' : 'grid';
  } catch {
    return 'grid';
  }
}

export function writeView(view: DirectoryView): void {
  try {
    window.localStorage.setItem(VIEW_STORAGE_KEY, view);
  } catch {
    /* storage blocked: the choice lasts for this visit only */
  }
}
