/**
 * Admin passcode prompt ([H2] Issue #76).
 *
 * When ADMIN_PASSCODE is configured, sensitive /api endpoints answer 403 until
 * the browser holds an admin session cookie. This module turns that 403 into an
 * accessible passcode dialog instead of a silent failure:
 *
 *   AdminAuth.fetch(url, opts)  - fetch(); on an admin 403, prompt, log in, retry once.
 *   AdminAuth.ensure()          - prompt up-front if protection is on and we're not admin.
 *   <a data-admin-download>     - download links that ensure() before navigating.
 *
 * In open mode (no passcode) nothing ever returns 403, so nothing is prompted.
 */
(function () {
  'use strict';

  var dialog = null;
  var form = null;
  var input = null;
  var errorEl = null;
  var submitBtn = null;
  var lastFocused = null;
  var pending = null; // shared Promise while the dialog is open
  var resolvePending = null;

  function toast(type, title, message) {
    if (typeof window.showToast === 'function') {
      window.showToast(type, title, message);
    }
  }

  function focusables() {
    return Array.prototype.filter.call(
      dialog.querySelectorAll('button, input, [href], [tabindex]:not([tabindex="-1"])'),
      function (el) { return !el.disabled && el.offsetParent !== null; }
    );
  }

  function setError(message) {
    errorEl.textContent = message || '';
    errorEl.hidden = !message;
    if (message) {
      input.setAttribute('aria-invalid', 'true');
    } else {
      input.removeAttribute('aria-invalid');
    }
  }

  function close(result) {
    dialog.hidden = true;
    input.value = '';
    setError('');
    submitBtn.disabled = false;
    submitBtn.removeAttribute('aria-busy');
    if (lastFocused && typeof lastFocused.focus === 'function' && document.contains(lastFocused)) {
      lastFocused.focus();
    }
    lastFocused = null;
    var resolve = resolvePending;
    pending = null;
    resolvePending = null;
    if (resolve) resolve(result);
  }

  /** Open the passcode dialog. Resolves true after a successful login, false on cancel. */
  function prompt() {
    if (!dialog) return Promise.resolve(false);
    if (pending) return pending;

    pending = new Promise(function (resolve) { resolvePending = resolve; });
    lastFocused = document.activeElement;
    setError('');
    dialog.hidden = false;
    // Move focus into the dialog so screen readers announce its name and description.
    input.focus();
    return pending;
  }

  function handleSubmit(event) {
    event.preventDefault();
    var passcode = input.value;
    if (!passcode) {
      setError('Enter the admin passcode.');
      input.focus();
      return;
    }

    submitBtn.disabled = true;
    submitBtn.setAttribute('aria-busy', 'true');
    setError('');

    window.fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ passcode: passcode })
    })
      .then(function (resp) {
        if (resp.ok) {
          close(true);
          toast('success', 'Admin unlocked', 'You can now perform protected actions.');
          return;
        }
        var message = 'That passcode is not correct. Try again.';
        if (resp.status === 429) {
          var retry = resp.headers.get('Retry-After');
          message = 'Too many attempts. Try again' + (retry ? ' in ' + retry + ' seconds.' : ' later.');
        } else if (resp.status !== 401 && resp.status !== 400) {
          message = 'Could not verify the passcode (server error ' + resp.status + ').';
        }
        setError(message);
        input.select();
        input.focus();
      })
      .catch(function () {
        setError('Network error while verifying the passcode.');
        input.focus();
      })
      .then(function () {
        submitBtn.disabled = false;
        submitBtn.removeAttribute('aria-busy');
      });
  }

  function handleKeydown(event) {
    // Keep page-level shortcut and modal handlers from reacting while the prompt is open.
    event.stopPropagation();
    if (event.key === 'Escape') {
      event.preventDefault();
      close(false);
      return;
    }
    if (event.key !== 'Tab') return;
    var items = focusables();
    if (!items.length) return;
    var first = items[0];
    var last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function isAdminDenied(resp) {
    if (resp.status !== 403) return Promise.resolve(false);
    return resp.clone().json()
      // A cross-site rejection ([H10] #146) is also a 403, but a passcode cannot fix it.
      .then(function (body) {
        return !!(body && body.error && body.error.code === 403 && body.error.reason !== 'csrf_failed');
      })
      .catch(function () { return false; });
  }

  /** fetch() that prompts for the admin passcode on a 403 and retries once. */
  function adminFetch(url, opts) {
    var options = Object.assign({ credentials: 'same-origin' }, opts || {});
    return window.fetch(url, options).then(function (resp) {
      return isAdminDenied(resp).then(function (denied) {
        if (!denied) return resp;
        return prompt().then(function (ok) {
          return ok ? window.fetch(url, options) : resp;
        });
      });
    });
  }

  /** Resolve true when protected actions are allowed, prompting if needed. */
  function ensure() {
    return window.fetch('/api/auth/status', { credentials: 'same-origin' })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (status) {
        if (!status || !status.admin_protection_enabled || status.is_admin) return true;
        return prompt();
      })
      .catch(function () { return true; }); // let the request itself surface the error
  }

  function handleDownloadClick(event) {
    var link = event.target.closest && event.target.closest('a[data-admin-download]');
    if (!link || link.getAttribute('href') === '#') return;
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    ensure().then(function (ok) {
      if (ok) window.location.href = link.href;
    });
  }

  function init() {
    dialog = document.getElementById('admin-passcode-modal');
    if (!dialog) return;
    form = document.getElementById('admin-passcode-form');
    input = document.getElementById('admin-passcode-input');
    errorEl = document.getElementById('admin-passcode-error');
    submitBtn = document.getElementById('admin-passcode-submit');

    form.addEventListener('submit', handleSubmit);
    dialog.addEventListener('keydown', handleKeydown);
    Array.prototype.forEach.call(dialog.querySelectorAll('[data-admin-cancel]'), function (btn) {
      btn.addEventListener('click', function () { close(false); });
    });
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) close(false); // backdrop click
    });
    document.addEventListener('click', handleDownloadClick);
  }

  window.AdminAuth = {
    fetch: adminFetch,
    ensure: ensure,
    prompt: prompt
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
