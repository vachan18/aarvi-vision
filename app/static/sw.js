/**
 * sw.js - Service Worker for Progressive Web App (PWA) Offline & Install Support ([C11] Issue #36).
 */
const CACHE_NAME = 'aarvi-cache-v5'; // v5: / redirects to /app/, classic dashboard at /classic (#201)
const STATIC_ASSETS = [
  // Not '/': it redirects to /app/ (#201), and a redirected response cannot serve a navigation.
  '/classic',
  '/offline',
  '/static/css/styles.css',
  '/static/js/theme.js',
  '/static/js/transitions.js',
  '/static/js/admin_auth.js',
  '/static/js/shortcuts.js',
  '/static/js/camera.js',
  '/static/js/recognition.js',
  '/static/js/pwa.js',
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

  // Don't intercept POST/PUT/DELETE API calls or stream requests
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // If fetching an API route, use network only
  if (url.pathname.startsWith('/api/')) return;

  // For static assets, try cache first, fall back to network
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(req).then(function (cached) {
        return cached || fetch(req).then(function (resp) {
          if (resp && resp.status === 200) {
            const clone = resp.clone();
            caches.open(CACHE_NAME).then(function (cache) {
              cache.put(req, clone);
            });
          }
          return resp;
        });
      })
    );
    return;
  }

  // For HTML navigation pages, try network first, then cache, then /offline
  event.respondWith(
    fetch(req).catch(function () {
      return caches.match(req).then(function (cached) {
        return cached || caches.match('/offline');
      });
    })
  );
});

