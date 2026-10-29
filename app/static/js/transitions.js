/**
 * Page Transitions & Navigation Progress Bar Module ([B1] Issue #14)
 * Provides smooth page exit/enter animations, a top viewport progress bar,
 * native View Transitions API integration, and full prefers-reduced-motion support.
 * Strict Content Security Policy (CSP) compliant. Zero inline dependencies.
 */
(function () {
  'use strict';

  var PROGRESS_ID = 'page-progress';
  var progressBarElem = null;
  var progressContainer = null;
  var progressTimer = null;
  var currentPercent = 0;
  var isNavigating = false;

  /**
   * Check if the user has requested reduced motion.
   * @returns {boolean}
   */
  function prefersReducedMotion() {
    return !!(
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    );
  }

  /**
   * Locate and cache progress bar DOM elements.
   */
  function ensureProgressBar() {
    if (!progressContainer) {
      progressContainer = document.getElementById(PROGRESS_ID);
    }
    if (progressContainer && !progressBarElem) {
      progressBarElem = progressContainer.querySelector('.page-progress__bar');
    }
    return !!(progressContainer && progressBarElem);
  }

  /**
   * Set progress bar width percentage.
   * @param {number} percent
   */
  function setProgress(percent) {
    if (!ensureProgressBar()) return;
    currentPercent = Math.min(100, Math.max(0, percent));
    progressBarElem.style.width = currentPercent + '%';
  }

  /**
   * Start or simulate progress bar increment.
   */
  function startProgress() {
    if (prefersReducedMotion()) return;
    if (!ensureProgressBar()) return;

    if (progressTimer) {
      clearInterval(progressTimer);
      progressTimer = null;
    }

    progressContainer.classList.remove('is-hidden', 'is-finishing');
    progressContainer.classList.add('is-active');
    setProgress(15);

    // Incrementally step progress while waiting for navigation
    progressTimer = setInterval(function () {
      if (currentPercent < 75) {
        setProgress(currentPercent + Math.random() * 12 + 6);
      } else if (currentPercent < 90) {
        setProgress(currentPercent + Math.random() * 3 + 1);
      }
    }, 180);
  }

  /**
   * Complete progress bar to 100% and fade out.
   */
  function finishProgress() {
    if (!ensureProgressBar()) return;

    if (progressTimer) {
      clearInterval(progressTimer);
      progressTimer = null;
    }

    progressContainer.classList.add('is-finishing');
    setProgress(100);

    setTimeout(function () {
      if (progressContainer) {
        progressContainer.classList.remove('is-active');
        progressContainer.classList.add('is-hidden');
      }
      setTimeout(function () {
        if (progressContainer) {
          progressContainer.classList.remove('is-finishing', 'is-hidden');
          setProgress(0);
        }
      }, 300);
    }, 200);
  }

  /**
   * Reset progress bar and remove transitioning classes (e.g. on bfcache pageshow).
   */
  function resetTransitions() {
    isNavigating = false;
    if (progressTimer) {
      clearInterval(progressTimer);
      progressTimer = null;
    }

    if (document.body) {
      document.body.classList.remove('page-transitioning-out');
    }

    var mainElem = document.getElementById('main');
    if (mainElem) {
      mainElem.classList.remove('is-exiting');
    }

    if (ensureProgressBar()) {
      progressContainer.classList.remove('is-active', 'is-finishing', 'is-hidden');
      setProgress(0);
    }
  }

  /**
   * Determine if a hyperlink should be handled with a smooth transition.
   * @param {HTMLAnchorElement} anchor
   * @param {MouseEvent} event
   * @returns {boolean}
   */
  function shouldTransitionLink(anchor, event) {
    if (!anchor || !anchor.getAttribute) return false;

    // Must be a left click with no keyboard modifier keys
    if (event.button !== 0 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
      return false;
    }

    // Must not have target (other than _self) or download attributes
    var target = anchor.getAttribute('target');
    if (target && target !== '_self') return false;
    if (anchor.hasAttribute('download')) return false;

    // Skip links opting out of transition
    if (anchor.hasAttribute('data-no-transition')) return false;

    var rawHref = anchor.getAttribute('href');
    if (!rawHref) return false;

    // Ignore hash-only, mailto, tel, javascript links
    var trimmed = rawHref.trim();
    if (
      trimmed.indexOf('#') === 0 ||
      trimmed.indexOf('javascript:') === 0 ||
      trimmed.indexOf('mailto:') === 0 ||
      trimmed.indexOf('tel:') === 0
    ) {
      return false;
    }

    // Must be same origin
    if (anchor.origin && anchor.origin !== window.location.origin) {
      return false;
    }

    // Skip if navigating to the exact same URL + hash
    if (
      anchor.pathname === window.location.pathname &&
      anchor.search === window.location.search &&
      anchor.hash === window.location.hash
    ) {
      return false;
    }

    return true;
  }

  /**
   * Intercept clicks on internal links to provide smooth exit transition and progress bar.
   * @param {MouseEvent} event
   */
  function handleLinkClick(event) {
    if (isNavigating) return;
    if (event.defaultPrevented) return;

    var target = event.target;
    var anchor = target && target.closest ? target.closest('a[href]') : null;
    if (!anchor) return;

    if (!shouldTransitionLink(anchor, event)) {
      return;
    }

    var destination = anchor.href;

    // If user prefers reduced motion, navigate immediately without animation delays
    if (prefersReducedMotion()) {
      return;
    }

    // Modern View Transitions API for cross-document is handled declaratively in CSS
    // when supported. For standard navigation or older engines, trigger exit animation:
    event.preventDefault();
    isNavigating = true;

    startProgress();

    var mainElem = document.getElementById('main');
    if (mainElem) {
      mainElem.classList.add('is-exiting');
    }
    if (document.body) {
      document.body.classList.add('page-transitioning-out');
    }

    var navigated = false;
    var navigate = function () {
      if (navigated) return;
      navigated = true;
      window.location.href = destination;
    };

    // Smooth exit duration matching CSS exit animation (160ms)
    setTimeout(navigate, 160);

    // Fallback safety timeout in case execution stalls
    setTimeout(navigate, 500);
  }

  /**
   * Initialise transition listeners once DOM is ready.
   */
  function initTransitions() {
    ensureProgressBar();

    // Subtle initial completion flourish on page load
    finishProgress();

    document.addEventListener('click', handleLinkClick, false);

    // Restore state if navigated via back/forward cache (bfcache)
    window.addEventListener('pageshow', function (event) {
      if (event.persisted) {
        resetTransitions();
      }
    });

    // Reset when tab is hidden or page is unfreezing
    window.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible' && isNavigating) {
        // If we returned without reload
        resetTransitions();
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initTransitions);
  } else {
    initTransitions();
  }

  // Expose global controller for programmatic control or automated testing
  window.__transitions = {
    start: startProgress,
    finish: finishProgress,
    reset: resetTransitions,
    isReducedMotion: prefersReducedMotion,
    shouldTransition: shouldTransitionLink
  };
})();
