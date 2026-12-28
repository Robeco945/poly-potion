// Always-ready quick-ask tutor: select-to-ask pill + floating Tutor trigger +
// modal/bottom-sheet with quoted excerpt, question box, quick prompts,
// conversation view, follow-ups and "Open in Tutor".
import { api } from './api.js';
import { ctx } from './state.js';
import { icon } from './icons.js';
import { DAYS, LANGUAGES, lang as langMeta, langClass } from './lang.js';
import { esc } from './ui.js';

const MAX_EXCERPT = 500;
const MAX_QUESTION = 1000;
const MAX_SOURCE = 120;
const MATERIAL_SECTIONS = new Set(['home', 'today', 'core', 'lessons', 'session', 'phrasebook', 'progress', 'alphabet', 'words']);
const QUICK_CHIPS = [
  'Explain the grammar here',
  'Why this form?',
  'Translate literally',
  'Give me 2 more examples',
];
const ENGINE_FALLBACK_MSG =
  'The tutor engines are all napping right now. Your question is saved — try again in a moment.';

let initialized = false;
let overlayEl = null;
let sheetEl = null;
let pillEl = null;
let fabEl = null;
let sheet = null;
let currentSelection = null;
let lastFocused = null;
let selectionTimer = null;
let pillActivateAt = 0;

// ---- helpers ---------------------------------------------------------------

function currentRoute() {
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
  const first = parts[0] || 'home';
  if (LANGUAGES.some((l) => l.code === first)) {
    return { section: parts[1] || 'today', id: parts[2] || null, lang: first, inLanguageSpace: true };
  }
  return { section: first, id: parts[1] || null, lang: null, inLanguageSpace: false };
}

function homeMainLang() {
  if (ctx.home && ctx.home.suggested_language) return ctx.home.suggested_language;
  if (ctx.home && ctx.home.main_language) return ctx.home.main_language;
  const active =
    (ctx.settings && Array.isArray(ctx.settings.active_languages) && ctx.settings.active_languages) ||
    LANGUAGES.map((l) => l.code);
  const sched = ctx.settings && ctx.settings.schedule;
  if (sched) {
    const todayIdx = (new Date().getDay() + 6) % 7;
    for (let i = 0; i < 7; i++) {
      const key = DAYS[(todayIdx + i) % 7];
      if (sched[key] && active.includes(sched[key])) return sched[key];
    }
  }
  return active[0] || 'it';
}

function defaultLang() {
  const route = currentRoute();
  if (route.lang) return route.lang;
  if (ctx.route && ctx.route.lang) return ctx.route.lang;
  if ((route.section === 'home' || route.section === 'today') && ctx.home && ctx.home.suggested_language) {
    return ctx.home.suggested_language;
  }
  return homeMainLang();
}

