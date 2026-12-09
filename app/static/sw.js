/**
 * sw.js - Service Worker for Progressive Web App (PWA) Offline & Install Support ([C11] Issue #36).
 *
 * Served at /sw.js (app/routes/pages.py) so its scope is the whole site (#202). It only
 * handles same-origin navigations (offline -> /offline) and /static/ files (network-first,
 * cached copy offline). API calls, React build files and other requests pass through.
 */
const CACHE_NAME = 'aarvi-cache-v6'; // v6: root scope, network-first static, no page HTML (#202)
const STATIC_ASSETS = [
  // The only page cached: pages are no-store because they may contain personal data
  // (security.py), and / redirects to /app/ (#201).
  '/offline',
  // Everything /offline loads, so it renders and its Retry button works offline.
  // tests/test_service_worker_202.py fails when this list and the page drift apart.
  '/static/css/aarvi.css',
  '/static/css/aarvi-pages.css',
  '/static/css/aarvi-intro.css',
  '/static/icons/lucide-sprite.svg',
  '/static/icons/favicon.svg',
  '/static/js/theme.js',
  '/static/js/transitions.js',
  '/static/js/navigation.js',
  '/static/js/admin_auth.js',
  '/static/js/shortcuts.js',
  '/static/js/audio_feedback.js',
  '/static/js/onboarding.js',
  '/static/js/aarvi_intro.js',
  '/static/js/aarvi_intro_audio.js',
  '/static/js/pwa.js',
  '/static/js/offline.js',
  '/static/manifest.json',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function (cache) {
      return cache.addAll(STATIC_ASSETS);
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(
        keys.map(function (key) {
          if (key !== CACHE_NAME) {
            return caches.delete(key);
          }
        })
      );
    }).then(function () {
      return self.clients.claim();
    })
  );
});

self.addEventListener('fetch', function (event) {
  const req = event.request;

  // Leave POST/PUT/DELETE, other origins (fonts) and the API (SSE, uploads,
  // personal data) to the browser.
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/')) return;

  // Static files: network first, because their URLs are not versioned and a cached
  // copy would outlive a deploy. The cache is the offline copy.
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      fetch(req).then(function (resp) {
        if (resp && resp.status === 200) {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then(function (cache) {
            cache.put(req, clone);
          });
        }
        return resp;
      }).catch(function () {
        return caches.match(req).then(function (cached) {
          return cached || Response.error();
        });
      })
    );
    return;
  }

  // Page navigations: always the network; offline, the /offline page. Pages are
  // never written to the cache.
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(function () {
        return caches.match('/offline');
      })
    );
  }
  // Anything else (React build files, photos) is not intercepted.
});
