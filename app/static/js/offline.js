/**
 * offline.js - Offline fallback page controller ([C11] Issue #36).
 */
(function () {
  'use strict';
  const retryBtn = document.getElementById('offline-retry-btn');
  if (retryBtn) {
    retryBtn.addEventListener('click', function () {
      window.location.reload();
    });
  }
  window.addEventListener('online', function () {
    window.location.href = '/';
  });
})();

