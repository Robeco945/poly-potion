// App shell + route rendering for global, language-space and focus screens.
import { api } from '../shared/api.js';
import { ctx } from '../shared/state.js';
import { brandMark, icon } from '../shared/icons.js';
import { LANGUAGES, langClass } from '../shared/lang.js';
import { hideOffline, setOfflineRetry, showOffline, toast } from '../shared/ui.js';
import { resolvedTheme } from '../shared/theme.js';
import { stopListening, stopSpeaking } from '../shared/speech.js';
import { resolveRoute } from './router.js';
import { renderHub } from '../features/home/hub.js';
import { renderToday } from '../features/home/today.js';
import { renderCore } from '../features/core/view.js';
import { renderAlphabet } from '../features/alphabet/view.js';
import { renderOnboarding } from '../features/onboarding/view.js';
import { renderSession } from '../features/session/view.js';
import { renderLessons } from '../features/lessons/view.js';
import { renderPhrasebook } from '../features/phrasebook/view.js';
import { renderTutor } from '../features/tutor/view.js';
import { renderProgress } from '../features/progress/view.js';
import { renderSettings } from '../features/settings/view.js';
import { renderWords } from '../features/words/view.js';

const LANG_TABS = [
  { id: 'today', label: 'Today', icon: 'home', path: '' },
  { id: 'lessons', label: 'Lessons', icon: 'lessons', path: 'lessons' },
  { id: 'core', label: 'Core', icon: 'core', path: 'core' },
  { id: 'phrasebook', label: 'Phrasebook', icon: 'phrasebook', path: 'phrasebook' },
  { id: 'tutor', label: 'Tutor', icon: 'tutor', path: 'tutor' },
];

const FOCUS = new Set(['onboarding', 'session']);

const SCREENS = {
  home: renderHub,
  today: renderToday,
  lessons: renderLessons,
  core: renderCore,
  phrasebook: renderPhrasebook,
  words: renderWords,
  tutor: renderTutor,
  alphabet: renderAlphabet,
  progress: renderProgress,
  settings: renderSettings,
  session: renderSession,
  onboarding: renderOnboarding,
};

function replaceHashOnly(hash) {
  try {
    history.replaceState(null, '', hash);
  } catch {
    location.hash = hash;
  }
}

function themeToggleHtml() {
  const dark = resolvedTheme() === 'dark';
  const label = dark ? 'Switch to light mode' : 'Switch to dark mode';
  return `<button type="button" class="icon-btn topbar-theme" data-theme-toggle aria-label="${label}" title="${label}">${icon(dark ? 'sun' : 'moon', 19)}</button>`;
}

function settingsGearHtml(route) {
  const active = route.name === 'settings';
  return `<a class="icon-btn topbar-settings${active ? ' is-active' : ''}" href="#/settings" aria-label="Settings" title="Settings"${active ? ' aria-current="page"' : ''}>${icon('settings', 21)}</a>`;
}

function brandHtml() {
  return `<a class="brand" href="#/home" aria-label="Poly Potion home">
    ${brandMark(34)}
    <span class="brand-name">Poly Potion</span>
  </a>`;
}

function globalNavHtml(route) {
  const homeActive = route.name === 'home';
  const progressActive = route.name === 'progress';
  return `<nav class="topnav" aria-label="Primary">
    <a class="topnav-link${homeActive ? ' is-active' : ''}" href="#/home"${homeActive ? ' aria-current="page"' : ''}>${icon('home', 18)}<span>Home</span></a>
    <a class="topnav-link${progressActive ? ' is-active' : ''}" href="#/progress"${progressActive ? ' aria-current="page"' : ''}>${icon('progress', 18)}<span>Progress</span></a>
  </nav>`;
}

function activeLangTab(route) {
  if (route.name === 'today') return 'today';
  if (route.name === 'lessons' || route.name === 'alphabet') return 'lessons';
  if (route.name === 'core') return 'core';
  if (route.name === 'phrasebook') return 'phrasebook';
  if (route.name === 'tutor') return 'tutor';
  return null;
}

function langTabHref(lang, tab) {
  return tab.path ? `#/${lang}/${tab.path}` : `#/${lang}`;
}

function langTopnavHtml(route) {
  const active = activeLangTab(route);
  const links = LANG_TABS.map((tab) => {
    const on = tab.id === active;
    return `<a class="topnav-link${on ? ' is-active' : ''}" href="${langTabHref(route.lang, tab)}"${on ? ' aria-current="page"' : ''}>${icon(tab.icon, 18)}<span>${tab.label}</span></a>`;
  }).join('');
  return `<nav class="topnav" aria-label="Primary">${links}</nav>`;
}

