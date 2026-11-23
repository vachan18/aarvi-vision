/** Dates from SQLite ("2026-11-22 10:00:00") or ISO strings, shown in the user's locale. */
export function formatDate(value: string | null | undefined, withTime = false): string {
  if (!value) return 'Unknown date';
  const date = new Date(value.includes('T') ? value : value.replace(' ', 'T'));
  if (Number.isNaN(date.getTime())) return value.slice(0, withTime ? 16 : 10);
  return withTime
    ? date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
    : date.toLocaleDateString(undefined, { dateStyle: 'medium' });
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}
