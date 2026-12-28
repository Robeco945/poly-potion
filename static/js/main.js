// Poly Potion app shell, hash router, global boot + TTS click delegation.
import { api } from './api.js';
import { brandMark, icon } from './icons.js';
import { lang as langMeta } from './lang.js';
import { ctx } from './state.js';
import { hideOffline, setOfflineRetry, showOffline, toast } from './ui.js';
import { speakText, stopListening, stopSpeaking, watchForVoice } from './speech.js';
import { renderHome } from './screens/home.js';
import { renderCore } from './screens/core.js';
import { renderAlphabet } from './screens/alphabet.js';
import { renderOnboarding } from './screens/onboarding.js';
import { renderSession } from './screens/session.js';
import { renderLessons } from './screens/lessons.js';
import { renderPhrasebook } from './screens/phrasebook.js';
import { renderTutor } from './screens/tutor.js';
import { renderProgress } from './screens/progress.js';
import { renderSettings } from './screens/settings.js';
import { renderWords } from './features/words/view.js';
import { initQuickAsk } from './quickask.js';
import { initTheme, resolvedTheme, toggleTheme } from './theme.js';

const NAV = [
  { id: 'home', label: 'Home', icon: 'home', href: '#/home' },
  { id: 'core', label: 'Core', icon: 'core', href: '#/core' },
  { id: 'lessons', label: 'Lessons', icon: 'lessons', href: '#/lessons' },
  { id: 'phrasebook', label: 'Phrasebook', icon: 'phrasebook', href: '#/phrasebook' },
  { id: 'tutor', label: 'Tutor', icon: 'tutor', href: '#/tutor' },
  { id: 'progress', label: 'Progress', icon: 'progress', href: '#/progress' },
];

const SCREENS = {
  home: renderHome,
  core: renderCore,
  alphabet: renderAlphabet,
  onboarding: renderOnboarding,
  session: renderSession,
  lessons: renderLessons,
  phrasebook: renderPhrasebook,
  tutor: renderTutor,
  progress: renderProgress,
  settings: renderSettings,
};

const FOCUS = new Set(['onboarding', 'session']);
const WORD_ROUTE_LANGS = new Set(['it', 'fi', 'ru', 'uk', 'zh']);

function parseRoute() {
  const raw = location.hash.replace(/^#\/?/, '');
  const parts = raw
    .split('/')
    .filter(Boolean)
    .map((p) => {
      try {
        return decodeURIComponent(p);
      } catch {
        return p;
      }
    });
  const section = parts[0] || 'home';
  return { section, parts, id: parts[1] || null };
}

function themeToggleLabel() {
  return resolvedTheme() === 'dark' ? 'Switch to light mode' : 'Switch to dark mode';
}

function themeToggleIcon(size = 19) {
  return icon(resolvedTheme() === 'dark' ? 'sun' : 'moon', size);
}

function syncThemeButtons() {
  const dark = resolvedTheme() === 'dark';
  const label = dark ? 'Switch to light mode' : 'Switch to dark mode';
  document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
    btn.setAttribute('aria-label', label);
    btn.setAttribute('title', label);
    btn.innerHTML = icon(dark ? 'sun' : 'moon', 19);
  });
}

function navLinks(section, className) {
  const isActive = (id) => section === id || (id === 'lessons' && (section === 'lessons' || section === 'alphabet'));
  return NAV.map(
    (n) => `
      <a class="${className}${isActive(n.id) ? ' is-active' : ''}" href="${n.href}" ${isActive(n.id) ? 'aria-current="page"' : ''}>
        ${icon(n.icon, className === 'nav-item' ? 22 : 18)}
        <span>${n.label}</span>
      </a>`
  ).join('');
}

function shellHtml(section) {
  return `
    <div class="app-shell">
      <header class="topbar">
        <div class="topbar-inner">
          <a class="brand" href="#/home" aria-label="Poly Potion home">
            ${brandMark(34)}
            <span class="brand-name">Poly Potion</span>
          </a>
          <nav class="topnav" aria-label="Primary">${navLinks(section, 'topnav-link')}</nav>
          <button type="button" class="icon-btn topbar-theme" data-theme-toggle aria-label="${themeToggleLabel()}" title="${themeToggleLabel()}">${themeToggleIcon(19)}</button>
          <a class="icon-btn topbar-settings${section === 'settings' ? ' is-active' : ''}" href="#/settings" aria-label="Settings" title="Settings"${section === 'settings' ? ' aria-current="page"' : ''}>
            ${icon('settings', 21)}
          </a>
        </div>
      </header>
      <main id="outlet" class="outlet" tabindex="-1"></main>
      <nav class="bottomnav" aria-label="Primary mobile">${navLinks(section, 'nav-item')}</nav>
    </div>`;
}

async function ensureSettings() {
  if (!ctx.settings) ctx.settings = await api('/api/settings');
  return ctx.settings;
}

