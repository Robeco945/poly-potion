// Tutor feature entry (#/<lang>/tutor[/<id>]): layout, chat panel and glue
// between the threads, messages, memory, chat and voice modules.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { LANGUAGES, lang as langMeta, langClass } from '../../shared/lang.js';
import { recognitionSupported } from '../../shared/speech.js';
import { esc, showLoadError, spinner } from '../../shared/ui.js';
import { messageHtml } from './messages.js';
import { createMemoryPanel } from './memory.js';
import {
  consumeFlash,
  createThreadsPanel,
  noEngineNoticeHtml,
  takePendingVoiceThreadId,
} from './threads.js';
import { bindChat } from './chat.js';

export async function renderTutor({ outlet, route, token }) {
  const threadId = route.id || null;
  const routeLang = route.lang && LANGUAGES.some((l) => l.code === route.lang) ? route.lang : null;
  const enterVoiceThreadId = takePendingVoiceThreadId();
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
  let detail = null;
  const memory = createMemoryPanel({
    outlet,
    token,
    routeLang,
    getChatLang: () => (detail && detail.thread && detail.thread.lang) || routeLang || null,
  });

  let threads = [];
  try {
    const [t] = await Promise.all([
      api('/api/chat/threads'),
      enginesPromise,
      settingsPromise,
      memory.start(),
      homePromise,
    ]);
    threads = t.threads || [];
  } catch (err) {
    outlet.innerHTML = `<section class="screen screen-tutor"><div id="tutor-error"></div></section>`;
    showLoadError(outlet.querySelector('#tutor-error'), err, () => renderTutor({ outlet, route, token }), 'Tutor didn\u2019t load');
    return;
  }
  if (!ctx.isActive(token)) return;

  const autoplay = !(ctx.settings && ctx.settings.tutor_autoplay === false);

  let notFound = false;
  let detailError = null;
  if (threadId) {
    try {
      detail = await api(`/api/chat/threads/${encodeURIComponent(threadId)}`);
    } catch (err) {
      if (err && err.status === 404) notFound = true;
      else detailError = err;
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

  const threadsPanel = createThreadsPanel({
    outlet,
    token,
    routeLang,
    preferredLang,
    activeCodes,
    engines,
    threadId,
    getDetail: () => detail,
    memorySidebarHtml: () => memory.sidebarHtml(),
  });
  threadsPanel.setThreads(threads);

  let chatController = null;

  function chatHtml() {
    const thread = detail ? detail.thread : null;
    const backLang = (thread && thread.lang) || routeLang || 'it';
    const lm = langMeta(thread ? thread.lang : 'it');
    const isQuickAskThread = !!(thread && thread.scenario === 'Quick ask');
    const voiceSupported = !isQuickAskThread && recognitionSupported();
    const messages = detail ? detail.messages || [] : [];
    const flashMsg = thread ? consumeFlash(thread.id) : '';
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
            <button type="button" class="btn btn-secondary btn-sm chat-memory-btn" data-memory-toggle="chat" aria-expanded="${memory.isOpen('chat')}" aria-controls="chat-memory-panel">${icon('sparkles', 14)} <span>Memory</span><span class="memory-count" data-memory-count>${memory.countText()}</span></button>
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
      ${memory.chatPanelHtml()}
      ${noEngineNoticeHtml(engines)}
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
    if (!threadId) return threadsPanel.newChatHtml();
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

  function bindMain() {
    if (threadId) {
      if (detail && !notFound && !detailError) {
        chatController = bindChat({
          outlet,
          token,
          threadId,
          detail,
          routeLang,
          autoplay,
          refreshThreads: () => threadsPanel.refresh(),
          refreshMemory: () => memory.refresh(),
        });
      }
      return;
    }
    threadsPanel.bindNewChat();
  }

  function drawAll() {
    const screen = outlet.querySelector('.screen-tutor') || outlet;
    screen.className = `screen screen-tutor${threadId ? ' has-thread' : ''}`;
    screen.innerHTML = `<div class="tutor-layout">
      ${threadsPanel.sidebarHtml()}
      <div class="tutor-main" id="tutor-main">${mainHtml()}</div>
    </div>`;
    bindMain();
  }

  // Initial scenarios fetch for the new-chat panel.
  if (!threadId) {
    await threadsPanel.initNewChat();
    if (!ctx.isActive(token)) return;
  }

  drawAll();
  const screen = outlet.querySelector('.screen-tutor') || outlet;
  memory.bind(screen);
  threadsPanel.bind(screen);
  if (threadId && enterVoiceThreadId === threadId && chatController) {
    chatController.startVoiceMode();
  }
}
