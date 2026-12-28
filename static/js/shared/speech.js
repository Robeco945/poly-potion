// Browser speech synthesis + server neural TTS (Piper) playback + speech
// recognition helpers (Web Speech API). Server audio is primary; browser
// speechSynthesis is the last-resort fallback.
import { lang as langMeta, ttsLang } from './lang.js';
import { getServerTts, serverTtsUrl } from './tts.js';

export { serverTtsStatus, getServerTts, serverTtsUrl, resetServerTtsStatus, TTS_MAX_TEXT } from './tts.js';

let activeRecognition = null;

// ---- Voice list caching / readiness ---------------------------------------

let voicesCache = [];
let voiceWatcherAttached = false;
const voiceSubscribers = new Set();

export function synthSupported() {
  return (
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof window.SpeechSynthesisUtterance === 'function'
  );
}

function readRawVoices() {
  if (!synthSupported()) return [];
  try {
    return window.speechSynthesis.getVoices() || [];
  } catch {
    return [];
  }
}

function ensureVoiceWatcher() {
  if (!synthSupported() || voiceWatcherAttached) return;
  voiceWatcherAttached = true;
  try {
    window.speechSynthesis.addEventListener('voiceschanged', () => {
      const fresh = readRawVoices();
      if (fresh.length) voicesCache = fresh;
      const list = voicesCache.slice();
      for (const cb of Array.from(voiceSubscribers)) {
        try {
          cb(list);
        } catch {
          /* ignore subscriber errors */
        }
      }
    });
  } catch {
    /* ignore */
  }
}

// Returns cached voices when available, otherwise the browser's current list.
export function getVoices() {
  if (!synthSupported()) return [];
  if (!voicesCache.length) {
    const fresh = readRawVoices();
    if (fresh.length) {
      voicesCache = fresh;
      ensureVoiceWatcher();
    }
  }
  return voicesCache.length ? voicesCache.slice() : [];
}

// Subscribe to voice-list updates (fired on every non-empty voiceschanged).
// Returns an unsubscribe function.
export function onVoicesChanged(cb) {
  if (typeof cb !== 'function' || !synthSupported()) return () => {};
  ensureVoiceWatcher();
  voiceSubscribers.add(cb);
  return () => voiceSubscribers.delete(cb);
}

// Wait for voices; resolves synchronously fast once a non-empty list is cached.
// If the list is initially empty, waits for `voiceschanged` up to timeoutMs
// (4000 ms default — Firefox + speech-dispatcher enumerates a very large list
// asynchronously) without blocking the UI.
export function getVoicesReady(timeoutMs = 4000) {
  return new Promise((resolve) => {
    if (!synthSupported()) return resolve([]);
    ensureVoiceWatcher();
    if (voicesCache.length) return resolve(voicesCache.slice());
    const existing = readRawVoices();
    if (existing.length) {
      voicesCache = existing;
      return resolve(existing.slice());
    }
    let done = false;
    const onChange = () => {
      const fresh = readRawVoices();
      if (fresh.length) {
        voicesCache = fresh;
        finish();
      }
    };
    const finish = () => {
      if (done) return;
      done = true;
      try {
        window.speechSynthesis.removeEventListener('voiceschanged', onChange);
      } catch {
        /* ignore */
      }
      const fresh = readRawVoices();
      if (fresh.length) voicesCache = fresh;
      resolve(voicesCache.slice());
    };
    try {
      window.speechSynthesis.addEventListener('voiceschanged', onChange);
    } catch {
      /* ignore */
    }
    setTimeout(finish, Math.max(0, Number(timeoutMs) || 0));
  });
}

// Call `onAvailable(voice)` once a matching voice for `langCode` is available.
// If a matching voice is already known, calls back immediately and returns a
// no-op unsubscribe. Safe against races: re-checks current voices on subscribe.
export function watchForVoice(langCode, onAvailable, { immediate = true } = {}) {
  if (typeof onAvailable !== 'function' || !synthSupported()) return () => {};
  const bcp47 = ttsLang(langCode);
  const check = (voices) => pickVoice(voices || [], bcp47);
  if (immediate) {
    const now = check(voicesCache.length ? voicesCache : readRawVoices());
    if (now) {
      onAvailable(now);
      return () => {};
    }
  }
  let done = false;
  let unsub = null;
  unsub = onVoicesChanged((voices) => {
    if (done) return;
    const v = check(voices);
    if (v) {
      done = true;
      if (unsub) unsub();
      onAvailable(v);
    }
  });
  return () => {
    done = true;
    if (unsub) unsub();
  };
}

