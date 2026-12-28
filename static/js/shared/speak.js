// Reusable "listen & repeat" practice controls with speech-recognition scoring
// and a self-rating fallback that never blocks the flow.
import { icon } from './icons.js';
import { lang as langMeta } from './lang.js';
import { checkVoice, recognitionSupported, listenOnce, scoreSpeech, stopListening, watchForVoice } from './speech.js';
import { esc } from './ui.js';

export function speakPracticeHtml({ langCode, audioText }) {
  const lm = langMeta(langCode);
  const text = esc(audioText || '');
  const code = esc(langCode);
  return `
    <div class="speak-root" data-speak-root data-lang="${code}">
      <div class="audio-row">
        <button class="btn btn-primary" type="button" data-tts="${text}" data-lang="${code}">
          ${icon('volume', 18)} Play ${esc(lm.name)}
        </button>
        <button class="btn btn-secondary" type="button" data-tts="${text}" data-lang="${code}" data-slow="1">
          ${icon('volume', 18)} Slow
        </button>
      </div>
      <p class="voice-notice" data-voice-notice hidden></p>
      <div class="mic-zone" data-mic-zone>
        <div class="mic-row" data-mic-row>
          <button class="btn btn-primary btn-mic" type="button" data-mic-btn aria-pressed="false">
            ${icon('mic', 18)} <span>Speak now</span>
          </button>
          <span class="voice-hint">Tap, say it aloud, and we'll score it.</span>
          <button class="link-btn" type="button" data-self-toggle>Rate myself instead</button>
        </div>
        <p class="voice-notice" data-mic-note hidden></p>
        <div class="mic-result" data-mic-result hidden></div>
        <div class="self-rate" data-self-rate hidden>
          <p class="self-rate-note" data-self-note></p>
          <div class="self-rate-btns">
            <button class="btn btn-secondary self-btn" type="button" data-rate="1">
              <span class="self-title">Again</span><span class="self-sub">Need practice</span>
            </button>
            <button class="btn btn-secondary self-btn" type="button" data-rate="2">
              <span class="self-title">Good</span><span class="self-sub">Mostly there</span>
            </button>
            <button class="btn btn-primary self-btn" type="button" data-rate="3">
              <span class="self-title">Easy</span><span class="self-sub">Got it!</span>
            </button>
          </div>
        </div>
      </div>
    </div>`;
}

function friendlyRecognitionError(errCode, langName, wasStopped) {
  if (wasStopped && (errCode === 'aborted' || errCode === 'no-result')) {
    return 'Stopped listening — try again, or rate yourself.';
  }
  switch (errCode) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Microphone permission was blocked — rate yourself instead.';
    case 'no-speech':
    case 'no-speech-timeout':
    case 'no-result':
    case 'aborted':
      return "I didn't catch that — try again, or rate yourself.";
    case 'language-not-supported':
      return `Speech recognition doesn't support ${langName} on this device — rate yourself instead.`;
    case 'audio-capture':
      return 'No microphone available — rate yourself instead.';
    case 'network':
      return "Speech recognition can't reach its service here — rate yourself instead.";
    default:
      return "Speech recognition didn't work in this browser — rate yourself instead.";
  }
}

