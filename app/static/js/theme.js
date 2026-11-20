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
   * Determine preferred theme.
   * Checks localStorage first, then the system preference, defaulting to light.
   * @returns {'light' | 'dark'}
   */
  function getPreferredTheme() {
    try {
      var saved = localStorage.getItem(THEME_KEY);
      if (saved === 'light' || saved === 'dark') {
        return saved;
      }
    } catch (e) {
      // localStorage may be restricted or unavailable
    }

    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
      return 'light';
    }
    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
      return 'light';
    }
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
      themeColor.setAttribute('content', validTheme === 'light' ? '#FAFAFA' : '#17151C');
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
      btn.setAttribute('aria-label', label);
      btn.setAttribute('title', label);
      btn.setAttribute('aria-pressed', theme === 'light' ? 'true' : 'false');
    }
  }

  // 1. Apply theme immediately upon execution
  var initialTheme = getPreferredTheme();
  applyTheme(initialTheme, false);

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
    var handleSchemeChange = function (event) {
      try {
        if (!localStorage.getItem(THEME_KEY)) {
          applyTheme(event.matches ? 'light' : 'dark', false);
        }
      } catch (e) {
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
    if (e.key === THEME_KEY && (e.newValue === 'light' || e.newValue === 'dark')) {
      applyTheme(e.newValue, false);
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
    toggle: function () {
      var current = document.documentElement.getAttribute('data-theme') || 'light';
      applyTheme(current === 'dark' ? 'light' : 'dark', true);
    }
  };
})();
