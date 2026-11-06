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

  // ==========================================================================
  // [B6] Button Press Ripple & Tactile Feedback Handler (#19)
  // ==========================================================================
  function initButtonRipples() {
    document.addEventListener('pointerdown', function (event) {
      if (prefersReducedMotion()) return;

      var target = event.target;
      var btn = target && target.closest ? target.closest('.btn, .theme-toggle, .nav-toggle, .modal-close-btn') : null;
      if (!btn) return;

      var rect = btn.getBoundingClientRect();
      var size = Math.max(rect.width, rect.height) * 2.2;
      var x = event.clientX - rect.left - size / 2;
      var y = event.clientY - rect.top - size / 2;

      var ripple = document.createElement('span');
      ripple.className = 'btn-ripple';
      ripple.style.width = Math.round(size) + 'px';
      ripple.style.height = Math.round(size) + 'px';
      ripple.style.left = Math.round(x) + 'px';
      ripple.style.top = Math.round(y) + 'px';

      btn.appendChild(ripple);

      var cleanup = function () {
        if (ripple.parentNode) {
          ripple.parentNode.removeChild(ripple);
        }
      };

      ripple.addEventListener('animationend', cleanup, false);
      setTimeout(cleanup, 700);
    }, { passive: true });
  }

  // ==========================================================================
  // [B7] Toast / Notification Slide-In System (#20)
  // ==========================================================================
  var TOAST_CONTAINER_ID = 'toast-container';

  function ensureToastContainer() {
    var container = document.getElementById(TOAST_CONTAINER_ID);
    if (!container) {
      container = document.createElement('div');
      container.id = TOAST_CONTAINER_ID;
      container.className = 'toast-container';
      container.setAttribute('aria-live', 'polite');
      container.setAttribute('aria-atomic', 'true');
      document.body.appendChild(container);
    }
    return container;
  }

  function showToast(type, title, message, durationMs) {
    var container = ensureToastContainer();
    var duration = typeof durationMs === 'number' && durationMs > 0 ? durationMs : 4500;
    var toastType = type || 'info';

    var toast = document.createElement('div');
    toast.className = 'toast toast--' + toastType;
    toast.setAttribute('role', 'alert');

    // Icon
    var iconSpan = document.createElement('span');
    iconSpan.className = 'toast__icon';
    iconSpan.setAttribute('aria-hidden', 'true');
    var iconMap = {
      success: '✓',
      error: '✕',
      warning: '⚠',
      info: 'ℹ'
    };
    iconSpan.textContent = iconMap[toastType] || 'ℹ';
    toast.appendChild(iconSpan);

    // Body
    var body = document.createElement('div');
    body.className = 'toast__body';

    if (title) {
      var titleElem = document.createElement('div');
      titleElem.className = 'toast__title';
      titleElem.textContent = title;
      body.appendChild(titleElem);
    }

    if (message) {
      var msgElem = document.createElement('div');
      msgElem.className = 'toast__message';
      msgElem.textContent = message;
      body.appendChild(msgElem);
    }
    toast.appendChild(body);

    // Close button
    var closeBtn = document.createElement('button');
    closeBtn.className = 'toast__close';
    closeBtn.setAttribute('type', 'button');
    closeBtn.setAttribute('aria-label', 'Dismiss notification');
    closeBtn.textContent = '×';
    toast.appendChild(closeBtn);

    // Progress bar
    var progressBar = document.createElement('div');
    progressBar.className = 'toast__progress';
    progressBar.style.animation = 'toastProgressShrink ' + duration + 'ms linear forwards';
    toast.appendChild(progressBar);

    var isDismissing = false;
    var autoTimer = null;

    var dismiss = function () {
      if (isDismissing) return;
      isDismissing = true;
      if (autoTimer) {
        clearTimeout(autoTimer);
        autoTimer = null;
      }
      toast.classList.add('toast--exiting');
      setTimeout(function () {
        if (toast.parentNode) {
          toast.parentNode.removeChild(toast);
        }
      }, 300);
    };

    closeBtn.addEventListener('click', dismiss, false);

    // Pause on hover
    if (!prefersReducedMotion()) {
      autoTimer = setTimeout(dismiss, duration);

      toast.addEventListener('mouseenter', function () {
        if (autoTimer) {
          clearTimeout(autoTimer);
          autoTimer = null;
        }
        progressBar.style.animationPlayState = 'paused';
      }, false);

      toast.addEventListener('mouseleave', function () {
        progressBar.style.animationPlayState = 'running';
        autoTimer = setTimeout(dismiss, 1800);
      }, false);
    } else {
      autoTimer = setTimeout(dismiss, duration);
    }

    container.appendChild(toast);
    return toast;
  }

  // ==========================================================================
  // [B8] Modal Open/Close Animated Transitions (#21)
  // ==========================================================================
  function openAnimatedModal(modalElement, focusTarget) {
    if (!modalElement) return;
    modalElement.classList.remove('modal--closing', 'modal-overlay--closing');
    modalElement.hidden = false;
    modalElement.classList.add('is-open');

    if (focusTarget && typeof focusTarget.focus === 'function') {
      focusTarget.focus();
    } else {
      var focusable = modalElement.querySelector('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])');
      if (focusable) focusable.focus();
    }
  }

  function closeAnimatedModal(modalElement, callback) {
    if (!modalElement) return;
    if (modalElement.classList.contains('modal-overlay--closing') || modalElement.hidden) return;

    if (prefersReducedMotion()) {
      modalElement.hidden = true;
      modalElement.classList.remove('is-open', 'modal--closing', 'modal-overlay--closing');
      if (typeof callback === 'function') callback();
      return;
    }

    modalElement.classList.add('modal-overlay--closing', 'modal--closing');
    setTimeout(function () {
      modalElement.hidden = true;
      modalElement.classList.remove('is-open', 'modal--closing', 'modal-overlay--closing');
      if (typeof callback === 'function') callback();
    }, 220);
  }

  // ==========================================================================
  // [B11] Scroll-Triggered Section Entrance Effects (#24)
  // ==========================================================================
  function animateCounter(counter) {
    if (!counter) return;
    var rawTarget = counter.getAttribute('data-counter-target');
    if (!rawTarget) return;

    var targetNum = parseFloat(rawTarget);
    if (isNaN(targetNum)) return;

    var duration = 800;
    var startTime = null;
    var isFloat = rawTarget.indexOf('.') !== -1;
    var suffix = counter.getAttribute('data-counter-suffix') || '';

    function step(timestamp) {
      if (!startTime) startTime = timestamp;
      var progress = Math.min((timestamp - startTime) / duration, 1);
      var current = progress * targetNum;
      counter.textContent = (isFloat ? current.toFixed(1) : Math.round(current)) + suffix;
      if (progress < 1) {
        requestAnimationFrame(step);
      } else {
        counter.textContent = rawTarget + suffix;
      }
    }
    requestAnimationFrame(step);
  }

  function initScrollReveals() {
    var revealElements = document.querySelectorAll('.reveal-on-scroll');
    if (revealElements.length === 0) return;

    if (prefersReducedMotion() || typeof window.IntersectionObserver === 'undefined') {
      for (var i = 0; i < revealElements.length; i++) {
        revealElements[i].classList.add('is-revealed');
      }
      return;
    }

    var observer = new IntersectionObserver(function (entries) {
      for (var i = 0; i < entries.length; i++) {
        var entry = entries[i];
        if (entry.isIntersecting) {
          entry.target.classList.add('is-revealed');
          var counters = entry.target.querySelectorAll('[data-counter-target]');
          for (var c = 0; c < counters.length; c++) {
            animateCounter(counters[c]);
          }
          if (entry.target.hasAttribute('data-counter-target')) {
            animateCounter(entry.target);
          }
          observer.unobserve(entry.target);
        }
      }
    }, { threshold: 0.1, rootMargin: '0px 0px -30px 0px' });

    for (var j = 0; j < revealElements.length; j++) {
      observer.observe(revealElements[j]);
    }
  }

  function initTransitions() {
    // Initialise micro-interaction systems
    initButtonRipples();
    initScrollReveals();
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

    initIrisLogoControls();
  }

  // IRIS Animated Logo Showcase Interactive Controls
  function initIrisLogoControls() {
    var toggleBtn = document.getElementById('btn-toggle-logo-anim');
    var triggerBtn = document.getElementById('btn-trigger-blink');
    var lab = document.getElementById('iris-live-lab');
    if (!toggleBtn || !lab) return;

    toggleBtn.addEventListener('click', function () {
      var isPaused = lab.classList.toggle('iris-paused');
      toggleBtn.textContent = isPaused ? 'Resume Motion' : 'Pause Motion';
    });

    if (triggerBtn) {
      triggerBtn.addEventListener('click', function () {
        var eyelids = lab.querySelectorAll('.iris-eyelid--upper, .iris-eyelid--lower');
        eyelids.forEach(function (el) {
          el.style.animation = 'none';
          void el.offsetHeight; /* trigger reflow */
          el.style.animation = '';
        });
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initTransitions);
  } else {
    initTransitions();
  }

  // Expose global controller for programmatic control or automated testing
  // Global toast & modal API
  window.showToast = showToast;
  window.AIToast = {
    show: showToast,
    success: function (title, msg, dur) { return showToast('success', title, msg, dur); },
    error: function (title, msg, dur) { return showToast('error', title, msg, dur); },
    warning: function (title, msg, dur) { return showToast('warning', title, msg, dur); },
    info: function (title, msg, dur) { return showToast('info', title, msg, dur); }
  };
  window.openAnimatedModal = openAnimatedModal;
  window.closeAnimatedModal = closeAnimatedModal;

  // Expose global controller for programmatic control or automated testing
  window.__transitions = {
    start: startProgress,
    finish: finishProgress,
    reset: resetTransitions,
    isReducedMotion: prefersReducedMotion,
    shouldTransition: shouldTransitionLink,
    showToast: showToast,
    openModal: openAnimatedModal,
    closeModal: closeAnimatedModal,
    initButtonRipples: initButtonRipples,
    initScrollReveals: initScrollReveals
  };
})();
