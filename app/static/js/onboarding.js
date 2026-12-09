/**
 * onboarding.js - Accessible first-run guided onboarding tutorial ([C12] Issue #37).
 * Strictly adheres to CSP: no inline handlers, full keyboard and ARIA support.
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'ai_person_onboarding_completed';

  const modal = document.getElementById('onboarding-modal');
  const stepBadge = document.getElementById('onboarding-step-badge');
  const stepTitle = document.getElementById('onboarding-step-title');
  const stepDesc = document.getElementById('onboarding-step-desc');
  const stepIcon = document.getElementById('onboarding-step-icon');
  const prevBtn = document.getElementById('onboarding-prev-btn');
  const nextBtn = document.getElementById('onboarding-next-btn');
  const skipBtn = document.getElementById('onboarding-skip-btn');
  const closeBtn = document.getElementById('onboarding-close-btn');
  const startTourBtn = document.getElementById('start-tutorial-btn');
  const dots = document.querySelectorAll('.onboarding-dot');

  if (!modal) return;

  const STEPS = [
    {
      badge: 'Step 1 of 3: Camera & Privacy',
      title: 'Private Recognition',
      desc: 'Open Live Vision and select "Start camera" to turn on your webcam. AARVI processes camera frames itself, on the computer or server where it runs. Faces are never sent to a third-party service.',
      icon: '&#128247;'
    },
    {
      badge: 'Step 2 of 3: Enrollment Studio',
      title: 'Multi-Angle Face Registration',
      desc: 'Visit "Register Person" to enroll identities with consent. The multi-photo wizard allows capturing frontal, left, right, and smiling expressions for robust matching across angles.',
      icon: '&#128100;'
    },
    {
      badge: 'Step 3 of 3: Recognition & Voice',
      title: 'Real-Time Spoken Feedback',
      desc: 'Activate continuous recognition or press the Spacebar shortcut to identify people in view. The assistant announces identities and visible facial cues via natural spoken voice.',
      icon: '&#128172;'
    }
  ];

  let currentStep = 0;

  function renderStep(idx) {
    currentStep = idx;
    const step = STEPS[idx];

    if (stepBadge) stepBadge.textContent = step.badge;
    if (stepTitle) stepTitle.textContent = step.title;
    if (stepDesc) stepDesc.textContent = step.desc;
    if (stepIcon) stepIcon.innerHTML = step.icon;

    if (prevBtn) prevBtn.disabled = (idx === 0);
    if (nextBtn) nextBtn.textContent = (idx === STEPS.length - 1) ? 'Finish Tour' : 'Next Step';

    dots.forEach(function (dot, i) {
      if (i === idx) {
        dot.classList.add('onboarding-dot--active');
        dot.setAttribute('aria-current', 'step');
      } else {
        dot.classList.remove('onboarding-dot--active');
        dot.removeAttribute('aria-current');
      }
    });
  }

  function openTour() {
    modal.hidden = false;
    modal.classList.remove('modal-overlay--closing');
    renderStep(0);
    if (nextBtn) nextBtn.focus();
  }

  function closeTour(markCompleted) {
    modal.classList.add('modal-overlay--closing');
    setTimeout(function () {
      modal.hidden = true;
      modal.classList.remove('modal-overlay--closing');
    }, 200);

    if (markCompleted) {
      localStorage.setItem(STORAGE_KEY, 'true');
    }
  }

  if (nextBtn) {
    nextBtn.addEventListener('click', function () {
      if (currentStep < STEPS.length - 1) {
        renderStep(currentStep + 1);
      } else {
        closeTour(true);
      }
    });
  }

  if (prevBtn) {
    prevBtn.addEventListener('click', function () {
      if (currentStep > 0) {
        renderStep(currentStep - 1);
      }
    });
  }

  if (skipBtn) {
    skipBtn.addEventListener('click', function () {
      closeTour(true);
    });
  }

  if (closeBtn) {
    closeBtn.addEventListener('click', function () {
      closeTour(true);
    });
  }

  if (startTourBtn) {
    startTourBtn.addEventListener('click', function () {
      openTour();
    });
  }

  const drawerTourBtn = document.getElementById('drawer-tour-btn');
  if (drawerTourBtn) {
    drawerTourBtn.addEventListener('click', function () {
      if (typeof window.closeMobileNavDrawer === 'function') {
        window.closeMobileNavDrawer(false);
      }
      openTour();
    });
  }

  // Keyboard navigation & accessibility focus trap
  modal.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowRight' && currentStep < STEPS.length - 1) {
      renderStep(currentStep + 1);
    } else if (e.key === 'ArrowLeft' && currentStep > 0) {
      renderStep(currentStep - 1);
    } else if (e.key === 'Escape') {
      closeTour(true);
    } else if (e.key === 'Tab') {
      const focusables = modal.querySelectorAll('button:not([disabled]), [tabindex]:not([tabindex="-1"])');
      if (focusables.length > 0) {
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey) {
          if (document.activeElement === first) {
            last.focus();
            e.preventDefault();
          }
        } else {
          if (document.activeElement === last) {
            first.focus();
            e.preventDefault();
          }
        }
      }
    }
  });

  // Auto-launch on first visit to Dashboard
  const isDashboard = ['/', '/classic'].includes(window.location.pathname) || window.location.pathname.endsWith('/index');
  const hasCompleted = localStorage.getItem(STORAGE_KEY) === 'true';

  if (isDashboard && !hasCompleted) {
    const launchTour = function () {
      setTimeout(function () {
        openTour();
      }, 600);
    };
    // Wait for the first-visit brand intro so the tour never opens beneath it.
    if (window.AarviIntro && window.AarviIntro.isActive()) {
      document.addEventListener('aarvi:intro-end', launchTour, { once: true });
    } else {
      launchTour();
    }
  }
})();

