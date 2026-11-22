import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { useMediaQuery } from '@/hooks/useMediaQuery';
import {
  applyPreferences,
  loadPreferences,
  resolveTheme,
  savePreference,
  STORAGE_KEYS,
  type Preferences,
} from '@/lib/preferences';

interface PreferencesContextValue {
  preferences: Preferences;
  /** The theme actually shown ("system" resolved). */
  resolvedTheme: 'dark' | 'light';
  /** True when the user asked for reduced motion here or in the OS. */
  reducedMotion: boolean;
  setPreference: <K extends keyof Preferences>(key: K, value: Preferences[K]) => void;
}

const PreferencesContext = createContext<PreferencesContextValue | null>(null);

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [preferences, setPreferences] = useState<Preferences>(loadPreferences);
  const systemPrefersLight = useMediaQuery('(prefers-color-scheme: light)');
  const systemReducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)');

  useEffect(() => {
    applyPreferences(preferences, systemPrefersLight);
  }, [preferences, systemPrefersLight]);

  // A change in another tab, including a classic AARVI page, applies here too.
  useEffect(() => {
    const keys = new Set<string>(Object.values(STORAGE_KEYS));
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || keys.has(event.key)) setPreferences(loadPreferences());
    };
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('storage', onStorage);
    };
  }, []);

  const setPreference = useCallback(<K extends keyof Preferences>(key: K, value: Preferences[K]) => {
    savePreference(key, value);
    setPreferences((current) => ({ ...current, [key]: value }));
  }, []);

  const value = useMemo<PreferencesContextValue>(
    () => ({
      preferences,
      resolvedTheme: resolveTheme(preferences.theme, systemPrefersLight),
      reducedMotion: preferences.motion === 'reduce' || systemReducedMotion,
      setPreference,
    }),
    [preferences, systemPrefersLight, systemReducedMotion, setPreference],
  );

  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): PreferencesContextValue {
  const context = useContext(PreferencesContext);
  if (!context) throw new Error('usePreferences must be used inside <PreferencesProvider>');
  return context;
}
