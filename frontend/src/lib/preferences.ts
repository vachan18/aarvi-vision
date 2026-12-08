/**
 * Display preferences shared with the classic pages (app/static/js/theme.js and
 * settings.js). Keys, values and the data-* attributes they set must stay
 * identical so a choice made in either interface applies to both.
 */

export type ThemePreference = 'dark' | 'light' | 'system';
export type TextSize = 'default' | 'large' | 'larger';
export type Contrast = 'standard' | 'high';
export type MotionPreference = 'system' | 'reduce';
/** Signature colour strength (React only): calm keeps person colours to soft tints. */
export type ColorIntensity = 'vivid' | 'calm';

export interface Preferences {
  theme: ThemePreference;
  textSize: TextSize;
  contrast: Contrast;
  motion: MotionPreference;
  colorIntensity: ColorIntensity;
  sidebarCollapsed: boolean;
}

export const STORAGE_KEYS = {
  theme: 'theme-preference',
  textSize: 'ai_person_text_size',
  contrast: 'ai_person_contrast',
  motion: 'ai_person_motion',
  colorIntensity: 'aarvi_color_intensity',
  sidebarCollapsed: 'ai_person_sidebar_collapsed',
} as const satisfies Record<keyof Preferences, string>;

/** Day is the Signature default (#190); a saved choice, from either interface, still wins. */
export const DEFAULT_PREFERENCES: Preferences = {
  theme: 'light',
  textSize: 'default',
  contrast: 'standard',
  motion: 'system',
  colorIntensity: 'vivid',
  sidebarCollapsed: false,
};

function oneOf<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
}

/** localStorage can throw (private mode, blocked site data): never let that break the app. */
export function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeStorage(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* storage blocked: the preference applies for this page only */
  }
}

export function loadPreferences(): Preferences {
  return {
    theme: oneOf(readStorage(STORAGE_KEYS.theme), ['dark', 'light', 'system'], DEFAULT_PREFERENCES.theme),
    textSize: oneOf(
      readStorage(STORAGE_KEYS.textSize),
      ['default', 'large', 'larger'],
      DEFAULT_PREFERENCES.textSize,
    ),
    contrast: oneOf(readStorage(STORAGE_KEYS.contrast), ['standard', 'high'], DEFAULT_PREFERENCES.contrast),
    motion: oneOf(readStorage(STORAGE_KEYS.motion), ['system', 'reduce'], DEFAULT_PREFERENCES.motion),
    colorIntensity: oneOf(
      readStorage(STORAGE_KEYS.colorIntensity),
      ['vivid', 'calm'],
      DEFAULT_PREFERENCES.colorIntensity,
    ),
    sidebarCollapsed: readStorage(STORAGE_KEYS.sidebarCollapsed) === 'true',
  };
}

export function savePreference<K extends keyof Preferences>(key: K, value: Preferences[K]): void {
  writeStorage(STORAGE_KEYS[key], String(value));
}

export function resolveTheme(theme: ThemePreference, systemPrefersLight: boolean): 'dark' | 'light' {
  if (theme === 'system') return systemPrefersLight ? 'light' : 'dark';
  return theme;
}

/** Mirror theme.js: an attribute is removed when the value is the default. */
export function applyPreferences(
  prefs: Preferences,
  systemPrefersLight: boolean,
  root: HTMLElement = document.documentElement,
): void {
  root.setAttribute('data-theme', resolveTheme(prefs.theme, systemPrefersLight));
  const set = (attr: string, value: string, skip: string) => {
    if (value === skip) root.removeAttribute(attr);
    else root.setAttribute(attr, value);
  };
  set('data-text-size', prefs.textSize, 'default');
  set('data-contrast', prefs.contrast, 'standard');
  set('data-motion', prefs.motion, 'system');
  set('data-intensity', prefs.colorIntensity, 'vivid');
  if (prefs.sidebarCollapsed) root.setAttribute('data-sidebar', 'collapsed');
  else root.removeAttribute('data-sidebar');
}