function primary(langTag) {
  const p = String(langTag || '').toLowerCase().replace(/_/g, '-').split('-')[0];
  return p === 'cmn' ? 'zh' : p;
}

function normLangTag(langTag) {
  return String(langTag || '').toLowerCase().replace(/_/g, '-');
}

function voiceName(v) {
  return String((v && v.name) || '').trim();
}

// Pick the best voice for a BCP-47 tag.
// Matching is by primary subtag (ru matches ru-RU/ru-CL; cmn matches zh-CN and
// cmn-LATN-PINYIN; yue does NOT match zh). Plain base voices always beat
// espeak-ng '+' variant voices (thousands of Demonic/whisper/croak variants);
// variants are only used as a last resort when no base voice exists.
// Score: exact lang +100, base name (no '+') +50, no '(' +5, default +2,
// localService +1, small penalty for long names / known variant markers.
export function pickVoice(voices, bcp47) {
  const target = normLangTag(bcp47);
  const prefix = primary(target);
  if (!prefix || !Array.isArray(voices)) return null;

  const matches = [];
  for (const v of voices) {
    if (!v) continue;
    if (primary(normLangTag(v.lang)) !== prefix) continue;
    matches.push(v);
  }
  if (!matches.length) return null;

  const baseVoices = matches.filter((v) => !voiceName(v).includes('+'));
  const pool = baseVoices.length ? baseVoices : matches;

  const score = (v) => {
    const lang = normLangTag(v.lang);
    const name = voiceName(v);
    let s = 0;
    if (lang === target) s += 100;
    if (!name.includes('+')) s += 50;
    if (!name.includes('(')) s += 5;
    if (/(\(classic\)|\b(demonic|whisper|croak|half-life|announcement)\b)/i.test(name)) s -= 15;
    if (v.default) s += 2;
    if (v.localService) s += 1;
    s -= Math.min(40, name.length) * 0.01;
    return s;
  };

  return pool
    .slice()
    .sort((a, b) => {
      const d = score(b) - score(a);
      if (Math.abs(d) > 1e-9) return d;
      const an = voiceName(a);
      const bn = voiceName(b);
      if (an.length !== bn.length) return an.length - bn.length;
      return an.localeCompare(bn);
    })[0];
}

// ---- Playback: server neural TTS primary, browser synthesis fallback -------

const CANCELLED = Symbol('cancelled');
const AUDIO_START_TIMEOUT_MS = 8000;

let activePlayback = null;
let playbackToken = 0;
let audioEl = null;
let audioAttached = false;
let activeBrowserSpeech = false;

function safeCall(fn) {
  if (typeof fn !== 'function') return;
  try {
    fn();
  } catch {
    /* ignore callback errors */
  }
}

function onceFn(fn) {
  let called = false;
  return () => {
    if (called) return;
    called = true;
    safeCall(fn);
  };
}

function makeCancelHandle() {
  let rejectFn = () => {};
  const promise = new Promise((_, reject) => {
    rejectFn = reject;
  });
  promise.catch(() => {});
  return { promise, cancel: () => rejectFn(CANCELLED) };
}

// Available if server neural TTS is available for this language OR a browser
// voice matches. Waits for the server status probe (<= 1.5 s) first; if the
// probe fails it falls back to the browser-voice result. Only when both are
// unavailable does available become false (so the "No X voice" notice only
// appears when neither engine can read the text).
export async function checkVoice(langCode) {
  let server = null;
  try {
    server = await getServerTts(langCode);
  } catch {
    server = null;
  }
  if (server && server.available) {
    return { supported: true, available: true, voice: null, engine: 'piper', server: true };
  }
  if (!synthSupported()) return { supported: false, available: false, voice: null, engine: null, server: false };
  const bcp47 = ttsLang(langCode);
  const voices = await getVoicesReady();
  const voice = pickVoice(voices, bcp47);
  return { supported: true, available: !!voice, voice, engine: voice ? 'browser' : null, server: false };
}