function timeLabel(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function parseTutorText(text) {
  const lines = String(text || '').split(/\r?\n/);
  const romanLines = [];
  const mainLines = [];
  let romanLabel = 'Romanization';
  for (const raw of lines) {
    const line = raw.trim();
    const m = /^(romanization|pinyin)\s*:\s*(.+)$/i.exec(line);
    if (m) {
      romanLabel = m[1][0].toUpperCase() + m[1].slice(1).toLowerCase();
      romanLines.push(m[2].trim());
    } else if (line) {
      mainLines.push(line);
    }
  }
  if (!mainLines.length && romanLines.length) {
    return { main: [], roman: romanLines.join(' '), romanLabel };
  }
  return { main: mainLines.length ? mainLines : ['…'], roman: romanLines.join(' '), romanLabel };
}

function normalizeSpace(s) {
  return String(s || '').replace(/\s+/g, ' ').trim();
}

// Backend stores quick-ask user messages as an AI-facing block:
//   About: "<excerpt>"
//   Source: <source>
//   Question: <question>
// Parse it back for display so the sheet shows a clean quote + question bubble.
function parseQuickAskUserText(raw) {
  const t = String(raw || '');
  if (!/^Question: /m.test(t) || (!/^About: "/m.test(t) && !/^Source: /m.test(t))) return null;
  const lines = t.split(/\r?\n/);
  let quote = '';
  let source = '';
  let question = '';
  let mode = '';
  for (const line of lines) {
    if (line.startsWith('About: "')) {
      mode = 'quote';
      quote = line.slice(8);
    } else if (line.startsWith('Source: ')) {
      mode = 'source';
      source = line.slice(8);
    } else if (line.startsWith('Question: ')) {
      mode = 'question';
      question = line.slice(10);
    } else if (mode === 'quote') {
      quote += `\n${line}`;
    } else if (mode === 'source') {
      source += `\n${line}`;
    } else if (mode === 'question') {
      question += `\n${line}`;
    }
  }
  if (quote.endsWith('"')) quote = quote.slice(0, -1);
  return { quote: quote.trim(), source: source.trim(), question: question.trim() };
}

// Context for the always-ready trigger: the language/source of the currently
// visible material, or the home main language when no single material language
// is on screen (e.g. mixed-language phrasebook list, home, progress).
function currentContext() {
  const route = currentRoute();
  const main = defaultLang();
  const visible = (el) => !!(el && el.getClientRects().length);
  if (route.section === 'phrasebook') {
    const cards = Array.from(document.querySelectorAll('#outlet .pb-card[data-ask-lang]')).filter(visible);
    const langs = Array.from(new Set(cards.map((c) => c.getAttribute('data-ask-lang')).filter(Boolean)));
    if (langs.length === 1) {
      return { lang: langs[0], source: cards[0].getAttribute('data-ask-source') || '' };
    }
    return { lang: main, source: '' };
  }
  const askables = Array.from(document.querySelectorAll('#outlet [data-askable][data-ask-lang]')).filter(visible);
  const langs = Array.from(new Set(askables.map((a) => a.getAttribute('data-ask-lang')).filter(Boolean)));
  if (langs.length === 1) {
    const first = askables.find((a) => a.getAttribute('data-ask-lang') === langs[0]);
    return { lang: langs[0], source: first ? first.getAttribute('data-ask-source') || '' : '' };
  }
  return { lang: main, source: '' };
}

// ---- selection pill --------------------------------------------------------

function isIgnoredNode(el) {
  if (!el || !el.closest) return true;
  if (el.closest('.quickask-overlay, .quickask-pill, .quickask-fab, [data-quickask-ui]')) return true;
  if (
    el.closest(
      'input, textarea, select, [contenteditable=""], [contenteditable="true"], [contenteditable="plaintext-only"]'
    )
  ) {
    return true;
  }
  if (el.closest('[class*="chat-"]')) return true;
  return false;
}

function nodeElement(node) {
  if (!node) return null;
  if (node.nodeType === Node.ELEMENT_NODE) return node;
  return node.parentElement || null;
}

function findAskable(range, startEl, endEl) {
  if (!startEl || !endEl) return null;
  let common = range.commonAncestorContainer;
  if (common && common.nodeType === Node.TEXT_NODE) common = common.parentElement;
  let askable = common && common.closest ? common.closest('[data-askable]') : null;
  if (!askable) {
    const candidate = startEl.closest ? startEl.closest('[data-askable]') : null;
    if (candidate && candidate.contains(endEl)) askable = candidate;
  }
  if (!askable) return null;
  if (!askable.contains(startEl) || !askable.contains(endEl)) return null;
  return askable;
}

function computeSelection() {
  if (typeof window.getSelection !== 'function') return null;
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
  const text = String(selection.toString() || '')
    .replace(/\r\n?/g, '\n')
    .trim();
  const compact = text.replace(/\s+/g, ' ');
  if (compact.length < 2) return null;
  let range;
  try {
    range = selection.getRangeAt(0);
  } catch {
    return null;
  }
  const active = document.activeElement;
  if (active && active.matches && active.matches('input, textarea, select, [contenteditable="true"]')) return null;
  const startEl = nodeElement(range.startContainer);
  const endEl = nodeElement(range.endContainer);
  if (!startEl || !endEl || isIgnoredNode(startEl) || isIgnoredNode(endEl)) return null;
  const askable = findAskable(range, startEl, endEl);
  if (!askable) return null;
  const lang = askable.getAttribute('data-ask-lang') || defaultLang();
  const source = (askable.getAttribute('data-ask-source') || '').slice(0, MAX_SOURCE);
  return { text, lang, source, range };
}

function hidePill() {
  currentSelection = null;
  if (pillEl) {
    pillEl.hidden = true;
    pillEl.classList.remove('is-visible');
  }
  updateFabVisibility();
}

function showPill(sel) {
  if (!pillEl || !sel) return;
  currentSelection = { text: sel.text, lang: sel.lang, source: sel.source };
  pillEl.hidden = false;
  pillEl.classList.remove('is-visible');
  pillEl.style.visibility = 'hidden';
  pillEl.style.left = '0px';
  pillEl.style.top = '0px';
  const w = pillEl.offsetWidth || 120;
  const h = pillEl.offsetHeight || 42;
  let rect = null;
  try {
    rect = sel.range.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) {
      const rects = sel.range.getClientRects();
      if (rects && rects.length) rect = rects[0];
    }
  } catch {
    rect = null;
  }
  if (!rect || (rect.width === 0 && rect.height === 0)) {
    hidePill();
    return;
  }
  const vw = window.innerWidth || document.documentElement.clientWidth || 390;
  const vh = window.innerHeight || document.documentElement.clientHeight || 800;
  const isMobile = vw < 768;
  // Prefer just above the selection; keep clear of the mobile bottom nav/footer.
  const bottomLimit = vh - (isMobile ? 86 : 10);
  let top = rect.top - h - 10;
  if (top < 8) top = rect.bottom + 10;
  top = Math.max(8, Math.min(top, bottomLimit - h));
  let left = rect.left + rect.width / 2 - w / 2;
  left = Math.max(8, Math.min(left, vw - w - 8));
  pillEl.style.left = `${Math.round(left)}px`;
  pillEl.style.top = `${Math.round(top)}px`;
  pillEl.style.visibility = 'visible';
  pillEl.classList.add('is-visible');
  updateFabVisibility();
}

function checkSelectionNow() {
  if (sheet) {
    hidePill();
    return;
  }
  if (!pillEl) return;
  const route = currentRoute();
  if (route.section === 'tutor' || route.section === 'onboarding') {
    hidePill();
    return;
  }
  const sel = computeSelection();
  if (!sel) {
    hidePill();
    return;
  }
  showPill(sel);
}

function scheduleSelectionCheck(delay = 120) {
  clearTimeout(selectionTimer);
  selectionTimer = setTimeout(checkSelectionNow, delay);
}

function updateFabVisibility() {
  if (!fabEl) return;
  const route = currentRoute();
  const section = route.section || 'home';
  const onboarded = !ctx.settings || ctx.settings.onboarded !== false;
  const quizOpen = (section === 'core' && !!document.querySelector('#outlet .core-quiz-view')) || (section === 'alphabet' && !!document.querySelector('#outlet .alphabet-quiz-view'));
  const visible = onboarded && MATERIAL_SECTIONS.has(section) && !quizOpen && !sheet && !(pillEl && !pillEl.hidden);
  fabEl.hidden = !visible;
  fabEl.classList.toggle('is-session', section === 'session');
  fabEl.setAttribute('aria-expanded', sheet ? 'true' : 'false');
}

// ---- sheet rendering -------------------------------------------------------

function openSheet({ text = '', lang, source = '' } = {}) {
  const code = lang || defaultLang();
  lastFocused = document.activeElement && document.activeElement.focus ? document.activeElement : null;
  hidePill();
  sheet = {
    lang: code,
    source: (source || '').slice(0, MAX_SOURCE),
    initialText: String(text || '').trim(),
    question: '',
    view: 'compose',
    messages: [],
    threadId: null,
    pendingUser: null,
    sending: false,
    error: '',
    lastAction: null,
    engine: null,
    quoteText: '',
    initialQuestion: '',
    reqSeq: 0,
  };
  if (!overlayEl) createOverlay();
  overlayEl.hidden = false;
  overlayEl.innerHTML = '';
  document.body.classList.add('qa-open');
  updateFabVisibility();
  renderSheet();
}

function closeSheet({ restoreFocus = true } = {}) {
  if (!sheet) return;
  clearTimeout(selectionTimer);
  const prev = lastFocused;
  sheet = null;
  lastFocused = null;
  sheetEl = null;
  if (overlayEl) {
    overlayEl.hidden = true;
    overlayEl.innerHTML = '';
  }
  document.body.classList.remove('qa-open');
  hidePill();
  updateFabVisibility();
  if (restoreFocus && prev && typeof prev.focus === 'function' && prev.isConnected) {
    try {
      prev.focus({ preventScroll: true });
    } catch {
      /* ignore */
    }
  }
}

function excerptInfo() {
  const full = sheet ? sheet.initialText || '' : '';
  const trimmed = full.length > MAX_EXCERPT;
  return { excerpt: full.slice(0, MAX_EXCERPT), trimmed, hasText: full.trim().length > 0 };
}

function canSendInitial() {
  if (!sheet) return false;
  return !!(sheet.question.trim() || sheet.initialText.trim());
}

function composeScrollHtml() {
  const st = sheet;
  const { excerpt, trimmed, hasText } = excerptInfo();
  const quoteBlock = hasText
    ? `<div class="qa-quote-block">
        <div class="qa-quote-label">${icon('phrasebook', 14)} <span>Selected text</span></div>
        <blockquote class="qa-quote" tabindex="0">${esc(excerpt)}${trimmed ? '<span class="qa-trim-note"> … (trimmed)</span>' : ''}</blockquote>
        <div class="qa-source">${
          st.source
            ? `from <strong>${esc(st.source.slice(0, MAX_SOURCE))}</strong>`
            : 'from your material'
        }${trimmed ? ' · <span class="qa-trim-note">selection trimmed to 500 characters</span>' : ''}</div>
      </div>`
    : `<p class="qa-intro muted">Ask anything about what you\u2019re studying — grammar, a phrase, or why something is said that way.</p>`;
  return `<div class="quickask-scroll">
    ${quoteBlock}
    <div class="qa-compose-fields">
      <label class="label" for="quickask-question">Your question</label>
      <textarea id="quickask-question" class="input textarea quickask-textarea" rows="3" maxlength="${MAX_QUESTION}"
        placeholder="Ask about this — grammar, meaning, why this form…"
        aria-label="Your question for the tutor">${esc(st.question)}</textarea>
      <div class="chip-row quickask-chips" role="group" aria-label="Quick prompts — fill in your question">
        ${QUICK_CHIPS.map(
          (c) => `<button type="button" class="chip chip-btn qa-chip" data-qa-chip="${esc(c)}">${esc(c)}</button>`
        ).join('')}
      </div>
    </div>
  </div>`;
}

function composeFooterHtml() {
  const disabled = !canSendInitial();
  return `<div class="quickask-foot">
    <span class="small muted qa-foot-hint">Enter sends · Shift+Enter for a new line</span>
    <button type="button" class="btn btn-primary" data-qa-send ${disabled ? 'disabled' : ''}>${icon('send', 17)} Send question</button>
  </div>`;
}

function userBubbleInner(quote, text, source = '') {
  let q = normalizeSpace(quote || '');
  const t = String(text || '').trim();
  const tNorm = normalizeSpace(t);
  if (q && tNorm) {
    const probe = q.slice(0, Math.min(40, q.length));
    if (probe && tNorm.includes(probe)) q = '';
  }
  return `${
    q
      ? `<div class="qa-bubble-quote"><span class="qa-bubble-quote-label">Selected text</span><span class="qa-bubble-quote-text">“${esc(q)}”</span>${
          source ? `<span class="qa-bubble-quote-source">from ${esc(source.slice(0, MAX_SOURCE))}</span>` : ''
        }</div>`
      : ''
  }${t ? `<p class="qa-bubble-text">${esc(t)}</p>` : ''}`;
}

function threadMessagesInner() {
  const st = sheet;
  const msgs = st.messages || [];
  const rows = [];
  if (st.threadId) {
    rows.push(`<div class="qa-thread-bar">
      <span class="small muted">${icon('check', 14)} Saved in Tutor</span>
      <button type="button" class="btn btn-secondary btn-sm" data-qa-open-tutor>Open in Tutor ${icon('arrowRight', 15)}</button>
    </div>`);
  }
  msgs.forEach((m, idx) => {
    if (m.role === 'user') {
      let quote = idx === 0 && st.quoteText ? st.quoteText.slice(0, MAX_EXCERPT) : '';
      let source = idx === 0 ? st.source || '' : '';
      let bodyText = m.text || '';
      if (idx === 0) {
        const parsed = parseQuickAskUserText(m.text);
        if (parsed) {
          if (parsed.quote) quote = parsed.quote.slice(0, MAX_EXCERPT);
          if (parsed.source) source = parsed.source.slice(0, MAX_SOURCE);
          bodyText = parsed.question || '';
        }
      }
      rows.push(`<div class="msg-row user qa-msg">
        <div class="bubble user">${userBubbleInner(quote, bodyText, source)}</div>
        ${m.created_at ? `<div class="msg-meta">You · ${esc(timeLabel(m.created_at))}</div>` : ''}
      </div>`);
    } else {
      const parsed = parseTutorText(m.text);
      rows.push(`<div class="msg-row assistant qa-msg">
        <div class="bubble assistant">
          <div class="bubble-meta">${icon('sparkles', 14)} <span>Tutor</span>${m.engine ? `<span class="engine-badge">${esc(m.engine)}</span>` : ''}</div>
          ${parsed.main.map((p) => `<p>${esc(p)}</p>`).join('')}
          ${parsed.roman ? `<div class="roman-line roman-chat"><span class="roman-label">${esc(parsed.romanLabel)}</span> ${esc(parsed.roman)}</div>` : ''}
        </div>
        ${m.created_at ? `<div class="msg-meta">${esc(timeLabel(m.created_at))}</div>` : ''}
      </div>`);
    }
  });
  if (st.pendingUser) {
    rows.push(`<div class="msg-row user qa-msg is-pending">
      <div class="bubble user">${userBubbleInner(st.pendingUser.quote || '', st.pendingUser.text || '', st.pendingUser.quote ? st.source || '' : '')}</div>
      <div class="msg-meta">You</div>
    </div>`);
  }
  if (st.sending) {
    rows.push(`<div class="msg-row assistant typing-row qa-msg qa-typing" role="status" aria-live="polite">
      <div class="bubble assistant typing-bubble">
        <span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span>
        <span class="small muted">Tutor is thinking…</span>
      </div>
    </div>`);
  }
  if (st.error) {
    const canEdit = st.lastAction && st.lastAction.type === 'initial';
    rows.push(`<div class="qa-error" role="alert">
      ${icon('x', 18)}
      <div class="qa-error-body">
        <p class="qa-error-msg">${esc(st.error)}</p>
        <div class="qa-error-actions">
          <button type="button" class="btn btn-primary btn-sm" data-qa-retry>${icon('refresh', 15)} Retry</button>
          ${canEdit ? '<button type="button" class="btn btn-secondary btn-sm" data-qa-edit>Edit question</button>' : ''}
        </div>
      </div>
    </div>`);
  }
  return rows.join('');
}

function threadFooterHtml() {
  const st = sheet;
  if (!st.threadId) {
    if (st.sending) {
      return `<div class="quickask-foot qa-thinking-foot"><span class="small muted" role="status">Tutor is thinking… this can take a few seconds.</span></div>`;
    }
    return '';
  }
  const disabled = st.sending;
  return `<div class="quickask-foot quickask-followup">
    <div class="qa-followup-row">
      <textarea id="quickask-followup" class="input composer-input" rows="1" maxlength="${MAX_QUESTION}" placeholder="Ask a follow-up…" aria-label="Ask a follow-up question" ${disabled ? 'disabled' : ''}></textarea>
      <button type="button" class="btn btn-primary btn-send" data-qa-followup-send ${disabled ? 'disabled' : ''}>${icon('send', 17)} <span>Send</span></button>
    </div>
    <p class="tiny muted composer-hint">Enter sends · Shift+Enter for a new line</p>
  </div>`;
}

function renderSheet() {
  if (!overlayEl || !sheet) return;
  const st = sheet;
  const lm = langMeta(st.lang);
  const head = `<header class="quickask-head">
    <div class="quickask-head-text">
      <h2 id="quickask-title" class="quickask-title">Ask the tutor</h2>
      <div class="quickask-sub">
        <span class="lang-chip ${langClass(st.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>
        <span class="small muted">English explanation with ${esc(lm.name)} examples</span>
      </div>
    </div>
    <button type="button" class="icon-btn quickask-close" data-qa-close aria-label="Close quick ask" title="Close (Esc)">${icon('x', 20)}</button>
  </header>`;
  const body =
    st.view === 'compose'
      ? composeScrollHtml()
      : `<div class="qa-messages" id="qa-messages" role="log" aria-live="polite" aria-label="Quick ask conversation">${threadMessagesInner()}</div>`;
  const foot = st.view === 'compose' ? composeFooterHtml() : threadFooterHtml();
  overlayEl.innerHTML = `<div class="quickask-backdrop" data-qa-close></div>
    <div class="quickask-sheet ${langClass(st.lang)}" role="dialog" aria-modal="true" aria-labelledby="quickask-title" tabindex="-1">
      ${head}
      <div class="quickask-body">${body}</div>
      ${foot}
    </div>`;
  sheetEl = overlayEl.querySelector('.quickask-sheet');
  bindSheet();
  if (st.view === 'compose') {
    const ta = overlayEl.querySelector('#quickask-question');
    if (ta) {
      ta.focus();
      try {
        ta.setSelectionRange(ta.value.length, ta.value.length);
      } catch {
        /* ignore */
      }
    }
  } else {
    scrollMessagesBottom();
    if (sheetEl) {
      try {
        sheetEl.focus({ preventScroll: true });
      } catch {
        /* ignore */
      }
    }
  }
}

function scrollMessagesBottom() {
  if (!overlayEl) return;
  const el = overlayEl.querySelector('#qa-messages');
  if (el) el.scrollTop = el.scrollHeight;
}

function renderThreadMessages() {
  if (!overlayEl || !sheet) return;
  const el = overlayEl.querySelector('#qa-messages');
  if (!el) {
    renderSheet();
    return;
  }
  el.innerHTML = threadMessagesInner();
  bindMessages(el);
  scrollMessagesBottom();
}

function updateSendState() {
  if (!overlayEl || !sheet) return;
  const btn = overlayEl.querySelector('[data-qa-send]');
  if (btn) btn.disabled = sheet.sending || !canSendInitial();
  const q = sheet.question.trim();
  overlayEl.querySelectorAll('[data-qa-chip]').forEach((b) => {
    b.classList.toggle('is-active', b.getAttribute('data-qa-chip') === q);
  });
}

function syncFollowupComposer() {
  if (!overlayEl || !sheet) return;
  const input = overlayEl.querySelector('#quickask-followup');
  const btn = overlayEl.querySelector('[data-qa-followup-send]');
  if (!input || !btn) return;
  const disabled = !!(sheet.sending || !sheet.threadId);
  input.disabled = disabled;
  btn.disabled = disabled || !input.value.trim();
}

function autoGrow(el) {
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = `${Math.min(120, Math.max(44, el.scrollHeight))}px`;
}

// ---- actions ---------------------------------------------------------------

async function sendInitial(payload) {
  if (!sheet || sheet.sending) return;
  const reqId = ++sheet.reqSeq;
  const st = sheet;
  st.view = 'thread';
  st.sending = true;
  st.error = '';
  st.engine = null;
  st.threadId = null;
  st.messages = [];
  st.lastAction = { type: 'initial', payload };
  st.quoteText = payload.text || '';
  st.initialQuestion = payload.question || '';
  st.pendingUser = { quote: st.quoteText, text: st.initialQuestion || '' };
  renderSheet();
  let res;
  try {
    res = await api('/api/chat/quick-ask', { method: 'POST', body: payload });
  } catch (err) {
    if (!sheet || sheet !== st || sheet.reqSeq !== reqId) return;
    st.sending = false;
    const data = err && err.payload;
    if (err && err.status === 503 && data) {
      if (data.thread && data.thread.id) st.threadId = data.thread.id;
      if (data.user_message) {
        st.messages = [data.user_message];
        st.pendingUser = null;
      }
      st.error = data.message || ENGINE_FALLBACK_MSG;
    } else if (err && err.network) {
      st.error = "Can't reach Poly Potion right now — check the connection and try again.";
    } else {
      st.error = (err && err.message) || 'Could not ask the tutor right now. Please try again.';
    }
    renderSheet();
    return;
  }
  if (!sheet || sheet !== st || sheet.reqSeq !== reqId) return;
  st.sending = false;
  st.error = '';
  st.lastAction = null;
  st.threadId = (res && res.thread && res.thread.id) || st.threadId;
  st.messages = [res && res.user_message, res && res.assistant_message].filter(Boolean);
  st.pendingUser = null;
  st.engine = (res && res.engine) || (res && res.assistant_message && res.assistant_message.engine) || null;
  renderSheet();
}

async function sendFollowUp(text) {
  const st = sheet;
  if (!st || st.sending || !st.threadId) return;
  const clean = String(text || '').trim().slice(0, MAX_QUESTION);
  if (!clean) return;
  const reqId = ++st.reqSeq;
  const threadId = st.threadId;
  st.sending = true;
  st.error = '';
  st.lastAction = { type: 'followup', text: clean };
  st.pendingUser = { quote: '', text: clean };
  const input = overlayEl.querySelector('#quickask-followup');
  if (input) {
    input.value = '';
    input.style.height = '';
  }
  renderThreadMessages();
  syncFollowupComposer();
  let res;
  try {
    res = await api(`/api/chat/threads/${encodeURIComponent(threadId)}/messages`, {
      method: 'POST',
      body: { text: clean },
    });
  } catch (err) {
    if (!sheet || sheet !== st || sheet.reqSeq !== reqId) return;
    st.sending = false;
    st.pendingUser = null;
    const data = err && err.payload;
    if (err && err.status === 503 && data) {
      if (data.user_message) st.messages.push(data.user_message);
      st.error = data.message || 'The tutor engines are all napping right now. Your message is saved — try again in a moment.';
    } else if (err && err.network) {
      st.error = "Can't reach Poly Potion right now — check the connection and try again.";
    } else {
      st.error = (err && err.message) || 'Could not send your follow-up. Please try again.';
    }
    const inp = overlayEl.querySelector('#quickask-followup');
    if (inp) {
      inp.value = clean;
      autoGrow(inp);
    }
    renderThreadMessages();
    syncFollowupComposer();
    return;
  }
  if (!sheet || sheet !== st || sheet.reqSeq !== reqId) return;
  st.sending = false;
  st.error = '';
  st.lastAction = null;
  st.pendingUser = null;
  if (res.user_message) st.messages.push(res.user_message);
  if (res.assistant_message) st.messages.push(res.assistant_message);
  if (res.engine) st.engine = res.engine;
  const inp = overlayEl.querySelector('#quickask-followup');
  if (inp) {
    inp.value = '';
    inp.style.height = '';
  }
  renderThreadMessages();
  syncFollowupComposer();
  const fi = overlayEl.querySelector('#quickask-followup');
  if (fi && !fi.disabled) fi.focus();
}

function triggerSendInitial() {
  if (!sheet || sheet.sending) return;
  const q = (sheet.question || '').trim().slice(0, MAX_QUESTION);
  const { excerpt, hasText } = excerptInfo();
  if (!q && !hasText) {
    const ta = overlayEl && overlayEl.querySelector('#quickask-question');
    if (ta) ta.focus();
    return;
  }
  const payload = { lang: sheet.lang };
  if (hasText && excerpt) payload.text = excerpt;
  if (q) payload.question = q;
  if (sheet.source) payload.source = sheet.source.slice(0, MAX_SOURCE);
  sendInitial(payload);
}

function applyChip(chipText) {
  if (!sheet || sheet.sending) return;
  const ta = overlayEl.querySelector('#quickask-question');
  sheet.question = chipText;
  if (ta) {
    ta.value = chipText;
    ta.focus();
    try {
      ta.setSelectionRange(ta.value.length, ta.value.length);
    } catch {
      /* ignore */
    }
  }
  updateSendState();
}

function retryLast() {
  if (!sheet || sheet.sending || !sheet.lastAction) return;
  const action = sheet.lastAction;
  if (action.type === 'initial') sendInitial(action.payload);
  else if (action.type === 'followup') sendFollowUp(action.text);
}

function backToCompose() {
  if (!sheet) return;
  const fromAction =
    sheet.lastAction && sheet.lastAction.type === 'initial' ? (sheet.lastAction.payload.question || '') : '';
  sheet.view = 'compose';
  sheet.messages = [];
  sheet.pendingUser = null;
  sheet.threadId = null;
  sheet.sending = false;
  sheet.error = '';
  sheet.lastAction = null;
  sheet.question = fromAction || sheet.initialQuestion || sheet.question || '';
  renderSheet();
}

function openInTutor() {
  if (!sheet || !sheet.threadId) return;
  const id = sheet.threadId;
  closeSheet({ restoreFocus: false });
  ctx.navigate(`#/tutor/${encodeURIComponent(id)}`);
}

// ---- binding ---------------------------------------------------------------

function bindMessages(root) {
  if (!root) return;
  root.querySelectorAll('[data-qa-retry]').forEach((b) => b.addEventListener('click', retryLast));
  root.querySelectorAll('[data-qa-edit]').forEach((b) => b.addEventListener('click', backToCompose));
  root.querySelectorAll('[data-qa-open-tutor]').forEach((b) => b.addEventListener('click', openInTutor));
}

function bindSheet() {
  if (!overlayEl) return;
  overlayEl.querySelectorAll('[data-qa-close]').forEach((el) =>
    el.addEventListener('click', () => closeSheet())
  );
  overlayEl.querySelectorAll('[data-qa-chip]').forEach((b) =>
    b.addEventListener('click', () => applyChip(b.getAttribute('data-qa-chip') || ''))
  );
  const ta = overlayEl.querySelector('#quickask-question');
  if (ta) {
    ta.addEventListener('input', () => {
      if (!sheet) return;
      sheet.question = ta.value;
      updateSendState();
    });
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        triggerSendInitial();
      }
    });
  }
  overlayEl.querySelectorAll('[data-qa-send]').forEach((b) => b.addEventListener('click', triggerSendInitial));
  const msgRoot = overlayEl.querySelector('#qa-messages');
  if (msgRoot) bindMessages(msgRoot);
  const fi = overlayEl.querySelector('#quickask-followup');
  const fbtn = overlayEl.querySelector('[data-qa-followup-send]');
  if (fi) {
    fi.addEventListener('input', () => {
      autoGrow(fi);
      syncFollowupComposer();
    });
    fi.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        const text = fi.value.trim();
        if (text && sheet && !sheet.sending) sendFollowUp(text);
      }
    });
  }
  if (fbtn) {
    fbtn.addEventListener('click', () => {
      if (!sheet || sheet.sending) return;
      const input = overlayEl.querySelector('#quickask-followup');
      const text = input ? input.value.trim() : '';
      if (!text) {
        if (input) input.focus();
        return;
      }
      sendFollowUp(text);
    });
  }
  if (sheet && sheet.view !== 'compose') syncFollowupComposer();
}

