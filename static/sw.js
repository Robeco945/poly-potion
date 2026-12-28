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
const CACHE = 'poly-potion-shell-v21';
const INDEX = '/';
const FALLBACK_INDEX = '/static/index.html';
const SHELL = [
  '/',
  '/static/index.html',
  '/manifest.webmanifest',
  '/static/css/base.css',
  '/static/css/home.css',
  '/static/css/session.css',
  '/static/css/lessons.css',
  '/static/css/phrasebook.css',
  '/static/css/tutor.css',
  '/static/css/progress.css',
  '/static/css/settings.css',
  '/static/css/pwa.css',
  '/static/css/tutor-2.css',
  '/static/css/core.css',
  '/static/css/dark.css',
  '/static/css/alphabet.css',
  '/static/css/words.css',
  '/static/css/drills.css',
  '/static/css/shell.css',
  '/static/favicon.svg',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
  '/static/icons/icon-192-maskable.png',
  '/static/icons/icon-512-maskable.png',
  '/static/icons/apple-touch-icon.png',
  '/static/js/features/alphabet/helpers.js',
  '/static/js/features/alphabet/quiz.js',
  '/static/js/features/alphabet/view.js',
  '/static/js/features/core/helpers.js',
  '/static/js/features/core/quiz.js',
  '/static/js/features/core/view.js',
  '/static/js/features/home/hub.js',
  '/static/js/features/home/today.js',
  '/static/js/features/lessons/detail.js',
  '/static/js/features/lessons/drill-html.js',
  '/static/js/features/lessons/drill.js',
  '/static/js/features/lessons/exercises.js',
  '/static/js/features/lessons/helpers.js',
  '/static/js/features/lessons/production.js',
  '/static/js/features/lessons/view.js',
  '/static/js/features/onboarding/view.js',
  '/static/js/features/phrasebook/view.js',
  '/static/js/features/progress/view.js',
  '/static/js/features/session/items.js',
  '/static/js/features/session/view.js',
  '/static/js/features/settings/view.js',
  '/static/js/features/tutor/chat.js',
  '/static/js/features/tutor/memory.js',
  '/static/js/features/tutor/messages.js',
  '/static/js/features/tutor/threads.js',
  '/static/js/features/tutor/view.js',
  '/static/js/features/tutor/voice.js',
  '/static/js/features/words/quiz.js',
  '/static/js/features/words/view.js',
  '/static/js/main.js',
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