function ensureAudioElement() {
  if (typeof Audio === 'undefined' || typeof document === 'undefined') return null;
  if (!audioEl) {
    try {
      audioEl = new Audio();
      audioEl.preload = 'auto';
      audioEl.hidden = true;
      audioEl.setAttribute('aria-hidden', 'true');
      audioEl.dataset.ttsAudio = '';
      audioEl.style.display = 'none';
    } catch {
      audioEl = null;
      return null;
    }
  }
  if (document.body && (!audioAttached || !audioEl.isConnected)) {
    try {
      document.body.appendChild(audioEl);
      audioAttached = true;
    } catch {
      /* ignore */
    }
  }
  return audioEl;
}

function teardownAudio() {
  if (!audioEl) return;
  try {
    audioEl.pause();
  } catch {
    /* ignore */
  }
  try {
    audioEl.removeAttribute('src');
  } catch {
    /* ignore */
  }
  try {
    audioEl.load();
  } catch {
    /* ignore */
  }
}

function cancelPlayback({ cancelSynth = false } = {}) {
  playbackToken += 1;
  const current = activePlayback;
  activePlayback = null;
  if (current) current.cancel();
  teardownAudio();
  if (cancelSynth && synthSupported()) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      /* ignore */
    }
  }
  activeBrowserSpeech = false;
}

// Stops any server audio, cancels browser speech synthesis and completes any
// pending callbacks exactly once.
export function stopSpeaking() {
  cancelPlayback({ cancelSynth: true });
}

// Current playback generation; increment whenever playback starts or stops.
// Chunked players use it to detect that another control superseded them.
export function currentPlaybackToken() {
  return playbackToken;
}

// Start loading/playing server audio; resolves once playback has started
// ({ok:true}), or fails before playback starts (error / play rejection /
// timeout) so the caller can fall back to browser speech synthesis.
function startServerAudioAttempt(audio, url) {
  let settleFn = null;
  const promise = new Promise((resolve) => {
    let done = false;
    const listeners = [];
    let timer = null;
    const settle = (result) => {
      if (done) return;
      done = true;
      if (timer) clearTimeout(timer);
      for (const [ev, fn] of listeners) {
        try {
          audio.removeEventListener(ev, fn);
        } catch {
          /* ignore */
        }
      }
      resolve(result);
    };
    settleFn = settle;
    const add = (ev, fn) => {
      try {
        audio.addEventListener(ev, fn);
        listeners.push([ev, fn]);
      } catch {
        /* ignore */
      }
    };
    add('playing', () => settle({ ok: true }));
    add('ended', () => settle({ ok: true, ended: true }));
    add('error', () => settle({ ok: false, reason: 'media-error' }));
    timer = setTimeout(() => settle({ ok: false, reason: 'timeout' }), AUDIO_START_TIMEOUT_MS);
    try {
      audio.pause();
      audio.src = url;
      audio.load();
    } catch {
      settle({ ok: false, reason: 'error' });
      return;
    }
    let playPromise = null;
    try {
      playPromise = audio.play();
    } catch {
      settle({ ok: false, reason: 'play-error' });
      return;
    }
    if (playPromise && typeof playPromise.then === 'function') {
      playPromise.then(() => settle({ ok: true })).catch(() => settle({ ok: false, reason: 'play-rejected' }));
    }
  });
  return { promise, abort: () => settleFn && settleFn({ ok: false, reason: 'aborted' }) };
}