// ---- global listeners / init ----------------------------------------------

function createOverlay() {
  overlayEl = document.createElement('div');
  overlayEl.id = 'quickask-overlay';
  overlayEl.className = 'quickask-overlay';
  overlayEl.hidden = true;
  overlayEl.setAttribute('data-quickask-ui', '');
  document.body.appendChild(overlayEl);
}

function createPill() {
  pillEl = document.createElement('button');
  pillEl.type = 'button';
  pillEl.id = 'quickask-pill';
  pillEl.className = 'quickask-pill';
  pillEl.hidden = true;
  pillEl.setAttribute('data-quickask-ui', '');
  pillEl.setAttribute('aria-label', 'Ask tutor about the selected text');
  pillEl.innerHTML = `${icon('sparkles', 15)} <span>Ask tutor</span>`;
  const activate = (e) => {
    if (e) {
      e.preventDefault();
      e.stopPropagation();
    }
    const now = Date.now();
    if (now - pillActivateAt < 350) return;
    pillActivateAt = now;
    const sel = currentSelection;
    if (!sel) return;
    const payload = { text: sel.text, lang: sel.lang, source: sel.source };
    openSheet(payload);
    try {
      const s = window.getSelection();
      if (s && s.removeAllRanges) s.removeAllRanges();
    } catch {
      /* ignore */
    }
  };
  pillEl.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    e.stopPropagation();
  });
  pillEl.addEventListener('mousedown', (e) => {
    e.preventDefault();
  });
  pillEl.addEventListener('touchstart', (e) => e.preventDefault(), { passive: false });
  pillEl.addEventListener('touchend', activate, { passive: false });
  pillEl.addEventListener('click', activate);
  document.body.appendChild(pillEl);
}

