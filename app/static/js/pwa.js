/**
 * pwa.js - Progressive Web App registration and installation prompt controller ([C11] Issue #36).
 * Strictly adheres to CSP: no inline handlers.
 */
(function () {
  'use strict';

  // Register service worker if supported
  if ('serviceWorker' in navigator && window.location.protocol.startsWith('http')) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/static/sw.js').catch(function () {
        // Service worker registration optional/silent fail on insecure dev contexts
      });
    });
  }

  // Install Prompt Banner
  let deferredPrompt = null;
  const installBanner = document.getElementById('pwa-install-banner');
  const installBtn = document.getElementById('pwa-install-btn');
  const closeInstallBannerBtn = document.getElementById('close-pwa-banner-btn');

  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferredPrompt = e;
    if (installBanner && localStorage.getItem('ai_person_pwa_dismissed') !== 'true') {
      installBanner.hidden = false;
    }
  });

  if (installBtn) {
    installBtn.addEventListener('click', async function () {
      if (!deferredPrompt) return;
      installBtn.disabled = true;
      deferredPrompt.prompt();
      const choice = await deferredPrompt.userChoice;
      if (choice && choice.outcome === 'accepted') {
        if (installBanner) installBanner.hidden = true;
      }
      deferredPrompt = null;
      installBtn.disabled = false;
    });
  }

  if (closeInstallBannerBtn) {
    closeInstallBannerBtn.addEventListener('click', function () {
      if (installBanner) installBanner.hidden = true;
      localStorage.setItem('ai_person_pwa_dismissed', 'true');
    });
  }
})();

