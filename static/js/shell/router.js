// Hash router: canonical route parsing, legacy redirects, last-lang memory.
// Canonicalisation is pure (returns the final hash); callers replaceState so
// Back never loops through legacy aliases.

export const LANG_CODES = ['it', 'fi', 'ru', 'uk', 'zh'];
const LANG_SET = new Set(LANG_CODES);
export const LAST_LANG_KEY = 'poly-potion-last-lang';
const WEEKDAY_KEYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];

export function isLangCode(code) {
  return LANG_SET.has(code);
}

export function getLastLang() {
  try {
    const value = localStorage.getItem(LAST_LANG_KEY);
    return isLangCode(value) ? value : null;
  } catch {
    return null;
  }
}

export function setLastLang(code) {
  if (!isLangCode(code)) return;
  try {
    localStorage.setItem(LAST_LANG_KEY, code);
  } catch {
    /* storage unavailable */
  }
}

export function weekdayKey(date = new Date()) {
  return WEEKDAY_KEYS[date.getDay()] || 'mon';
}

// <L>: valid last-lang, else (today's scheduled language if active), else
// first active language, else 'it'.
export function fallbackLang(settings) {
  const last = getLastLang();
  if (last) return last;
  const active =
    settings && Array.isArray(settings.active_languages)
      ? settings.active_languages.filter(isLangCode)
      : [];
  const schedule = settings && settings.schedule;
  if (schedule) {
    const scheduled = schedule[weekdayKey()];
    if (isLangCode(scheduled) && active.includes(scheduled)) return scheduled;
  }
  if (active.length) return active[0];
  return 'it';
}

function safeDecode(segment) {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

function parseParts(rawHash) {
  const raw = String(rawHash || '').replace(/^#\/?/, '');
  return raw.split('/').filter(Boolean).map(safeDecode);
}

function globalRoute(name) {
  return {
    hash: `#/${name}`,
    route: { name, lang: null, id: null, space: false },
  };
}

function langRoute(lang, name, id = null) {
  let hash;
  if (name === 'today') hash = `#/${lang}`;
  else if (name === 'lessons' && id) hash = `#/${lang}/lessons/${encodeURIComponent(id)}`;
  else if (name === 'tutor' && id) hash = `#/${lang}/tutor/${encodeURIComponent(id)}`;
  else hash = `#/${lang}/${name}`;
  return {
    hash,
    route: { name, lang, id: id || null, space: true },
  };
}

// Resolve any raw hash to { hash, route, changed }. `changed` is true when the
// raw hash is a legacy alias / non-canonical form and should be replaced.
export function resolveRoute(rawHash, settings) {
  const parts = parseParts(rawHash);
  let target;

  if (!parts.length) {
    target = globalRoute('home');
  } else {
    const first = parts[0];
    const rest = parts.slice(1);
    if (first === 'home') target = globalRoute('home');
    else if (first === 'languages') target = globalRoute('home');
    else if (first === 'progress' && !rest.length) target = globalRoute('progress');
    else if (first === 'settings' && !rest.length) target = globalRoute('settings');
    else if (first === 'session' && !rest.length) target = globalRoute('session');
    else if (first === 'onboarding' && !rest.length) target = globalRoute('onboarding');
    else if (first === 'lessons') {
      const lang = fallbackLang(settings);
      if (rest.length === 1) target = langRoute(lang, 'lessons', rest[0]);
      else if (!rest.length) target = langRoute(lang, 'lessons');
      else target = globalRoute('home');
    } else if (first === 'core') {
      if (!rest.length) target = langRoute(fallbackLang(settings), 'core');
      else if (rest.length === 1 && isLangCode(rest[0])) target = langRoute(rest[0], 'core');
      else target = globalRoute('home');
    } else if (first === 'phrasebook' && !rest.length) {
      target = langRoute(fallbackLang(settings), 'phrasebook');
    } else if (first === 'tutor') {
      const lang = fallbackLang(settings);
      if (!rest.length) target = langRoute(lang, 'tutor');
      else if (rest.length === 1) target = langRoute(lang, 'tutor', rest[0]);
      else target = globalRoute('home');
    } else if (first === 'alphabet') {
      const fallback = fallbackLang(settings);
      if (!rest.length) {
        target = langRoute(fallback === 'ru' || fallback === 'uk' ? fallback : 'ru', 'alphabet');
      } else if (rest.length === 1) {
        const code = rest[0];
        if (code === 'ru' || code === 'uk') target = langRoute(code, 'alphabet');
        else if (isLangCode(code)) target = langRoute(code, 'lessons');
        else target = globalRoute('home');
      } else {
        target = globalRoute('home');
      }
    } else if (isLangCode(first)) {
      const lang = first;
      if (!rest.length) {
        target = langRoute(lang, 'today');
      } else if (rest.length === 1) {
        const sub = rest[0];
        if (sub === 'lessons') target = langRoute(lang, 'lessons');
        else if (sub === 'core') target = langRoute(lang, 'core');
        else if (sub === 'phrasebook') target = langRoute(lang, 'phrasebook');
        else if (sub === 'words') target = langRoute(lang, 'words');
        else if (sub === 'tutor') target = langRoute(lang, 'tutor');
        else if (sub === 'alphabet') {
          target = lang === 'ru' || lang === 'uk' ? langRoute(lang, 'alphabet') : langRoute(lang, 'lessons');
        } else target = globalRoute('home');
      } else if (rest.length === 2) {
        const [sub, id] = rest;
        if (sub === 'lessons') target = langRoute(lang, 'lessons', id);
        else if (sub === 'tutor') target = langRoute(lang, 'tutor', id);
        else target = globalRoute('home');
      } else {
        target = globalRoute('home');
      }
    } else {
      target = globalRoute('home');
    }
  }

  if (target.route.lang) setLastLang(target.route.lang);
  const changed = String(rawHash || '') !== target.hash;
  return { hash: target.hash, route: target.route, changed };
}