async function renderRoute() {
  const token = ++ctx.token;
  stopSpeaking();
  stopListening();
  hideOffline();
  document.querySelectorAll('dialog.modal').forEach((d) => {
    try {
      d.close();
    } catch {
      /* ignore */
    }
    d.remove();
  });

  try {
    await ensureSettings();
  } catch (err) {
    const boot = document.getElementById('boot-loader');
    if (boot) boot.remove();
    if (err && err.network) showOffline();
    else toast((err && err.message) || 'Could not reach the server', 'error');
    return;
  }
  if (!ctx.isActive(token)) return;

  const route = parseRoute();
  if (!ctx.settings.onboarded && route.section !== 'onboarding') {
    location.hash = '#/onboarding';
    return;
  }
  if (ctx.settings.onboarded && route.section === 'onboarding') {
    location.hash = '#/home';
    return;
  }
  const isWordsRoute = WORD_ROUTE_LANGS.has(route.section) && route.parts.length === 2 && route.id === 'words';
  if (!isWordsRoute && !SCREENS[route.section]) {
    location.hash = '#/home';
    return;
  }

  const boot = document.getElementById('boot-loader');
  if (boot) boot.remove();

  const app = document.getElementById('app');
  const renderer = isWordsRoute ? renderWords : SCREENS[route.section];

  if (FOCUS.has(route.section)) {
    app.innerHTML = `<div class="focus-outlet" id="outlet"></div>`;
    const outlet = document.getElementById('outlet');
    window.scrollTo(0, 0);
    await renderer({ outlet, route, token });
  } else {
    app.innerHTML = shellHtml(route.section);
    const outlet = document.getElementById('outlet');
    window.scrollTo(0, 0);
    await renderer({ outlet, route, token });
  }
}

function onHashChange() {
  renderRoute();
}

function registerServiceWorker() {
  // Root-scoped worker at /sw.js controls start_url "/" and scope "/".
  // Remove the earlier /static/-scoped registration if one is still present.
  if (typeof navigator.serviceWorker.getRegistrations === 'function') {
    navigator.serviceWorker
      .getRegistrations()
      .then((regs) => {
        for (const reg of regs) {
          try {
            if (new URL(reg.scope).pathname === '/static/') reg.unregister();
          } catch {
            /* ignore */
          }
        }
      })
      .catch(() => {});
  }
  navigator.serviceWorker
    .register('/sw.js', { scope: '/' })
    .then((reg) => {
      reg.addEventListener('updatefound', () => {
        const worker = reg.installing;
        if (!worker) return;
        worker.addEventListener('statechange', () => {
          // Activate an updated worker in the background; never force a reload.
          if (worker.state === 'installed' && navigator.serviceWorker.controller) {
            try {
              worker.postMessage({ type: 'SKIP_WAITING' });
            } catch {
              /* ignore */
            }
          }
        });
      });
    })
    .catch(() => {
      /* offline shell is best-effort */
    });
}

async function boot() {
  initTheme();
  if ('serviceWorker' in navigator) {
    registerServiceWorker();
  }
  window.addEventListener('poly-themechange', syncThemeButtons);
  document.addEventListener('click', (e) => {
    const btn = e.target && e.target.closest ? e.target.closest('[data-theme-toggle]') : null;
    if (!btn) return;
    toggleTheme();
  });
  initQuickAsk();
  ctx.rerender = () => renderRoute();
  setOfflineRetry(() => renderRoute());
  if (!location.hash) {
    try {
      history.replaceState(null, '', '#/home');
    } catch {
      /* ignore */
    }
  }
  window.addEventListener('hashchange', onHashChange);

  // Global TTS button delegation: [data-tts="text"] [data-lang] [data-slow]
  // All Listen/Play/Slow controls route through speakText (server Piper audio
  // first, browser speechSynthesis fallback). Buttons get a brief busy state
  // (aria-busy + .is-loading) while the first audio is fetched/started.
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-tts]');
    if (!btn || btn.disabled) return;
    const text = btn.getAttribute('data-tts');
    const code = btn.getAttribute('data-lang') || 'it';
    const slow = btn.getAttribute('data-slow') === '1';
    const baseRate = Number(ctx.settings && ctx.settings.tts_rate) || 0.9;
    const clickToken = (btn.__ttsToken = (btn.__ttsToken || 0) + 1);
    btn.classList.add('is-loading');
    btn.setAttribute('aria-busy', 'true');
    const res = await speakText(text, { langCode: code, slow, rate: baseRate });
    if (btn.isConnected && btn.__ttsToken === clickToken) {
      btn.classList.remove('is-loading');
      btn.removeAttribute('aria-busy');
    }
    const scope = btn.closest('[data-speak-root], [data-tts-scope]');
    const holder = scope && scope.querySelector('[data-voice-notice]');
    if (res && res.ok) {
      // Playback started (piper or browser fallback): clear any stale notice.
      if (holder && holder.isConnected) {
        holder.hidden = true;
        holder.textContent = '';
        holder.dataset.voiceWatch = '';
      }
      return;
    }
    const reason = res && res.reason;
    if (reason === 'cancelled') return; // superseded by a newer click/stop
    const name = langMeta(code).name;
    const msg =
      reason === 'no-voice'
        ? `No ${name} voice on this device — read the text instead.`
        : reason === 'unsupported'
        ? 'Audio is not supported in this browser — read the text instead.'
        : reason === 'error'
        ? "Couldn't play audio — try again."
        : null;
    if (!msg) return;
    if (holder) {
      holder.textContent = msg;
      holder.hidden = false;
      if (reason === 'no-voice') {
        holder.dataset.voiceWatch = code;
        watchForVoice(code, () => {
          if (holder.dataset.voiceWatch === code && holder.isConnected) {
            holder.hidden = true;
            holder.textContent = '';
          }
        });
      } else {
        holder.dataset.voiceWatch = '';
      }
    } else {
      toast(msg, reason === 'error' ? 'error' : 'info');
    }
  });

  await renderRoute();
}

boot();
