/**
 * Mobile Navigation Drawer & Hamburger Toggle Module ([A8] Issue #10)
 * Provides animated mobile hamburger menu, slide-out drawer, overlay backdrop,
 * keyboard accessibility (ESC to close, focus trapping), and background scroll lock.
 * Strict CSP compliant.
 */
(function () {
  'use strict';

  function initNavigation() {
    var toggleBtn = document.getElementById('nav-toggle');
    var drawer = document.getElementById('mobile-nav-drawer');
    var backdrop = document.getElementById('nav-backdrop');
    var closeBtn = document.getElementById('close-nav-drawer-btn');

    if (!toggleBtn || !drawer || !backdrop) {
      return;
    }

    var focusableSelectors = 'a[href], button:not([disabled]), input:not([disabled]), [tabindex="0"]';

    function isDrawerOpen() {
      return toggleBtn.getAttribute('aria-expanded') === 'true';
    }

    function openDrawer() {
      toggleBtn.setAttribute('aria-expanded', 'true');
      toggleBtn.classList.add('is-active');
      drawer.removeAttribute('hidden');
      drawer.classList.add('is-open');
      backdrop.classList.add('is-visible');
      backdrop.removeAttribute('aria-hidden');
      document.body.classList.add('nav-drawer-open');

      // Focus first interactive element in drawer
      var focusable = drawer.querySelectorAll(focusableSelectors);
      if (focusable.length > 0) {
        focusable[0].focus();
      }
    }

    function closeDrawer(restoreFocus) {
      toggleBtn.setAttribute('aria-expanded', 'false');
      toggleBtn.classList.remove('is-active');
      drawer.classList.remove('is-open');
      drawer.setAttribute('hidden', '');
      backdrop.classList.remove('is-visible');
      backdrop.setAttribute('aria-hidden', 'true');
      document.body.classList.remove('nav-drawer-open');

      if (restoreFocus !== false) {
        toggleBtn.focus();
      }
    }

    window.closeMobileNavDrawer = closeDrawer;

    toggleBtn.addEventListener('click', function (e) {
      e.preventDefault();
      if (isDrawerOpen()) {
        closeDrawer();
      } else {
        openDrawer();
      }
    });

    if (closeBtn) {
      closeBtn.addEventListener('click', function (e) {
        e.preventDefault();
        closeDrawer();
      });
    }

    backdrop.addEventListener('click', function () {
      closeDrawer();
    });

    // Keyboard support: ESC to close and Focus Trapping
    document.addEventListener('keydown', function (e) {
      if (!isDrawerOpen()) return;

      if (e.key === 'Escape' || e.keyCode === 27) {
        e.preventDefault();
        closeDrawer();
        return;
      }

      if (e.key === 'Tab' || e.keyCode === 9) {
        var focusables = drawer.querySelectorAll(focusableSelectors);
        if (focusables.length === 0) return;

        var firstEl = focusables[0];
        var lastEl = focusables[focusables.length - 1];

        if (e.shiftKey) {
          if (document.activeElement === firstEl) {
            e.preventDefault();
            lastEl.focus();
          }
        } else {
          if (document.activeElement === lastEl) {
            e.preventDefault();
            firstEl.focus();
          }
        }
      }
    });

    // Close on navigation link click
    var drawerLinks = drawer.querySelectorAll('.nav-drawer__link');
    for (var i = 0; i < drawerLinks.length; i++) {
      drawerLinks[i].addEventListener('click', function () {
        closeDrawer(false);
      });
    }

    // Auto close on viewport resize to desktop
    window.addEventListener('resize', function () {
      if (window.innerWidth >= 768 && isDrawerOpen()) {
        closeDrawer(false);
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initNavigation);
  } else {
    initNavigation();
  }
})();

