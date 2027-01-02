// Device-local quiz preferences (question count + Core mode) and shared count chips.
export const QUIZ_PREFS_KEY = 'poly-potion-quiz-prefs';

const COUNTS = [5, 10, 15, 20];
const CORE_MODES = ['mixed', 'meaning', 'build', 'type_meaning', 'type_target'];
const DRILL_MODES = ['mixed', 'type_meaning', 'type_target'];
const WORD_DIRECTIONS = ['to_meaning', 'to_target', 'both'];
const WORD_FORMATS = ['type', 'mc'];
const COUNT_SCOPES = ['drill', 'production', 'core', 'alphabet', 'words'];

const DEFAULTS = {
  core: { count: 10, mode: 'mixed' },
  drill: { count: 10, mode: 'mixed' },
  production: { count: 10 },
  alphabet: { count: 10 },
  words: { count: 10, direction: 'to_meaning', format: 'type', include_started: false, include_phrases: false },
};

function isPlainObject(value) {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function validCount(value) {
  return typeof value === 'number' && COUNTS.includes(value);
}

function validWordsCount(value) {
  return validCount(value) || value === 'all';
}

function validMember(value, allowed) {
  return typeof value === 'string' && allowed.includes(value);
}

function sanitizeScope(scope, raw) {
  const base = DEFAULTS[scope];
  const src = isPlainObject(raw) ? raw : {};
  const out = {};
  if ('count' in base) {
    const ok = scope === 'words' ? validWordsCount(src.count) : validCount(src.count);
    out.count = ok ? src.count : base.count;
  }
  if ('mode' in base) {
    const allowedModes = scope === 'drill' ? DRILL_MODES : CORE_MODES;
    out.mode = validMember(src.mode, allowedModes) ? src.mode : base.mode;
  }
  if ('direction' in base) out.direction = validMember(src.direction, WORD_DIRECTIONS) ? src.direction : base.direction;
  if ('format' in base) out.format = validMember(src.format, WORD_FORMATS) ? src.format : base.format;
  if ('include_started' in base) {
    out.include_started = typeof src.include_started === 'boolean' ? src.include_started : base.include_started;
  }
  if ('include_phrases' in base) {
    out.include_phrases = typeof src.include_phrases === 'boolean' ? src.include_phrases : base.include_phrases;
  }
  return out;
}

function writePrefs(all) {
  try {
    localStorage.setItem(QUIZ_PREFS_KEY, JSON.stringify(all));
  } catch {
    /* storage unavailable — in-memory selection still applies for this view */
  }
}

export function getQuizPrefs() {
  let parsed = null;
  try {
    const raw = localStorage.getItem(QUIZ_PREFS_KEY);
    if (raw) parsed = JSON.parse(raw);
  } catch {
    parsed = null;
  }
  const src = isPlainObject(parsed) ? parsed : {};
  return {
    core: sanitizeScope('core', src.core),
    drill: sanitizeScope('drill', src.drill),
    production: sanitizeScope('production', src.production),
    alphabet: sanitizeScope('alphabet', src.alphabet),
    words: sanitizeScope('words', src.words),
  };
}

export function getQuizCount(scope) {
  if (!COUNT_SCOPES.includes(scope)) return 10;
  const prefs = getQuizPrefs();
  const count = prefs[scope] && prefs[scope].count;
  return validCount(count) ? count : 10;
}

export function setQuizCount(scope, count) {
  if (!COUNT_SCOPES.includes(scope) || !validCount(count)) {
    return COUNT_SCOPES.includes(scope) ? getQuizCount(scope) : 10;
  }
  const all = getQuizPrefs();
  all[scope].count = count;
  writePrefs(all);
  return all[scope].count;
}

export function getCoreMode() {
  const mode = getQuizPrefs().core.mode;
  return validMember(mode, CORE_MODES) ? mode : 'mixed';
}

export function setCoreMode(mode) {
  if (!validMember(mode, CORE_MODES)) return getCoreMode();
  const all = getQuizPrefs();
  all.core.mode = mode;
  writePrefs(all);
  return all.core.mode;
}

export function getDrillMode() {
  const mode = getQuizPrefs().drill.mode;
  return validMember(mode, DRILL_MODES) ? mode : 'mixed';
}

export function setDrillMode(mode) {
  if (!validMember(mode, DRILL_MODES)) return getDrillMode();
  const all = getQuizPrefs();
  all.drill.mode = mode;
  writePrefs(all);
  return all.drill.mode;
}

export function getWordsPrefs() {
  return getQuizPrefs().words;
}

export function updateWordsPrefs(patch) {
  const all = getQuizPrefs();
  all.words = sanitizeScope('words', { ...all.words, ...(isPlainObject(patch) ? patch : {}) });
  writePrefs(all);
  return all.words;
}

export function countChipsHtml(scope, selectedCount, opts = {}) {
  const safeScope = COUNT_SCOPES.includes(scope) ? scope : 'drill';
  const includeAll = !!(opts && opts.includeAll);
  const isAll = includeAll && selectedCount === 'all';
  const numericCount = Number(selectedCount);
  const selected = isAll ? 'all' : COUNTS.includes(numericCount) ? numericCount : 10;
  const disabled = opts && opts.disabled ? ' disabled' : '';
  const extraClass = opts && typeof opts.className === 'string' && opts.className.trim() ? ` ${opts.className.trim()}` : '';
  const buttons = COUNTS.map((n) => {
    const on = n === selected;
    return `<button type="button" class="chip chip-btn quiz-count-chip${on ? ' is-active' : ''}" data-${safeScope}-count="${n}" aria-pressed="${on}"${disabled}>${n}</button>`;
  }).join('');
  const allButton = includeAll
    ? `<button type="button" class="chip chip-btn quiz-count-chip${isAll ? ' is-active' : ''}" data-${safeScope}-count="all" aria-pressed="${isAll}"${disabled}>All</button>`
    : '';
  return `<div class="chip-row quiz-count-row ${safeScope}-count-row${extraClass}" role="group" aria-label="Number of questions"><span class="small muted quiz-count-label">Questions</span>${buttons}${allButton}</div>`;
}

export function updateCountChipsDom(container, scope, selectedCount) {
  if (!container || !COUNT_SCOPES.includes(scope)) return;
  const wantAll = selectedCount === 'all';
  const selected = Number(selectedCount);
  container.querySelectorAll(`[data-${scope}-count]`).forEach((btn) => {
    const raw = btn.getAttribute(`data-${scope}-count`);
    const on = raw === 'all' ? wantAll : !wantAll && Number(raw) === selected;
    btn.classList.toggle('is-active', on);
    btn.setAttribute('aria-pressed', String(on));
  });
}