function langBottomnavHtml(route) {
  const active = activeLangTab(route);
  const links = LANG_TABS.map((tab) => {
    const on = tab.id === active;
    return `<a class="nav-item${on ? ' is-active' : ''}" href="${langTabHref(route.lang, tab)}"${on ? ' aria-current="page"' : ''}>${icon(tab.icon, 22)}<span>${tab.label}</span></a>`;
  }).join('');
  return `<nav class="bottomnav lang-bottomnav" aria-label="Primary mobile">${links}</nav>`;
}

function switchHref(route, target) {
  switch (route.name) {
    case 'today':
      return `#/${target}`;
    case 'lessons':
      return `#/${target}/lessons`;
    case 'core':
      return `#/${target}/core`;
    case 'phrasebook':
      return `#/${target}/phrasebook`;
    case 'words':
      return `#/${target}/words`;
    case 'tutor':
      return `#/${target}/tutor`;
    case 'alphabet':
      return target === 'ru' || target === 'uk' ? `#/${target}/alphabet` : `#/${target}/lessons`;
    default:
      return `#/${target}`;
  }
}

function langSpaceBarHtml(route) {
  const chips = LANGUAGES.map((l) => {
    const active = l.code === route.lang;
    const href = switchHref(route, l.code);
    return `<a class="lang-chip lang-switch-chip lang-${l.code}${active ? ' is-active' : ''}" data-switch-lang="${l.code}" href="${href}" aria-label="${l.name}"${active ? ' aria-current="page"' : ''}>
      <span class="lang-dot" aria-hidden="true"></span>
      <span class="chip-label-full">${l.native}</span>
      <span class="chip-label-short">${l.short}</span>
    </a>`;
  }).join('');
  return `<div class="lang-space-bar" role="navigation" aria-label="Language switcher">
    <div class="lang-space-bar-inner">
      <a class="link-btn lang-bar-all" href="#/home" aria-label="All languages">
        ${icon('home', 17)}
        <span class="lang-bar-all-full">All languages</span>
        <span class="lang-bar-all-short">All</span>
      </a>
      ${chips}
    </div>
  </div>`;
}

function shellHtml(route) {
  if (route.space) {
    return `<div class="app-shell app-shell-language ${langClass(route.lang)}">
      <header class="topbar">
        <div class="topbar-inner">
          ${brandHtml()}
          ${langTopnavHtml(route)}
          ${themeToggleHtml()}
          ${settingsGearHtml(route)}
        </div>
      </header>
      ${langSpaceBarHtml(route)}
      <main id="outlet" class="outlet" tabindex="-1"></main>
      ${langBottomnavHtml(route)}
    </div>`;
  }
  return `<div class="app-shell app-shell-global">
    <header class="topbar">
      <div class="topbar-inner">
        ${brandHtml()}
        ${globalNavHtml(route)}
        ${themeToggleHtml()}
        ${settingsGearHtml(route)}
      </div>
    </header>
    <main id="outlet" class="outlet" tabindex="-1"></main>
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

  const resolved = resolveRoute(location.hash, ctx.settings);
  if (resolved.changed) replaceHashOnly(resolved.hash);
  let route = resolved.route;

  if (!ctx.settings.onboarded && route.name !== 'onboarding') {
    replaceHashOnly('#/onboarding');
    route = { name: 'onboarding', lang: null, id: null, space: false };
  } else if (ctx.settings.onboarded && route.name === 'onboarding') {
    replaceHashOnly('#/home');
    route = { name: 'home', lang: null, id: null, space: false };
  }
  ctx.route = route;

  const boot = document.getElementById('boot-loader');
  if (boot) boot.remove();

  const app = document.getElementById('app');
  const renderer = SCREENS[route.name];
  if (!renderer) {
    replaceHashOnly('#/home');
    ctx.route = { name: 'home', lang: null, id: null, space: false };
    app.innerHTML = shellHtml(ctx.route);
    const outlet = document.getElementById('outlet');
    window.scrollTo(0, 0);
    await renderHub({ outlet, token });
  } else if (FOCUS.has(route.name)) {
    app.innerHTML = '<div class="focus-outlet" id="outlet"></div>';
    const outlet = document.getElementById('outlet');
    window.scrollTo(0, 0);
    await renderer({ outlet, route, token });
  } else {
    app.innerHTML = shellHtml(route);
    const outlet = document.getElementById('outlet');
    window.scrollTo(0, 0);
    await renderer({ outlet, route, token });
  }
  if (ctx.isActive(token)) {
    try {
      window.dispatchEvent(new Event('poly-quickask-refresh'));
    } catch {
      /* ignore */
    }
  }
}

export async function initShell() {
  ctx.rerender = () => renderRoute();
  setOfflineRetry(() => renderRoute());
  window.addEventListener('hashchange', () => {
    renderRoute();
  });
  await renderRoute();
  return renderRoute;
}

