/**
 * pwa.js - Progressive Web App registration and installation prompt controller ([C11] Issue #36).
 * Strictly adheres to CSP: no inline handlers.
 */
(function () {
  'use strict';

  // Register the service worker from the root so it controls every page (#202).
  // It used to live at /static/sw.js, whose scope (/static/) covered no page.
  if ('serviceWorker' in navigator && window.location.protocol.startsWith('http')) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).then(function () {
        // Remove the old /static/-scoped registration left by earlier versions.
        return navigator.serviceWorker.getRegistrations();
      }).then(function (registrations) {
        registrations.forEach(function (registration) {
          if (new URL(registration.scope).pathname === '/static/') {
            registration.unregister();
          }
        });
      }).catch(function () {
        // Registration is optional: it fails silently on insecure dev contexts.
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