function createFab() {
  fabEl = document.createElement('button');
  fabEl.type = 'button';
  fabEl.id = 'quickask-fab';
  fabEl.className = 'quickask-fab';
  fabEl.hidden = true;
  fabEl.setAttribute('data-quickask-ui', '');
  fabEl.setAttribute('aria-label', 'Ask the tutor about this material');
  fabEl.setAttribute('aria-expanded', 'false');
  fabEl.title = 'Ask the tutor';
  fabEl.innerHTML = `${icon('sparkles', 18)} <span>Ask tutor</span>`;
  fabEl.addEventListener('click', () => {
    const c = currentContext();
    openSheet({ text: '', lang: c.lang, source: c.source });
  });
  document.body.appendChild(fabEl);
}

function onKeydown(e) {
  if (sheet) {
    if (e.key === 'Escape') {
      e.preventDefault();
      closeSheet();
      return;
    }
    if (e.key === 'Tab' && sheetEl) {
      const focusables = Array.from(
        sheetEl.querySelectorAll(
          'button:not([disabled]), textarea:not([disabled]), input:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => el.getClientRects().length > 0);
      if (!focusables.length) {
        e.preventDefault();
        sheetEl.focus();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === first || active === sheetEl)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && active === last) {
        e.preventDefault();
        first.focus();
      } else if (!sheetEl.contains(active)) {
        e.preventDefault();
        first.focus();
      }
    }
    return;
  }
  if (e.key === 'Escape' && pillEl && !pillEl.hidden) hidePill();
}

export function initQuickAsk() {
  if (initialized) return;
  initialized = true;
  createOverlay();
  createPill();
  createFab();

  const inUi = (target) =>
    !!(target && target.closest && target.closest('.quickask-pill, .quickask-fab, .quickask-overlay, [data-quickask-ui]'));

  document.addEventListener(
    'mouseup',
    (e) => {
      if (sheet || inUi(e.target)) return;
      scheduleSelectionCheck(80);
    },
    true
  );
  document.addEventListener(
    'touchend',
    (e) => {
      if (sheet || inUi(e.target)) return;
      scheduleSelectionCheck(150);
    },
    { capture: true, passive: true }
  );
  document.addEventListener(
    'keyup',
    (e) => {
      if (sheet || e.key === 'Escape') return;
      scheduleSelectionCheck(120);
    },
    true
  );
  document.addEventListener('selectionchange', () => {
    if (sheet) {
      hidePill();
      return;
    }
    scheduleSelectionCheck(120);
  });
  document.addEventListener(
    'pointerdown',
    (e) => {
      if (sheet) return;
      if (inUi(e.target)) return;
      hidePill();
    },
    true
  );
  document.addEventListener(
    'touchstart',
    (e) => {
      if (sheet) return;
      if (inUi(e.target)) return;
      hidePill();
    },
    { capture: true, passive: true }
  );
  window.addEventListener(
    'scroll',
    () => {
      if (pillEl && !pillEl.hidden) hidePill();
    },
    true
  );
  window.addEventListener('resize', () => {
    if (pillEl && !pillEl.hidden) hidePill();
  });
  document.addEventListener('keydown', onKeydown);
  window.addEventListener('hashchange', () => {
    if (sheet) closeSheet({ restoreFocus: false });
    hidePill();
    updateFabVisibility();
  });
  window.addEventListener('poly-quickask-refresh', updateFabVisibility);
  updateFabVisibility();
}