// Play text: server /api/tts audio (Piper) first, browser speechSynthesis as
// last-resort fallback. `slow: true` requests Piper slow=1 (server) or a 0.7
// rate (browser); `rate` applies to the browser fallback only.
// `onStart`/`onEnd` fire once each; the returned promise resolves once playback
// starts (so callers get an immediate result for notices/loading states).
export async function speakText(text, { langCode, rate = 0.9, slow = false, onEnd, onStart, onToken } = {}) {
  const clean = String(text == null ? '' : text).trim();
  if (!clean) return { ok: false, reason: 'empty' };

  // Supersede any current playback (stop previous, play new). Only cancel
  // browser synthesis when a browser utterance is active so server audio is
  // never held up by unrelated speechSynthesis.cancel() calls.
  cancelPlayback({ cancelSynth: activeBrowserSpeech });
  const token = playbackToken;
  if (typeof onToken === 'function') {
    try {
      onToken(token);
    } catch {
      /* ignore callback errors */
    }
  }
  const cancelHandle = makeCancelHandle();
  const runOnStart = onceFn(onStart);
  const runOnEnd = onceFn(onEnd);
  let activeEnd = null;
  const record = {
    token,
    cancel: () => {
      cancelHandle.cancel();
      if (activeEnd) activeEnd();
      else runOnEnd();
    },
  };
  activePlayback = record;
  const release = () => {
    if (activePlayback === record) activePlayback = null;
  };

  try {
    // 1) Server neural TTS (Piper).
    let server = { available: false };
    try {
      server = await Promise.race([getServerTts(langCode), cancelHandle.promise]);
    } catch (err) {
      if (err === CANCELLED) {
        release();
        return { ok: false, reason: 'cancelled' };
      }
      server = { available: false };
    }
    if (token !== playbackToken) {
      release();
      return { ok: false, reason: 'cancelled' };
    }
    let serverFailed = false;
    if (server && server.available) {
      const audio = ensureAudioElement();
      if (audio) {
        const url = serverTtsUrl(langCode, clean, { slow: !!slow });
        const attempt = startServerAudioAttempt(audio, url);
        let startRes;
        try {
          startRes = await Promise.race([attempt.promise, cancelHandle.promise]);
        } catch {
          attempt.abort();
          teardownAudio();
          release();
          return { ok: false, reason: 'cancelled' };
        }
        if (token !== playbackToken) {
          attempt.abort();
          teardownAudio();
          release();
          return { ok: false, reason: 'cancelled' };
        }
        if (startRes && startRes.ok) {
          runOnStart();
          let finished = false;
          let detach = () => {};
          const finish = () => {
            if (finished) return;
            finished = true;
            detach();
            release();
            runOnEnd();
          };
          const onEnded = () => finish();
          const onErr = () => finish();
          detach = () => {
            try {
              audio.removeEventListener('ended', onEnded);
              audio.removeEventListener('error', onErr);
            } catch {
              /* ignore */
            }
          };
          audio.addEventListener('ended', onEnded);
          audio.addEventListener('error', onErr);
          activeEnd = () => {
            detach();
            finish();
          };
          if (startRes.ended) finish();
          return { ok: true, engine: 'piper', voice: server.voice || null, slow: !!slow };
        }
        // Server audio failed before playback started (503, network, decode).
        serverFailed = true;
        attempt.abort();
        teardownAudio();
      } else {
        serverFailed = true;
      }
    }

    // 2) Browser speechSynthesis fallback (base-voice-first pickVoice).
    if (!synthSupported()) {
      release();
      runOnEnd();
      return { ok: false, reason: serverFailed ? 'error' : 'unsupported' };
    }
    const bcp47 = ttsLang(langCode);
    let voices;
    try {
      voices = await Promise.race([getVoicesReady(), cancelHandle.promise]);
    } catch (err) {
      release();
      if (err === CANCELLED) return { ok: false, reason: 'cancelled' };
      runOnEnd();
      return { ok: false, reason: 'error' };
    }
    if (token !== playbackToken) {
      release();
      return { ok: false, reason: 'cancelled' };
    }
    const voice = pickVoice(voices, bcp47);
    if (!voice) {
      release();
      runOnEnd();
      // If server TTS was available but the audio request failed, don't claim
      // "no voice on this device" — report a generic playback error instead.
      return { ok: false, reason: serverFailed ? 'error' : 'no-voice', langCode };
    }
    let browserFinished = false;
    const finishBrowser = () => {
      if (browserFinished) return;
      browserFinished = true;
      activeBrowserSpeech = false;
      release();
      runOnEnd();
    };
    activeEnd = finishBrowser;
    const utterance = new window.SpeechSynthesisUtterance(String(clean));
    utterance.lang = bcp47 || voice.lang;
    utterance.voice = voice;
    utterance.rate = slow ? 0.7 : Math.min(2, Math.max(0.5, Number(rate) || 0.9));
    utterance.onstart = () => runOnStart();
    utterance.onend = () => finishBrowser();
    utterance.onerror = () => finishBrowser();
    try {
      if (window.speechSynthesis.paused && typeof window.speechSynthesis.resume === 'function') {
        window.speechSynthesis.resume();
      }
    } catch {
      /* ignore */
    }
    try {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* ignore */
      }
      activeBrowserSpeech = true;
      window.speechSynthesis.speak(utterance);
    } catch {
      activeBrowserSpeech = false;
      release();
      runOnEnd();
      return { ok: false, reason: 'error' };
    }
    if (token !== playbackToken) {
      return { ok: false, reason: 'cancelled' };
    }
    runOnStart();
    return { ok: true, engine: 'browser', voice, slow: !!slow };
  } catch (err) {
    release();
    if (err === CANCELLED) return { ok: false, reason: 'cancelled' };
    runOnEnd();
    return { ok: false, reason: 'error' };
  }
}

