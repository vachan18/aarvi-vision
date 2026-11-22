import { useSyncExternalStore } from 'react';

/** Subscribe to a CSS media query. Returns false where matchMedia is unavailable. */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      if (typeof window === 'undefined' || !('matchMedia' in window)) return () => undefined;
      const mql = window.matchMedia(query);
      mql.addEventListener('change', onChange);
      return () => {
        mql.removeEventListener('change', onChange);
      };
    },
    () =>
      typeof window !== 'undefined' && 'matchMedia' in window ? window.matchMedia(query).matches : false,
    () => false,
  );
}

export const DESKTOP_QUERY = '(min-width: 1024px)';
