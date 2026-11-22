/**
 * Theme Management Module
 * Provides Dark/Light theme switching, localStorage persistence,
 * system preference detection (prefers-color-scheme), and cross-tab sync.
 * Strict Content Security Policy (CSP) compliant. Zero inline dependencies.
 */
(function () {
  'use strict';

  var THEME_KEY = 'theme-preference';

  /**
   * Read the saved theme preference ('light', 'dark' or 'system').
   * getPreferredTheme() is dark-first: with no saved choice it is defaulting to dark.
   * @returns {'light' | 'dark' | 'system' | null}
   */
  function getSavedPreference() {
    try {
      var saved = localStorage.getItem(THEME_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'system') return saved;
    } catch (e) {
      // localStorage may be restricted or unavailable
    }
    return null;
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  }

  // AARVI is dark-first: dark unless the user chose light or "match system".
  function getPreferredTheme() {
    var saved = getSavedPreference();
    if (saved === 'light' || saved === 'dark') return saved;
    if (saved === 'system') return systemTheme();
    return 'dark';
  }

  /**
   * Apply theme to the document root and update toggle button if present.
   * @param {'light' | 'dark'} theme
   * @param {boolean} [persist=false]
   */
  function applyTheme(theme, persist) {
    var validTheme = (theme === 'light') ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', validTheme);

    var themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) {
      themeColor.setAttribute('content', validTheme === 'light' ? '#F4F7FA' : '#080F1C');
    }

    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, validTheme);
      } catch (e) {
        // Ignore storage errors
      }
    }

    updateToggleControls(validTheme);

    try {
      window.dispatchEvent(new CustomEvent('themechange', { detail: { theme: validTheme } }));
    } catch (e) {
      // CustomEvent fallback
    }
  }

  /**
   * Update all theme toggle buttons on the page with accurate ARIA labels and states.
   * @param {'light' | 'dark'} theme
   */
  function updateToggleControls(theme) {
    var toggles = document.querySelectorAll('#theme-toggle, .theme-toggle');
    for (var i = 0; i < toggles.length; i++) {
      var btn = toggles[i];
      var nextTheme = (theme === 'dark') ? 'light' : 'dark';
      var label = 'Switch to ' + nextTheme + ' theme';
      // The label names the action, so the button must not also expose a pressed
      // state ("Switch to light theme, not pressed" contradicts itself).
      btn.setAttribute('aria-label', label);
      btn.setAttribute('title', label);
      btn.removeAttribute('aria-pressed');
    }
  }

  // 1. Apply theme immediately upon execution
  var initialTheme = getPreferredTheme();
  applyTheme(initialTheme, false);

  // 1b. Accessibility and shell preferences, applied before first paint.
  //     Set on /accessibility (settings.js); stored in this browser only.
  var PREFS = {
    ai_person_text_size: { attr: 'data-text-size', values: ['default', 'large', 'larger'], skip: 'default' },
    ai_person_contrast: { attr: 'data-contrast', values: ['standard', 'high'], skip: 'standard' },
    ai_person_motion: { attr: 'data-motion', values: ['system', 'reduce'], skip: 'system' }
  };

  function applyPref(key, value) {
    var spec = PREFS[key];
    if (!spec) return;
    if (spec.values.indexOf(value) === -1 || value === spec.skip) {
      document.documentElement.removeAttribute(spec.attr);
    } else {
      document.documentElement.setAttribute(spec.attr, value);
    }
  }

  function readPref(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }

  Object.keys(PREFS).forEach(function (key) { applyPref(key, readPref(key)); });

  if (readPref('ai_person_sidebar_collapsed') === 'true') {
    document.documentElement.setAttribute('data-sidebar', 'collapsed');
  }

  window.__a11yPrefs = {
    get: function (key) { return readPref(key) || (PREFS[key] && PREFS[key].skip) || null; },
    set: function (key, value) {
      if (!PREFS[key]) return;
      try { localStorage.setItem(key, value); } catch (e) { /* storage blocked */ }
      applyPref(key, value);
    },
    // True when the user asked for reduced motion here or in the OS.
    reducedMotion: function () {
      return document.documentElement.getAttribute('data-motion') === 'reduce' ||
        !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    }
  };

  /**
   * Initialize interactive toggle button listeners once DOM is ready.
   */
  function initThemeControls() {
    updateToggleControls(document.documentElement.getAttribute('data-theme') || initialTheme);

    document.addEventListener('click', function (event) {
      var target = event.target;
      var toggleBtn = target && target.closest ? target.closest('#theme-toggle, .theme-toggle') : null;
      if (!toggleBtn) return;

      event.preventDefault();
      var currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
      var nextTheme = (currentTheme === 'dark') ? 'light' : 'dark';
      applyTheme(nextTheme, true);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initThemeControls);
  } else {
    initThemeControls();
  }

  // 2. React to OS preference changes when the user has not selected a theme
  if (window.matchMedia) {
    var mediaQuery = window.matchMedia('(prefers-color-scheme: light)');
    // Only follows the OS when the user picked "Match system".
    var handleSchemeChange = function (event) {
      if (getSavedPreference() === 'system') {
        applyTheme(event.matches ? 'light' : 'dark', false);
      }
    };

    if (mediaQuery.addEventListener) {
      mediaQuery.addEventListener('change', handleSchemeChange);
    } else if (mediaQuery.addListener) {
      mediaQuery.addListener(handleSchemeChange);
    }
  }

  // 3. React to cross-tab storage changes
  window.addEventListener('storage', function (e) {
    if (e.key === THEME_KEY) {
      applyTheme(getPreferredTheme(), false);
    } else if (e.key && PREFS[e.key]) {
      applyPref(e.key, e.newValue);
    }
  });

  // Global helper on window for programmatic control or testing
  window.__theme = {
    get: function () {
      return document.documentElement.getAttribute('data-theme') || 'light';
    },
    set: function (theme, persist) {
      applyTheme(theme, persist !== false);
    },
    // 'light' | 'dark' | 'system' — used by the Voice & Accessibility page.
    setPreference: function (pref) {
      if (pref === 'system') {
        try { localStorage.setItem(THEME_KEY, 'system'); } catch (e) { /* ignore */ }
        applyTheme(systemTheme(), false);
      } else {
        applyTheme(pref, true);
      }
    },
    getPreference: function () { return getSavedPreference() || 'dark'; },
    toggle: function () {
      var current = document.documentElement.getAttribute('data-theme') || 'light';
      applyTheme(current === 'dark' ? 'light' : 'dark', true);
    }
  };
})();