// ---- Speech recognition ----------------------------------------------------

export const RECOGNITION_MAX_MS = 10000;
export const RECOGNITION_START_DELAY_MS = 250;
const STOP_GRACE_MS = 400;
const FINAL_ABORT_GRACE_MS = 500;

// Most recent control, kept even after it finishes while it may still have
// pending timers or an un-ended recognizer. A new listenOnce() supersedes it
// (cancels timers, aborts the old recognizer) before creating/starting a new
// one so Android Chrome's audio session is cleanly released.
let latestControl = null;

export function recognitionSupported() {
  return typeof window !== 'undefined' && !!(window.SpeechRecognition || window.webkitSpeechRecognition);
}

// Graceful stop of the active recognizer (user stop / route change / new
// request): during the start settle delay cancels the pending start (never
// calls rec.start()); once started asks the recognizer to finalize and lets a
// pending final result arrive, aborting ~400 ms later if it hasn't ended.
// Callbacks fire at most once (see listenOnce).
export function stopListening() {
  const active = activeRecognition;
  if (!active) return;
  try {
    active.stop();
  } catch {
    /* ignore */
  }
}

function recognitionLimit(maxMs) {
  const requested = Number(maxMs);
  if (Number.isFinite(requested) && requested > 0) return requested;
  let override = 0;
  try {
    override = Number(typeof window !== 'undefined' ? window.__POLY_RECOGNITION_MAX_MS : 0);
  } catch {
    override = 0;
  }
  if (Number.isFinite(override) && override > 0) return override;
  return RECOGNITION_MAX_MS;
}

function recognitionStartDelay(optionDelay) {
  if (optionDelay !== undefined && optionDelay !== null && optionDelay !== '') {
    const requested = Number(optionDelay);
    if (Number.isFinite(requested) && requested >= 0) return requested;
  }
  let override = NaN;
  try {
    override = Number(typeof window !== 'undefined' ? window.__POLY_RECOGNITION_START_DELAY_MS : NaN);
  } catch {
    override = NaN;
  }
  if (Number.isFinite(override) && override >= 0) return override;
  return RECOGNITION_START_DELAY_MS;
}

// Compact comparison form: Unicode NFD, combining diacritics stripped,
// lowercase, punctuation/symbols removed, and all whitespace removed so word
// merges/splits ("bussi keskustaan" vs "bussikeskustaan") cost nothing.
export function normalizeSpeech(value) {
  return Array.from(
    String(value == null ? '' : value)
      .normalize('NFD')
      .replace(/\p{M}/gu, '')
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]/gu, '')
  ).join('');
}

function levenshtein(a, b) {
  const m = Array.from(a).length;
  const n = Array.from(b).length;
  if (!m) return n;
  if (!n) return m;
  const A = Array.from(a);
  const B = Array.from(b);
  let prev = new Array(n + 1);
  let cur = new Array(n + 1);
  for (let j = 0; j <= n; j++) prev[j] = j;
  for (let i = 1; i <= m; i++) {
    cur[0] = i;
    for (let j = 1; j <= n; j++) {
      const cost = A[i - 1] === B[j - 1] ? 0 : 1;
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
    }
    [prev, cur] = [cur, prev];
  }
  return prev[n];
}

// 0–100 forgiving similarity: character-level Levenshtein (code points) on
// diacritic/punctuation/whitespace-insensitive compact strings.
export function scoreSpeech(heard, target) {
  const t = normalizeSpeech(target);
  const h = normalizeSpeech(heard);
  if (!t || !h) return 0;
  const maxLen = Math.max(Array.from(t).length, Array.from(h).length);
  if (!maxLen) return 0;
  const dist = levenshtein(t, h);
  const score = Math.round(100 * Math.max(0, 1 - dist / maxLen));
  return Math.max(0, Math.min(100, score));
}