// Wires controls inside `scope` (an element containing [data-speak-root]).
// onAnswer({score, transcript} | {self_rating}) may return a Promise.
export function wireSpeakPractice(scope, { langCode, target, onAnswer }) {
  const root = scope.querySelector('[data-speak-root]');
  if (!root) return;
  const notice = root.querySelector('[data-voice-notice]');
  const micRow = root.querySelector('[data-mic-row]');
  const micBtn = root.querySelector('[data-mic-btn]');
  const micNote = root.querySelector('[data-mic-note]');
  const micResult = root.querySelector('[data-mic-result]');
  const selfBox = root.querySelector('[data-self-rate]');
  const selfNote = root.querySelector('[data-self-note]');
  const selfToggle = root.querySelector('[data-self-toggle]');
  const hasRecognition = recognitionSupported();
  const lm = langMeta(langCode);
  let lastHeard = '';
  let lastScore = 0;
  let attemptSeq = 0;
  let listening = false;
  let stopRequested = false;
  let stopResetTimer = null;
  let currentUtteranceShown = false;
  let interimShown = false;

  // Proactive voice availability notice (non-blocking). Server neural TTS
  // (Piper) counts as available; browser voices may arrive late (Firefox +
  // speech-dispatcher enumerates a huge list asynchronously), so hide the
  // notice when a matching voice appears later without a reload.
  let stopVoiceWatch = null;
  const clearVoiceNotice = () => {
    if (notice && notice.isConnected) {
      notice.hidden = true;
      notice.textContent = '';
    }
  };
  const watchLateVoice = () => {
    if (stopVoiceWatch) stopVoiceWatch();
    stopVoiceWatch = watchForVoice(
      langCode,
      () => {
        if (notice && notice.isConnected) clearVoiceNotice();
        if (stopVoiceWatch) stopVoiceWatch();
        stopVoiceWatch = null;
      },
      { immediate: true }
    );
  };
  checkVoice(langCode).then((res) => {
    if (!notice || !notice.isConnected) return;
    if (!res.supported) {
      notice.textContent = `Audio isn't supported in this browser — read the text aloud instead.`;
      notice.hidden = false;
      return;
    }
    if (res.available) {
      clearVoiceNotice();
      return;
    }
    if (!notice.textContent) {
      notice.textContent = `No ${lm.name} voice on this device — read the text instead.`;
    }
    notice.hidden = false;
    watchLateVoice();
  });

  const setBusy = (busy) => {
    if (busy) root.dataset.busy = '1';
    else delete root.dataset.busy;
    root.querySelectorAll('button').forEach((b) => {
      if (b.dataset.baseDisabled === '1') return;
      b.disabled = !!busy;
    });
  };

  const submit = async (payload) => {
    if (root.dataset.busy) return;
    setBusy(true);
    try {
      await onAnswer(payload);
    } catch {
      setBusy(false);
    }
  };

  const showSelf = (note, { hideMicRow = false } = {}) => {
    if (selfNote) selfNote.textContent = note;
    if (selfBox) selfBox.hidden = false;
    if (hideMicRow && micRow) micRow.hidden = true;
    if (!hasRecognition && micRow) micRow.hidden = true;
  };

  const setMicIdle = () => {
    listening = false;
    if (!micBtn) return;
    micBtn.disabled = false;
    micBtn.setAttribute('aria-pressed', 'false');
    micBtn.classList.remove('is-listening');
    micBtn.innerHTML = `${icon('mic', 18)} <span>Speak now</span>`;
  };

  const setMicListening = () => {
    listening = true;
    if (!micBtn) return;
    // Never disabled while listening: tapping again stops the recognizer.
    micBtn.disabled = false;
    micBtn.setAttribute('aria-pressed', 'true');
    micBtn.classList.add('is-listening');
    micBtn.innerHTML = `<span class="rec-dot" aria-hidden="true"></span><span>Listening… tap to stop</span>`;
  };

  const setNote = (text, { interim = false } = {}) => {
    if (!micNote) return;
    micNote.textContent = text || '';
    micNote.hidden = !text;
    micNote.classList.toggle('is-interim', !!interim && !!text);
  };

  const startListening = () => {
    if (root.dataset.busy || listening) return;
    if (stopResetTimer) {
      clearTimeout(stopResetTimer);
      stopResetTimer = null;
    }
    const myAttempt = ++attemptSeq;
    stopRequested = false;
    currentUtteranceShown = false;
    interimShown = false;
    if (micNote) micNote.classList.remove('is-interim');
    setNote('');
    if (micResult) {
      micResult.hidden = true;
      micResult.innerHTML = '';
    }
    if (selfBox) selfBox.hidden = true;
    if (micRow) micRow.hidden = !hasRecognition;
    setMicListening();
    const guard = () => myAttempt === attemptSeq;
    const rec = listenOnce({
      langCode,
      onInterim: (text) => {
        if (!guard() || !listening || currentUtteranceShown) return;
        if (!text) return;
        interimShown = true;
        setNote(`Listening… heard: “${text}”`, { interim: true });
      },
      onResult: (alts) => {
        if (!guard()) return;
        listening = false;
        stopRequested = false;
        currentUtteranceShown = true;
        interimShown = false;
        setMicIdle();
        if (micNote) micNote.classList.remove('is-interim');
        setNote('');
        if (selfBox) selfBox.hidden = true;
        const list = (alts && alts.length ? alts : ['']).map((text) => ({
          text,
          score: scoreSpeech(text, target),
        }));
        list.sort((a, b) => b.score - a.score);
        const best = list[0];
        lastHeard = best.text;
        lastScore = best.score;
        renderMicResult(best);
      },
      onError: (errCode) => {
        if (!guard()) return;
        const wasStopped = stopRequested;
        listening = false;
        stopRequested = false;
        currentUtteranceShown = true;
        interimShown = false;
        setMicIdle();
        const msg = friendlyRecognitionError(errCode, lm.name, wasStopped);
        setNote(msg);
        if (micResult) {
          micResult.hidden = true;
          micResult.innerHTML = '';
        }
        showSelf('Say it aloud once more, then pick how it felt:');
      },
      onEnd: () => {
        if (!guard()) return;
        if (interimShown) {
          interimShown = false;
          setNote('');
        }
        if (listening) {
          listening = false;
          stopRequested = false;
          setMicIdle();
        }
      },
    });
    if (!rec && listening) {
      // listenOnce already reported 'unsupported'/'start-failed' synchronously
      // when possible; make sure the UI can never stay stuck in listening.
      setMicIdle();
    }
  };

  const renderMicResult = (best) => {
    if (!micResult) return;
    const passed = best.score >= 60;
    micResult.hidden = false;
    micResult.innerHTML = `
      <div class="score-head">
        <span class="score-num">${best.score}<span class="score-max">/100</span></span>
        <span class="pill ${passed ? 'pill-success' : 'pill-warn'}">${passed ? 'Nice!' : 'Keep practicing'}</span>
      </div>
      <div class="score-bar" role="img" aria-label="Pronunciation score ${best.score} out of 100">
        <div class="score-fill ${passed ? 'is-pass' : ''}" style="width:${Math.max(4, best.score)}%"></div>
      </div>
      <p class="transcript"><span class="muted small">I heard:</span> ${esc(best.text || '(nothing)')}</p>
      <div class="mic-result-actions">
        <button class="btn btn-secondary btn-sm" type="button" data-mic-retry>${icon('refresh', 16)} Try again</button>
        <button class="btn btn-primary btn-sm" type="button" data-mic-continue>Continue ${icon('arrowRight', 16)}</button>
      </div>`;
    setMicIdle();
    micResult.querySelector('[data-mic-retry]').addEventListener('click', () => {
      micResult.hidden = true;
      micResult.innerHTML = '';
      startListening();
    });
    micResult.querySelector('[data-mic-continue]').addEventListener('click', () => {
      submit({ score: lastScore, transcript: lastHeard });
    });
  };

  if (hasRecognition) {
    if (micBtn) {
      micBtn.addEventListener('click', () => {
        if (listening) {
          // Toggle stop: stop the recognizer gracefully, reset the UI at once
          // and offer self-rating. A pending final result can still arrive
          // within the stop grace window and will be scored instead.
          stopRequested = true;
          const myAttempt = attemptSeq;
          listening = false;
          interimShown = false;
          setMicIdle();
          if (micResult) {
            micResult.hidden = true;
            micResult.innerHTML = '';
          }
          setNote('Stopped listening — try again, or rate yourself.');
          showSelf('Say it aloud once more, then pick how it felt:');
          stopListening();
          if (stopResetTimer) clearTimeout(stopResetTimer);
          stopResetTimer = setTimeout(() => {
            stopResetTimer = null;
            if (attemptSeq === myAttempt) stopRequested = false;
          }, 800);
          return;
        }
        startListening();
      });
    }
    if (selfToggle) {
      selfToggle.addEventListener('click', () => {
        // Cancel any active listening; ignore callbacks from that attempt.
        attemptSeq += 1;
        if (stopResetTimer) {
          clearTimeout(stopResetTimer);
          stopResetTimer = null;
        }
        listening = false;
        stopRequested = false;
        interimShown = false;
        setMicIdle();
        setNote('');
        stopListening();
        if (selfBox && !selfBox.hidden) {
          selfBox.hidden = true;
          if (micRow) micRow.hidden = false;
          return;
        }
        showSelf('Say it aloud, then pick how it felt:');
      });
    }
  } else {
    if (micRow) micRow.hidden = true;
    if (selfToggle) selfToggle.parentElement && (selfToggle.hidden = true);
    showSelf("Speech recognition isn't available in this browser — say it aloud, then rate yourself.", {
      hideMicRow: true,
    });
  }

  if (selfBox) {
    selfBox.querySelectorAll('[data-rate]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const rating = Number(btn.getAttribute('data-rate'));
        submit({ self_rating: rating });
      });
    });
  }
}
