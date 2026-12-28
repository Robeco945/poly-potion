// Appearance preference (System / Light / Dark). UI-only localStorage pref —
// never server progress. Applies data-theme on <html>, meta theme-color and
// follows prefers-color-scheme live while on System.
export const THEME_KEY = 'poly-potion-theme';
export const THEME_CHANGE_EVENT = 'poly-themechange';
export const THEME_META_LIGHT = '#fbf7f4';
export const THEME_META_DARK = '#1a151d';

let initialized = false;
let darkMedia = null;

export function normalizeThemePref(value) {
  return value === 'light' || value === 'dark' ? value : 'auto';
}

export function getThemePref() {
  try {
    return normalizeThemePref(localStorage.getItem(THEME_KEY));
  } catch {
    return 'auto';
  }
}

export function systemPrefersDark() {
  try {
    return !!(typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  } catch {
    return false;
  }
}

export function resolveTheme(pref) {
  const p = normalizeThemePref(pref == null ? getThemePref() : pref);
  return p === 'dark' || (p === 'auto' && systemPrefersDark()) ? 'dark' : 'light';
}

export function resolvedTheme() {
  if (typeof document === 'undefined') return 'light';
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

export function themePrefLabel(pref) {
  const p = normalizeThemePref(pref);
  return p === 'dark' ? 'Dark' : p === 'light' ? 'Light' : 'System';
}

export function applyTheme(pref, { persist = false, silent = false } = {}) {
  const p = normalizeThemePref(pref);
  const resolved = resolveTheme(p);
  if (typeof document !== 'undefined') {
    const root = document.documentElement;
    root.dataset.theme = resolved;
    root.dataset.themePref = p;
    root.style.colorScheme = resolved;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', resolved === 'dark' ? THEME_META_DARK : THEME_META_LIGHT);
    const scheme = document.querySelector('meta[name="color-scheme"]');
    if (scheme) scheme.setAttribute('content', resolved);
  }
  if (persist) {
    try {
      localStorage.setItem(THEME_KEY, p);
    } catch {
      /* ignore storage failures */
    }
  }
  if (!silent && typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    try {
      window.dispatchEvent(new CustomEvent(THEME_CHANGE_EVENT, { detail: { pref: p, theme: resolved } }));
    } catch {
      /* ignore */
    }
  }
  return { pref: p, theme: resolved };
}

export function setThemePref(pref) {
  return applyTheme(pref, { persist: true });
}

export function toggleTheme() {
  const next = resolvedTheme() === 'dark' ? 'light' : 'dark';
  return setThemePref(next);
}

export function initTheme() {
  if (initialized) {
    applyTheme(getThemePref(), { persist: false, silent: true });
    return;
  }
  initialized = true;
  try {
    darkMedia = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  } catch {
    darkMedia = null;
  }
  applyTheme(getThemePref(), { persist: false, silent: true });
  const onSystemChange = () => {
    if (getThemePref() === 'auto') applyTheme('auto', { persist: false });
  };
  if (darkMedia) {
    if (typeof darkMedia.addEventListener === 'function') darkMedia.addEventListener('change', onSystemChange);
    else if (typeof darkMedia.addListener === 'function') darkMedia.addListener(onSystemChange);
  }
  if (typeof window !== 'undefined') {
    window.addEventListener('storage', (e) => {
      if (e && e.key === THEME_KEY) applyTheme(getThemePref(), { persist: false });
    });
  }
}