// options: { langCode, onResult, onError, onEnd, onInterim, maxMs, startDelayMs }
// Returns the attempt control synchronously when SpeechRecognition exists
// (null only when unsupported). `rec.start()` is delayed by ~250 ms (after
// aborting/superseding the previous recognizer) so Chrome Android can release
// its audio session; the hard timeout starts when start() is actually called.
export function listenOnce({ langCode, onResult, onError, onEnd, onInterim, maxMs, startDelayMs } = {}) {
  const SR = typeof window !== 'undefined' ? window.SpeechRecognition || window.webkitSpeechRecognition : null;
  if (!SR) {
    if (typeof onError === 'function') {
      try {
        onError('unsupported');
      } catch {
        /* ignore */
      }
    }
    return null;
  }

  // 1) Supersede the previous attempt BEFORE creating/starting the new
  // recognizer: cancel all its pending timers (main timeout, grace/abort,
  // delayed start), mark it superseded, and explicitly abort the old
  // recognizer so a stale abort timer can never fire into the new attempt.
  const previous = latestControl;
  if (previous) {
    try {
      previous.supersede();
    } catch {
      /* ignore */
    }
  }
  if (activeRecognition) activeRecognition = null;

  let rec;
  try {
    rec = new SR();
  } catch {
    if (typeof onError === 'function') {
      try {
        onError('unsupported');
      } catch {
        /* ignore */
      }
    }
    return null;
  }

  const limitMs = recognitionLimit(maxMs);
  const delayMs = recognitionStartDelay(startDelayMs);
  let finished = false;
  let superseded = false;
  let started = false;
  let recEnded = false;
  let endCalled = false;
  let startTimer = null;
  let timeoutTimer = null;
  let graceTimer = null;
  let control = null;

  const safe = (fn, arg) => {
    if (typeof fn !== 'function') return;
    try {
      fn(arg);
    } catch {
      /* ignore listener errors */
    }
  };
  const clearStartTimer = () => {
    if (startTimer) {
      clearTimeout(startTimer);
      startTimer = null;
    }
  };
  const clearMainTimer = () => {
    if (timeoutTimer) {
      clearTimeout(timeoutTimer);
      timeoutTimer = null;
    }
  };
  const clearGraceTimer = () => {
    if (graceTimer) {
      clearTimeout(graceTimer);
      graceTimer = null;
    }
  };
  const clearTimers = () => {
    clearStartTimer();
    clearMainTimer();
    clearGraceTimer();
  };
  const callEndOnce = () => {
    if (endCalled) return;
    endCalled = true;
    safe(onEnd);
  };
  // Idempotent completion: clears all timers, releases activeRecognition,
  // reports an optional error code once, and calls onEnd exactly once. All
  // late browser events are ignored once finished/superseded.
  const finish = (errorCode, { stopRec = false, abortRec = false } = {}) => {
    if (finished || superseded) return false;
    finished = true;
    clearTimers();
    if (activeRecognition === control) activeRecognition = null;
    if (stopRec) {
      try {
        rec.stop();
      } catch {
        /* ignore */
      }
    }
    if (abortRec) {
      try {
        rec.abort();
      } catch {
        /* ignore */
      }
    }
    if (errorCode) safe(onError, errorCode);
    callEndOnce();
    return true;
  };
  // Called when a newer listenOnce() starts: cancel every old timer, block all
  // stale events, abort the old recognizer (before the new one is created),
  // and complete any still-pending attempt callbacks exactly once.
  const supersede = () => {
    if (superseded) return;
    superseded = true;
    const wasFinished = finished;
    finished = true;
    clearTimers();
    if (activeRecognition === control) activeRecognition = null;
    try {
      rec.abort();
    } catch {
      /* ignore */
    }
    if (!wasFinished && !endCalled) {
      // Attempt was still starting/listening/in stop-grace: notify once; a
      // pending start is cancelled and rec.start() is never called.
      safe(onError, 'aborted');
      callEndOnce();
    }
  };

  control = {
    rec,
    supersede,
    stop: () => {
      if (finished || superseded) return;
      if (!started) {
        // Stop during the settle delay: cancel the pending start entirely
        // (rec.start() is never called); callbacks fire once.
        finish('aborted');
        return;
      }
      // Started: clear the hard timeout and ask the recognizer to finalize;
      // if no final result/end arrives within the grace window, abort and
      // finish with 'aborted'.
      clearMainTimer();
      if (activeRecognition === control) activeRecognition = null;
      try {
        rec.stop();
      } catch {
        /* ignore */
      }
      if (finished || superseded || recEnded) return;
      clearGraceTimer();
      graceTimer = setTimeout(() => {
        graceTimer = null;
        if (finished || superseded || recEnded) return;
        finish('aborted', { abortRec: true });
      }, STOP_GRACE_MS);
    },
  };
  latestControl = control;
  activeRecognition = control;

  rec.lang = ttsLang(langCode) || langMeta(langCode).tts || 'en-US';
  rec.interimResults = true;
  rec.continuous = false;
  rec.maxAlternatives = 3;

  const extractAlts = (result) => {
    const out = [];
    if (!result) return out;
    let len = 0;
    try {
      len = Number(result.length) || 0;
    } catch {
      len = 0;
    }
    if (!len) len = result[0] != null ? 1 : 0;
    for (let j = 0; j < len && out.length < 3; j++) {
      const alt = result[j];
      const text = alt && alt.transcript != null ? String(alt.transcript).trim() : '';
      if (text && !out.includes(text)) out.push(text);
    }
    return out.slice(0, 3);
  };

  rec.onresult = (event) => {
    if (finished || superseded || !started) return;
    const results = event && event.results;
    if (!results) return;
    let total = 0;
    try {
      total = Number(results.length) || 0;
    } catch {
      total = 0;
    }
    const finals = [];
    let sawFinal = false;
    let combined = '';
    let interim = '';
    for (let i = 0; i < total; i++) {
      const r = results[i];
      if (!r) continue;
      if (r.isFinal) {
        sawFinal = true;
        const alts = extractAlts(r);
        if (alts.length) {
          finals.push({ alts, text: alts[0] });
          combined = combined ? `${combined} ${alts[0]}` : alts[0];
        }
      } else {
        const t = r[0] && r[0].transcript != null ? String(r[0].transcript).trim() : '';
        if (t) interim = interim ? `${interim} ${t}` : t;
      }
    }
    if (finals.length) {
      // Final result: build up to 3 alternatives from the best final result
      // (multi-segment finals combine their primary transcripts).
      let alts;
      if (finals.length === 1) {
        alts = finals[0].alts.slice(0, 3);
      } else {
        alts = [combined];
        const best = finals[finals.length - 1].alts;
        for (let j = 1; j < best.length && alts.length < 3; j++) {
          if (!alts.includes(best[j])) alts.push(best[j]);
        }
      }
      if (!alts.length) {
        finish('no-result', { stopRec: true });
        return;
      }
      // Mark finished before stopping/callbacks so any re-entrant events from
      // rec.stop()/rec.abort() are ignored.
      finished = true;
      clearTimers();
      if (activeRecognition === control) activeRecognition = null;
      safe(onResult, alts);
      try {
        rec.stop();
      } catch {
        /* ignore */
      }
      if (!recEnded && !superseded) {
        graceTimer = setTimeout(() => {
          graceTimer = null;
          if (superseded || recEnded || latestControl !== control) return;
          try {
            rec.abort();
          } catch {
            /* ignore */
          }
        }, FINAL_ABORT_GRACE_MS);
      }
      callEndOnce();
      return;
    }
    if (sawFinal) {
      // A final result with only blank alternatives: finish immediately as a
      // miss so callers reset instead of waiting for timeout/onend.
      finish('no-result', { stopRec: true });
      return;
    }
    if (interim && typeof onInterim === 'function') safe(onInterim, interim);
  };

  rec.onerror = (event) => {
    if (finished || superseded || !started) return;
    const code = event && event.error ? String(event.error) : 'error';
    finish(code);
  };

  rec.onend = () => {
    recEnded = true;
    clearGraceTimer();
    if (finished || superseded || !started) return;
    finish('no-result');
  };

  // 2) Settle delay before rec.start(): after aborting any previous recognizer
  // Chrome Android needs a moment to release the audio session. The hard
  // timeout is armed only once rec.start() has actually been called.
  const beginStart = () => {
    startTimer = null;
    if (finished || superseded) return;
    started = true;
    try {
      rec.start();
    } catch {
      finish('start-failed');
      return;
    }
    if (finished || superseded) return;
    timeoutTimer = setTimeout(() => {
      if (finished || superseded || !started) return;
      finish('no-speech-timeout', { abortRec: true, stopRec: true });
    }, limitMs);
  };

  if (delayMs <= 0) {
    beginStart();
  } else {
    startTimer = setTimeout(beginStart, delayMs);
  }
  return control;
}
