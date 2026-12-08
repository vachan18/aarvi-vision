/** Stored timestamps are UTC ISO ("2026-12-08T15:22:03+00:00") or SQLite ("2026-12-08 15:22:03"). */
export function parseTimestamp(value: string | null | undefined): Date | null {
  if (!value) return null;
  const normalised = value.includes('T') ? value : `${value.replace(' ', 'T')}Z`;
  const date = new Date(normalised);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "4:30 pm" in the user's locale. */
export function formatTime(value: string | Date | null | undefined): string {
  const date = value instanceof Date ? value : parseTimestamp(value);
  if (!date) return '';
  return date.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
}

function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

/** "Today, 4:30 pm", "Yesterday, 9:15 am", "Monday, 10:02 am" or "3 Dec, 5:47 pm". */
export function formatWhen(value: string | null | undefined, now = new Date()): string {
  const date = parseTimestamp(value);
  if (!date) return 'Not seen yet';
  const time = formatTime(date);
  if (sameDay(date, now)) return `Today, ${time}`;
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (sameDay(date, yesterday)) return `Yesterday, ${time}`;
  const weekAgo = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6);
  if (date >= weekAgo) return `${date.toLocaleDateString(undefined, { weekday: 'long' })}, ${time}`;
  return `${date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}, ${time}`;
}

/** "Monday 8 December". */
export function formatLongDate(date: Date): string {
  return date.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
}

/** "8 Dec". */
export function formatShortDate(value: string | Date | null | undefined): string {
  const date = value instanceof Date ? value : parseTimestamp(value);
  if (!date) return '';
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

export function greeting(date: Date): string {
  const hour = date.getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

/** Hours since midnight, local time, as a decimal (13.5 is 1:30 pm). */
export function hourOfDay(date: Date): number {
  return date.getHours() + date.getMinutes() / 60;
}
