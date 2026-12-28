// Tutor voice input + hands-free voice chat controller.
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { stopListening, stopSpeaking } from '../../shared/speech.js';
import { listenUtterance } from '../../shared/voicecapture.js';
import { esc } from '../../shared/ui.js';

export function tutorVoiceErrorText(code, langName) {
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

export function createVoiceController({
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
  isSending,
  getActiveAudio,
  send,
  autoGrow,
  stopTutorPlayback,
  clearComposerError,
}) {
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
      } else if (isSending()) {
        text = 'Voice chat on · waiting for tutor…';
        kind = 'waiting';
      } else if (getActiveAudio()) {
        if (getActiveAudio().role === 'assistant') {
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
    if (!voiceMode || !micBtn || !ctx.isActive(token)) {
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
        isSending() ||
        listening ||
        getActiveAudio()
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

  function setComposerEnabled(on) {
    composerEnabled = !!on;
    syncComposerControls();
  }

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
    if (!micBtn || listening || !composerEnabled || isSending()) {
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
    if (clearComposerError) clearComposerError();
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

  function clearTransientStatus() {
    if (voiceStatusKind === 'error' || voiceStatusKind === 'stopped') setVoiceStatus('', '');
  }

  function onPlaybackError() {
    if (voiceMode) pauseVoiceMode();
    else updateVoiceModeUi();
  }

  function onPlaybackIdle({ failed = false, role = 'assistant' } = {}) {
    if (!failed && role === 'assistant' && voiceMode) scheduleAutoListen();
    else updateVoiceModeUi();
  }

  function resumeAfterStop() {
    voicePaused = false;
    clearAutoListenTimer();
    startVoice();
  }

  function primeVoiceMode() {
    clearAutoListenTimer();
    voiceRunSeq += 1;
    voiceMode = true;
    voicePaused = false;
  }

  function shutdown() {
    voiceMode = false;
    voicePaused = false;
    voiceRunSeq += 1;
    clearAutoListenTimer();
    if (listening) stopVoice('', '');
  }

  function bindControls() {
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
        if (!composerEnabled || isSending()) return;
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
  }

  bindControls();

  return {
    updateVoiceModeUi,
    syncComposerControls,
    setComposerEnabled,
    clearTransientStatus,
    onPlaybackError,
    onPlaybackIdle,
    resumeAfterStop,
    primeVoiceMode,
    shutdown,
    isListening: () => listening,
    isVoiceMode: () => voiceMode,
    startVoice,
    stopVoice,
    scheduleAutoListen,
    pauseVoiceMode,
  };
}
