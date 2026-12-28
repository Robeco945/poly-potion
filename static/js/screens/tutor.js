import { api, qs } from '../shared/api.js';
import { ctx } from '../shared/state.js';
import { icon } from '../shared/icons.js';
import { LANGUAGES, formatDate, lang as langMeta, langClass } from '../shared/lang.js';
import { speakTextChunked, userMessageSpeakable } from '../shared/tutorvoice.js';
import { recognitionSupported, stopListening, stopSpeaking } from '../shared/speech.js';
import { listenUtterance } from '../shared/voicecapture.js';
import {
  confirmDialog,
  esc,
  setButtonLoading,
  showLoadError,
  showOffline,
  spinner,
  toast,
} from '../shared/ui.js';

let flash = null; // { threadId, message } passed from new-chat creation to chat view
let pendingVoiceThreadId = null; // open this newly created thread with voice chat ON
let tutorVoiceAbort = null;
const PENDING_USER_KEY = '__pending_user__';
const TRANSLATE_ERROR = 'Translation unavailable — try again.';
const MEMORY_KIND_LABELS = { quick_ask: 'Quick ask', chat: 'Chat', note: 'Note' };

function memoryKindLabel(kind) {
  return MEMORY_KIND_LABELS[kind] || kind || 'Note';
}

function tutorVoiceErrorText(code, langName) {
  switch (String(code || '')) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Microphone permission was blocked — allow the mic or type instead.';
    case 'no-speech':
    case 'no-speech-timeout':
    case 'no-result':
    case 'aborted':
      return "I didn't catch that — tap the mic and try again.";
    case 'language-not-supported':
      return `Speech recognition doesn't support ${langName} on this device — use Chrome on Android or type instead.`;
    case 'audio-capture':
      return 'No microphone available — type instead.';
    case 'network':
      return "Speech recognition can't reach its service — try again or type.";
    case 'unsupported':
      return "Voice input isn't supported on this device — type instead.";
    default:
      return "Voice input couldn't start — tap the mic and try again.";
  }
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

function speakBtnHtml(key, role, playing) {
  const label = playing ? 'Stop audio' : role === 'assistant' ? 'Play reply' : 'Play message';
  return `<button type="button" class="msg-tts-btn tutor-tts-btn${playing ? ' is-playing' : ''}" data-tutor-tts="${esc(key)}" data-msg-role="${role}" aria-label="${label}" title="${label}" aria-pressed="${playing}">${icon(playing ? 'stop' : 'play', 13)}</button>`;
}

function translateBtnHtml(key, m, opts = {}) {
  const { translating = false, translationOpen = false } = opts;
  const hasTranslation = !!(m && m.translation);
  if (translating) {
    return `<button type="button" class="msg-translate-btn" data-tutor-translate="${esc(key)}" aria-label="Translating…" title="Translating…" aria-expanded="false" aria-busy="true" disabled>${icon('translate', 13)}<span>Translating…</span></button>`;
  }
  const open = hasTranslation && translationOpen;
  const text = open ? 'Hide translation' : 'Translate';
  const label = open ? 'Hide English translation' : hasTranslation ? 'Show English translation' : 'Translate message to English';
  const title = open ? 'Hide translation' : hasTranslation ? 'Show English translation' : 'Translate to English';
  return `<button type="button" class="msg-translate-btn${open ? ' is-open' : ''}" data-tutor-translate="${esc(key)}" aria-label="${esc(label)}" title="${esc(title)}" aria-expanded="${open}">${icon('translate', 13)}<span>${text}</span></button>`;
}

function translationBlockHtml(m, key, opts = {}) {
  const text = m && typeof m.translation === 'string' ? m.translation : '';
  if (!text) return '';
  const { translationOpen = false } = opts;
  const engine = m && m.translation_engine ? String(m.translation_engine) : '';
  return `<div class="msg-translation" data-translation-for="${esc(key)}" role="region" aria-label="English translation" ${translationOpen ? '' : 'hidden'}>
    <div class="msg-translation-head"><span class="msg-translation-label">English</span>${engine ? `<span class="engine-badge">${esc(engine)}</span>` : ''}</div>
    <p class="msg-translation-text">${esc(text)}</p>
  </div>`;
}

function translateErrorHtml(key, opts = {}) {
  const msg = opts.translateError || '';
  if (!msg) return '';
  return `<p class="msg-translate-error" data-translate-error="${esc(key)}" role="alert">${icon('x', 13)} <span>${esc(msg)}</span></p>`;
}

function messageHtml(m, opts = {}) {
  const {
    index = 0,
    playingKey = null,
    isQuickAsk = false,
    langCode = 'it',
    translating = false,
    translationOpen = false,
    translateError = '',
  } = opts;
  const key = String(m.id || `${m.role || 'msg'}-${index}`);
  const hasRealId = m.id !== undefined && m.id !== null && m.id !== '' && !isQuickAsk;
  const transOpts = { translating, translationOpen, translateError };
  if (m.role === 'user') {
    const canSpeak = !isQuickAsk && userMessageSpeakable(m.text, langCode);
    const playing = playingKey === key;
    return `<div class="msg-row user" data-msg-key="${esc(key)}">
      <div class="bubble user">${esc(m.text)}</div>
      <div class="msg-meta msg-meta-row">
        <span>You${m.created_at ? ` · ${esc(timeLabel(m.created_at))}` : ''}</span>
        ${canSpeak ? speakBtnHtml(key, 'user', playing) : ''}
        ${hasRealId ? translateBtnHtml(key, m, transOpts) : ''}
      </div>
      ${translateErrorHtml(key, transOpts)}
      ${translationBlockHtml(m, key, transOpts)}
    </div>`;
  }
  const parsed = parseTutorText(m.text);
  const canSpeak = !isQuickAsk && !!String(m.text || '').trim();
  const playing = playingKey === key;
  const showMetaRow = canSpeak || hasRealId;
  return `<div class="msg-row assistant" data-msg-key="${esc(key)}">
    <div class="bubble assistant">
      <div class="bubble-meta">${icon('sparkles', 14)} <span>Tutor</span>${m.engine ? `<span class="engine-badge">${esc(m.engine)}</span>` : ''}</div>
      ${parsed.main.map((p) => `<p>${esc(p)}</p>`).join('')}
      ${parsed.roman ? `<div class="roman-line roman-chat"><span class="roman-label">${esc(parsed.romanLabel)}</span> ${esc(parsed.roman)}</div>` : ''}
    </div>
    ${
      showMetaRow
        ? `<div class="msg-meta msg-meta-row">${canSpeak ? speakBtnHtml(key, 'assistant', playing) : ''}${hasRealId ? translateBtnHtml(key, m, transOpts) : ''}</div>`
        : ''
    }
    ${translateErrorHtml(key, transOpts)}
    ${translationBlockHtml(m, key, transOpts)}
  </div>`;
}

function typingHtml() {
  return `<div class="msg-row assistant typing-row">
    <div class="bubble assistant typing-bubble">
      <span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span>
      <span class="small muted">Tutor is thinking…</span>
    </div>
  </div>`;
}

function pendingUserHtml(text, opts = {}) {
  const { playingKey = null, isQuickAsk = false, langCode = 'it' } = opts;
  const canSpeak = !isQuickAsk && userMessageSpeakable(text, langCode);
  const playing = playingKey === PENDING_USER_KEY;
  return `<div class="msg-row user is-pending" data-msg-key="${PENDING_USER_KEY}">
    <div class="bubble user">${esc(text)}</div>
    <div class="msg-meta msg-meta-row">
      <span>You</span>
      ${canSpeak ? speakBtnHtml(PENDING_USER_KEY, 'user', playing) : ''}
    </div>
  </div>`;
}

