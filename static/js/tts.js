// Server-side neural TTS (Piper) status + URL helpers.
// Speech playback itself lives in speech.js: server /api/tts audio is the
// primary source, browser speechSynthesis is the last-resort fallback.

export const TTS_MAX_TEXT = 400;
const STATUS_URL = '/api/tts/status';
const STATUS_TIMEOUT_MS = 1500;
const FAILURE_THROTTLE_MS = 1000;

let statusPromise = null;
let statusResult = null;
let lastFailureAt = 0;

function unavailableStatus() {
  return { available: false, piper: false, ffmpeg: false, engines: {}, error: true };
}

export function resetServerTtsStatus() {
  statusPromise = null;
  statusResult = null;
  lastFailureAt = 0;
}

export function getCachedServerTtsStatus() {
  return statusResult;
}

async function fetchServerTtsStatus() {
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  let timer = null;
  const timeoutPromise = new Promise((_, reject) => {
    timer = setTimeout(() => {
      try {
        if (controller) controller.abort();
      } catch {
        /* ignore */
      }
      reject(new Error('tts_status_timeout'));
    }, STATUS_TIMEOUT_MS);
  });
  try {
    if (typeof fetch !== 'function') throw new Error('fetch_unavailable');
    const res = await Promise.race([
      fetch(STATUS_URL, {
        method: 'GET',
        headers: { Accept: 'application/json' },
        cache: 'no-store',
        signal: controller ? controller.signal : undefined,
      }),
      timeoutPromise,
    ]);
    if (!res || !res.ok) throw new Error('tts_status_http');
    const data = await Promise.race([res.json(), timeoutPromise]);
    if (!data || typeof data !== 'object' || typeof data.available !== 'boolean') {
      throw new Error('tts_status_bad_payload');
    }
    const engines = data.engines && typeof data.engines === 'object' ? data.engines : {};
    return {
      available: !!data.available,
      piper: !!data.piper,
      ffmpeg: !!data.ffmpeg,
      engines,
    };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

// Lazily fetch /api/tts/status with a short timeout (1.5 s) and cache the
// in-flight promise + successful result. Failures/timeouts are NOT cached
// permanently: the promise clears and a short throttle (1 s) lets a later call
// retry. Callers always get an object (never a rejection).
export function serverTtsStatus({ force = false } = {}) {
  if (force) resetServerTtsStatus();
  if (statusResult) return Promise.resolve(statusResult);
  if (statusPromise) return statusPromise;
  if (lastFailureAt && Date.now() - lastFailureAt < FAILURE_THROTTLE_MS) {
    return Promise.resolve(unavailableStatus());
  }
  statusPromise = fetchServerTtsStatus()
    .then((result) => {
      statusResult = result;
      statusPromise = null;
      lastFailureAt = 0;
      return result;
    })
    .catch(() => {
      statusPromise = null;
      statusResult = null;
      lastFailureAt = Date.now();
      return unavailableStatus();
    });
  return statusPromise;
}

// Resolve { available, slow, voice } for a language, waiting at most ~1.5 s
// for the status probe. available requires both the overall server status and
// the language engine to be available.
export async function getServerTts(langCode) {
  const status = await serverTtsStatus();
  const engine = status && status.engines ? status.engines[langCode] : null;
  const available = !!(status && status.available && engine && engine.available);
  return {
    available,
    slow: !!(available && engine && (engine.slow_available === undefined || engine.slow_available)),
    voice: engine && engine.voice ? String(engine.voice) : null,
  };
}

// Build /api/tts URL. Text is trimmed and truncated to 400 chars (the server
// rejects longer text); slow=1 requests Piper's natural slow length-scale.
export function serverTtsUrl(langCode, text, { slow = false } = {}) {
  const clean = String(text == null ? '' : text)
    .trim()
    .slice(0, TTS_MAX_TEXT)
    .trim();
  return `/api/tts?lang=${encodeURIComponent(langCode)}&text=${encodeURIComponent(clean)}&slow=${slow ? '1' : '0'}`;
}
