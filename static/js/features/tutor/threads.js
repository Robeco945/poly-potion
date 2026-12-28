// Tutor sidebar: engine status, language-scoped thread list, new-chat panel.
import { api, qs } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { LANGUAGES, formatDate, lang as langMeta, langClass } from '../../shared/lang.js';
import { recognitionSupported } from '../../shared/speech.js';
import { esc, setButtonLoading, showOffline } from '../../shared/ui.js';

let flash = null;
let pendingVoiceThreadId = null;

export function takePendingVoiceThreadId() {
  const id = pendingVoiceThreadId;
  pendingVoiceThreadId = null;
  return id;
}

export function consumeFlash(threadId) {
  if (flash && flash.threadId === threadId) {
    const message = flash.message || '';
    flash = null;
    return message;
  }
  return '';
}

export function enginesStripHtml(engines) {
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

export function noEngineNoticeHtml(engines) {
  if (!engines || !Array.isArray(engines.order) || engines.order.length > 0) return '';
  return `<div class="notice notice-warn">${icon('offline', 18)} <span>No tutor engine is online right now. You can still browse your conversations — messages will work again once an engine is back.</span></div>`;
}

export function createThreadsPanel({
  outlet,
  token,
  routeLang,
  preferredLang,
  activeCodes,
  engines,
  threadId,
  getDetail,
  memorySidebarHtml,
}) {
  let threads = [];
  let scope = routeLang ? 'this' : 'all';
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

  function visibleThreads() {
    if (scope === 'all' || !routeLang) return threads;
    return threads.filter((t) => t.lang === routeLang);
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
    const items = visibleThreads();
    if (items.length) return items.map(threadItemHtml).join('');
    if (threads.length && scope === 'this' && routeLang) {
      return `<p class="small muted empty-inline">No conversations in this language yet — switch to All languages to see the rest.</p>`;
    }
    return `<p class="small muted empty-inline">No conversations yet — start one and say ciao!</p>`;
  }

  function scopeRowHtml() {
    const thisOn = scope === 'this';
    return `<div class="chip-row tutor-scope-row" role="group" aria-label="Thread language scope">
      <button type="button" class="chip chip-btn${thisOn ? ' is-active' : ''}" data-tutor-thread-scope="this" aria-pressed="${thisOn}">This language</button>
      <button type="button" class="chip chip-btn${!thisOn ? ' is-active' : ''}" data-tutor-thread-scope="all" aria-pressed="${!thisOn}">All languages</button>
    </div>`;
  }

  function sidebarHtml() {
    return `<aside class="tutor-side card" aria-label="Conversations">
      <div class="tutor-side-head">
        <h2 class="side-title">Tutor</h2>
        <a class="btn btn-primary btn-sm" href="#/${encodeURIComponent(routeLang || preferredLang)}/tutor">${icon('plus', 16)} New</a>
      </div>
      ${enginesStripHtml(engines)}
      ${scopeRowHtml()}
      <div class="thread-list" id="thread-list">
        ${threadsListHtml()}
      </div>
      ${memorySidebarHtml ? memorySidebarHtml() : ''}
    </aside>`;
  }

  function updateListDom() {
    const list = outlet.querySelector('#thread-list');
    if (list) list.innerHTML = threadsListHtml();
    outlet.querySelectorAll('[data-tutor-thread-scope]').forEach((b) => {
      const on = b.getAttribute('data-tutor-thread-scope') === scope;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', String(on));
    });
  }

  function setScope(next) {
    if (next !== 'this' && next !== 'all') return;
    scope = next;
    updateListDom();
  }

  async function refresh() {
    try {
      const res = await api('/api/chat/threads');
      if (!ctx.isActive(token)) return;
      threads = res.threads || [];
      const list = outlet.querySelector('#thread-list');
      if (list) list.innerHTML = threadsListHtml();
      const detail = getDetail ? getDetail() : null;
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
    const chipCodes = LANGUAGES.map((l) => l.code).filter(
      (c) => activeCodes.includes(c) || c === routeLang || c === newChat.lang
    );
    return `<div class="card new-chat-card">
      <h1 class="tutor-title">Chat with your tutor</h1>
      <p class="muted">Pick a language and a scenario — your tutor replies at your level and gently nudges your mistakes.</p>
      ${noEngineNoticeHtml(engines)}
      <div class="field">
        <span class="label">Language</span>
        <div class="chip-row" id="new-lang-row" role="group" aria-label="Language">
          ${chipCodes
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

  function bind(screen) {
    if (!screen) return;
    screen.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-tutor-thread-scope]');
      if (!btn) return;
      setScope(btn.getAttribute('data-tutor-thread-scope'));
    });
  }

  async function initNewChat() {
    if (threadId) return;
    await loadScenarios(newChat.lang);
  }

  return {
    setThreads(list) {
      threads = Array.isArray(list) ? list : [];
    },
    sidebarHtml,
    newChatHtml,
    bindNewChat,
    refresh,
    bind,
    initNewChat,
    setScope,
  };
}
