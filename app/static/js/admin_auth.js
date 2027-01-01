/**
 * Admin passcode and API key prompt ([H2] Issue #76, [H6] Issue #80).
 *
 * When ADMIN_PASSCODE is configured, sensitive /api endpoints answer 403 until
 * the browser holds an admin session. When API_KEY is configured, every /api
 * endpoint answers 401 (reason "api_key_required") until the browser signs in
 * with the key once. Both sign-ins set the signed, HttpOnly session cookie; this
 * script never sees a token and never stores the key.
 *
 *   AdminAuth.fetch(url, opts)  - fetch(); on an admin 403 or key 401, prompt, sign in, retry once.
 *   AdminAuth.ensure()          - prompt up-front if protection is on and we're not admin.
 *   <a data-admin-download>     - download links that ensure() before navigating.
 *
 * On load, a page that needs the API key and has no key session prompts for it
 * and reloads after a successful sign-in, so its data requests succeed.
 * In open mode nothing returns 401/403, so nothing is prompted.
 */
(function () {
  'use strict';

  var MODES = {
    admin: {
      title: 'Admin passcode required',
      description: 'This action is protected. Enter the admin passcode to continue.',
      label: 'Admin passcode',
      submit: 'Unlock',
      endpoint: '/api/auth/login',
      field: 'passcode',
      empty: 'Enter the admin passcode.',
      wrong: 'That passcode is not correct. Try again.',
      noun: 'passcode',
      successTitle: 'Admin unlocked',
      successMessage: 'You can now perform protected actions.'
    },
    key: {
      title: 'API key required',
      description: 'This AARVI server is protected by an API key. Enter it once to use this browser.',
      label: 'API key',
      submit: 'Continue',
      endpoint: '/api/auth/key',
      field: 'api_key',
      empty: 'Enter the API key.',
      wrong: 'That API key is not correct. Try again.',
      noun: 'API key',
      successTitle: 'Signed in',
      successMessage: 'This browser can now use AARVI.'
    }
  };

  var dialog = null;
  var form = null;
  var input = null;
  var errorEl = null;
  var submitBtn = null;
  var titleEl = null;
  var descEl = null;
  var labelEl = null;
  var mode = MODES.admin;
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

  function applyMode(name) {
    mode = MODES[name] || MODES.admin;
    titleEl.textContent = mode.title;
    descEl.textContent = mode.description;
    labelEl.textContent = mode.label;
    submitBtn.textContent = mode.submit;
  }

  /**
   * Open the sign-in dialog: "admin" (the default) or "key".
   * Resolves true after a successful sign-in, false on cancel.
   */
  function prompt(name) {
    if (!dialog) return Promise.resolve(false);
    if (pending) return pending;

    applyMode(name === 'key' ? 'key' : 'admin');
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
    var secret = input.value;
    if (!secret) {
      setError(mode.empty);
      input.focus();
      return;
    }
    var current = mode;
    var payload = {};
    payload[current.field] = secret;

    submitBtn.disabled = true;
    submitBtn.setAttribute('aria-busy', 'true');
    setError('');

    window.fetch(current.endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify(payload)
    })
      .then(function (resp) {
        if (resp.ok) {
          close(true);
          toast('success', current.successTitle, current.successMessage);
          return;
        }
        var message = current.wrong;
        if (resp.status === 429) {
          var retry = resp.headers.get('Retry-After');
          message = 'Too many attempts. Try again' + (retry ? ' in ' + retry + ' seconds.' : ' later.');
        } else if (resp.status !== 401 && resp.status !== 400) {
          message = 'Could not verify the ' + current.noun + ' (server error ' + resp.status + ').';
        }
        setError(message);
        input.select();
        input.focus();
      })
      .catch(function () {
        setError('Network error while verifying the ' + current.noun + '.');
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

  function needsApiKey(resp) {
    if (resp.status !== 401) return Promise.resolve(false);
    return resp.clone().json()
      .then(function (body) { return !!(body && body.error && body.error.reason === 'api_key_required'); })
      .catch(function () { return false; });
  }

  /** The sign-in a failed response asks for: "key", "admin", or null. */
  function signInNeeded(resp) {
    return needsApiKey(resp).then(function (key) {
      if (key) return 'key';
      return isAdminDenied(resp).then(function (admin) { return admin ? 'admin' : null; });
    });
  }

  var BACKUP_KEY = 'aarvi_backup_state';
  var BACKUP_WARNINGS = {
    pending: 'This change is not yet backed up. It could be undone if the server restarts.',
    partial: 'Some people agreed to the older consent text, so they are not backed up. Register them again with their consent.'
  };

  /** Show the server's backup warning (header X-AARVI-Backup) at the top of the page. */
  function showBackupState(state) {
    var message = BACKUP_WARNINGS[state];
    var box = document.getElementById('backup-warning');
    if (!message) {
      if (state === 'saved') {
        sessionStorage.removeItem(BACKUP_KEY);
        if (box) box.remove();
      }
      return;
    }
    sessionStorage.setItem(BACKUP_KEY, state);
    if (!box) {
      box = document.createElement('p');
      box.id = 'backup-warning';
      box.className = 'alert alert--danger';
      box.style.marginBottom = 'var(--s-4)';
      box.setAttribute('role', 'alert');
      document.getElementById('main').prepend(box);
    }
    box.textContent = message;
  }

  /** Some pages move on right after a change: show its warning once on the next page too. */
  function showEarlierBackupState() {
    var state = sessionStorage.getItem(BACKUP_KEY);
    showBackupState(state);
    sessionStorage.removeItem(BACKUP_KEY);
  }

  /**
   * fetch() that prompts for the API key (401) or admin passcode (403) and
   * retries. Each kind is prompted at most once, so it cannot loop.
   */
  function adminFetch(url, opts, asked) {
    var options = Object.assign({ credentials: 'same-origin' }, opts || {});
    var done = asked || {};
    return window.fetch(url, options).then(function (resp) {
      return signInNeeded(resp).then(function (kind) {
        if (!kind || done[kind]) {
          showBackupState(resp.headers.get('X-AARVI-Backup'));
          return resp;
        }
        done[kind] = true;
        return prompt(kind).then(function (ok) {
          return ok ? adminFetch(url, opts, done) : resp;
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
        return prompt('admin');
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

  /** On load: ask for the API key when this browser has no key session yet. */
  function ensureApiKey() {
    return window.fetch('/api/auth/status', { credentials: 'same-origin' })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (status) {
        if (!status || !status.api_key_required || status.api_authenticated) return true;
        return prompt('key').then(function (ok) {
          if (ok) window.location.reload(); // the page's earlier data requests got 401
          return ok;
        });
      })
      .catch(function () { return true; });
  }

  function init() {
    showEarlierBackupState();
    dialog = document.getElementById('admin-passcode-modal');
    if (!dialog) return;
    titleEl = document.getElementById('admin-passcode-title');
    descEl = document.getElementById('admin-passcode-desc');
    labelEl = document.getElementById('admin-passcode-label');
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
    ensureApiKey();
  }

  window.AdminAuth = {
    fetch: adminFetch,
    ensure: ensure,
    ensureApiKey: ensureApiKey,
    prompt: prompt
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
