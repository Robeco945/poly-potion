// Tutor spoken messages: clean/chunk tutor or learner text for /api/tts
// (Piper, 400-char/encoded-URL safe) and play chunks sequentially with the
// same single global audio as speakText()/stopSpeaking().
import { currentPlaybackToken, speakText, stopSpeaking } from './speech.js';

export const SPEECH_CHUNK_MAX_CHARS = 400;
export const SPEECH_CHUNK_MAX_ENCODED = 1800;

const ROMAN_RE = /^(romanization|pinyin|pronunciation|transliteration)\s*[:：-]/i;
const PRIMARY = new Set(['.', '!', '?', '…', '。', '！', '？', ';', '；']);
const SECONDARY = new Set([',', '，', '、', ':', '：', '—', '–']);
const CLOSERS = new Set(['"', "'", '”', '’', '»', ')', ']', '}']);

function safeCall(fn, ...args) {
  if (typeof fn !== 'function') return;
  try {
    fn(...args);
  } catch {
    /* ignore callback errors */
  }
}

function normalizeInline(s) {
  return String(s == null ? '' : s)
    .replace(/\s+/gu, ' ')
    .trim();
}

function fitsChunk(s) {
  if (!s) return false;
  if (Array.from(s).length > SPEECH_CHUNK_MAX_CHARS) return false;
  try {
    return encodeURIComponent(s).length <= SPEECH_CHUNK_MAX_ENCODED;
  } catch {
    return false;
  }
}

