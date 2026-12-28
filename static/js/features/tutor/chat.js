// Tutor chat controller: messages, translate toggle, playback, composer, voice.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta } from '../../shared/lang.js';
import { speakTextChunked, userMessageSpeakable } from '../../shared/tutorvoice.js';
import { stopSpeaking } from '../../shared/speech.js';
import { PENDING_USER_KEY, TRANSLATE_ERROR, messageHtml, pendingUserHtml, typingHtml } from './messages.js';
import { createVoiceController } from './voice.js';
import { confirmDialog, showOffline, toast } from '../../shared/ui.js';

let tutorVoiceAbort = null;

export function bindChat({ outlet, token, threadId, detail, routeLang, autoplay: initialAutoplay, refreshThreads, refreshMemory }) {
  const messagesEl = outlet.querySelector('#chat-messages');
  const form = outlet.querySelector('#chat-form');
  const input = outlet.querySelector('#chat-input');
  const sendBtn = outlet.querySelector('#chat-send');
  const errorEl = outlet.querySelector('#chat-error');
  const deleteBtn = outlet.querySelector('#thread-delete');
  const micBtn = outlet.querySelector('[data-tutor-mic]');
  const voiceStatusEl = outlet.querySelector('[data-voice-status]');
  const basePlaceholder = input.getAttribute('placeholder') || '';
  if (!form || !input || !messagesEl) return null;
  const thread = (detail && detail.thread) || {};
  const isQuickAsk = thread.scenario === 'Quick ask';
  const langCode = thread.lang || 'it';
  const langName = langMeta(langCode).name;
  let messages = (detail && detail.messages ? detail.messages : []).slice();
  let sending = false;
  let pendingText = '';
  let playingKey = null;
  let activeAudio = null;
  let autoplay = !!initialAutoplay;
  const autoPlayedIds = new Set();
  const openTranslations = new Set();
  const translatingIds = new Set();
  const translateErrors = new Map();
  const voiceToggleBtn = outlet.querySelector('[data-voice-chat-toggle]');
  const voiceModeStatusEl = outlet.querySelector('[data-voice-mode-status]');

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

  function autoGrow() {
    input.style.height = 'auto';
    input.style.height = `${Math.min(132, Math.max(44, input.scrollHeight))}px`;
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
    voice.updateVoiceModeUi();
  }

  function playMessage(key, text, { role = 'assistant' } = {}) {
    if (!text || !String(text).trim()) return;
    if (voice.isListening()) voice.stopVoice('Stopped listening', 'stopped');
    const item = { key, role, failed: false, control: null };
    activeAudio = item;
    playingKey = key;
    syncPlaybackButtons();
    voice.updateVoiceModeUi();
    const control = speakTextChunked(text, {
      langCode,
      slow: false,
      rate: Number(ctx.settings && ctx.settings.tts_rate) || 0.9,
      onState: (state) => {
        if (activeAudio !== item) return;
        if (state === 'playing') {
          voice.updateVoiceModeUi();
        } else if (state === 'error') {
          item.failed = true;
          toast("Couldn't play audio — try again.", 'error', 2600);
          voice.onPlaybackError();
        } else if (state === 'idle') {
          activeAudio = null;
          if (playingKey === key) playingKey = null;
          syncPlaybackButtons();
          voice.onPlaybackIdle({ failed: item.failed, role: item.role });
        }
      },
    });
    item.control = control;
    control.promise.catch(() => {});
  }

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

  const voice = createVoiceController({
    token,
    langCode,
    langName,
    micBtn,
    voiceToggleBtn,
    voiceStatusEl,
    voiceModeStatusEl,
    input,
    sendBtn,
    basePlaceholder,
    isSending: () => sending,
    getActiveAudio: () => activeAudio,
    send: () => send(),
    autoGrow,
    stopTutorPlayback: () => stopTutorPlayback(),
    clearComposerError: () => showError(''),
  });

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
      if (voice.isVoiceMode() && wasAssistant && !sending) {
        voice.resumeAfterStop();
      }
      voice.updateVoiceModeUi();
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

  async function send() {
    if (sending) return;
    if (voice.isListening()) voice.stopVoice('', '');
    const text = input.value.trim();
    if (!text) {
      input.focus();
      return;
    }
    sending = true;
    pendingText = text;
    stopTutorPlayback();
    showError('');
    voice.setComposerEnabled(false);
    voice.updateVoiceModeUi();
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
      voice.setComposerEnabled(true);
      input.focus();
      if (res.assistant_message && !isQuickAsk && (autoplay || voice.isVoiceMode())) {
        const assistantIdx = messages.length - 1;
        const assistantKey = msgKey(res.assistant_message, assistantIdx);
        if (!autoPlayedIds.has(assistantKey)) {
          autoPlayedIds.add(assistantKey);
          playMessage(assistantKey, String(res.assistant_message.text || ''), { role: 'assistant' });
        }
      }
      if (voice.isVoiceMode() && !activeAudio && !voice.isListening()) {
        voice.scheduleAutoListen();
      } else {
        voice.updateVoiceModeUi();
      }
      if (refreshThreads) refreshThreads();
      if (refreshMemory) refreshMemory();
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
        voice.setComposerEnabled(true);
        input.value = text;
        autoGrow();
        showError(
          err.payload.message ||
            'The tutor engines are all napping right now. Your message is saved — try again in a moment.'
        );
        input.focus();
        if (voice.isVoiceMode()) voice.pauseVoiceMode();
        else voice.updateVoiceModeUi();
        if (refreshThreads) refreshThreads();
        if (refreshMemory) refreshMemory();
      } else {
        stopTutorPlayback();
        redrawMessages();
        voice.setComposerEnabled(true);
        input.value = text;
        autoGrow();
        showError((err && err.message) || 'Could not send your message. Please try again.');
        if (err && err.network) showOffline();
        if (voice.isVoiceMode()) voice.pauseVoiceMode();
        else voice.updateVoiceModeUi();
      }
    }
  }

  voice.syncComposerControls();
  voice.updateVoiceModeUi();
  scrollBottom();
  input.addEventListener('input', () => {
    autoGrow();
    voice.clearTransientStatus();
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });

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
      voice.shutdown();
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
    if (voice.isVoiceMode()) {
      voice.pauseVoiceMode();
    } else if (voice.isListening()) {
      voice.stopVoice('', '');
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
  function startVoiceMode() {
    if (!voiceToggleBtn || !micBtn || !ctx.isActive(token)) return;
    voice.primeVoiceMode();
    stopTutorPlayback();
    try {
      stopSpeaking();
    } catch {
      /* ignore */
    }
    voice.updateVoiceModeUi();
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
      if (!activeAudio && voice.isVoiceMode()) voice.startVoice();
    } else {
      voice.startVoice();
    }
    voice.updateVoiceModeUi();
  }

  return { startVoiceMode };
}
