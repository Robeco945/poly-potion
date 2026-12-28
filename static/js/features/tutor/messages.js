// Tutor message rendering: bubbles, translate controls, TTS buttons, typing.
import { icon } from '../../shared/icons.js';
import { esc } from '../../shared/ui.js';
import { userMessageSpeakable } from '../../shared/tutorvoice.js';

export const PENDING_USER_KEY = '__pending_user__';
export const TRANSLATE_ERROR = 'Translation unavailable — try again.';

export function timeLabel(iso) {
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

export function messageHtml(m, opts = {}) {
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

export function typingHtml() {
  return `<div class="msg-row assistant typing-row">
    <div class="bubble assistant typing-bubble">
      <span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span>
      <span class="small muted">Tutor is thinking…</span>
    </div>
  </div>`;
}

export function pendingUserHtml(text, opts = {}) {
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
