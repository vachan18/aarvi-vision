import { describe, expect, it } from 'vitest';

import {
  applyPreferences,
  DEFAULT_PREFERENCES,
  loadPreferences,
  resolveTheme,
  savePreference,
} from './preferences';

describe('preferences shared with the classic pages', () => {
  it('defaults to Day (light) when nothing is stored', () => {
    expect(loadPreferences()).toEqual(DEFAULT_PREFERENCES);
  });

  it('reads the exact localStorage keys used by theme.js and settings.js', () => {
    localStorage.setItem('theme-preference', 'light');
    localStorage.setItem('ai_person_text_size', 'larger');
    localStorage.setItem('ai_person_contrast', 'high');
    localStorage.setItem('ai_person_motion', 'reduce');
    localStorage.setItem('ai_person_sidebar_collapsed', 'true');
    expect(loadPreferences()).toEqual({
      theme: 'light',
      textSize: 'larger',
      contrast: 'high',
      motion: 'reduce',
      colorIntensity: 'vivid',
      sidebarCollapsed: true,
    });
  });

  it('reads the React-only colour intensity and ignores unknown values', () => {
    localStorage.setItem('aarvi_color_intensity', 'calm');
    expect(loadPreferences().colorIntensity).toBe('calm');
    localStorage.setItem('aarvi_color_intensity', 'neon');
    expect(loadPreferences().colorIntensity).toBe('vivid');
  });

  it('ignores invalid stored values instead of applying them', () => {
    localStorage.setItem('theme-preference', 'purple');
    localStorage.setItem('ai_person_text_size', '300%');
    expect(loadPreferences().theme).toBe('light');
    expect(loadPreferences().textSize).toBe('default');
  });

  it('writes values the classic pages understand', () => {
    savePreference('theme', 'system');
    savePreference('sidebarCollapsed', true);
    expect(localStorage.getItem('theme-preference')).toBe('system');
    expect(localStorage.getItem('ai_person_sidebar_collapsed')).toBe('true');
  });

  it('resolves "system" from the OS colour scheme', () => {
    expect(resolveTheme('system', true)).toBe('light');
    expect(resolveTheme('system', false)).toBe('dark');
    expect(resolveTheme('dark', true)).toBe('dark');
  });

  it('sets data attributes like theme.js and removes them for default values', () => {
    const root = document.documentElement;
    applyPreferences(
      {
        theme: 'light',
        textSize: 'large',
        contrast: 'high',
        motion: 'reduce',
        colorIntensity: 'calm',
        sidebarCollapsed: true,
      },
      false,
    );
    expect(root.dataset.theme).toBe('light');
    expect(root.dataset.textSize).toBe('large');
    expect(root.dataset.contrast).toBe('high');
    expect(root.dataset.motion).toBe('reduce');
    expect(root.dataset.intensity).toBe('calm');
    expect(root.dataset.sidebar).toBe('collapsed');

    applyPreferences(DEFAULT_PREFERENCES, false);
    expect(root.dataset.theme).toBe('light');
    expect(root.hasAttribute('data-intensity')).toBe(false);
    expect(root.hasAttribute('data-text-size')).toBe(false);
    expect(root.hasAttribute('data-contrast')).toBe(false);
    expect(root.hasAttribute('data-motion')).toBe(false);
    expect(root.hasAttribute('data-sidebar')).toBe(false);
  });
});
