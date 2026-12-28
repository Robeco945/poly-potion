/* Poly Potion service worker — root scope (/), served at /sw.js.
 *
 * The Flask app maps files in static/ to root paths as well as /static/, so
 * this worker is served from the site root and controls the whole app
 * (manifest start_url "/", scope "/").
 *
 * - App shell (index, CSS, JS modules, manifest, icons) is cached on install.
 * - /api/* and /healthz are always network-only: never cached or served from
 *   the cache (even when offline).
 * - Navigations are network-first with the cached app shell as fallback.
 */
const CACHE = 'poly-potion-shell-v18';
const INDEX = '/';
const FALLBACK_INDEX = '/static/index.html';
const SHELL = [
  '/',
  '/static/index.html',
  '/manifest.webmanifest',
  '/static/css/app.css',
  '/static/favicon.svg',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
  '/static/icons/icon-192-maskable.png',
  '/static/icons/icon-512-maskable.png',
  '/static/icons/apple-touch-icon.png',
  '/static/js/drill.js',
  '/static/js/features/home/hub.js',
  '/static/js/features/home/today.js',
  '/static/js/features/words/quiz.js',
  '/static/js/features/words/view.js',
  '/static/js/main.js',
  '/static/js/production.js',
  '/static/js/screens/alphabet.js',
  '/static/js/screens/core.js',
  '/static/js/screens/lessons.js',
  '/static/js/screens/onboarding.js',
  '/static/js/screens/phrasebook.js',
  '/static/js/screens/progress.js',
  '/static/js/screens/session.js',
  '/static/js/screens/settings.js',
  '/static/js/screens/tutor.js',
  '/static/js/shared/api.js',
  '/static/js/shared/feedback.js',
  '/static/js/shared/icons.js',
  '/static/js/shared/lang.js',
  '/static/js/shared/quickask.js',
  '/static/js/shared/quizprefs.js',
  '/static/js/shared/speak.js',
  '/static/js/shared/speech.js',
  '/static/js/shared/state.js',
  '/static/js/shared/theme.js',
  '/static/js/shared/tts.js',
  '/static/js/shared/tutorvoice.js',
  '/static/js/shared/ui.js',
  '/static/js/shared/voicecapture.js',
  '/static/js/shell/router.js',
  '/static/js/shell/shell.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // API, health and the worker script itself: network-only, never cached.
  if (url.pathname.startsWith('/api/') || url.pathname === '/healthz' || url.pathname === '/sw.js') return;

  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(async () => {
        const cache = await caches.open(CACHE);
        return (await cache.match(INDEX)) || (await cache.match(FALLBACK_INDEX)) || Response.error();
      })
    );
    return;
  }

  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE);
      try {
        const res = await fetch(req);
        if (res && res.ok && res.type === 'basic') cache.put(req, res.clone());
        return res;
      } catch (err) {
        const cached = await cache.match(req);
        if (cached) return cached;
        throw err;
      }
    })()
  );
});
