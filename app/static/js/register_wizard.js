/**
 * register_wizard.js - three-step enrolment wizard (Details & consent ->
 * Reference photos -> Review & register).
 *
 * Layered on top of register.js, which still owns validation messages,
 * photo slots, webcam capture, duplicate checks and the submit request.
 * This file only shows one step at a time, blocks moving forward until a
 * step is complete, builds the review summary and returns to step 1 after
 * "Register another". Without JavaScript all steps stay usable in order.
 */
(function () {
  'use strict';

  var form = document.getElementById('register-form');
  if (!form) return;

  var steps = Array.prototype.slice.call(form.querySelectorAll('.wizard-step'));
  var navItems = [1, 2, 3].map(function (n) { return document.getElementById('step-nav-' + n); });
  var nameInput = document.getElementById('person-name');
  var consent = document.getElementById('consent-checkbox');
  var guest = document.getElementById('guest-checkbox');
  var days = document.getElementById('expires-in-days');
  var current = 1;

  var POSES = ['Frontal', 'Slight left', 'Slight right', 'Smile'];

  function slotImages() {
    var imgs = [];
    for (var i = 0; i < 4; i++) {
      var img = document.getElementById('slot-img-' + i);
      if (img && !img.hidden && img.getAttribute('src')) imgs.push({ img: img, pose: POSES[i] });
    }
    return imgs;
  }

  function showError(id, show, field) {
    var el = document.getElementById(id);
    if (el) el.hidden = !show;
    if (field) {
      if (show) field.setAttribute('aria-invalid', 'true');
      else field.removeAttribute('aria-invalid');
    }
  }

  // Pure check: is the step complete? Never touches the UI.
  function isComplete(step) {
    if (step === 1) return !!(nameInput && nameInput.value.trim()) && !!(consent && consent.checked);
    if (step === 2) return slotImages().length > 0;
    return true;
  }

  // Check and report: shows inline errors and moves focus to the first problem.
  // Only called when the user tries to move forward.
  function validate(step) {
    if (step === 1) {
      var hasName = !!(nameInput && nameInput.value.trim());
      var hasConsent = !!(consent && consent.checked);
      showError('name-error', !hasName, nameInput);
      showError('consent-error', !hasConsent, consent);
      if (!hasName && nameInput) nameInput.focus();
      else if (!hasConsent && consent) consent.focus();
      return hasName && hasConsent;
    }
    if (step === 2) {
      var ok = slotImages().length > 0;
      showError('photos-error', !ok);
      if (!ok) {
        var first = document.querySelector('#slot-card-0 .slot-browse-label');
        if (first) first.focus();
      }
      return ok;
    }
    return true;
  }

  function renderReview() {
    document.getElementById('review-name').textContent = nameInput.value.trim() || '—';
    document.getElementById('review-consent').textContent = consent.checked ? 'Confirmed' : 'Missing';
    var isGuest = guest && guest.checked;
    document.getElementById('review-type').textContent = isGuest
      ? 'Temporary visitor, deleted after ' + (parseInt(days.value, 10) || 30) + ' days'
      : 'Standard profile';
    var imgs = slotImages();
    document.getElementById('review-photo-count').textContent = imgs.length + ' of 4 poses';
    var wrap = document.getElementById('review-photos');
    wrap.textContent = '';
    imgs.forEach(function (entry) {
      var fig = document.createElement('figure');
      fig.className = 'review-photo';
      var img = document.createElement('img');
      img.src = entry.img.getAttribute('src');
      img.alt = entry.pose + ' reference photo';
      var cap = document.createElement('figcaption');
      cap.textContent = entry.pose;
      fig.appendChild(img);
      fig.appendChild(cap);
      wrap.appendChild(fig);
    });
  }

  function syncNav() {
    navItems.forEach(function (item, i) {
      if (!item) return;
      var n = i + 1;
      item.classList.toggle('is-current', n === current);
      if (n === current) item.setAttribute('aria-current', 'step');
      else item.removeAttribute('aria-current');
      // A step can be opened once every step before it is complete.
      var reachable = n === 1 || (n === 2 ? isComplete(1) : isComplete(1) && isComplete(2));
      var btn = item.querySelector('[data-wizard-goto]');
      if (btn) btn.disabled = !reachable && n !== current;
    });
    if (navItems[2]) navItems[2].classList.toggle('is-active', current === 3);
    // Clear validation messages that the user has since fixed, silently.
    if (nameInput && nameInput.value.trim()) showError('name-error', false, nameInput);
    if (consent && consent.checked) showError('consent-error', false, consent);
    if (slotImages().length) showError('photos-error', false);
  }

  function goTo(n, opts) {
    opts = opts || {};
    if (n > current) {
      for (var s = current; s < n; s++) {
        if (!isComplete(s)) {
          if (s !== current) goToStep(s, { focus: false });
          validate(s);
          return;
        }
      }
    }
    goToStep(n, opts);
  }

  function goToStep(n, opts) {
    opts = opts || {};
    current = n;
    steps.forEach(function (section) {
      section.hidden = parseInt(section.getAttribute('data-step'), 10) !== n;
    });
    if (n === 3) renderReview();
    syncNav();
    if (opts.focus !== false) {
      var heading = steps[n - 1] && steps[n - 1].querySelector('.panel__title');
      if (heading) heading.focus({ preventScroll: true });
      var top = document.querySelector('.wizard');
      if (top && top.getBoundingClientRect().top < 0) top.scrollIntoView({ block: 'start' });
    }
  }

  form.addEventListener('click', function (e) {
    var next = e.target.closest('[data-wizard-next]');
    var back = e.target.closest('[data-wizard-back]');
    if (next) { e.preventDefault(); goTo(current + 1); }
    else if (back) { e.preventDefault(); goTo(current - 1); }
  });

  document.querySelectorAll('[data-wizard-goto]').forEach(function (btn) {
    btn.addEventListener('click', function () { goTo(parseInt(btn.getAttribute('data-wizard-goto'), 10)); });
  });

  // Enter in the name field moves forward instead of submitting the form.
  if (nameInput) {
    nameInput.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); goTo(2); }
    });
  }

  form.addEventListener('input', syncNav);
  form.addEventListener('change', function () { window.setTimeout(syncNav, 0); });

  // register.js fills slot previews asynchronously (FileReader / webcam).
  var observer = new MutationObserver(function () { syncNav(); if (current === 3) renderReview(); });
  for (var i = 0; i < 4; i++) {
    var img = document.getElementById('slot-img-' + i);
    if (img) observer.observe(img, { attributes: true, attributeFilter: ['src', 'hidden'] });
  }

  // After a successful registration register.js resets the form; start over.
  var another = document.getElementById('register-another-btn');
  if (another) another.addEventListener('click', function () { window.setTimeout(function () { goToStep(1); }, 0); });
  var success = document.getElementById('feedback-success');
  if (success) {
    new MutationObserver(function () {
      if (!success.hidden) goToStep(1, { focus: false });
    }).observe(success, { attributes: true, attributeFilter: ['hidden'] });
  }

  goToStep(1, { focus: false });
})();
