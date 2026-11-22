/**
 * navigation.js - AARVI application shell navigation.
 *
 * Desktop (>= 1024px): the sidebar is a persistent rail that collapses to
 * icons; the choice is stored in localStorage (ai_person_sidebar_collapsed)
 * and applied before first paint by theme.js.
 * Below 1024px: the same sidebar is an off-canvas drawer opened from the
 * topbar menu button, with Escape to close, focus containment, scroll lock
 * and focus restore.
 * Strict CSP compliant.
 */
(function () {
  'use strict';

  var COLLAPSE_KEY = 'ai_person_sidebar_collapsed';
  var DESKTOP = window.matchMedia ? window.matchMedia('(min-width: 1024px)') : null;

  function isDesktop() { return DESKTOP ? DESKTOP.matches : window.innerWidth >= 1024; }

  function initNavigation() {
    var root = document.documentElement;
    var sidebar = document.getElementById('app-sidebar');
    var toggleBtn = document.getElementById('nav-toggle');
    var collapseBtn = document.getElementById('sidebar-collapse-btn');
    var closeBtn = document.getElementById('close-nav-drawer-btn');
    var backdrop = document.getElementById('nav-backdrop');
    if (!sidebar) return;

    // ---- Desktop collapse ---------------------------------------------------
    function syncCollapseButton() {
      if (!collapseBtn) return;
      var collapsed = root.getAttribute('data-sidebar') === 'collapsed';
      var label = collapsed ? 'Expand sidebar' : 'Collapse sidebar';
      collapseBtn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      collapseBtn.setAttribute('aria-label', label);
      collapseBtn.setAttribute('title', label);
    }

    function setCollapsed(collapsed) {
      if (collapsed) root.setAttribute('data-sidebar', 'collapsed');
      else root.removeAttribute('data-sidebar');
      try { localStorage.setItem(COLLAPSE_KEY, collapsed ? 'true' : 'false'); } catch (e) { /* storage blocked */ }
      syncCollapseButton();
    }

    if (collapseBtn) {
      collapseBtn.addEventListener('click', function () {
        setCollapsed(root.getAttribute('data-sidebar') !== 'collapsed');
      });
    }
    syncCollapseButton();

    // ---- Mobile / tablet drawer ----------------------------------------------
    var focusable = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex="0"]';

    function isOpen() { return sidebar.classList.contains('is-open'); }

    function openDrawer() {
      sidebar.classList.add('is-open');
      if (toggleBtn) toggleBtn.setAttribute('aria-expanded', 'true');
      if (backdrop) { backdrop.classList.add('is-visible'); backdrop.removeAttribute('aria-hidden'); }
      document.body.classList.add('nav-drawer-open');
      var first = sidebar.querySelector('.nav-link.is-active') || sidebar.querySelector(focusable);
      if (first) first.focus();
    }

    function closeDrawer(restoreFocus) {
      if (!isOpen()) return;
      sidebar.classList.remove('is-open');
      if (toggleBtn) toggleBtn.setAttribute('aria-expanded', 'false');
      if (backdrop) { backdrop.classList.remove('is-visible'); backdrop.setAttribute('aria-hidden', 'true'); }
      document.body.classList.remove('nav-drawer-open');
      if (restoreFocus !== false && toggleBtn) toggleBtn.focus();
    }

    // Kept for onboarding.js / shortcuts.js, which close the drawer before opening dialogs.
    window.closeMobileNavDrawer = closeDrawer;

    if (toggleBtn) {
      toggleBtn.addEventListener('click', function (e) {
        e.preventDefault();
        if (isOpen()) closeDrawer(); else openDrawer();
      });
    }
    if (closeBtn) closeBtn.addEventListener('click', function () { closeDrawer(); });
    if (backdrop) backdrop.addEventListener('click', function () { closeDrawer(); });

    document.addEventListener('keydown', function (e) {
      if (!isOpen() || isDesktop()) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        closeDrawer();
        return;
      }
      if (e.key === 'Tab') {
        var items = sidebar.querySelectorAll(focusable);
        if (!items.length) return;
        var firstEl = items[0], lastEl = items[items.length - 1];
        // Focus can start outside the drawer (e.g. still on the menu button);
        // pull it in instead of letting Tab reach the page behind the backdrop.
        if (!sidebar.contains(document.activeElement)) { e.preventDefault(); (e.shiftKey ? lastEl : firstEl).focus(); }
        else if (e.shiftKey && document.activeElement === firstEl) { e.preventDefault(); lastEl.focus(); }
        else if (!e.shiftKey && document.activeElement === lastEl) { e.preventDefault(); firstEl.focus(); }
      }
    });

    var links = sidebar.querySelectorAll('.nav-link');
    for (var i = 0; i < links.length; i++) {
      links[i].addEventListener('click', function () { if (!isDesktop()) closeDrawer(false); });
    }

    function onBreakpoint() { if (isDesktop()) closeDrawer(false); }
    if (DESKTOP && DESKTOP.addEventListener) DESKTOP.addEventListener('change', onBreakpoint);
    else window.addEventListener('resize', onBreakpoint);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initNavigation);
  } else {
    initNavigation();
  }
})();