function stripMarkdownLine(raw) {
  let s = String(raw == null ? '' : raw);
  s = s.replace(/^\s{0,3}#{1,6}\s+/, ''); // heading prefix
  s = s.replace(/^\s*[-*+]\s+/, ''); // bullet prefix
  s = s.replace(/`+/g, '');
  s = s.replace(/\*\*|__/g, '');
  s = s.replace(/[*_]/g, '');
  s = s.replace(/\(\s*(?:romanization|pinyin|pronunciation|transliteration)\s*[:：-][^)]*\)/gi, ' ');
  s = s.replace(/[ \t]+/g, ' ').trim();
  return s;
}

function isRomanizationLine(cleaned) {
  const probe = cleaned.replace(/^[\s"'“”‘’«»]+|[\s"'“”‘’«»]+$/gu, '');
  return ROMAN_RE.test(probe);
}

function splitAtBoundary(text, boundarySet) {
  const cps = Array.from(text);
  const out = [];
  let cur = '';
  for (let i = 0; i < cps.length; i += 1) {
    const ch = cps[i];
    cur += ch;
    if (ch === '\n') {
      out.push(cur);
      cur = '';
      continue;
    }
    if (boundarySet.has(ch)) {
      while (i + 1 < cps.length && boundarySet.has(cps[i + 1])) {
        cur += cps[i + 1];
        i += 1;
      }
      while (i + 1 < cps.length && CLOSERS.has(cps[i + 1])) {
        cur += cps[i + 1];
        i += 1;
      }
      if (i + 1 >= cps.length || /\s/u.test(cps[i + 1])) {
        while (i + 1 < cps.length && /\s/u.test(cps[i + 1]) && cps[i + 1] !== '\n') {
          cur += cps[i + 1];
          i += 1;
        }
        out.push(cur);
        cur = '';
      }
    }
  }
  if (cur) out.push(cur);
  return out;
}

function hardSplit(text) {
  const out = [];
  let cur = '';
  for (const cp of Array.from(text)) {
    const cand = cur + cp;
    if (cur && !fitsChunk(cand)) {
      const trimmed = cur.trim();
      if (trimmed) out.push(trimmed);
      cur = cp;
    } else {
      cur = cand;
    }
  }
  const last = cur.trim();
  if (last) out.push(last);
  return out;
}

function splitToFit(text, level = 0) {
  const t = normalizeInline(text);
  if (!t) return [];
  if (fitsChunk(t)) return [t];
  if (level >= 3) return hardSplit(t);
  let parts;
  if (level === 0) parts = splitAtBoundary(t, PRIMARY);
  else if (level === 1) parts = splitAtBoundary(t, SECONDARY);
  else parts = t.split(/\s+/u);
  const cleaned = parts.map((p) => normalizeInline(p)).filter(Boolean);
  if (!cleaned.length) return hardSplit(t);
  const out = [];
  let cur = '';
  const push = () => {
    const x = cur.trim();
    if (x) out.push(x);
    cur = '';
  };
  for (const piece of cleaned) {
    if (!fitsChunk(piece)) {
      push();
      const subs = splitToFit(piece, level + 1);
      for (const sub of subs) {
        const cand = cur ? `${cur} ${sub}` : sub;
        if (fitsChunk(cand)) cur = cand;
        else {
          push();
          cur = sub;
        }
      }
      continue;
    }
    const cand = cur ? `${cur} ${piece}` : piece;
    if (fitsChunk(cand)) cur = cand;
    else {
      push();
      cur = piece;
    }
  }
  push();
  return out;
}

// Pure, testable cleaner/splitter. Strips markdown markers, drops
// Romanization/Pinyin/Pronunciation/Transliteration lines (and inline
// parentheticals), keeps target-script lines, and splits into sequential
// chunks each ≤400 code points and ≤1800 encoded URL characters. Never splits
// inside a surrogate pair. Falls back to the markdown-stripped original when
// filtering would remove everything.
export function buildSpeechChunks(text, langCode) {
  void langCode;
  const original = String(text == null ? '' : text);
  if (!original.trim()) return [];
  const allLines = [];
  const speechLines = [];
  for (const raw of original.split(/\r?\n/u)) {
    const cleaned = stripMarkdownLine(raw);
    if (!cleaned) continue;
    allLines.push(cleaned);
    if (!isRomanizationLine(cleaned)) speechLines.push(cleaned);
  }
  let lines = speechLines.length ? speechLines : allLines;
  if (!lines.length) {
    const fallback = normalizeInline(stripMarkdownLine(original));
    lines = fallback ? [fallback] : [];
  }
  if (!lines.length) return [];
  const source = lines.join('\n').trim();
  if (!source) return [];
  return splitToFit(source, 0).filter((c) => c && c.trim());
}

// User bubbles in ru/uk need Cyrillic, zh needs Hanzi; it/fi accept any letter.
// English/romanized-only messages in ru/uk/zh are skipped (the tutor reply
// echoes the target-language form and is spoken instead).
export function userMessageSpeakable(text, langCode) {
  const t = String(text == null ? '' : text).trim();
  if (!t) return false;
  const code = String(langCode || '').toLowerCase();
  if (code === 'ru' || code === 'uk') return /[\u0400-\u04FF]/u.test(t);
  if (code === 'zh') return /[\u4E00-\u9FFF]/u.test(t);
  return /\p{L}/u.test(t);
}

let chunkSeq = 0;

// Sequential chunked playback. Starting a new chunked playback (or any other
// speakText / stopSpeaking / Stop click) cancels current audio and marks older
// loops stale. onState fires 'playing', then exactly one of 'idle' / 'error'
// followed by 'idle' (errors never leave callers stuck in a playing state).
export function speakTextChunked(text, { langCode, slow = false, rate, onState } = {}) {
  const chunks = buildSpeechChunks(text, langCode);
  const seq = (chunkSeq += 1);
  let stopped = false;
  let stateEnded = false;
  let statePlaying = false;

  const emit = (state) => {
    if (state === 'playing') {
      if (stateEnded || statePlaying) return;
      statePlaying = true;
      safeCall(onState, 'playing');
    } else if (state === 'error') {
      if (stateEnded) return;
      safeCall(onState, 'error');
    } else if (state === 'idle') {
      if (stateEnded) return;
      stateEnded = true;
      safeCall(onState, 'idle');
    }
  };

  const control = { promise: null, stop: null };
  control.stop = () => {
    if (stopped) return;
    stopped = true;
    if (!stateEnded && seq === chunkSeq) {
      chunkSeq += 1;
      stopSpeaking();
    }
    emit('idle');
  };

  if (!chunks.length) {
    emit('idle');
    control.promise = Promise.resolve({ ok: false, reason: 'empty', chunks: 0, played: 0 });
    return control;
  }

  // Take over the single global audio channel before starting chunk 1.
  stopSpeaking();

  control.promise = (async () => {
    let failedReason = '';
    let cancelled = false;
    let played = 0;
    for (let i = 0; i < chunks.length; i += 1) {
      if (stopped || seq !== chunkSeq) {
        cancelled = true;
        break;
      }
      let myToken = null;
      let endResolve = () => {};
      const chunkEnd = new Promise((resolve) => {
        endResolve = resolve;
      });
      let ended = false;
      const onEnd = () => {
        if (ended) return;
        ended = true;
        endResolve();
      };
      const onToken = (token) => {
        myToken = token;
      };
      let res;
      try {
        res = await speakText(chunks[i], { langCode, slow: !!slow, rate, onEnd, onToken });
      } catch {
        res = { ok: false, reason: 'error' };
      }
      if (stopped || seq !== chunkSeq) {
        cancelled = true;
        break;
      }
      if (!res || !res.ok) {
        if (res && res.reason === 'cancelled') cancelled = true;
        else failedReason = (res && res.reason) || 'error';
        break;
      }
      emit('playing');
      played += 1;
      await chunkEnd;
      if (stopped || seq !== chunkSeq) {
        cancelled = true;
        break;
      }
      if (myToken !== null && currentPlaybackToken() !== myToken) {
        cancelled = true;
        break;
      }
    }
    if (failedReason) emit('error');
    emit('idle');
    return {
      ok: !failedReason && !cancelled && played === chunks.length,
      reason: failedReason || (cancelled ? 'cancelled' : undefined),
      chunks: chunks.length,
      played,
    };
  })();
  control.promise.catch(() => {});
  return control;
}