export async function renderTutor({ outlet, route, token }) {
  const threadId = route.id || null;
  const routeLang = route.lang && LANGUAGES.some((l) => l.code === route.lang) ? route.lang : null;
  const enterVoiceThreadId = pendingVoiceThreadId;
  pendingVoiceThreadId = null;
  outlet.innerHTML = `<section class="screen screen-tutor"><div class="loading-page small-page">${spinner(threadId ? 'Opening conversation…' : 'Waking the tutor…')}</div></section>`;

  // Load engines, settings (tutor_autoplay), memory + threads (threads is
  // critical for the screen; the others degrade gracefully).
  let engines = null;
  const enginesPromise = api('/api/chat/engines')
    .then((e) => {
      engines = e;
    })
    .catch(() => {
      engines = null;
    });
  const settingsPromise = api('/api/settings')
    .then((s) => {
      ctx.settings = s;
    })
    .catch(() => {});
  const homePromise = api('/api/home')
    .then((h) => {
      ctx.home = h;
    })
    .catch(() => {});
  const memoryState = {
    loaded: false,
    loading: true,
    error: '',
    items: [],
    count: 0,
    noteDraft: '',
    noteError: '',
    adding: false,
    clearing: false,
    deleting: new Set(),
    openSide: false,
    openChat: false,
  };
  const memoryPromise = api('/api/chat/memory')
    .then((res) => {
      const items = Array.isArray(res && res.items) ? res.items : [];
      memoryState.items = items;
      memoryState.count = Number.isFinite(Number(res && res.count)) ? Number(res.count) : items.length;
      memoryState.loaded = true;
      memoryState.loading = false;
      memoryState.error = '';
    })
    .catch((err) => {
      memoryState.loading = false;
      memoryState.loaded = false;
      memoryState.error = (err && err.message) || 'Couldn\u2019t load tutor memory.';
    });

  let threads = [];
  try {
    const [t] = await Promise.all([
      api('/api/chat/threads'),
      enginesPromise,
      settingsPromise,
      memoryPromise,
      homePromise,
    ]);
    threads = t.threads || [];
  } catch (err) {
    if (threadId) {
      outlet.innerHTML = `<section class="screen screen-tutor"><div id="tutor-error"></div></section>`;
      showLoadError(outlet.querySelector('#tutor-error'), err, () => renderTutor({ outlet, route, token }), 'Tutor didn\u2019t load');
    } else {
      outlet.innerHTML = `<section class="screen screen-tutor"><div id="tutor-error"></div></section>`;
      showLoadError(outlet.querySelector('#tutor-error'), err, () => renderTutor({ outlet, route, token }), 'Tutor didn\u2019t load');
    }
    return;
  }
  if (!ctx.isActive(token)) return;

  let autoplay = !(ctx.settings && ctx.settings.tutor_autoplay === false);

  let detail = null;
  let notFound = false;
  let detailError = null;
  if (threadId) {
    try {
      detail = await api(`/api/chat/threads/${encodeURIComponent(threadId)}`);
    } catch (err) {
      if (err && err.status === 404) notFound = true;
      else if (err && err.network) {
        detailError = err;
      } else detailError = err;
    }
  }
  if (!ctx.isActive(token)) return;

  if (threadId && detail && detail.thread && routeLang && detail.thread.lang && detail.thread.lang !== routeLang) {
    await ctx.replace(`#/${encodeURIComponent(detail.thread.lang)}/tutor/${encodeURIComponent(threadId)}`);
    return;
  }

  const activeCodes = LANGUAGES.map((l) => l.code).filter((c) =>
    (ctx.settings && ctx.settings.active_languages ? ctx.settings.active_languages : LANGUAGES.map((l) => l.code)).includes(c)
  );
  const preferredLang =
    routeLang ||
    (ctx.home && ctx.home.main_language && activeCodes.includes(ctx.home.main_language)
      ? ctx.home.main_language
      : activeCodes[0] || 'it');

  let voiceModeStarter = null;
  const newChat = {
    lang: preferredLang,
    scenario: '',
    custom: '',
    loadingScenarios: false,
    scenarios: [],
    scenarioError: '',
    busy: false,
    error: '',
  };

  // ---------------- tutor memory ("Tutor remembers")

  let memoryReqSeq = 0;

  function memoryItemHtml(it) {
    const id = String(it.id);
    const busy = memoryState.deleting.has(id) || memoryState.clearing;
    const lm = it.lang ? langMeta(it.lang) : null;
    const text = String(it.text || '');
    const short = text.length > 64 ? `${text.slice(0, 61)}…` : text;
    return `<li class="memory-item" data-memory-id="${esc(id)}">
      <div class="memory-item-top">
        <p class="memory-text">${esc(text)}</p>
        <button type="button" class="icon-btn icon-btn-soft memory-del" data-memory-delete="${esc(id)}" aria-label="Delete memory: ${esc(short)}" title="Delete" ${busy ? 'disabled' : ''}>${icon('trash', 15)}</button>
      </div>
      <div class="memory-meta">
        <span class="memory-kind">${esc(memoryKindLabel(it.kind))}</span>
        ${lm ? `<span class="memory-lang ${langClass(it.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>` : ''}
        ${it.created_at ? `<span class="memory-date">${esc(formatDate(it.created_at))}</span>` : ''}
      </div>
    </li>`;
  }

  function memoryBodyHtml(scope) {
    void scope;
    if (memoryState.loading && !memoryState.loaded) {
      return `<div class="memory-loading small muted">${spinner('Loading memory…')}</div>`;
    }
    const errorBlock = memoryState.error
      ? `<div class="memory-error" role="alert">${icon('x', 15)} <span>${esc(memoryState.error)}</span> <button type="button" class="btn btn-secondary btn-sm" data-memory-retry>${icon('refresh', 14)} Retry</button></div>`
      : '';
    if (!memoryState.loaded && memoryState.error) return errorBlock;
    const items = memoryState.items || [];
    const list = items.length
      ? `<ul class="memory-list">${items.map(memoryItemHtml).join('')}</ul>`
      : `<p class="small muted memory-empty">Nothing remembered yet — questions you ask will appear here.</p>`;
    const clearBtn = items.length
      ? `<div class="memory-foot"><button type="button" class="btn btn-ghost btn-sm memory-clear" data-memory-clear ${memoryState.clearing ? 'disabled' : ''}>${icon('trash', 14)} ${memoryState.clearing ? 'Clearing…' : 'Clear all'}</button></div>`
      : '';
    return `<p class="tiny muted memory-caption">Tutor uses these to remember what you\u2019ve asked.</p>
      ${errorBlock}
      <form class="memory-add" data-memory-form novalidate>
        <input class="input memory-input" type="text" maxlength="400" placeholder="Tell the tutor to remember something…" aria-label="Remember a note" value="${esc(memoryState.noteDraft)}" data-memory-input autocomplete="off" />
        <button type="submit" class="btn btn-primary btn-sm memory-add-btn" data-memory-add ${memoryState.adding ? 'disabled' : ''}>${memoryState.adding ? 'Adding…' : 'Add'}</button>
      </form>
      ${memoryState.noteError ? `<p class="memory-error" role="alert">${icon('x', 14)} <span>${esc(memoryState.noteError)}</span></p>` : ''}
      ${list}
      ${clearBtn}`;
  }

  function memorySidebarHtml() {
    return `<section class="memory-section" aria-label="Tutor memory">
      <button type="button" class="memory-toggle" data-memory-toggle="side" aria-expanded="${memoryState.openSide}" aria-controls="memory-side-body">
        <span class="memory-toggle-label">${icon('sparkles', 15)} <span>Tutor remembers</span></span>
        <span class="memory-toggle-right"><span class="memory-count" data-memory-count>${memoryState.loaded ? memoryState.count : '\u2026'}</span>${icon('chevronRight', 15, 'memory-chev')}</span>
      </button>
      <div class="memory-body" id="memory-side-body" data-memory-body="side" ${memoryState.openSide ? '' : 'hidden'}>${memoryState.openSide ? memoryBodyHtml('side') : ''}</div>
    </section>`;
  }

  function updateMemoryDom() {
    const screen = outlet.querySelector('.screen-tutor');
    if (!screen) return;
    screen.querySelectorAll('[data-memory-toggle]').forEach((btn) => {
      const scope = btn.getAttribute('data-memory-toggle');
      const open = scope === 'chat' ? memoryState.openChat : memoryState.openSide;
      btn.setAttribute('aria-expanded', String(open));
    });
    screen.querySelectorAll('[data-memory-body]').forEach((body) => {
      const scope = body.getAttribute('data-memory-body');
      const open = scope === 'chat' ? memoryState.openChat : memoryState.openSide;
      body.hidden = !open;
      if (open) body.innerHTML = memoryBodyHtml(scope);
      else body.innerHTML = '';
    });
    screen.querySelectorAll('[data-memory-count]').forEach((el) => {
      el.textContent = memoryState.loaded ? String(memoryState.count) : '\u2026';
    });
  }

  async function refreshMemory({ showLoading = false } = {}) {
    const seq = ++memoryReqSeq;
    if (showLoading && !memoryState.loaded) {
      memoryState.loading = true;
      memoryState.error = '';
      updateMemoryDom();
    }
    try {
      const res = await api('/api/chat/memory');
      if (!ctx.isActive(token) || seq !== memoryReqSeq) return;
      const items = Array.isArray(res && res.items) ? res.items : [];
      memoryState.items = items;
      memoryState.count = Number.isFinite(Number(res && res.count)) ? Number(res.count) : items.length;
      memoryState.loaded = true;
      memoryState.loading = false;
      memoryState.error = '';
    } catch (err) {
      if (!ctx.isActive(token) || seq !== memoryReqSeq) return;
      memoryState.loading = false;
      memoryState.error = (err && err.message) || 'Couldn\u2019t load tutor memory.';
      if (!showLoading && memoryState.loaded) {
        // keep showing the existing items; error block is informational
      } else {
        memoryState.loaded = false;
      }
    }
    updateMemoryDom();
  }

  function setMemoryOpen(scope, open) {
    if (scope === 'chat') memoryState.openChat = open;
    else memoryState.openSide = open;
    updateMemoryDom();
    if (open) refreshMemory({ showLoading: !memoryState.loaded });
  }

  async function addMemoryFromForm(form) {
    if (memoryState.adding) return;
    const input = form ? form.querySelector('[data-memory-input]') : null;
    if (input) memoryState.noteDraft = input.value;
    const text = String(memoryState.noteDraft || '').trim();
    if (!text) {
      memoryState.noteError = 'Type something to remember first.';
      updateMemoryDom();
      return;
    }
    if (text.length > 400) {
      memoryState.noteError = 'Notes can be up to 400 characters.';
      updateMemoryDom();
      return;
    }
    memoryState.noteError = '';
    memoryState.adding = true;
    updateMemoryDom();
    try {
      const lang = threadId && detail && detail.thread ? detail.thread.lang : null;
      const res = await api('/api/chat/memory', {
        method: 'POST',
        body: { text, lang: lang || null, kind: 'note' },
      });
      if (!ctx.isActive(token)) return;
      const item = res && res.item;
      if (item) {
        const id = String(item.id);
        memoryState.items = [item, ...memoryState.items.filter((x) => String(x.id) !== id)];
        memoryState.count = memoryState.items.length;
      }
      memoryState.noteDraft = '';
      memoryState.noteError = '';
    } catch (err) {
      if (!ctx.isActive(token)) return;
      memoryState.noteError = (err && err.message) || 'Couldn\u2019t save that note — try again.';
      if (err && err.network) showOffline();
    } finally {
      memoryState.adding = false;
      updateMemoryDom();
    }
  }

  async function deleteMemoryItem(id) {
    const key = String(id);
    if (!key || memoryState.deleting.has(key) || memoryState.clearing) return;
    memoryState.deleting.add(key);
    updateMemoryDom();
    try {
      await api(`/api/chat/memory/${encodeURIComponent(key)}`, { method: 'DELETE' });
      if (!ctx.isActive(token)) return;
      memoryState.items = memoryState.items.filter((it) => String(it.id) !== key);
      memoryState.count = memoryState.items.length;
    } catch (err) {
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Couldn\u2019t delete that memory entry', 'error');
    } finally {
      memoryState.deleting.delete(key);
      updateMemoryDom();
    }
  }

  async function clearAllMemory() {
    if (memoryState.clearing) return;
    const ok = await confirmDialog({
      title: 'Clear all tutor memory?',
      message: 'This removes every remembered question and note. The tutor will start fresh.',
      confirmLabel: 'Clear all',
      danger: true,
    });
    if (!ok) return;
    memoryState.clearing = true;
    updateMemoryDom();
    try {
      await api('/api/chat/memory', { method: 'DELETE' });
      if (!ctx.isActive(token)) return;
      memoryState.items = [];
      memoryState.count = 0;
      toast('Tutor memory cleared', 'info', 2200);
    } catch (err) {
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Couldn\u2019t clear tutor memory', 'error');
    } finally {
      memoryState.clearing = false;
      updateMemoryDom();
    }
  }

  function bindMemoryDelegation() {
    const screen = outlet.querySelector('.screen-tutor');
    if (!screen) return;
    screen.addEventListener('click', (e) => {
      const toggle = e.target.closest('[data-memory-toggle]');
      if (toggle) {
        const scope = toggle.getAttribute('data-memory-toggle') === 'chat' ? 'chat' : 'side';
        const open = scope === 'chat' ? memoryState.openChat : memoryState.openSide;
        setMemoryOpen(scope, !open);
        return;
      }
      if (e.target.closest('[data-memory-retry]')) {
        refreshMemory({ showLoading: true });
        return;
      }
      const del = e.target.closest('[data-memory-delete]');
      if (del) {
        deleteMemoryItem(del.getAttribute('data-memory-delete'));
        return;
      }
      if (e.target.closest('[data-memory-clear]')) {
        clearAllMemory();
      }
    });
    screen.addEventListener('submit', (e) => {
      const form = e.target.closest('[data-memory-form]');
      if (!form) return;
      e.preventDefault();
      addMemoryFromForm(form);
    });
    screen.addEventListener('input', (e) => {
      const input = e.target.closest('[data-memory-input]');
      if (!input) return;
      memoryState.noteDraft = input.value;
    });
  }

  // ---------------- engines / threads / memory UI

  function enginesStripHtml() {
    if (!engines) {
      return `<div class="engines-strip"><p class="tiny muted">Engine status unavailable.</p></div>`;
    }
    const list = engines.engines || [];
    const order = engines.order || [];
    return `<div class="engines-strip" data-tts-scope>
      <div class="engines-row">
        ${list
          .map(
            (e) =>
              `<span class="engine-pill ${e.available ? 'is-up' : 'is-down'}" title="${esc(e.id)}: ${esc(e.detail || '')}"><span class="engine-dot" aria-hidden="true"></span>${esc(e.id)}</span>`
          )
          .join('')}
      </div>
      <p class="tiny muted">${
        order.length
          ? `Tutor order: ${order.map(esc).join(' → ')}${engines.preferred && engines.preferred !== 'auto' ? ` · prefers ${esc(engines.preferred)}` : ''}`
          : 'No tutor engine is online right now.'
      }</p>
    </div>`;
  }

  function noEngineNoticeHtml() {
    if (!engines || !Array.isArray(engines.order) || engines.order.length > 0) return '';
    return `<div class="notice notice-warn">${icon('offline', 18)} <span>No tutor engine is online right now. You can still browse your conversations — messages will work again once an engine is back.</span></div>`;
  }

  function threadItemHtml(t) {
    const active = threadId === t.id;
    const preview = String(t.last_message_preview || '').trim();
    const count = Number(t.message_count) || 0;
    const metaParts = [langMeta(t.lang).name, formatDate(t.last_message_at || t.created_at)];
    if (count > 0) metaParts.push(`${count} message${count === 1 ? '' : 's'}`);
    const threadLang = t.lang || routeLang || 'it';
    return `<a class="thread-item${active ? ' is-active' : ''}" href="#/${encodeURIComponent(threadLang)}/tutor/${encodeURIComponent(t.id)}"${active ? ' aria-current="page"' : ''}>
      <span class="lang-dot lang-dot-${esc(t.lang)}" aria-hidden="true"></span>
      <span class="thread-text">
        <span class="thread-title">${esc(t.title || t.scenario || 'Conversation')}</span>
        ${preview ? `<span class="thread-preview">${esc(preview)}</span>` : ''}
        <span class="thread-meta">${esc(metaParts.filter(Boolean).join(' · '))}</span>
      </span>
      ${t.last_engine ? `<span class="engine-badge">${esc(t.last_engine)}</span>` : ''}
    </a>`;
  }

  function threadsListHtml() {
    return threads.length
      ? threads.map(threadItemHtml).join('')
      : `<p class="small muted empty-inline">No conversations yet — start one and say ciao!</p>`;
  }

  async function refreshThreads() {
    try {
      const res = await api('/api/chat/threads');
      if (!ctx.isActive(token)) return;
      threads = res.threads || [];
      const list = outlet.querySelector('#thread-list');
      if (list) list.innerHTML = threadsListHtml();
      if (threadId && detail && detail.thread) {
        const current = threads.find((t) => t.id === threadId);
        if (current) {
          detail.thread = { ...detail.thread, ...current };
          const titleEl = outlet.querySelector('.chat-title');
          if (titleEl) titleEl.textContent = current.title || current.scenario || 'Conversation';
        }
      }
    } catch {
      /* non-critical background refresh */
    }
  }

  function sidebarHtml() {
    return `<aside class="tutor-side card" aria-label="Conversations">
      <div class="tutor-side-head">
        <h2 class="side-title">Tutor</h2>
        <a class="btn btn-primary btn-sm" href="#/${encodeURIComponent(routeLang || preferredLang)}/tutor">${icon('plus', 16)} New</a>
      </div>
      ${enginesStripHtml()}
      <div class="thread-list" id="thread-list">
        ${threadsListHtml()}
      </div>
      ${memorySidebarHtml()}
    </aside>`;
  }

  function scenariosHtml() {
    if (newChat.loadingScenarios) return `<p class="small muted">Loading scenarios…</p>`;
    if (newChat.scenarioError) {
      return `<p class="small muted">Couldn\u2019t load scenarios — write your own below, or try again.</p>`;
    }
    if (!newChat.scenarios.length) {
      return `<p class="small muted">No presets for this language — write your own scenario below.</p>`;
    }
    return newChat.scenarios
      .map(
        (s) =>
          `<button type="button" class="chip chip-btn${newChat.scenario === s.id ? ' is-active' : ''}" data-scenario="${esc(s.id)}" aria-pressed="${newChat.scenario === s.id}">${esc(s.title)}</button>`
      )
      .join('');
  }

  function newChatHtml() {
    const lm = langMeta(newChat.lang);
    return `<div class="card new-chat-card">
      <h1 class="tutor-title">Chat with your tutor</h1>
      <p class="muted">Pick a language and a scenario — your tutor replies at your level and gently nudges your mistakes.</p>
      ${noEngineNoticeHtml()}
      <div class="field">
        <span class="label">Language</span>
        <div class="chip-row" id="new-lang-row" role="group" aria-label="Language">
          ${activeCodes
            .map((code) => {
              const l = langMeta(code);
              const on = code === newChat.lang;
              return `<button type="button" class="chip chip-btn ${langClass(code)}${on ? ' is-active' : ''}" data-new-lang="${code}" aria-pressed="${on}"><span class="lang-dot" aria-hidden="true"></span>${esc(l.name)}</button>`;
            })
            .join('')}
        </div>
      </div>
      <div class="field">
        <span class="label">Scenario</span>
        <div class="chip-row scenario-chips" id="new-scenarios" role="group" aria-label="Scenario">${scenariosHtml()}</div>
      </div>
      <label class="field" for="new-custom">
        <span class="label">Or write your own scenario <span class="muted">(optional — overrides the preset)</span></span>
        <input id="new-custom" class="input" type="text" placeholder="e.g. ${esc(lm.name === 'Italian' ? 'Ordinare un caffè a Lecce' : 'A chat about your day')}" value="${esc(newChat.custom)}" maxlength="140" autocomplete="off" />
      </label>
      <div class="form-error" id="new-error" ${newChat.error ? '' : 'hidden'} role="alert">${newChat.error ? `${icon('x', 16)} <span>${esc(newChat.error)}</span>` : ''}</div>
      <div class="item-actions new-chat-actions">
        <button type="button" class="btn btn-primary btn-lg" id="new-start">${icon('sparkles', 18)} Start chatting</button>
        ${
          recognitionSupported()
            ? `<button type="button" class="btn btn-secondary btn-lg voice-start-btn" id="new-voice-start">${icon('mic', 18)} <span>Start voice chat</span></button>`
            : ''
        }
      </div>
      ${
        recognitionSupported()
          ? `<p class="tiny muted new-chat-voice-hint">Hands-free in ${esc(lm.name)}: speak, hear the tutor reply, then answer again — no typing.</p>`
          : `<p class="tiny muted new-chat-voice-hint" data-voice-unsupported>Voice input works in Chrome on Android — type here on this browser.</p>`
      }
    </div>`;
  }

  function chatHtml() {
    const thread = detail ? detail.thread : null;
    const backLang = (thread && thread.lang) || routeLang || 'it';
    const lm = langMeta(thread ? thread.lang : 'it');
    const isQuickAskThread = !!(thread && thread.scenario === 'Quick ask');
    const voiceSupported = !isQuickAskThread && recognitionSupported();
    const messages = detail ? detail.messages || [] : [];
    const showFlash = flash && flash.threadId === (thread && thread.id);
    const flashMsg = showFlash ? flash.message : '';
    if (showFlash) flash = null;
    return `<div class="card chat-panel">
      <div class="chat-head">
        <a class="icon-btn chat-back" href="#/${encodeURIComponent(backLang)}/tutor" aria-label="Back to conversations">${icon('arrowLeft', 20)}</a>
        <div class="chat-head-text">
          <h1 class="chat-title">${esc(thread.title || thread.scenario || 'Conversation')}</h1>
          <div class="small muted chat-sub">
            <span class="lang-chip ${langClass(thread.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>
            <span>${thread.scenario === 'Quick ask' ? 'Quick ask' : 'Practice conversation'}</span>
            <label class="switch chat-switch" title="Speak new messages automatically">
              <input type="checkbox" id="tutor-autoplay-toggle" role="switch" aria-label="Auto-speak new messages" ${autoplay ? 'checked' : ''} />
              <span class="switch-ui" aria-hidden="true"></span>
              <span class="switch-label">Auto-speak</span>
            </label>
            <button type="button" class="btn btn-secondary btn-sm chat-memory-btn" data-memory-toggle="chat" aria-expanded="${memoryState.openChat}" aria-controls="chat-memory-panel">${icon('sparkles', 14)} <span>Memory</span><span class="memory-count" data-memory-count>${memoryState.loaded ? memoryState.count : '\u2026'}</span></button>
          </div>
          ${
            voiceSupported
              ? `<div class="voice-mode-bar">
                  <button type="button" class="btn btn-secondary btn-sm voice-chat-toggle" id="tutor-voice-toggle" data-voice-chat-toggle aria-pressed="false" aria-label="Voice chat mode" title="Hands-free voice chat">${icon('mic', 15)} <span>Voice chat</span></button>
                  <span class="voice-mode-status small" data-voice-mode-status role="status" aria-live="polite">Hands-free voice chat</span>
                </div>`
              : ''
          }
        </div>
        <button type="button" class="icon-btn danger-hover" id="thread-delete" aria-label="Delete conversation" title="Delete conversation">${icon('trash', 20)}</button>
      </div>
      <section class="memory-panel chat-memory-panel" id="chat-memory-panel" data-memory-body="chat" aria-label="Tutor memory" ${memoryState.openChat ? '' : 'hidden'}>${memoryState.openChat ? memoryBodyHtml('chat') : ''}</section>
      ${noEngineNoticeHtml()}
      ${flashMsg ? `<div class="notice notice-warn" role="status">${icon('sparkles', 18)} <span>${esc(flashMsg)}</span></div>` : ''}
      <div class="chat-messages" id="chat-messages" role="log" aria-live="polite" aria-label="Conversation">
        ${
          messages.length
            ? messages.map((m, idx) => messageHtml(m, { index: idx, isQuickAsk: thread.scenario === 'Quick ask', langCode: thread.lang || 'it' })).join('')
            : `<div class="chat-empty"><div class="empty-icon">${icon('tutor', 24)}</div><p class="muted">No messages yet — say hello to your tutor below.</p></div>`
        }
      </div>
      <form class="chat-composer" id="chat-form" autocomplete="off">
        <div class="chat-error" id="chat-error" hidden role="alert"></div>
        <div class="composer-row">
          <textarea id="chat-input" class="input composer-input" rows="1" placeholder="Type in ${esc(lm.name)} or English…" aria-label="Message your tutor"></textarea>
          ${voiceSupported ? `<button type="button" class="btn btn-secondary tutor-mic-btn" id="tutor-mic" data-tutor-mic aria-label="Speak your message" title="Speak your message" aria-pressed="false">${icon('mic', 20)}</button>` : ''}
          <button type="submit" class="btn btn-primary btn-send" id="chat-send">${icon('send', 18)} <span>Send</span></button>
        </div>
        ${
          isQuickAskThread
            ? ''
            : voiceSupported
            ? `<p class="composer-voice-status small" data-voice-status role="status" aria-live="polite"></p>`
            : `<p class="tiny muted composer-voice-hint" data-voice-unsupported>Voice input works in Chrome on Android — type here on this browser.</p>`
        }
        <p class="tiny muted composer-hint">Enter sends · Shift+Enter for a new line</p>
      </form>
    </div>`;
  }

  function mainHtml() {
    if (!threadId) return newChatHtml();
    if (notFound) {
      return `<div class="card empty-state">
        <div class="empty-icon">${icon('tutor', 26)}</div>
        <h1 class="empty-title">Conversation not found</h1>
        <p class="muted">It may have been deleted — start a fresh one from your tutor.</p>
        <a class="btn btn-primary" href="#/${encodeURIComponent(routeLang || preferredLang)}/tutor">Back to tutor</a>
      </div>`;
    }
    if (detailError || !detail) {
      return `<div class="card error-card" role="alert">
        <div class="error-icon">${icon('x', 22)}</div>
        <div><h2>Couldn\u2019t open this conversation</h2><p class="muted">${esc((detailError && detailError.message) || 'Please try again.')}</p><a class="btn btn-secondary" href="#/${encodeURIComponent(routeLang || preferredLang)}/tutor">Back to tutor</a></div>
      </div>`;
    }
    return chatHtml();
  }

  function drawAll() {
    const screen = outlet.querySelector('.screen-tutor') || outlet;
    screen.className = `screen screen-tutor${threadId ? ' has-thread' : ''}`;
    screen.innerHTML = `<div class="tutor-layout">
      ${sidebarHtml()}
      <div class="tutor-main" id="tutor-main">${mainHtml()}</div>
    </div>`;
    bindMain();
  }

  // ---------------- new chat binding + scenario loading

  function renderScenarios() {
    const el = outlet.querySelector('#new-scenarios');
    if (!el) return;
    el.innerHTML = scenariosHtml();
    el.querySelectorAll('[data-scenario]').forEach((b) =>
      b.addEventListener('click', () => {
        newChat.scenario = b.getAttribute('data-scenario');
        newChat.custom = '';
        const customEl = outlet.querySelector('#new-custom');
        if (customEl) customEl.value = '';
        renderScenarios();
      })
    );
  }

  async function loadScenarios(langCode) {
    newChat.loadingScenarios = true;
    newChat.scenarioError = '';
    newChat.scenarios = [];
    newChat.scenario = '';
    renderScenarios();
    const scenariosSlot = outlet.querySelector('#new-scenarios');
    if (scenariosSlot) scenariosSlot.innerHTML = `<p class="small muted">Loading scenarios…</p>`;
    try {
      const res = await api(`/api/chat/scenarios${qs({ lang: langCode })}`);
      if (!ctx.isActive(token) || newChat.lang !== langCode) return;
      newChat.loadingScenarios = false;
      newChat.scenarios = res.scenarios || [];
      if (!newChat.scenarios.some((s) => s.id === newChat.scenario)) {
        newChat.scenario = newChat.scenarios[0] ? newChat.scenarios[0].id : '';
      }
      renderScenarios();
    } catch (err) {
      if (!ctx.isActive(token) || newChat.lang !== langCode) return;
      newChat.loadingScenarios = false;
      newChat.scenarioError = (err && err.message) || 'Could not load scenarios';
      renderScenarios();
      if (err && err.network) showOffline();
    }
  }

  function setNewError(msg) {
    newChat.error = msg || '';
    const el = outlet.querySelector('#new-error');
    if (!el) return;
    if (msg) {
      el.innerHTML = `${icon('x', 16)} <span>${esc(msg)}</span>`;
      el.hidden = false;
    } else {
      el.hidden = true;
      el.innerHTML = '';
    }
  }

  function bindNewChat() {
    outlet.querySelectorAll('[data-new-lang]').forEach((b) =>
      b.addEventListener('click', () => {
        const code = b.getAttribute('data-new-lang');
        if (code === newChat.lang) return;
        newChat.lang = code;
        newChat.custom = '';
        newChat.error = '';
        const customEl = outlet.querySelector('#new-custom');
        if (customEl) customEl.value = '';
        outlet.querySelectorAll('[data-new-lang]').forEach((other) => {
          const on = other === b;
          other.classList.toggle('is-active', on);
          other.setAttribute('aria-pressed', String(on));
        });
        setNewError('');
        loadScenarios(code);
      })
    );
    renderScenarios();
    const customEl = outlet.querySelector('#new-custom');
    if (customEl) customEl.addEventListener('input', () => {
      newChat.custom = customEl.value;
    });
    const startBtn = outlet.querySelector('#new-start');
    if (startBtn) {
      startBtn.addEventListener('click', async () => {
        if (newChat.busy) return;
        newChat.busy = true;
        setNewError('');
        setButtonLoading(startBtn, true, 'Setting up your tutor…');
        const scenario = newChat.custom.trim() || newChat.scenario || '';
        try {
          const res = await api('/api/chat/threads', {
            method: 'POST',
            body: { lang: newChat.lang, scenario },
          });
          if (!ctx.isActive(token)) return;
          if (!res.assistant_message && res.warning) {
            flash = { threadId: res.thread.id, message: res.warning };
          }
          ctx.navigate(`#/${encodeURIComponent(newChat.lang)}/tutor/${encodeURIComponent(res.thread.id)}`);
        } catch (err) {
          newChat.busy = false;
          if (!ctx.isActive(token)) return;
          if (startBtn.isConnected) setButtonLoading(startBtn, false);
          if (err && err.network) {
            showOffline();
          } else {
            setNewError((err && err.message) || 'Could not start the conversation');
          }
        }
      });
    }
    const voiceStartBtn = outlet.querySelector('#new-voice-start');
    if (voiceStartBtn) {
      voiceStartBtn.addEventListener('click', async () => {
        if (newChat.busy) return;
        newChat.busy = true;
        setNewError('');
        setButtonLoading(voiceStartBtn, true, 'Starting voice chat\u2026');
        try {
          const res = await api('/api/chat/threads', {
            method: 'POST',
            body: { lang: newChat.lang, scenario: 'Free conversation' },
          });
          if (!ctx.isActive(token)) return;
          if (!res.assistant_message && res.warning) {
            flash = { threadId: res.thread.id, message: res.warning };
          }
          pendingVoiceThreadId = res.thread.id;
          ctx.navigate(`#/${encodeURIComponent(newChat.lang)}/tutor/${encodeURIComponent(res.thread.id)}`);
        } catch (err) {
          newChat.busy = false;
          if (!ctx.isActive(token)) return;
          if (voiceStartBtn.isConnected) setButtonLoading(voiceStartBtn, false);
          if (err && err.network) {
            showOffline();
          } else {
            setNewError((err && err.message) || 'Could not start voice chat');
          }
        }
      });
    }
  }

  // ---------------- chat binding

  function bindChat() {
    const messagesEl = outlet.querySelector('#chat-messages');
    const form = outlet.querySelector('#chat-form');
    const input = outlet.querySelector('#chat-input');
    const sendBtn = outlet.querySelector('#chat-send');
    const errorEl = outlet.querySelector('#chat-error');
    const deleteBtn = outlet.querySelector('#thread-delete');
    const micBtn = outlet.querySelector('[data-tutor-mic]');
    const voiceStatusEl = outlet.querySelector('[data-voice-status]');
    const basePlaceholder = input.getAttribute('placeholder') || '';
    if (!form || !input || !messagesEl) return;
    const thread = (detail && detail.thread) || {};
    const isQuickAsk = thread.scenario === 'Quick ask';
    const langCode = thread.lang || 'it';
    const langName = langMeta(langCode).name;
    let messages = (detail && detail.messages ? detail.messages : []).slice();
    let sending = false;
    let pendingText = '';
    let playingKey = null;
    let activeAudio = null;
    const autoPlayedIds = new Set();
    const openTranslations = new Set();
    const translatingIds = new Set();
    const translateErrors = new Map();
    const voiceToggleBtn = outlet.querySelector('[data-voice-chat-toggle]');
    const voiceModeStatusEl = outlet.querySelector('[data-voice-mode-status]');
    let composerEnabled = true;
    let listening = false;
    let voiceAttemptSeq = 0;
    let voiceStatusKind = '';
    let voiceCapture = null;
    let liveVoiceText = '';
    let voiceMode = false;
    let voicePaused = false;
    let voiceRunSeq = 0;
    let autoListenTimer = null;
    const AUTO_LISTEN_DELAY_MS = 320;

    const msgKey = (m, idx) => String(m.id || `${m.role || 'msg'}-${idx}`);
    const renderOpts = (idx = 0, m = null) => {
      const key = m ? msgKey(m, idx) : '';
      return {
        index: idx,
        isQuickAsk,
        langCode,
        playingKey,
        translationOpen: m ? openTranslations.has(key) : false,
        translating: m ? translatingIds.has(key) : false,
        translateError: m ? translateErrors.get(key) || '' : '',
      };
    };

    const scrollBottom = () => {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    };
    const showError = (msg) => {
      if (!errorEl) return;
      errorEl.textContent = msg || '';
      errorEl.hidden = !msg;
    };

    function setVoiceStatus(text, kind = '') {
      voiceStatusKind = text ? kind || '' : '';
      if (!voiceStatusEl) return;
      const msg = String(text || '');
      if (!msg) {
        voiceStatusEl.className = 'composer-voice-status small';
        voiceStatusEl.innerHTML = '';
        return;
      }
      if (kind === 'listening' || kind === 'interim') {
        voiceStatusEl.className = `composer-voice-status small is-${kind}`;
        voiceStatusEl.innerHTML = `<span class="rec-dot" aria-hidden="true"></span><span>${esc(msg)}</span>`;
      } else if (kind === 'error') {
        voiceStatusEl.className = 'composer-voice-status small is-error';
        voiceStatusEl.innerHTML = `${icon('x', 14)} <span>${esc(msg)}</span>`;
      } else {
        voiceStatusEl.className = `composer-voice-status small${kind ? ` is-${kind}` : ''}`;
        voiceStatusEl.innerHTML = `<span>${esc(msg)}</span>`;
      }
    }

    function updateVoiceModeUi() {
      if (voiceToggleBtn) {
        const on = !!voiceMode;
        voiceToggleBtn.setAttribute('aria-pressed', String(on));
        voiceToggleBtn.classList.toggle('is-on', on);
      }
      if (!voiceModeStatusEl) return;
      let text = 'Hands-free voice chat';
      let kind = '';
      if (voiceMode) {
        if (listening) {
          text = 'Voice chat on · listening… tap mic to send';
          kind = 'listening';
        } else if (sending) {
          text = 'Voice chat on · waiting for tutor…';
          kind = 'waiting';
        } else if (activeAudio) {
          if (activeAudio.role === 'assistant') {
            text = 'Voice chat on · tutor is speaking…';
            kind = 'speaking';
          } else {
            text = 'Voice chat on · playing…';
            kind = 'playing';
          }
        } else if (autoListenTimer) {
          text = 'Voice chat on · ready…';
          kind = 'ready';
        } else {
          text = 'Voice chat on';
          kind = 'on';
        }
      } else if (voicePaused) {
        text = 'Voice chat paused — tap Voice chat or mic to resume.';
        kind = 'paused';
      }
      voiceModeStatusEl.textContent = text;
      voiceModeStatusEl.className = `voice-mode-status small${kind ? ` is-${kind}` : ''}`;
    }

    function clearAutoListenTimer() {
      if (autoListenTimer) {
        clearTimeout(autoListenTimer);
        autoListenTimer = null;
      }
    }

    function scheduleAutoListen() {
      clearAutoListenTimer();
      if (!voiceMode || isQuickAsk || !micBtn || !ctx.isActive(token)) {
        updateVoiceModeUi();
        return;
      }
      const run = voiceRunSeq;
      autoListenTimer = setTimeout(() => {
        autoListenTimer = null;
        if (
          !voiceMode ||
          run !== voiceRunSeq ||
          !ctx.isActive(token) ||
          sending ||
          listening ||
          activeAudio
        ) {
          updateVoiceModeUi();
          return;
        }
        if (typeof document !== 'undefined' && document.hidden) {
          pauseVoiceMode();
          return;
        }
        startVoice();
      }, AUTO_LISTEN_DELAY_MS);
      updateVoiceModeUi();
    }

    function pauseVoiceMode() {
      voiceMode = false;
      voicePaused = true;
      voiceRunSeq += 1;
      clearAutoListenTimer();
      if (listening) stopVoice('', '');
      stopTutorPlayback();
      try {
        stopSpeaking();
      } catch {
        /* ignore */
      }
      syncComposerControls();
      updateVoiceModeUi();
    }

    function setVoiceMode(on) {
      if (!voiceToggleBtn) return;
      clearAutoListenTimer();
      voiceRunSeq += 1;
      if (on) {
        voiceMode = true;
        voicePaused = false;
        stopTutorPlayback();
        try {
          stopSpeaking();
        } catch {
          /* ignore */
        }
        updateVoiceModeUi();
        startVoice();
        updateVoiceModeUi();
      } else {
        voiceMode = false;
        voicePaused = false;
        if (listening) {
          stopVoice('', '');
        } else {
          setVoiceStatus('', '');
          setMicIdle();
          syncComposerControls();
        }
        stopTutorPlayback();
        try {
          stopSpeaking();
        } catch {
          /* ignore */
        }
        updateVoiceModeUi();
      }
    }

    function setMicIdle() {
      if (!micBtn) return;
      micBtn.setAttribute('aria-pressed', 'false');
      micBtn.classList.remove('is-listening');
      micBtn.setAttribute('aria-label', 'Speak your message');
      micBtn.setAttribute('title', 'Speak your message');
      micBtn.innerHTML = icon('mic', 20);
    }

    function setMicListening() {
      if (!micBtn) return;
      micBtn.disabled = false;
      micBtn.setAttribute('aria-pressed', 'true');
      micBtn.classList.add('is-listening');
      micBtn.setAttribute('aria-label', 'Listening… tap mic to send');
      micBtn.setAttribute('title', 'Listening… tap mic to send');
      micBtn.innerHTML = `${icon('mic', 18)}<span class="rec-dot tutor-mic-rec" aria-hidden="true"></span>`;
    }

    function syncComposerControls() {
      const editable = composerEnabled && !listening;
      input.disabled = !editable;
      input.placeholder = listening ? 'Listening…' : basePlaceholder;
      if (sendBtn) sendBtn.disabled = !editable;
      if (micBtn) micBtn.disabled = listening ? false : !composerEnabled;
    }

    const setComposerEnabled = (on) => {
      composerEnabled = !!on;
      syncComposerControls();
    };

    function stopVoice(status = '', kind = '') {
      if (!listening) return;
      voiceAttemptSeq += 1;
      listening = false;
      liveVoiceText = '';
      const capture = voiceCapture;
      voiceCapture = null;
      if (capture) {
        try {
          capture.cancel();
        } catch {
          /* ignore */
        }
      }
      try {
        stopListening();
      } catch {
        /* ignore */
      }
      setMicIdle();
      syncComposerControls();
      setVoiceStatus(status, kind);
      updateVoiceModeUi();
    }

    function startVoice() {
      if (!micBtn || listening || !composerEnabled || sending) {
        updateVoiceModeUi();
        return;
      }
      clearAutoListenTimer();
      // Stop any tutor audio first so the microphone does not pick it up.
      stopTutorPlayback();
      try {
        stopSpeaking();
      } catch {
        /* ignore */
      }
      const myAttempt = ++voiceAttemptSeq;
      listening = true;
      liveVoiceText = '';
      showError('');
      setMicListening();
      syncComposerControls();
      setVoiceStatus('Listening… tap mic to send', 'listening');
      updateVoiceModeUi();
      if (voiceCapture) {
        try {
          voiceCapture.cancel();
        } catch {
          /* ignore */
        }
        voiceCapture = null;
      }
      const capture = listenUtterance({
        langCode,
        isActive: () => myAttempt === voiceAttemptSeq && listening && ctx.isActive(token),
        onUpdate: (text) => {
          if (myAttempt !== voiceAttemptSeq || !listening || !ctx.isActive(token)) return;
          liveVoiceText = String(text || '').trim();
          if (liveVoiceText) setVoiceStatus(`Listening… heard: “${liveVoiceText}”`, 'interim');
          else setVoiceStatus('Listening… tap mic to send', 'listening');
        },
        onFinal: (text) => {
          if (myAttempt !== voiceAttemptSeq || !listening || !ctx.isActive(token)) return;
          voiceCapture = null;
          listening = false;
          voiceAttemptSeq += 1;
          liveVoiceText = '';
          setMicIdle();
          syncComposerControls();
          const transcript = String(text || '').trim();
          if (!transcript) {
            setVoiceStatus("I didn't catch that — tap the mic and try again.", 'error');
            if (voiceMode) pauseVoiceMode();
            else updateVoiceModeUi();
            return;
          }
          input.value = transcript;
          autoGrow();
          setVoiceStatus('', '');
          updateVoiceModeUi();
          send();
        },
        onError: (errCode) => {
          if (myAttempt !== voiceAttemptSeq || !ctx.isActive(token)) return;
          if (!listening) return;
          voiceCapture = null;
          listening = false;
          voiceAttemptSeq += 1;
          liveVoiceText = '';
          setMicIdle();
          syncComposerControls();
          setVoiceStatus(tutorVoiceErrorText(errCode, langName), 'error');
          if (voiceMode) pauseVoiceMode();
          else updateVoiceModeUi();
        },
      });
      if (capture && listening && myAttempt === voiceAttemptSeq && ctx.isActive(token)) {
        voiceCapture = capture;
      } else if (capture) {
        try {
          capture.cancel();
        } catch {
          /* ignore */
        }
      }
    }

    function syncPlaybackButtons() {
      messagesEl.querySelectorAll('[data-tutor-tts]').forEach((btn) => {
        const key = btn.getAttribute('data-tutor-tts');
        const role = btn.getAttribute('data-msg-role');
        const playing = !!activeAudio && playingKey === key;
        const label = playing ? 'Stop audio' : role === 'assistant' ? 'Play reply' : 'Play message';
        btn.classList.toggle('is-playing', playing);
        btn.setAttribute('aria-pressed', String(playing));
        btn.setAttribute('aria-label', label);
        btn.setAttribute('title', label);
        btn.innerHTML = icon(playing ? 'stop' : 'play', 13);
      });
    }

    function stopTutorPlayback() {
      const item = activeAudio;
      activeAudio = null;
      playingKey = null;
      if (item && item.control) {
        try {
          item.control.stop();
        } catch {
          /* ignore */
        }
      }
      syncPlaybackButtons();
      updateVoiceModeUi();
    }

    function playMessage(key, text, { role = 'assistant' } = {}) {
      if (!text || !String(text).trim()) return;
      if (listening) stopVoice('Stopped listening', 'stopped');
      const item = { key, role, failed: false, control: null };
      activeAudio = item;
      playingKey = key;
      syncPlaybackButtons();
      updateVoiceModeUi();
      const control = speakTextChunked(text, {
        langCode,
        slow: false,
        rate: Number(ctx.settings && ctx.settings.tts_rate) || 0.9,
        onState: (state) => {
          if (activeAudio !== item) return;
          if (state === 'playing') {
            updateVoiceModeUi();
          } else if (state === 'error') {
            item.failed = true;
            toast("Couldn't play audio — try again.", 'error', 2600);
            if (voiceMode) pauseVoiceMode();
            else updateVoiceModeUi();
          } else if (state === 'idle') {
            activeAudio = null;
            if (playingKey === key) playingKey = null;
            syncPlaybackButtons();
            if (!item.failed && item.role === 'assistant' && voiceMode) {
              scheduleAutoListen();
            } else {
              updateVoiceModeUi();
            }
          }
        },
      });
      item.control = control;
      control.promise.catch(() => {});
    }

    const redrawMessages = (extraHtml = '') => {
      const base = messages.length
        ? messages.map((m, idx) => messageHtml(m, renderOpts(idx, m))).join('')
        : `<div class="chat-empty"><div class="empty-icon">${icon('tutor', 24)}</div><p class="muted">No messages yet — say hello to your tutor below.</p></div>`;
      messagesEl.innerHTML = base + extraHtml;
      syncPlaybackButtons();
      scrollBottom();
    };
    const refreshMessageRow = (key) => {
      const idx = messages.findIndex((m, i) => msgKey(m, i) === key);
      if (idx < 0) return;
      const row = Array.from(messagesEl.querySelectorAll('.msg-row')).find(
        (r) => r.getAttribute('data-msg-key') === key
      );
      if (!row) return;
      const holder = document.createElement('div');
      holder.innerHTML = messageHtml(messages[idx], renderOpts(idx, messages[idx]));
      const next = holder.firstElementChild;
      if (!next) return;
      row.replaceWith(next);
      syncPlaybackButtons();
    };
    async function toggleTranslate(key) {
      if (isQuickAsk || translatingIds.has(key)) return;
      const idx = messages.findIndex((m, i) => msgKey(m, i) === key);
      if (idx < 0) return;
      const m = messages[idx];
      if (!m || !m.id) return;
      if (m.translation) {
        if (openTranslations.has(key)) openTranslations.delete(key);
        else openTranslations.add(key);
        translateErrors.delete(key);
        refreshMessageRow(key);
        return;
      }
      translatingIds.add(key);
      translateErrors.delete(key);
      refreshMessageRow(key);
      try {
        const res = await api(`/api/chat/messages/${encodeURIComponent(m.id)}/translate`, { method: 'POST' });
        if (!ctx.isActive(token) || !messagesEl.isConnected) return;
        const translation = res && typeof res.translation === 'string' ? res.translation : '';
        if (!translation.trim()) throw new Error('empty translation');
        m.translation = translation;
        m.translation_engine = (res && (res.engine || res.translation_engine)) || null;
        openTranslations.add(key);
        translateErrors.delete(key);
      } catch (err) {
        if (!ctx.isActive(token) || !messagesEl.isConnected) return;
        translateErrors.set(key, TRANSLATE_ERROR);
      } finally {
        translatingIds.delete(key);
        if (ctx.isActive(token) && messagesEl.isConnected) refreshMessageRow(key);
      }
    }
    const autoGrow = () => {
      input.style.height = 'auto';
      input.style.height = `${Math.min(132, Math.max(44, input.scrollHeight))}px`;
    };

    // Play/Stop and Translate per bubble (event delegation survives redraws).
    messagesEl.addEventListener('click', (e) => {
      const translateBtn = e.target.closest('[data-tutor-translate]');
      if (translateBtn) {
        if (translateBtn.disabled) return;
        toggleTranslate(translateBtn.getAttribute('data-tutor-translate'));
        return;
      }
      const btn = e.target.closest('[data-tutor-tts]');
      if (!btn) return;
      const key = btn.getAttribute('data-tutor-tts');
      const role = btn.getAttribute('data-msg-role');
      if (activeAudio && playingKey === key) {
        const wasAssistant = activeAudio.role === 'assistant';
        stopTutorPlayback();
        if (voiceMode && wasAssistant && !sending) {
          voicePaused = false;
          clearAutoListenTimer();
          startVoice();
        }
        updateVoiceModeUi();
        return;
      }
      let text = '';
      if (key === PENDING_USER_KEY) {
        text = pendingText;
      } else {
        const idx = messages.findIndex((m, i) => msgKey(m, i) === key);
        if (idx >= 0) text = String(messages[idx].text || '');
      }
      if (!text) return;
      if (!isQuickAsk && role === 'user' && !userMessageSpeakable(text, langCode)) return;
      playMessage(key, text, { role });
    });

    // Auto-speak toggle in the chat header (optimistic PUT, revert on error).
    const autoplayInput = outlet.querySelector('#tutor-autoplay-toggle');
    if (autoplayInput) {
      autoplayInput.checked = autoplay;
      autoplayInput.addEventListener('change', async () => {
        const next = !!autoplayInput.checked;
        const prev = autoplay;
        autoplay = next;
        if (ctx.settings) ctx.settings.tutor_autoplay = next;
        autoplayInput.disabled = true;
        try {
          const updated = await api('/api/settings', { method: 'PUT', body: { tutor_autoplay: next } });
          if (!ctx.isActive(token)) return;
          if (updated && typeof updated === 'object') ctx.settings = updated;
          autoplay = !(ctx.settings && ctx.settings.tutor_autoplay === false);
          autoplayInput.checked = autoplay;
        } catch (err) {
          if (!ctx.isActive(token)) return;
          autoplay = prev;
          if (ctx.settings) ctx.settings.tutor_autoplay = prev;
          autoplayInput.checked = prev;
          if (err && err.network) showOffline();
          else toast((err && err.message) || 'Couldn\u2019t update auto-speak', 'error');
        } finally {
          if (autoplayInput.isConnected) autoplayInput.disabled = false;
        }
      });
    }

    if (micBtn) {
      micBtn.addEventListener('click', () => {
        if (listening) {
          const capture = voiceCapture;
          const accumulated = capture
            ? String(capture.getTranscript() || '').trim()
            : String(liveVoiceText || '').trim();
          if (accumulated && capture) {
            // Tap the mic while listening = finish this turn now and send the
            // accumulated transcript (both Voice chat and composer mic).
            if (capture.commit()) return;
          }
          clearAutoListenTimer();
          if (voiceMode) {
            voiceRunSeq += 1;
            voiceMode = false;
            voicePaused = true;
            stopVoice('Paused — tap the mic or Voice chat to talk again.', 'stopped');
          } else {
            stopVoice('Stopped listening', 'stopped');
          }
          updateVoiceModeUi();
          return;
        }
        if (!composerEnabled || sending) return;
        if (voicePaused) {
          voicePaused = false;
          voiceMode = true;
          clearAutoListenTimer();
          voiceRunSeq += 1;
        }
        startVoice();
        updateVoiceModeUi();
      });
    }
    if (voiceToggleBtn) {
      voiceToggleBtn.addEventListener('click', () => {
        setVoiceMode(!voiceMode);
      });
    }

    syncComposerControls();
    updateVoiceModeUi();
    scrollBottom();
    input.addEventListener('input', () => {
      autoGrow();
      if (voiceStatusKind === 'error' || voiceStatusKind === 'stopped') setVoiceStatus('', '');
    });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        send();
      }
    });

    async function send() {
      if (sending) return;
      if (listening) stopVoice('', '');
      const text = input.value.trim();
      if (!text) {
        input.focus();
        return;
      }
      sending = true;
      pendingText = text;
      stopTutorPlayback();
      showError('');
      setComposerEnabled(false);
      updateVoiceModeUi();
      input.value = '';
      autoGrow();
      redrawMessages(pendingUserHtml(text, renderOpts()) + typingHtml());
      if (autoplay && !isQuickAsk && userMessageSpeakable(text, langCode)) {
        playMessage(PENDING_USER_KEY, text, { role: 'user' });
      }
      try {
        const res = await api(`/api/chat/threads/${encodeURIComponent(threadId)}/messages`, {
          method: 'POST',
          body: { text },
        });
        if (!ctx.isActive(token)) return;
        const baseIdx = messages.length;
        if (res.user_message) messages.push(res.user_message);
        if (res.assistant_message) messages.push(res.assistant_message);
        // If the just-sent user bubble is still speaking, remap its temporary
        // key to the persisted message id so Stop state stays attached.
        if (activeAudio && playingKey === PENDING_USER_KEY && res.user_message) {
          const userKey = msgKey(res.user_message, baseIdx);
          activeAudio.key = userKey;
          playingKey = userKey;
        }
        sending = false;
        redrawMessages();
        setComposerEnabled(true);
        input.focus();
        if (res.assistant_message && !isQuickAsk && (autoplay || voiceMode)) {
          const assistantIdx = messages.length - 1;
          const assistantKey = msgKey(res.assistant_message, assistantIdx);
          if (!autoPlayedIds.has(assistantKey)) {
            autoPlayedIds.add(assistantKey);
            playMessage(assistantKey, String(res.assistant_message.text || ''), { role: 'assistant' });
          }
        }
        if (voiceMode && !activeAudio && !listening) {
          scheduleAutoListen();
        } else {
          updateVoiceModeUi();
        }
        refreshThreads();
        refreshMemory();
      } catch (err) {
        if (!ctx.isActive(token)) return;
        sending = false;
        if (err && err.status === 503 && err.payload) {
          const baseIdx = messages.length;
          if (err.payload.user_message) messages.push(err.payload.user_message);
          if (activeAudio && playingKey === PENDING_USER_KEY && err.payload.user_message) {
            const userKey = msgKey(err.payload.user_message, baseIdx);
            activeAudio.key = userKey;
            playingKey = userKey;
          } else if (!err.payload.user_message) {
            stopTutorPlayback();
          }
          redrawMessages();
          setComposerEnabled(true);
          input.value = text;
          autoGrow();
          showError(
            err.payload.message ||
              'The tutor engines are all napping right now. Your message is saved — try again in a moment.'
          );
          input.focus();
          if (voiceMode) pauseVoiceMode();
          else updateVoiceModeUi();
          refreshThreads();
          refreshMemory();
        } else {
          stopTutorPlayback();
          redrawMessages();
          setComposerEnabled(true);
          input.value = text;
          autoGrow();
          showError((err && err.message) || 'Could not send your message. Please try again.');
          if (err && err.network) showOffline();
          if (voiceMode) pauseVoiceMode();
          else updateVoiceModeUi();
        }
      }
    }

    form.addEventListener('submit', (e) => {
      e.preventDefault();
      send();
    });

    if (deleteBtn) {
      deleteBtn.addEventListener('click', async () => {
        const threadInfo = detail && detail.thread;
        const ok = await confirmDialog({
          title: 'Delete this conversation?',
          message: `"${(threadInfo && (threadInfo.title || threadInfo.scenario)) || 'Conversation'}" and all its messages will be removed.`,
          confirmLabel: 'Delete',
          danger: true,
        });
        if (!ok) return;
        voiceMode = false;
        voicePaused = false;
        voiceRunSeq += 1;
        clearAutoListenTimer();
        if (listening) stopVoice('', '');
        stopTutorPlayback();
        try {
          stopSpeaking();
        } catch {
          /* ignore */
        }
        try {
          await api(`/api/chat/threads/${encodeURIComponent(threadId)}`, { method: 'DELETE' });
          if (!ctx.isActive(token)) return;
          toast('Conversation deleted', 'info', 2200);
          ctx.navigate(`#/${encodeURIComponent((threadInfo && threadInfo.lang) || routeLang || 'it')}/tutor`);
        } catch (err) {
          if (err && err.network) showOffline();
          else toast((err && err.message) || 'Could not delete the conversation', 'error');
        }
      });
    }

    // Stop listening + voice loop + audio when the tab/page is hidden.
    const onVisibility = () => {
      if (typeof document === 'undefined' || !document.hidden || !ctx.isActive(token)) return;
      if (voiceMode) {
        pauseVoiceMode();
      } else if (listening) {
        stopVoice('', '');
        stopTutorPlayback();
        try {
          stopSpeaking();
        } catch {
          /* ignore */
        }
      } else {
        stopTutorPlayback();
        try {
          stopSpeaking();
        } catch {
          /* ignore */
        }
      }
    };
    if (tutorVoiceAbort) {
      try {
        tutorVoiceAbort.abort();
      } catch {
        /* ignore */
      }
    }
    tutorVoiceAbort = typeof AbortController !== 'undefined' ? new AbortController() : null;
    if (tutorVoiceAbort) {
      try {
        document.addEventListener('visibilitychange', onVisibility, { signal: tutorVoiceAbort.signal });
      } catch {
        document.addEventListener('visibilitychange', onVisibility);
      }
    } else {
      document.addEventListener('visibilitychange', onVisibility);
    }

    // Entry point for "Start voice chat": voice mode ON, speak the opener,
    // then auto-listen once its audio ends.
    voiceModeStarter = () => {
      if (!voiceToggleBtn || !micBtn || !ctx.isActive(token)) return;
      clearAutoListenTimer();
      voiceRunSeq += 1;
      voiceMode = true;
      voicePaused = false;
      stopTutorPlayback();
      try {
        stopSpeaking();
      } catch {
        /* ignore */
      }
      updateVoiceModeUi();
      let lastAssistantIdx = -1;
      for (let i = messages.length - 1; i >= 0; i -= 1) {
        if (messages[i] && messages[i].role === 'assistant' && String(messages[i].text || '').trim()) {
          lastAssistantIdx = i;
          break;
        }
      }
      if (lastAssistantIdx >= 0) {
        const m = messages[lastAssistantIdx];
        const key = msgKey(m, lastAssistantIdx);
        autoPlayedIds.add(key);
        playMessage(key, String(m.text || ''), { role: 'assistant' });
        if (!activeAudio && voiceMode) startVoice();
      } else {
        startVoice();
      }
      updateVoiceModeUi();
    };
  }

  function bindMain() {
    if (threadId) {
      if (detail && !notFound && !detailError) bindChat();
      return;
    }
    bindNewChat();
  }

  // Initial scenarios fetch for the new-chat panel.
  if (!threadId) {
    await loadScenarios(newChat.lang);
    if (!ctx.isActive(token)) return;
  }

  drawAll();
  bindMemoryDelegation();
  if (threadId && enterVoiceThreadId === threadId && voiceModeStarter) {
    voiceModeStarter();
  }
}
