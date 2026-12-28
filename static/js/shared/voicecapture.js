// Utterance accumulation for tutor voice input (v2j-1 / AC44, v2p / AC50–AC51).
// Wraps repeated listenOnce() sessions so a turn stays open across thinking
// pauses and recognizer restarts; it ends only when the learner taps the mic
// (commit) or the 60 s per-turn safety cap elapses — never on silence.
import { listenOnce } from './speech.js';

export const UTTERANCE_MAX_MS = 60000;
export const UTTERANCE_RESTART_DELAY_MS = 0;

function numericOverride(name, fallback, { allowZero = false } = {}) {
  try {
    const raw = typeof window !== 'undefined' ? window[name] : undefined;
    if (raw === undefined || raw === null || raw === '') return fallback;
    const v = Number(raw);
    if (Number.isFinite(v) && (allowZero ? v >= 0 : v > 0)) return v;
  } catch {
    /* ignore */
  }
  return fallback;
}

function positiveOption(value, fallback) {
  if (value === undefined || value === null || value === '') return fallback;
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

function nonNegativeOption(value, fallback) {
  if (value === undefined || value === null || value === '') return fallback;
  const n = Number(value);
  return Number.isFinite(n) && n >= 0 ? n : fallback;
}

function cleanText(value) {
  return String(value == null ? '' : value)
    .replace(/\s+/gu, ' ')
    .trim();
}

function safeCall(fn, ...args) {
  if (typeof fn !== 'function') return;
  try {
    fn(...args);
  } catch {
    /* ignore callback errors */
  }
}

function normalizeToken(token) {
  return String(token || '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, '');
}

// Merge a newly heard segment / interim onto the accumulated transcript,
// removing overlap when a restarted recognizer re-hears the tail (or the
// whole utterance up to a new continuation). Legitimate single-word repeats
// ("да", "да") are preserved; a lone re-recognised tail word is dropped.
export function mergeTranscript(prevRaw, nextRaw) {
  const prev = cleanText(prevRaw);
  const next = cleanText(nextRaw);
  if (!prev) return next;
  if (!next) return prev;
  const prevTokens = prev.split(' ');
  const nextTokens = next.split(' ');
  const prevNorm = prevTokens.map(normalizeToken);
  const nextNorm = nextTokens.map(normalizeToken);
  const maxK = Math.min(prevNorm.length, nextNorm.length);
  let overlap = 0;
  for (let k = maxK; k >= 1; k -= 1) {
    let match = true;
    for (let i = 0; i < k; i += 1) {
      if (prevNorm[prevNorm.length - k + i] !== nextNorm[i]) {
        match = false;
        break;
      }
    }
    if (match) {
      overlap = k;
      break;
    }
  }
  if (overlap > 0) {
    const wholeNext = overlap === nextTokens.length;
    if (wholeNext && overlap === 1) {
      if (prevTokens.length === 1) {
        if (prev === next && /[\u3400-\u9fff]/.test(prev)) return prev;
        return `${prev} ${next}`;
      }
      // Preserve a legitimate repeated word ("да", "да") but drop a lone
      // re-recognised tail word from a chained session.
      if (prevNorm[prevNorm.length - 2] === nextNorm[0]) return `${prev} ${next}`;
      return prev;
    }
    return [...prevTokens.slice(0, prevTokens.length - overlap), ...nextTokens].join(' ');
  }
  // Space-free CJK segments: match at code-point suffix/prefix level.
  if (
    prevTokens.length === 1 &&
    nextTokens.length === 1 &&
    /[\u3400-\u9fff]/.test(prev) &&
    /[\u3400-\u9fff]/.test(next)
  ) {
    const p = Array.from(prev);
    const n = Array.from(next);
    let charOverlap = 0;
    for (let k = Math.min(p.length, n.length); k >= 1; k -= 1) {
      if (p.slice(p.length - k).join('') === n.slice(0, k).join('')) {
        charOverlap = k;
        break;
      }
    }
    if (charOverlap > 0) {
      if (n.length <= charOverlap) return prev;
      return p.slice(0, p.length - charOverlap).join('') + next;
    }
  }
  return `${prev} ${next}`;
}

// listenUtterance({langCode, maxMs, restartDelayMs, startDelayMs, isActive,
//                  onUpdate, onFinal, onError})
// Returns { getTranscript(), commit(), cancel(), isActive() }.
// - onUpdate(combinedText, {segments, interim}) on every interim/final update.
// - onFinal(text) exactly once on commit() or the 60 s cap with text.
// - onError(code) exactly once on the cap with no text / fatal recognizer error.
// - cancel() ends silently (no callbacks); used by stop/pause/teardown/hide.
export function listenUtterance({
  langCode,
  maxMs,
  restartDelayMs,
  startDelayMs,
  isActive,
  onUpdate,
  onFinal,
  onError,
} = {}) {
  const maxLimit = positiveOption(maxMs, numericOverride('__POLY_VOICE_MAX_MS', UTTERANCE_MAX_MS));
  const restartDelay = nonNegativeOption(
    restartDelayMs,
    numericOverride('__POLY_VOICE_RESTART_MS', UTTERANCE_RESTART_DELAY_MS, { allowZero: true })
  );
  const active = () => (typeof isActive === 'function' ? !!isActive() : true);

  let finished = false;
  let accumulated = '';
  let interim = '';
  let sessionControl = null;
  let sessionSeq = 0;
  let maxTimer = null;
  let restartTimer = null;

  const combinedText = () => mergeTranscript(accumulated, interim);

  const clearTimer = (timer) => {
    if (timer) clearTimeout(timer);
    return null;
  };

  const stopSession = () => {
    const ctrl = sessionControl;
    sessionControl = null;
    sessionSeq += 1;
    if (ctrl) {
      try {
        ctrl.stop();
      } catch {
        /* ignore */
      }
    }
  };

  const cleanup = () => {
    finished = true;
    maxTimer = clearTimer(maxTimer);
    restartTimer = clearTimer(restartTimer);
    stopSession();
  };

  const finishWithText = (text) => {
    if (finished) return false;
    const clean = cleanText(text);
    if (!clean) return false;
    cleanup();
    safeCall(onFinal, clean);
    return true;
  };

  const fail = (code) => {
    if (finished) return false;
    cleanup();
    safeCall(onError, code || 'no-result');
    return true;
  };

  const emitUpdate = () => {
    if (finished) return;
    safeCall(onUpdate, combinedText(), {
      segments: accumulated ? [accumulated] : [],
      interim: cleanText(interim),
    });
  };

  const appendSegment = (raw) => {
    const merged = mergeTranscript(accumulated, raw);
    if (!merged || merged === accumulated) return false;
    accumulated = merged;
    return true;
  };

  // The 60 s per-turn safety cap is the only automatic end; it is armed once
  // from the start of the listening turn and never refreshed by activity.
  const onHardCapElapsed = () => {
    maxTimer = null;
    if (finished) return;
    if (!active()) {
      cleanup();
      return;
    }
    const text = combinedText();
    if (text) finishWithText(text);
    else fail('no-speech-timeout');
  };

  const scheduleRestart = () => {
    if (finished) return;
    restartTimer = clearTimer(restartTimer);
    restartTimer = setTimeout(() => {
      restartTimer = null;
      if (finished) return;
      if (!active()) {
        cleanup();
        return;
      }
      startSession();
    }, restartDelay);
  };

  const handleSessionEnd = (code, gotFinal) => {
    if (finished) return;
    const fatal = new Set([
      'not-allowed',
      'service-not-allowed',
      'language-not-supported',
      'audio-capture',
      'network',
      'unsupported',
      'start-failed',
    ]);
    const chainable =
      code === 'no-result' ||
      code === 'no-speech' ||
      code === 'no-speech-timeout' ||
      code === 'aborted' ||
      code === 'session-end';
    if (!gotFinal && chainable && cleanText(interim)) {
      // Keep the last interim text when the browser drops a session mid-speech
      // so the utterance is not cut off.
      const pendingInterim = interim;
      interim = '';
      appendSegment(pendingInterim);
      emitUpdate();
    }
    if (!active()) {
      cleanup();
      return;
    }
    if (fatal.has(code)) {
      fail(code);
      return;
    }
    if (gotFinal || chainable) {
      // listenOnce ends on a final result or when the browser ends a session
      // at a pause; start a fresh session transparently while the turn is open.
      scheduleRestart();
      return;
    }
    fail(code || 'no-result');
  };

  const startSession = () => {
    if (finished) return;
    if (!active()) {
      cleanup();
      return;
    }
    restartTimer = clearTimer(restartTimer);
    const mySession = (sessionSeq += 1);
    sessionControl = null;
    let sessionDone = false;
    let sessionGotFinal = false;
    const alive = () => !finished && mySession === sessionSeq;

    const onSessionError = (errCode) => {
      if (!alive() || sessionDone) return;
      sessionDone = true;
      sessionControl = null;
      sessionSeq += 1;
      handleSessionEnd(errCode || 'no-result', false);
    };
    const onSessionEnd = () => {
      if (!alive() || sessionDone) return;
      sessionDone = true;
      sessionControl = null;
      sessionSeq += 1;
      handleSessionEnd(sessionGotFinal ? 'session-end' : 'no-result', sessionGotFinal);
    };

    const options = {
      langCode,
      onInterim: (text) => {
        if (!alive()) return;
        const t = cleanText(text);
        if (!t) return;
        interim = t;
        if (!finished) emitUpdate();
      },
      onResult: (alts) => {
        if (!alive()) return;
        sessionGotFinal = true;
        interim = '';
        const seg = alts && alts.length ? alts[0] : '';
        appendSegment(seg);
        if (!finished) emitUpdate();
      },
      onError: onSessionError,
      onEnd: onSessionEnd,
    };
    if (startDelayMs !== undefined) options.startDelayMs = startDelayMs;
    const ctrl = listenOnce(options);
    if (!alive()) {
      if (ctrl) {
        try {
          ctrl.stop();
        } catch {
          /* ignore */
        }
      }
      return;
    }
    if (!ctrl) {
      // listenOnce reported onError('unsupported')/failure synchronously or
      // could not create a recognizer; ensure we never stay stuck.
      if (!sessionDone) onSessionError('unsupported');
      return;
    }
    sessionControl = ctrl;
  };

  // Start the utterance: the 60 s per-turn cap runs from the start so an
  // empty attempt still ends cleanly; there is no silence timer.
  maxTimer = setTimeout(onHardCapElapsed, maxLimit);
  startSession();

  const api = {
    getTranscript: () => combinedText(),
    commit: () => {
      if (finished) return false;
      const text = combinedText();
      if (!text) return false;
      return finishWithText(text);
    },
    cancel: () => {
      cleanup();
    },
    isActive: () => !finished,
  };
  // If session setup failed synchronously, finished is already true; return the
  // still-inert control object so callers can safely cancel/commit as no-ops.
  return api;
}
