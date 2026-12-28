#!/usr/bin/env node
/* Poly Potion screenshot driver.
 *
 * Requires a running server (default http://127.0.0.1:5099) on a TEMP DB.
 * Usage:
 *   PP_DB=/tmp/opencode/polypotion-ui.sqlite3 node scripts/screenshot.mjs
 *
 * Env:
 *   PP_BASE_URL   server base URL (default http://127.0.0.1:5099)
 *   PP_DB         SQLite path of the TEMP server DB (enables chat fixtures and
 *                 per-viewport session-state restore via a template copy)
 *   PP_OUT        output dir (default docs/screenshots)
 *   PP_VIEWPORTS  comma list of viewport names to limit (e.g. 390x844)
 *   PP_PLAYWRIGHT path to playwright/index.mjs (default repo sibling install)
 *
 * Never point PP_DB at a production DB — the script mutates it for fixtures.
 *
 * Start the temp server WITHOUT AI engine overrides (default opencode/ollama
 * endpoints) so /api/chat/engines reports the real healthy state and the
 * tutor screenshots don't capture an offline-engine banner.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(__dirname, '..');
const BASE = (process.env.PP_BASE_URL || 'http://127.0.0.1:5099').replace(/\/$/, '');
const DB_PATH = process.env.PP_DB || '';
const OUT = process.env.PP_OUT || path.join(REPO, 'docs', 'screenshots');
const PLAYWRIGHT =
  process.env.PP_PLAYWRIGHT || path.join(os.homedir(), 'IT/AGSwebsite/frontend/node_modules/playwright/index.mjs');
const PYTHON = process.env.PP_PYTHON || path.join(REPO, '.venv/bin/python');
const TMP_DIR = fs.existsSync('/tmp/opencode') ? '/tmp/opencode' : os.tmpdir();
const TEMPLATE_DB = path.join(TMP_DIR, 'polypotion-screenshot-template.sqlite3');

const ALL_VIEWPORTS = [
  { name: '1440x900', width: 1440, height: 900, mobile: false },
  { name: '1024x800', width: 1024, height: 800, mobile: false },
  { name: '390x844', width: 390, height: 844, mobile: true },
];
const only = (process.env.PP_VIEWPORTS || '')
  .split(',')
  .map((s) => s.trim())
  .filter(Boolean);
const VIEWPORTS = only.length ? ALL_VIEWPORTS.filter((v) => only.includes(v.name)) : ALL_VIEWPORTS;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function makeWav(seconds = 3, sampleRate = 8000) {
  const n = Math.floor(seconds * sampleRate);
  const dataLen = n * 2;
  const b = Buffer.alloc(44 + dataLen);
  b.write('RIFF', 0);
  b.writeUInt32LE(36 + dataLen, 4);
  b.write('WAVE', 8);
  b.write('fmt ', 12);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(sampleRate, 24);
  b.writeUInt32LE(sampleRate * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write('data', 36);
  b.writeUInt32LE(dataLen, 40);
  return b;
}

// Deterministic SpeechRecognition stub for tutor screenshots (v2i/v2j UI);
// tests drive it through window.__polyFakeRec / __polyFireInterim/Final.
function FAKE_SR_INIT() {
  window.__POLY_RECOGNITION_START_DELAY_MS = 0;
  let seq = 0;
  class FakeSR {
    constructor() {
      this.id = ++seq;
      this.lang = '';
      this.started = false;
      this.startCalls = 0;
      this.stopCalls = 0;
      this.abortCalls = 0;
      this.onresult = null;
      this.onerror = null;
      this.onend = null;
      window.__polyFakeRec = this;
    }
    start() {
      this.started = true;
      this.startCalls += 1;
    }
    stop() {
      this.stopCalls += 1;
      this.started = false;
      if (typeof this.onend === 'function') {
        try {
          this.onend();
        } catch {
          /* ignore */
        }
      }
    }
    abort() {
      this.abortCalls += 1;
      this.started = false;
      if (typeof this.onend === 'function') {
        try {
          this.onend();
        } catch {
          /* ignore */
        }
      }
    }
  }
  for (const n of ['SpeechRecognition', 'webkitSpeechRecognition']) {
    try {
      Object.defineProperty(window, n, { configurable: true, writable: true, value: FakeSR });
    } catch {
      try {
        window[n] = FakeSR;
      } catch {
        /* ignore */
      }
    }
  }
  window.__polyFireInterim = (text) => {
    const r = window.__polyFakeRec;
    if (!r || typeof r.onresult !== 'function') return false;
    const row = [{ transcript: text, confidence: 0.9 }];
    row.isFinal = false;
    r.onresult({ results: [row], resultIndex: 0 });
    return true;
  };
  window.__polyFireFinal = (text) => {
    const r = window.__polyFakeRec;
    if (!r || typeof r.onresult !== 'function') return false;
    const row = [{ transcript: text, confidence: 0.9 }];
    Object.defineProperty(row, 'isFinal', { value: true, enumerable: true });
    r.onresult({ results: [row], resultIndex: 0 });
    return true;
  };
}

async function api(method, p, body) {
  const init = { method, headers: { Accept: 'application/json' } };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const res = await fetch(BASE + p, init);
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) throw new Error(`API ${method} ${p} -> ${res.status}: ${typeof data === 'string' ? data : JSON.stringify(data)}`);
  return data;
}

function runDb(code, spec) {
  if (!DB_PATH) return '';
  return execFileSync(PYTHON, ['-c', code], {
    input: JSON.stringify({ db: DB_PATH, ...spec }),
    encoding: 'utf8',
  });
}

const DB_FIXTURE_CODE = `
import json, sqlite3, sys, uuid
spec = json.load(sys.stdin)
conn = sqlite3.connect(spec['db'])
with conn:
    for t in spec.get('threads', []):
        conn.execute(
            "INSERT INTO chat_threads (id, language, scenario, title, engine_pref, last_engine, created_at, updated_at, opencode_session_id) VALUES (?,?,?,?,?,?,?,?,NULL)",
            (t['id'], t['language'], t['scenario'], t['title'], t.get('engine_pref', 'auto'), t.get('last_engine'), t['created_at'], t['updated_at']),
        )
    for m in spec.get('messages', []):
        conn.execute(
            "INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at) VALUES (?,?,?,?,?,?)",
            (uuid.uuid4().hex, m['thread_id'], m['role'], m['content'], m['engine'], m['created_at']),
        )
conn.close()
`;

function restoreTemplate() {
  if (!DB_PATH) return false;
  if (!fs.existsSync(TEMPLATE_DB)) return false;
  for (const ext of ['', '-journal', '-wal', '-shm']) {
    try {
      fs.unlinkSync(DB_PATH + ext);
    } catch {
      /* ignore */
    }
  }
  fs.copyFileSync(TEMPLATE_DB, DB_PATH);
  return true;
}

async function shot(page, vpName, name, { fullPage = false } = {}) {
  const dir = path.join(OUT, vpName);
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${name}.png`);
  await page.screenshot({ path: file, fullPage });
  console.log(`  saved ${path.relative(REPO, file)}`);
}

async function darkShot(page, vpName, name, { fullPage = false } = {}) {
  const dir = path.join(OUT, 'dark', vpName);
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${name}.png`);
  await page.screenshot({ path: file, fullPage });
  console.log(`  saved ${path.relative(REPO, file)}`);
}

function todayWeekdayKey(health) {
  const dateStr = health && /^\d{4}-\d{2}-\d{2}$/.test(health.date || '') ? health.date : new Date().toISOString().slice(0, 10);
  const day = new Date(`${dateStr}T00:00:00Z`).getUTCDay();
  return ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'][day];
}

async function prepareData(weekdayKey) {
  console.log('Preparing temp-DB fixture data via API…');
  const settings = await api('GET', '/api/settings');
  // Make today Italian so the daily session has dialogue + grammar + quiz +
  // speak + write items (the weekday key comes from the server's local date).
  await api('PUT', '/api/settings', {
    schedule: { ...settings.schedule, [weekdayKey]: 'it' },
    daily_minutes: 15,
    active_languages: ['it', 'fi', 'ru', 'uk', 'zh'],
    onboarded: true,
  });

  // Saved SRS cards (due now) + favourites in the phrasebook (idempotent).
  const itPb = await api('GET', '/api/phrasebook?lang=it');
  const targets = [...itPb.items.slice(0, 3), ...itPb.items.slice(3, 5)];
  for (const item of targets) {
    if (!item.saved_to_srs) await api('POST', `/api/phrasebook/${encodeURIComponent(item.id)}/save`, {});
  }
  for (const item of itPb.items.slice(0, 3)) {
    if (!item.favourite) await api('POST', `/api/phrasebook/${encodeURIComponent(item.id)}/favourite`, {});
  }
  for (const code of ['fi', 'ru']) {
    const pb = await api('GET', `/api/phrasebook?lang=${code}`);
    const pick = pb.items.find((it) => !it.saved_to_srs) || pb.items[0];
    if (pick && !pick.saved_to_srs) await api('POST', `/api/phrasebook/${encodeURIComponent(pick.id)}/save`, {});
  }
  const due = await api('GET', '/api/srs/due?limit=20');
  const gradedCard = due.cards[due.cards.length - 1];
  if (gradedCard) {
    await api('POST', `/api/srs/${encodeURIComponent(gradedCard.id)}/grade`, { grade: 'good' });
  }

  // Complete the first Italian lesson so it unlocks the next one, and the
  // Russian script lesson so ru.l1 (grammar card) is unlocked for v2d shots
  // (and ru.l0 completion lets the RU daily session produce its grammar item).
  await api('POST', '/api/lessons/it.l1/progress', { action: 'complete' });
  await api('POST', '/api/lessons/ru.l0/progress', { action: 'complete' });

  // v2e: manual tutor-memory notes so the "Tutor remembers" panel has content
  // for the tutor-memory screenshot. Fresh temp DB expected per run; guard
  // against reruns by checking existing text.
  const mem = await api('GET', '/api/chat/memory');
  const memTexts = (mem.items || []).map((it) => it.text);
  for (const note of [
    { text: "I'm learning Italian for a trip to Lecce.", lang: 'it', kind: 'note' },
    { text: 'Please speak slowly in Russian.', lang: 'ru', kind: 'note' },
  ]) {
    if (!memTexts.includes(note.text)) await api('POST', '/api/chat/memory', note);
  }

  // Tutor threads with deterministic messages.
  // With PP_DB set, the threads and messages are inserted straight into the
  // temp DB so no real AI generation is triggered (the engine probe stays
  // healthy for the screenshots); without PP_DB, threads are created via API.
  if (DB_PATH) {
    const now = Date.now();
    const iso = (sec) => new Date(now + sec * 1000).toISOString();
    const ruThreadId = randomUUID().replace(/-/g, '');
    const itThreadId = randomUUID().replace(/-/g, '');
    const msgs = [
      {
        thread_id: ruThreadId,
        role: 'user',
        content: 'Как сказать «nice to meet you»?',
        engine: null,
        created_at: iso(1),
      },
      {
        thread_id: ruThreadId,
        role: 'assistant',
        content:
          'Очень приятно! Так говорят при знакомстве.\nRomanization: Ochen\' priyatno! Tak govoryat pri znakomstve.\nКак тебя зовут?',
        engine: 'opencode',
        created_at: iso(2),
      },
      {
        thread_id: itThreadId,
        role: 'user',
        content: 'Ciao! Come si dice “my grandmother lives in Squinzano”?',
        engine: null,
        created_at: iso(10),
      },
      {
        thread_id: itThreadId,
        role: 'assistant',
        content:
          'Ciao! Si dice: «Mia nonna abita a Squinzano.» Prova a ripeterlo ad alta voce! E tu, quanti cugini hai?',
        engine: 'opencode',
        created_at: iso(11),
      },
      {
        thread_id: itThreadId,
        role: 'user',
        content: 'Ho due cugini. Abitano a Lecce.',
        engine: null,
        created_at: iso(20),
      },
      {
        thread_id: itThreadId,
        role: 'assistant',
        content:
          'Perfetto! «Ho due cugini e abitano a Lecce.» Vuoi raccontarmi del pranzo di famiglia?',
        engine: 'opencode',
        created_at: iso(21),
      },
    ];
    runDb(DB_FIXTURE_CODE, {
      messages: msgs,
      threads: [
        {
          id: ruThreadId,
          language: 'ru',
          scenario: 'Знакомство',
          title: 'Знакомство',
          last_engine: 'opencode',
          created_at: iso(1),
          updated_at: iso(2),
        },
        {
          id: itThreadId,
          language: 'it',
          scenario: 'Famiglia a Squinzano',
          title: 'Famiglia a Squinzano',
          last_engine: 'opencode',
          created_at: iso(9),
          updated_at: iso(21),
        },
      ],
    });
    console.log('  inserted chat fixtures (Italian + Russian threads)');
    return { itThreadId, ruThreadId };
  }
  const ruThread = await api('POST', '/api/chat/threads', { lang: 'ru', scenario: 'znakomstvo' });
  const itThread = await api('POST', '/api/chat/threads', { lang: 'it', scenario: 'famiglia-a-squinzano' });
  console.log('  PP_DB not set — chat threads created via API without fixture messages');
  return { itThreadId: itThread.thread.id, ruThreadId: ruThread.thread.id };
}

// The tutor screens await /api/chat/engines before painting; wait for the
// engine pills to render and settle (attached, since the sidebar is hidden on
// mobile chat view) so screenshots never catch a loading/transient state.
async function waitEnginesSettled(page) {
  await page.waitForSelector('.engines-strip .engine-pill', { state: 'attached', timeout: 15000 }).catch(() => {});
  await page.waitForSelector('.engines-strip .engine-pill.is-up', { state: 'attached', timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(350);
}

// v2q: deterministic mocked translation for the Russian tutor thread so the
// screenshot shows the expanded English translation block + engine badge
// without any real AI engine call.
const TUTOR_TRANSLATION =
  "Nice to meet you! That's what people say when getting acquainted. What's your name?";
async function captureTutorTranslated(page, vpName, shotFn, ruThreadId) {
  await page.route('**/api/chat/messages/*/translate', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    const match = /\/api\/chat\/messages\/([^/]+)\/translate/.exec(route.request().url());
    const messageId = match ? decodeURIComponent(match[1]) : 'fixture-message';
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        message_id: messageId,
        translation: TUTOR_TRANSLATION,
        engine: 'opencode',
        cached: false,
        tried: [{ engine: 'opencode', ok: true }],
      }),
    });
  });
  await page.goto(`${BASE}/#/ru/tutor/${encodeURIComponent(ruThreadId)}`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.chat-messages .roman-chat', { timeout: 20000 });
  await waitEnginesSettled(page);
  await page.locator('.msg-row.assistant [data-tutor-translate]').last().click();
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll('.msg-row.assistant .msg-translation')].some(
        (el) => !el.hidden && el.textContent.includes('Nice to meet you')
      ),
    null,
    { timeout: 6000 }
  );
  await page
    .locator('.msg-row.assistant')
    .filter({ has: page.locator('.msg-translation:not([hidden])') })
    .last()
    .scrollIntoViewIfNeeded();
  await page.waitForTimeout(250);
  await shotFn(page, vpName, 'tutor-translated');
  await page.unroute('**/api/chat/messages/*/translate');
}

function attachDiagnostics(page, bag) {
  page.on('pageerror', (err) => bag.push(`pageerror: ${err.message}`));
  page.on('console', (msg) => {
    if (msg.type() === 'error') bag.push(`console.error: ${msg.text()}`);
  });
}

async function walkSession(page, vpName) {
  await page.goto(`${BASE}/#/session`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.session-card, .summary-card', { timeout: 20000 });
  const seen = new Set();
  for (let step = 0; step < 70; step++) {
    if (await page.locator('.summary-card').count()) break;
    await page.waitForSelector('.session-card', { timeout: 15000 });
    await page.waitForTimeout(120);
    await page.evaluate(() => window.scrollTo(0, 0));
    const kind = await page.evaluate(() => {
      const c = document.querySelector('.session-card');
      if (!c) return null;
      if (c.classList.contains('item-srs')) return 'srs';
      if (c.classList.contains('item-dialogue')) return 'dialogue';
      if (c.classList.contains('item-grammar')) return 'grammar';
      if (c.classList.contains('item-script')) return 'script';
      if (c.classList.contains('item-speak')) return 'speak';
      if (c.classList.contains('item-write')) return 'write';
      if (c.classList.contains('item-quiz')) {
        return c.querySelector('.choice-list') ? 'quiz-mc' : 'quiz-fill';
      }
      return 'unknown';
    });
    if (!kind || kind === 'unknown') throw new Error(`Unknown session card kind: ${kind}`);

    if (kind === 'srs') {
      if (await page.locator('[data-reveal]').count()) {
        await page.click('[data-reveal]');
        await page.waitForSelector('.grade-grid');
        await page.waitForTimeout(120);
      }
    }
    if (kind === 'speak' && !seen.has('session-speak')) {
      // With server Piper TTS available, voice checks succeed via
      // /api/tts/status so no "No Italian voice" notice should appear; settle
      // briefly before capturing.
      await page.waitForTimeout(700);
    }
    const captureName =
      kind === 'quiz-mc' || kind === 'quiz-fill'
        ? 'session-quiz'
        : kind === 'script'
        ? 'session-script'
        : `session-${kind}`;
    if (!seen.has(captureName)) {
      seen.add(captureName);
      await page.evaluate(() => window.scrollTo(0, 0));
      await shot(page, vpName, captureName);
    }

    if (kind === 'srs') {
      await page.click('[data-grade="good"]');
      await page.waitForSelector('.srs-result');
    } else if (kind === 'dialogue' || kind === 'grammar' || kind === 'script') {
      await page.click('[data-item-done]');
      await page.waitForSelector('.done-banner');
    } else if (kind === 'quiz-mc') {
      await page.locator('.choice-btn').first().click();
      await page.waitForSelector('[data-check]:not([disabled])');
      await page.click('[data-check]');
      await page.waitForSelector('.feedback');
    } else if (kind === 'quiz-fill') {
      await page.fill('[data-answer-input]', 'sono');
      await page.click('[data-check]');
      await page.waitForSelector('.feedback');
    } else if (kind === 'write') {
      await page.fill('[data-answer-input]', 'Piacere');
      await page.click('[data-check]');
      await page.waitForSelector('.feedback');
    } else if (kind === 'speak') {
      if (await page.locator('[data-self-toggle]').isVisible().catch(() => false)) {
        await page.click('[data-self-toggle]');
      }
      await page.locator('[data-rate="3"]').waitFor({ state: 'visible' });
      await page.locator('[data-rate="3"]').click();
      await page.waitForSelector('.speak-done');
    }

    if ((kind === 'quiz-mc' || kind === 'quiz-fill' || kind === 'write') && !seen.has('session-feedback')) {
      seen.add('session-feedback');
      await page.waitForTimeout(150);
      await page.locator('.feedback').first().scrollIntoViewIfNeeded();
      await page.waitForTimeout(120);
      await shot(page, vpName, 'session-feedback');
    }

    const next = page.locator('[data-next]');
    await next.waitFor({ state: 'visible' });
    await page.waitForFunction(
      () => {
        const b = document.querySelector('[data-next]');
        return b && !b.disabled;
      },
      null,
      { timeout: 10000 }
    );
    const label = (await next.innerText()).trim();
    await next.click();
    if (/finish session/i.test(label)) {
      await page.waitForSelector('.summary-card', { timeout: 20000 });
      break;
    }
  }
  if (!(await page.locator('.summary-card').count())) throw new Error('Session walk did not reach the summary');
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(220);
  await shot(page, vpName, 'session-summary');
}

async function darkSessionShots(page, vpName) {
  await page.goto(`${BASE}/#/session`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.session-card, .summary-card', { timeout: 20000 });
  const wanted = new Set(['session-srs', 'session-quiz']);
  for (let step = 0; step < 60 && wanted.size; step++) {
    if (await page.locator('.summary-card').count()) break;
    await page.waitForSelector('.session-card', { timeout: 15000 });
    await page.waitForTimeout(120);
    await page.evaluate(() => window.scrollTo(0, 0));
    const kind = await page.evaluate(() => {
      const c = document.querySelector('.session-card');
      if (!c) return null;
      if (c.classList.contains('item-srs')) return 'srs';
      if (c.classList.contains('item-dialogue')) return 'dialogue';
      if (c.classList.contains('item-grammar')) return 'grammar';
      if (c.classList.contains('item-script')) return 'script';
      if (c.classList.contains('item-speak')) return 'speak';
      if (c.classList.contains('item-write')) return 'write';
      if (c.classList.contains('item-quiz')) {
        return c.querySelector('.choice-list') ? 'quiz-mc' : 'quiz-fill';
      }
      return 'unknown';
    });
    if (!kind || kind === 'unknown') throw new Error(`Unknown dark session card kind: ${kind}`);
    if (kind === 'srs' && (await page.locator('[data-reveal]').count())) {
      await page.click('[data-reveal]');
      await page.waitForSelector('.grade-grid');
      await page.waitForTimeout(150);
    }
    const captureName =
      kind === 'quiz-mc' || kind === 'quiz-fill'
        ? 'session-quiz'
        : kind === 'script'
        ? 'session-script'
        : `session-${kind}`;
    if (wanted.has(captureName)) {
      wanted.delete(captureName);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(150);
      await darkShot(page, vpName, captureName);
      if (!wanted.size) break;
    }
    if (kind === 'srs') {
      await page.click('[data-grade="good"]');
      await page.waitForSelector('.srs-result');
    } else if (kind === 'dialogue' || kind === 'grammar' || kind === 'script') {
      await page.click('[data-item-done]');
      await page.waitForSelector('.done-banner');
    } else if (kind === 'quiz-mc') {
      await page.locator('.choice-btn').first().click();
      await page.waitForSelector('[data-check]:not([disabled])');
      await page.click('[data-check]');
      await page.waitForSelector('.feedback');
    } else if (kind === 'quiz-fill') {
      await page.fill('[data-answer-input]', 'sono');
      await page.click('[data-check]');
      await page.waitForSelector('.feedback');
    } else if (kind === 'write') {
      await page.fill('[data-answer-input]', 'Piacere');
      await page.click('[data-check]');
      await page.waitForSelector('.feedback');
    } else if (kind === 'speak') {
      if (await page.locator('[data-self-toggle]').isVisible().catch(() => false)) {
        await page.click('[data-self-toggle]');
      }
      await page.locator('[data-rate="3"]').waitFor({ state: 'visible' });
      await page.locator('[data-rate="3"]').click();
      await page.waitForSelector('.speak-done');
    }
    const next = page.locator('[data-next]');
    await next.waitFor({ state: 'visible' });
    await page.waitForFunction(
      () => {
        const b = document.querySelector('[data-next]');
        return b && !b.disabled;
      },
      null,
      { timeout: 10000 }
    );
    const label = (await next.innerText()).trim();
    await next.click();
    if (/finish session/i.test(label)) {
      await page.waitForSelector('.summary-card', { timeout: 20000 });
      break;
    }
  }
  if (wanted.size) throw new Error(`Dark session capture missing: ${[...wanted].join(', ')}`);
}

async function captureCoreWordForms(page, shoot) {
  const target = await page.evaluate(() => {
    const card = [...document.querySelectorAll('.core-word-card')].find(
      (c) => (c.querySelector('.core-word-text')?.textContent || '').trim() === 'essere'
    );
    const btn = card && card.querySelector('[data-core-forms-toggle]');
    return card && btn ? card.getAttribute('data-core-word') : null;
  });
  if (!target) throw new Error('Could not find the Italian essere Forms toggle');
  const cardSel = `.core-word-card[data-core-word="${target}"]`;
  await page.locator(`${cardSel} [data-core-forms-toggle]`).click();
  await page.waitForSelector(`${cardSel} .core-forms-panel:not([hidden])`, { timeout: 5000 });
  await page.evaluate((sel) => {
    const card = document.querySelector(sel);
    if (card) window.scrollTo(0, Math.max(0, card.getBoundingClientRect().top + window.scrollY - 104));
  }, cardSel);
  await page.mouse.move(2, 2);
  await page.waitForTimeout(300);
  await shoot('core-word-forms');
  await page.locator(`${cardSel} [data-core-forms-toggle]`).click();
  await page.waitForSelector(`${cardSel} .core-forms-panel[hidden]`, { state: 'attached', timeout: 5000 });
  await page.waitForTimeout(120);
}

function normAlphaText(value) {
  return String(value == null ? '' : value)
    .replace(/\s+/gu, ' ')
    .trim()
    .toLowerCase();
}

function alphabetExpected(q, byId, casesById) {
  if (!q) return '';
  if (q.type === 'letter_latin') return byId.get(q.ref_id)?.latin || '';
  if (q.type === 'latin_letter') {
    const l = byId.get(q.ref_id);
    return l ? `${l.upper || ''}${l.lower || ''}` : '';
  }
  if (q.type === 'word_letter') {
    const l = byId.get(q.ref_id);
    if (!l) return '';
    const vals = Object.values(q.options || {});
    const hit = vals.find((v) => (l.words || []).some((w) => normAlphaText(w.target) === normAlphaText(v)));
    return hit || l.words?.[0]?.target || '';
  }
  if (q.type === 'case_sound') return casesById.get(q.ref_id)?.sound || '';
  return '';
}

function alphabetOptionKey(question, expected, wantCorrect) {
  const entries = Object.entries((question && question.options) || {});
  const found = entries.find(([, v]) => normAlphaText(v) === normAlphaText(expected));
  const correctKey = found ? found[0] : entries[0]?.[0];
  if (!correctKey) throw new Error('No alphabet option available for fixture');
  if (wantCorrect) return correctKey;
  const wrong = entries.find(([k]) => k !== correctKey);
  return wrong ? wrong[0] : correctKey;
}

// Deterministic Core quiz for screenshots after varied mixed proportions:
// keep seed=1 content, place an MC question at Q1 and sentence_build at Q2.
async function coreSeedQuizRoute(route) {
  const u = new URL(route.request().url());
  if (!u.searchParams.get('seed')) u.searchParams.set('seed', '1');
  try {
    const resp = await route.fetch({ url: u.toString() });
    const body = await resp.json();
    const questions = Array.isArray(body.questions) ? body.questions : [];
    if (questions.length) {
      let mcIdx = questions.findIndex((q) => q && q.type === 'meaning_mc' && q.options);
      if (mcIdx < 0) mcIdx = questions.findIndex((q) => q && q.options && q.type !== 'sentence_build');
      const buildIdx = questions.findIndex((q) => q && q.type === 'sentence_build');
      const used = new Set();
      const ordered = [];
      for (const idx of [mcIdx, buildIdx]) {
        if (idx >= 0 && !used.has(idx)) {
          used.add(idx);
          ordered.push(questions[idx]);
        }
      }
      questions.forEach((q, idx) => {
        if (!used.has(idx)) ordered.push(q);
      });
      body.questions = ordered;
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(body),
    });
  } catch {
    return route.continue({ url: u.toString() });
  }
}

async function loadAlphabetFixture() {
  const alphabet = await api('GET', '/api/alphabet?lang=ru');
  const byId = new Map((alphabet.letters || []).map((l) => [l.id, l]));
  const casesById = new Map();
  for (const l of alphabet.letters || []) {
    for (const c of l.cases || []) casesById.set(c.id, { ...c, letter: l });
  }
  const seedQuiz = await api('GET', '/api/alphabet/quiz?lang=ru&count=10&mode=mixed&seed=1');
  const questions = seedQuiz.questions || [];
  const expected = questions.map((q) => alphabetExpected(q, byId, casesById));
  const plan = questions.map((_, i) => ![1, 3, 5, 8].includes(i));
  return { questions, expected, plan };
}

async function captureAlphabetShots(page, shoot, fixture) {
  await page.goto(`${BASE}/#/ru/alphabet`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.screen-alphabet .alphabet-letter', { timeout: 20000 });
  await page.waitForFunction(() => document.querySelectorAll('.alphabet-letter').length === 33, null, {
    timeout: 10000,
  });
  await page.evaluate(() => {
    const layout = document.querySelector('.alphabet-layout');
    if (layout) window.scrollTo(0, Math.max(0, layout.getBoundingClientRect().top + window.scrollY - 84));
  });
  await page.mouse.move(2, 2);
  await page.waitForTimeout(350);
  await shoot('alphabet-letters');

  await page.locator('[data-alphabet-letter="ru.letter.g"]').click();
  await page.waitForSelector('#alphabet-detail[data-ask-source="Alphabet: Гг"]', { timeout: 5000 });
  await page.waitForTimeout(450);
  await page.evaluate(() => {
    const detail = document.getElementById('alphabet-detail');
    if (detail) window.scrollTo(0, Math.max(0, detail.getBoundingClientRect().top + window.scrollY - 84));
  });
  await page.mouse.move(2, 2);
  await page.waitForTimeout(300);
  await shoot('alphabet-letter-detail');

  const quizRoute = async (route) => {
    const u = new URL(route.request().url());
    if (!u.searchParams.get('seed')) u.searchParams.set('seed', '1');
    return route.continue({ url: u.toString() });
  };
  const completeHandler = async (route) => {
    const req = route.request();
    if (req.method() !== 'POST') return route.continue();
    let body = {};
    try {
      body = req.postDataJSON() || {};
    } catch {
      /* ignore */
    }
    const correct = Number(body.correct) || 0;
    const total = Number(body.total) || 0;
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        xp_gained: correct * 3,
        minutes_credited: 1.0,
        correct,
        total,
        streak: { current: 1, best: 1 },
        daily_goal: { minutes_today: 1.0, goal: 15, met: false },
      }),
    });
  };
  await page.route('**/api/alphabet/quiz?*', quizRoute);
  await page.route('**/api/alphabet/quiz/complete', completeHandler);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.locator('[data-alphabet-quiz-start]').click();
  await page.waitForFunction(
    () => /Question 1 of 10/.test(document.querySelector('.core-quiz-title')?.textContent || ''),
    null,
    { timeout: 10000 }
  );
  await page.waitForSelector('[data-alphabet-option]', { timeout: 5000 });
  const firstKey = alphabetOptionKey(fixture.questions[0], fixture.expected[0], true);
  await page.locator(`[data-alphabet-option="${firstKey}"]`).click();
  await page.waitForFunction((k) => document.querySelector(`[data-alphabet-option="${k}"]`)?.getAttribute('aria-pressed') === 'true', firstKey, {
    timeout: 4000,
  });
  await page.locator('[data-alphabet-check]').click();
  await page.waitForSelector('.core-feedback', { timeout: 6000 });
  await page.waitForTimeout(300);
  await shoot('alphabet-quiz');

  for (let i = 1; i < fixture.questions.length; i += 1) {
    await page.locator('[data-alphabet-next]').click();
    await page.waitForFunction(
      (n) => new RegExp(`Question ${n} of 10`).test(document.querySelector('.core-quiz-title')?.textContent || ''),
      i + 1,
      { timeout: 8000 }
    );
    const key = alphabetOptionKey(fixture.questions[i], fixture.expected[i], fixture.plan[i]);
    await page.locator(`[data-alphabet-option="${key}"]`).click();
    await page.waitForFunction((k) => document.querySelector(`[data-alphabet-option="${k}"]`)?.getAttribute('aria-pressed') === 'true', key, {
      timeout: 4000,
    });
    await page.locator('[data-alphabet-check]').click();
    await page.waitForSelector('.core-feedback', { timeout: 6000 });
  }
  await page.locator('[data-alphabet-next]').click();
  await page.waitForSelector('.alphabet-summary-card', { timeout: 8000 });
  await page.waitForTimeout(350);
  await shoot('alphabet-summary');
  await page.unroute('**/api/alphabet/quiz?*');
  await page.unroute('**/api/alphabet/quiz/complete');
  await page.locator('.core-summary-actions [data-alphabet-back]').click();
  await page.waitForSelector('.screen-alphabet .alphabet-grid', { timeout: 8000 });
}

async function main() {
  console.log(`Poly Potion screenshots -> ${path.relative(REPO, OUT)}/ (${BASE})`);
  if (DB_PATH) {
    if (!fs.existsSync(DB_PATH)) throw new Error(`PP_DB does not exist: ${DB_PATH}`);
    console.log(`Using temp DB: ${DB_PATH}`);
  } else {
    console.log('PP_DB not set — chat fixtures and per-viewport session restore are disabled');
  }
  let health = null;
  try {
    health = await api('GET', '/healthz');
  } catch (err) {
    throw new Error(`Server not reachable at ${BASE}: ${err.message}`);
  }
  const weekdayKey = todayWeekdayKey(health);

  const pw = await import(pathToFileURL(PLAYWRIGHT).href);
  const chromium = pw.chromium || (pw.default && pw.default.chromium);
  // The cached browser may be the full chromium build (no headless shell), so
  // point Playwright at it explicitly when present (env override first, then
  // the standard ms-playwright cache, then the staged /tmp/opencode copy).
  const chromeCandidates = [
    process.env.PP_CHROME,
    path.join(os.homedir(), '.cache/ms-playwright/chromium-1148/chrome-linux/chrome'),
    '/tmp/opencode/chromium/chrome-linux/chrome',
  ].filter(Boolean);
  const chromePath = chromeCandidates.find((p) => fs.existsSync(p));
  const launchOpts = { headless: true };
  if (chromePath) launchOpts.executablePath = chromePath;
  const browser = await chromium.launch(launchOpts);
  const errors = [];

  try {
    // --- Onboarding + first-run flow (UI) on the first viewport -------------
    const first = VIEWPORTS[0];
    await api('PUT', '/api/settings', { onboarded: false });
    console.log(`\n[${first.name}] onboarding flow + screens`);
    const firstCtx = await browser.newContext({ viewport: { width: first.width, height: first.height } });
    const firstPage = await firstCtx.newPage();
    const firstBag = [];
    attachDiagnostics(firstPage, firstBag);
    await firstPage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' });
    await firstPage.waitForSelector('.onboard-card', { timeout: 20000 });
    await firstPage.waitForTimeout(250);
    await shot(firstPage, first.name, 'onboarding');
    await firstPage.click('[data-next]');
    await firstPage.waitForSelector('.lang-toggle-grid');
    await firstPage.waitForTimeout(200);
    await shot(firstPage, first.name, 'onboarding-step2');
    await firstPage.click('[data-finish]');
    await firstPage.waitForSelector('.hub-lang-grid', { timeout: 20000 });
    await firstCtx.close();

    // --- Fixture data + template snapshot ----------------------------------
    const threads = await prepareData(weekdayKey);
    const alphabetFixture = await loadAlphabetFixture();
    if (DB_PATH) {
      fs.copyFileSync(DB_PATH, TEMPLATE_DB);
      console.log(`  saved DB template: ${TEMPLATE_DB}`);
    }

    for (let vi = 0; vi < VIEWPORTS.length; vi++) {
      const vp = VIEWPORTS[vi];
      console.log(`\n[${vp.name}] capturing`);
      if (DB_PATH) restoreTemplate();
      const ctx = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        isMobile: vp.mobile,
        hasTouch: vp.mobile,
        deviceScaleFactor: 1,
      });
      await ctx.addInitScript(FAKE_SR_INIT);
      const page = await ctx.newPage();
      const bag = [];
      attachDiagnostics(page, bag);

      if (vi > 0) {
        // Capture onboarding for this viewport by briefly resetting the flag.
        await api('PUT', '/api/settings', { onboarded: false });
        await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' });
        await page.waitForSelector('.onboard-card', { timeout: 20000 });
        await page.waitForTimeout(250);
        await shot(page, vp.name, 'onboarding');
        await api('PUT', '/api/settings', { onboarded: true });
        // Force a full reload so the SPA picks up onboarded=true.
        await page.goto('about:blank');
      }

      // Home
      await page.goto(`${BASE}/#/home`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.hub-lang-grid', { timeout: 20000 });
      await page.waitForTimeout(350);
      await shot(page, vp.name, 'home');

      // v2h: Core 100 Words / Patterns / Mix & Match quiz + summary.
      await page.goto(`${BASE}/#/it/core`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.screen-core .core-word-card', { timeout: 20000 });
      await page.waitForTimeout(450);
      await shot(page, vp.name, 'core-words');
      await captureCoreWordForms(page, (name) => shot(page, vp.name, name));
      await page.locator('[data-core-tab="patterns"]').click();
      await page.waitForSelector('.core-pattern-card', { timeout: 10000 });
      await page.waitForTimeout(250);
      await page.evaluate(() => {
        const card = document.querySelector('.core-pattern-card');
        if (card) window.scrollTo(0, Math.max(0, card.getBoundingClientRect().top + window.scrollY - 76));
      });
      await page.waitForTimeout(250);
      await shot(page, vp.name, 'core-patterns');
      // Deterministic seed=1 quiz: Q1 meaning_mc -> selected option,
      // Q2 sentence_build -> tiles placed in the answer.
      await page.route('**/api/core/quiz?*', coreSeedQuizRoute);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.locator('[data-core-quiz-start]').click();
      await page.waitForFunction(
        () => /Question 1 of 10/.test(document.querySelector('.core-quiz-title')?.textContent || ''),
        null,
        { timeout: 10000 }
      );
      await page.waitForSelector('.core-option', { timeout: 6000 });
      await page.locator('.core-option').first().click();
      await page.waitForFunction(() => !!document.querySelector('.core-option.is-selected'), null, { timeout: 4000 });
      await page.waitForTimeout(220);
      await shot(page, vp.name, 'core-quiz-mc');
      await page.locator('[data-core-check]').click();
      await page.waitForSelector('.core-feedback', { timeout: 6000 });
      await page.locator('[data-core-next]').click();
      await page.waitForFunction(
        () => /Question 2 of 10/.test(document.querySelector('.core-quiz-title')?.textContent || '') && !!document.querySelector('.core-builder'),
        null,
        { timeout: 8000 }
      );
      await page.waitForTimeout(200);
      await page.locator('.core-builder .builder-tile').first().click();
      await page.waitForTimeout(150);
      await page.locator('.core-builder .builder-tile').first().click();
      await page.waitForFunction(() => document.querySelectorAll('.core-builder .builder-token').length === 2, null, {
        timeout: 4000,
      });
      await page.waitForTimeout(200);
      await shot(page, vp.name, 'core-quiz-build');
      await page.unroute('**/api/core/quiz?*');
      // Summary fixture: deterministic 3-question meaning quiz (2 correct, 1
      // wrong) + route-fulfilled complete so later progress/session shots stay
      // on the fixture baseline.
      const coreData = await api('GET', '/api/core?lang=it');
      const quizWords = coreData.words.slice(0, 12);
      const quizQuestions = [0, 1, 2].map((i) => {
        const w = quizWords[i];
        const correct = w.translation;
        const others = [];
        for (const other of quizWords) {
          const tr = other.translation;
          if (tr !== correct && !others.includes(tr)) others.push(tr);
          if (others.length >= 3) break;
        }
        return {
          qid: `meaning_mc:${w.id}`,
          ref_id: w.id,
          type: 'meaning_mc',
          prompt: { word: w.word, romanization: w.romanization || null, audio_text: w.audio_text || w.word },
          options: { a: correct, b: others[0], c: others[1], d: others[2] },
        };
      });
      await page.route('**/api/core/quiz?*', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ lang: 'it', mode: 'meaning', count: 3, seed: 42, questions: quizQuestions }),
        })
      );
      await page.route('**/api/core/quiz/complete', async (route) => {
        if (route.request().method() !== 'POST') return route.continue();
        let body = {};
        try {
          body = route.request().postDataJSON() || {};
        } catch {
          /* ignore */
        }
        const correct = Number(body.correct) || 0;
        const total = Number(body.total) || 0;
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            xp_gained: correct * 3,
            minutes_credited: 1.0,
            correct,
            total,
            streak: { current: 1, best: 1 },
            daily_goal: { minutes_today: 1.0, goal: 15, met: false },
          }),
        });
      });
      await page.goto('about:blank');
      await page.goto(`${BASE}/#/it/core`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.screen-core .core-word-card', { timeout: 20000 });
      await page.waitForTimeout(350);
      await page.locator('[data-core-quiz-start]').click();
      await page.waitForFunction(
        () => /Question 1 of 3/.test(document.querySelector('.core-quiz-title')?.textContent || ''),
        null,
        { timeout: 8000 }
      );
      for (let qi = 0; qi < 3; qi += 1) {
        await page.waitForSelector('.core-option', { timeout: 6000 });
        if (qi < 2) await page.locator('.core-option').first().click();
        else await page.locator('.core-option').last().click();
        await page.locator('[data-core-check]').click();
        await page.waitForSelector('.core-feedback', { timeout: 6000 });
        await page.locator('[data-core-next]').click();
        if (qi < 2) {
          await page.waitForFunction(
            (n) => new RegExp(`Question ${n} of 3`).test(document.querySelector('.core-quiz-title')?.textContent || ''),
            qi + 2,
            { timeout: 6000 }
          );
        }
      }
      await page.waitForSelector('.core-summary-card [data-core-play-again]', { timeout: 8000 });
      await page.waitForTimeout(350);
      await shot(page, vp.name, 'core-quiz-summary');
      await page.unroute('**/api/core/quiz?*');
      await page.unroute('**/api/core/quiz/complete');

      // Lessons list
      await page.goto(`${BASE}/#/it/lessons`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.screen-lessons .lesson-card', { timeout: 20000 });
      await page.waitForTimeout(300);
      await shot(page, vp.name, 'lessons');

      // Lesson detail (Italian first lesson, completed → shows unlocked next)
      await page.goto(`${BASE}/#/it/lessons/it.l1`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.detail-head', { timeout: 20000 });
      await page.waitForSelector('.detail-body .dialogue-card', { timeout: 20000 });
      await page.waitForTimeout(400);
      await shot(page, vp.name, 'lesson-detail');
      // scroll to vocabulary + practice for extra visual checks
      const vocab = page.locator('.vocab-card').first();
      if (await vocab.count()) {
        await vocab.scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        await shot(page, vp.name, 'lesson-detail-vocab');
      }
      const practice = page.locator('.exercise-card').first();
      if (await practice.count()) {
        await practice.scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        await shot(page, vp.name, 'lesson-detail-practice');
      }
      const completeBar = page.locator('#complete-bar');
      if (await completeBar.count()) {
        await completeBar.scrollIntoViewIfNeeded();
        await page.waitForTimeout(150);
        await shot(page, vp.name, 'lesson-detail-complete');
      }

      // v2d: RU lesson detail — grammar card (title/explanation/examples with
      // romanization + literal) and vocabulary literals.
      await page.goto(`${BASE}/#/ru/lessons/ru.l1`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.detail-body .grammar-card', { timeout: 20000 });
      await page.waitForTimeout(350);
      await page.evaluate(() => {
        const heading = [...document.querySelectorAll('.detail-section .section-heading')].find((h) =>
          /Grammar/i.test(h.textContent || '')
        );
        const target = heading || document.querySelector('.grammar-card');
        if (target) target.scrollIntoView({ block: 'start' });
        window.scrollBy(0, -84);
      });
      await page.waitForTimeout(250);
      await shot(page, vp.name, 'lesson-detail-ru-grammar');

      // Quick-ask tutor: selection pill, sheet with quote, mocked answer,
      // always-ready FAB + free-question sheet (route-intercepted quick-ask).
      await page.route('**/api/chat/quick-ask', async (route) => {
        let body = {};
        try {
          body = route.request().postDataJSON() || {};
        } catch {
          /* ignore */
        }
        const now = '2026-12-18T20:30:00+00:00';
        const quote = body.text || '';
        const question = body.question || 'Explain what this means and the grammar behind it.';
        const lines = [];
        if (quote) lines.push(`About: "${quote}"`);
        if (body.source) lines.push(`Source: ${body.source}`);
        lines.push(`Question: ${question}`);
        const answer =
          '\u201cCosa desidera?\u201d is the polite way to say \u201cWhat would you like?\u201d. It uses the formal Lei form of desiderare (desidera), which is common with customers and strangers.\n\nExamples:\n\u2022 Cosa desidera? \u2014 What would you like? (polite)\n\u2022 Cosa vuoi? \u2014 What do you want? (informal)';
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            thread: {
              id: 'qa-screenshot-1',
              lang: body.lang || 'it',
              scenario: 'Quick ask',
              title: (quote || question).slice(0, 40),
              created_at: now,
              last_message_at: now,
              last_engine: 'opencode',
            },
            user_message: {
              id: 'qa-u-1',
              role: 'user',
              text: lines.join('\n'),
              engine: null,
              created_at: now,
            },
            assistant_message: {
              id: 'qa-a-1',
              role: 'assistant',
              text: answer,
              engine: 'opencode',
              created_at: now,
            },
            engine: 'opencode',
            tried: [{ engine: 'opencode', ok: true }],
          }),
        });
      });
      await page.goto(`${BASE}/#/it/lessons/it.l1`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.detail-body .dialogue-line .line-target', { timeout: 20000 });
      await page.waitForTimeout(450);
      await page.evaluate(() => {
        const el = document.querySelector('.detail-body .dialogue-line .line-target');
        if (el) el.scrollIntoView({ block: 'center' });
      });
      await page.waitForTimeout(180);
      await page.evaluate(() => {
        const el = document.querySelector('.detail-body .dialogue-line .line-target');
        if (!el) return;
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        const node = walker.nextNode();
        if (!node) return;
        const range = document.createRange();
        range.setStart(node, 0);
        range.setEnd(node, node.textContent.length);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        document.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      });
      await page.waitForSelector('#quickask-pill:not([hidden])', { timeout: 5000 });
      await page.waitForTimeout(300);
      await shot(page, vp.name, 'select-ask');

      await page.click('#quickask-pill');
      await page.waitForSelector('#quickask-overlay:not([hidden]) .quickask-sheet', { timeout: 5000 });
      await page.waitForTimeout(430);
      await shot(page, vp.name, 'quickask-open');

      await page.click('[data-qa-chip="Explain the grammar here"]');
      await page.click('[data-qa-send]');
      await page.waitForSelector('.qa-msg:not(.qa-typing) .bubble.assistant', { timeout: 6000 });
      await page.waitForTimeout(430);
      await shot(page, vp.name, 'quickask-answer');

      await page.keyboard.press('Escape');
      await page.waitForFunction(() => document.querySelector('#quickask-overlay')?.hidden === true, null, {
        timeout: 4000,
      });
      await page.waitForTimeout(220);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(220);
      await shot(page, vp.name, 'quickask-fab');

      await page.click('#quickask-fab');
      await page.waitForSelector('#quickask-overlay:not([hidden]) .quickask-sheet', { timeout: 5000 });
      await page.waitForTimeout(430);
      await shot(page, vp.name, 'quickask-fab-sheet');
      await page.keyboard.press('Escape');
      await page.waitForFunction(() => document.querySelector('#quickask-overlay')?.hidden === true, null, {
        timeout: 4000,
      });
      await page.unroute('**/api/chat/quick-ask');

      // Phrasebook (Italian, canonical language route + first phrase selected)
      await page.goto(`${BASE}/#/it/phrasebook`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.pb-card', { timeout: 20000 });
      await page.waitForTimeout(450);
      await page.locator('[data-pb-select]').first().click();
      await page.waitForTimeout(300);
      await page.evaluate(() => window.scrollTo(0, 0));
      await shot(page, vp.name, 'phrasebook');

      // v2d: Russian phrase selected showing literal word-by-word gloss.
      await page.goto(`${BASE}/#/ru/phrasebook`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.pb-card', { timeout: 20000 });
      await page.waitForTimeout(350);
      await page.locator('[data-pb-select]').first().click();
      await page.waitForTimeout(300);
      await page.evaluate(() => window.scrollTo(0, 0));
      await shot(page, vp.name, 'phrasebook-literal');

      // T7: All languages scope toggle on the canonical Russian route.
      await page.locator('[data-pb-scope="all"]').click();
      await page.waitForFunction(
        () => {
          const cards = [...document.querySelectorAll('.pb-card')];
          return cards.length > 0 && cards.some((c) => !c.classList.contains('lang-ru'));
        },
        null,
        { timeout: 10000 }
      );
      await page.waitForTimeout(350);
      await page.evaluate(() => window.scrollTo(0, 0));
      await shot(page, vp.name, 'phrasebook-all');
      await page.locator('[data-pb-scope="this"]').click();
      await page.waitForFunction(
        () => {
          const cards = [...document.querySelectorAll('.pb-card')];
          return cards.length > 0 && cards.every((c) => c.classList.contains('lang-ru'));
        },
        null,
        { timeout: 10000 }
      );
      await page.waitForTimeout(300);

      // Tutor chat (Italian thread with fixture messages)
      await page.goto(`${BASE}/#/it/tutor/${encodeURIComponent(threads.itThreadId)}`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.chat-messages .bubble', { timeout: 20000 });
      await waitEnginesSettled(page);
      await shot(page, vp.name, 'tutor');

      // v2e/v2f: thread previews/counts in the list + open "Tutor remembers"
      // panel (desktop sidebar toggle; mobile in-thread Memory button).
      const memToggle = page.locator('[data-memory-toggle]:visible').first();
      await memToggle.click();
      await page.waitForSelector('[data-memory-body]:not([hidden]) .memory-item', { timeout: 10000 });
      await page.waitForTimeout(300);
      await shot(page, vp.name, 'tutor-memory');

      // v2i: close memory, capture one-shot voice input listening with interim.
      await page.locator('[data-memory-toggle]:visible').first().click();
      await page.waitForFunction(
        () => ![...document.querySelectorAll('[data-memory-body]')].some((el) => !el.hidden && el.getClientRects().length > 0),
        null,
        { timeout: 5000 }
      );
      await page.waitForTimeout(150);
      await page.locator('[data-tutor-mic]').click();
      await page.waitForFunction(
        () => document.querySelector('[data-tutor-mic]')?.getAttribute('aria-pressed') === 'true',
        null,
        { timeout: 5000 }
      );
      await page.evaluate(() => window.__polyFireInterim('Vorrei un caffè'));
      await page.waitForFunction(
        () => document.querySelector('[data-voice-status]')?.textContent.includes('heard:'),
        null,
        { timeout: 4000 }
      );
      await page.waitForTimeout(220);
      await shot(page, vp.name, 'tutor-listening');
      // Reload the thread to cancel the open utterance without sending (a
      // second mic tap now commits & sends the accumulated transcript).
      await page.goto(`${BASE}/#/it/tutor/${encodeURIComponent(threads.itThreadId)}`, {
        waitUntil: 'domcontentloaded',
      });
      await page.waitForSelector('.chat-messages .bubble', { timeout: 20000 });
      await waitEnginesSettled(page);
      await page.waitForTimeout(150);

      // v2j: Voice chat ON -> listening + interim, then deterministic mocked
      // reply + long WAV TTS so the "tutor is speaking" state is captured.
      const voiceWav = makeWav(3);
      await page.route('**/api/chat/threads/*/messages', async (route) => {
        if (route.request().method() !== 'POST') return route.continue();
        const now = new Date().toISOString();
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            user_message: { id: 'shot-v-u', role: 'user', text: 'Vorrei un caffè', engine: null, created_at: now },
            assistant_message: {
              id: 'shot-v-a',
              role: 'assistant',
              text: 'Certo! Ecco il tuo caffè. Vuoi anche un cornetto?',
              engine: 'opencode',
              created_at: now,
            },
            engine: 'opencode',
            tried: [{ engine: 'opencode', ok: true }],
          }),
        });
      });
      await page.route(/\/api\/tts\?/, (route) =>
        route.fulfill({ status: 200, contentType: 'audio/wav', body: voiceWav })
      );
      await page.locator('#tutor-voice-toggle').click();
      await page.waitForFunction(
        () => {
          const t = document.querySelector('[data-voice-chat-toggle]');
          const s = document.querySelector('[data-voice-mode-status]');
          return t?.getAttribute('aria-pressed') === 'true' && /listening/.test(s?.textContent || '');
        },
        null,
        { timeout: 5000 }
      );
      await page.waitForFunction(
        () => {
          const r = window.__polyFakeRec;
          return r && r.startCalls >= 1;
        },
        null,
        { timeout: 4000 }
      );
      await page.evaluate(() => window.__polyFireInterim('Vorrei ordinare un caffè'));
      await page.waitForFunction(
        () => document.querySelector('[data-voice-status]')?.textContent.includes('heard:'),
        null,
        { timeout: 4000 }
      );
      await page.waitForTimeout(220);
      await shot(page, vp.name, 'tutor-voice-listening');
      await page.evaluate(() => window.__polyFireFinal('Vorrei un caffè'));
      await page.waitForFunction(
        () => {
          const s = document.querySelector('[data-voice-status]')?.textContent || '';
          return s.includes('heard:') && s.includes('Vorrei un caffè');
        },
        null,
        { timeout: 4000 }
      );
      // Manual finish & send: tap the mic to commit the accumulated transcript.
      await page.locator('[data-tutor-mic]').click();
      await page.waitForFunction(
        () => document.querySelector('[data-voice-mode-status]')?.textContent.includes('tutor is speaking'),
        null,
        { timeout: 6000 }
      );
      await page.waitForTimeout(180);
      await shot(page, vp.name, 'tutor-voice-speaking');
      await page.locator('#tutor-voice-toggle').click();
      await page.waitForFunction(
        () => document.querySelector('[data-voice-chat-toggle]')?.getAttribute('aria-pressed') === 'false',
        null,
        { timeout: 4000 }
      );
      await page.unroute('**/api/chat/threads/*/messages');
      await page.unroute(/\/api\/tts\?/);

      // Tutor chat Russian thread (romanization line)
      await page.goto(`${BASE}/#/ru/tutor/${encodeURIComponent(threads.ruThreadId)}`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.chat-messages .roman-chat', { timeout: 20000 });
      await waitEnginesSettled(page);
      await shot(page, vp.name, 'tutor-ru');

      // v2q: Translate button expanded on the tutor bubble (mocked POST).
      await captureTutorTranslated(page, vp.name, shot, threads.ruThreadId);

      // Tutor new conversation panel
      await page.goto(`${BASE}/#/it/tutor`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.new-chat-card', { timeout: 20000 });
      await page.waitForSelector('#new-scenarios .chip', { timeout: 10000 }).catch(() => {});
      await waitEnginesSettled(page);
      await shot(page, vp.name, 'tutor-new');

      // Settings
      await page.goto(`${BASE}/#/settings`, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('.settings-card', { timeout: 20000 });
      await page.waitForTimeout(450);
      await shot(page, vp.name, 'settings');
      await shot(page, vp.name, 'settings-full', { fullPage: true });

      // v2o: Cyrillic alphabet browser + drill + summary (light)
      await captureAlphabetShots(page, (name) => shot(page, vp.name, name), alphabetFixture);

      // Daily session + summary + progress + home-done
      const canSession = DB_PATH ? true : vi === 0;
      if (canSession) {
        await page.goto('about:blank');
        await sleep(250);
        if (DB_PATH) {
          // v2d: capture the RU daily session grammar card (title, explanation,
          // examples with romanization + literal). Mark earlier items done via
          // the temp DB so the session resumes directly on the grammar item,
          // then restore the template before the full Italian walk.
          restoreTemplate();
          const settingsRu = await api('GET', '/api/settings');
          await api('PUT', '/api/settings', { schedule: { ...settingsRu.schedule, [weekdayKey]: 'ru' } });
          const ruSession = await api('POST', '/api/sessions/daily', {});
          const grammarItem = (ruSession.items || []).find((it) => it.kind === 'grammar');
          if (grammarItem) {
            runDb(
              `import json, sqlite3, sys\nspec = json.load(sys.stdin)\nconn = sqlite3.connect(spec['db'])\nwith conn:\n    conn.execute("UPDATE session_items SET status = 'done' WHERE session_id = ? AND seq < ?", (spec['sid'], spec['seq']))\n    conn.execute("UPDATE sessions SET status = 'in_progress' WHERE id = ?", (spec['sid'],))\nconn.close()`,
              { sid: ruSession.id, seq: grammarItem.seq }
            );
            await page.goto(`${BASE}/#/session`, { waitUntil: 'domcontentloaded' });
            await page.waitForSelector('.session-card.item-grammar', { timeout: 20000 });
            await page.waitForTimeout(400);
            await page.evaluate(() => window.scrollTo(0, 0));
            await shot(page, vp.name, 'session-grammar-ru');
            await page.click('[data-item-done]');
            await page.waitForSelector('.done-banner').catch(() => {});
          } else {
            console.log('  [v2d] RU session has no grammar item — skipping session-grammar-ru');
          }
          await page.goto('about:blank');
          await sleep(250);
          restoreTemplate();
        }
        await sleep(250);
        if (DB_PATH) restoreTemplate();
        console.log(`  [${vp.name}] walking daily session…`);
        await walkSession(page, vp.name);
        await page.goto(`${BASE}/#/progress`, { waitUntil: 'domcontentloaded' });
        await page.waitForSelector('.screen-progress .lp-stats', { timeout: 20000 });
        await page.waitForTimeout(400);
        await shot(page, vp.name, 'progress');
        await shot(page, vp.name, 'progress-full', { fullPage: true });
        await page.goto(`${BASE}/#/home`, { waitUntil: 'domcontentloaded' });
        await page.waitForSelector('.hub-lang-grid', { timeout: 20000 });
        await page.waitForTimeout(350);
        await shot(page, vp.name, 'home-done');
      } else {
        console.log('  (skipping session walk for this viewport — no PP_DB template restore available)');
      }

      await ctx.close();
      if (bag.length) {
        console.log(`  [${vp.name}] browser diagnostics:`);
        bag.forEach((line) => console.log(`    - ${line}`));
        errors.push(...bag.map((l) => `[${vp.name}] ${l}`));
      } else {
        console.log(`  [${vp.name}] no console/page errors`);
      }
    }

    // --- Dark set (AC45): curated screens per viewport on restored fixtures ---
    for (let vi = 0; vi < VIEWPORTS.length; vi++) {
      const vp = VIEWPORTS[vi];
      console.log(`\n[${vp.name}] capturing dark set`);
      if (DB_PATH) restoreTemplate();
      const darkCtx = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        isMobile: vp.mobile,
        hasTouch: vp.mobile,
        deviceScaleFactor: 1,
        colorScheme: 'dark',
      });
      await darkCtx.addInitScript(() => {
        try {
          localStorage.setItem('poly-potion-theme', 'dark');
        } catch {
          /* ignore */
        }
      });
      await darkCtx.addInitScript(FAKE_SR_INIT);
      const darkPage = await darkCtx.newPage();
      const darkBag = [];
      attachDiagnostics(darkPage, darkBag);

      // Home
      await darkPage.goto(`${BASE}/#/home`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('.hub-lang-grid', { timeout: 20000 });
      await darkPage.waitForTimeout(400);
      await darkShot(darkPage, vp.name, 'home');

      // Core words
      await darkPage.goto(`${BASE}/#/it/core`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('.screen-core .core-word-card', { timeout: 20000 });
      await darkPage.waitForTimeout(450);
      await darkShot(darkPage, vp.name, 'core-words');
      await captureCoreWordForms(darkPage, (name) => darkShot(darkPage, vp.name, name));

      // Core quiz builder (seed=1, Q2 sentence_build)
      await darkPage.route('**/api/core/quiz?*', coreSeedQuizRoute);
      await darkPage.evaluate(() => window.scrollTo(0, 0));
      await darkPage.locator('[data-core-quiz-start]').click();
      await darkPage.waitForFunction(
        () => /Question 1 of 10/.test(document.querySelector('.core-quiz-title')?.textContent || ''),
        null,
        { timeout: 10000 }
      );
      await darkPage.waitForSelector('.core-option', { timeout: 6000 });
      await darkPage.locator('.core-option').first().click();
      await darkPage.waitForFunction(() => !!document.querySelector('.core-option.is-selected'), null, {
        timeout: 4000,
      });
      await darkPage.locator('[data-core-check]').click();
      await darkPage.waitForSelector('.core-feedback', { timeout: 6000 });
      await darkPage.locator('[data-core-next]').click();
      await darkPage.waitForFunction(
        () =>
          /Question 2 of 10/.test(document.querySelector('.core-quiz-title')?.textContent || '') &&
          !!document.querySelector('.core-builder'),
        null,
        { timeout: 8000 }
      );
      await darkPage.waitForTimeout(200);
      await darkPage.locator('.core-builder .builder-tile').first().click();
      await darkPage.waitForTimeout(150);
      await darkPage.locator('.core-builder .builder-tile').first().click();
      await darkPage.waitForFunction(() => document.querySelectorAll('.core-builder .builder-token').length === 2, null, {
        timeout: 4000,
      });
      await darkPage.waitForTimeout(220);
      await darkShot(darkPage, vp.name, 'core-quiz-build');
      await darkPage.unroute('**/api/core/quiz?*');

      // Lessons
      await darkPage.goto(`${BASE}/#/it/lessons`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('.screen-lessons .lesson-card', { timeout: 20000 });
      await darkPage.waitForTimeout(350);
      await darkShot(darkPage, vp.name, 'lessons');

      // Lesson detail
      await darkPage.goto(`${BASE}/#/it/lessons/it.l1`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('.detail-body .dialogue-card', { timeout: 20000 });
      await darkPage.waitForTimeout(400);
      await darkShot(darkPage, vp.name, 'lesson-detail');

      // Quick ask open + answer
      await darkPage.route('**/api/chat/quick-ask', async (route) => {
        let body = {};
        try {
          body = route.request().postDataJSON() || {};
        } catch {
          /* ignore */
        }
        const now = '2026-12-18T20:30:00+00:00';
        const quote = body.text || '';
        const question = body.question || 'Explain what this means and the grammar behind it.';
        const lines = [];
        if (quote) lines.push(`About: "${quote}"`);
        if (body.source) lines.push(`Source: ${body.source}`);
        lines.push(`Question: ${question}`);
        const answer =
          '\u201cCosa desidera?\u201d is the polite way to say \u201cWhat would you like?\u201d. It uses the formal Lei form of desiderare (desidera), which is common with customers and strangers.\n\nExamples:\n\u2022 Cosa desidera? \u2014 What would you like? (polite)\n\u2022 Cosa vuoi? \u2014 What do you want? (informal)';
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            thread: {
              id: 'dark-qa-1',
              lang: body.lang || 'it',
              scenario: 'Quick ask',
              title: (quote || question).slice(0, 40),
              created_at: now,
              last_message_at: now,
              last_engine: 'opencode',
            },
            user_message: { id: 'dark-qa-u', role: 'user', text: lines.join('\n'), engine: null, created_at: now },
            assistant_message: {
              id: 'dark-qa-a',
              role: 'assistant',
              text: answer,
              engine: 'opencode',
              created_at: now,
            },
            engine: 'opencode',
            tried: [{ engine: 'opencode', ok: true }],
          }),
        });
      });
      await darkPage.goto(`${BASE}/#/it/lessons/it.l1`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('.detail-body .dialogue-line .line-target', { timeout: 20000 });
      await darkPage.waitForTimeout(450);
      await darkPage.evaluate(() => {
        const el = document.querySelector('.detail-body .dialogue-line .line-target');
        if (el) el.scrollIntoView({ block: 'center' });
      });
      await darkPage.waitForTimeout(180);
      await darkPage.evaluate(() => {
        const el = document.querySelector('.detail-body .dialogue-line .line-target');
        if (!el) return;
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        const node = walker.nextNode();
        if (!node) return;
        const range = document.createRange();
        range.setStart(node, 0);
        range.setEnd(node, node.textContent.length);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        document.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      });
      await darkPage.waitForSelector('#quickask-pill:not([hidden])', { timeout: 5000 });
      await darkPage.waitForTimeout(300);
      await darkPage.click('#quickask-pill');
      await darkPage.waitForSelector('#quickask-overlay:not([hidden]) .quickask-sheet', { timeout: 5000 });
      await darkPage.waitForTimeout(430);
      await darkShot(darkPage, vp.name, 'quickask-open');
      await darkPage.click('[data-qa-chip="Explain the grammar here"]');
      await darkPage.click('[data-qa-send]');
      await darkPage.waitForSelector('.qa-msg:not(.qa-typing) .bubble.assistant', { timeout: 6000 });
      await darkPage.waitForTimeout(430);
      await darkShot(darkPage, vp.name, 'quickask-answer');
      await darkPage.keyboard.press('Escape');
      await darkPage.waitForFunction(() => document.querySelector('#quickask-overlay')?.hidden === true, null, {
        timeout: 4000,
      });
      await darkPage.unroute('**/api/chat/quick-ask');

      // Phrasebook (Italian, canonical language route)
      await darkPage.goto(`${BASE}/#/it/phrasebook`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('.pb-card', { timeout: 20000 });
      await darkPage.waitForTimeout(450);
      await darkPage.locator('[data-pb-select]').first().click();
      await darkPage.waitForTimeout(300);
      await darkPage.evaluate(() => window.scrollTo(0, 0));
      await darkShot(darkPage, vp.name, 'phrasebook');
      await darkPage.locator('[data-pb-scope="all"]').click();
      await darkPage.waitForFunction(
        () => {
          const cards = [...document.querySelectorAll('.pb-card')];
          return cards.length > 0 && cards.some((c) => !c.classList.contains('lang-it'));
        },
        null,
        { timeout: 10000 }
      );
      await darkPage.waitForTimeout(350);
      await darkPage.evaluate(() => window.scrollTo(0, 0));
      await darkShot(darkPage, vp.name, 'phrasebook-all');
      await darkPage.locator('[data-pb-scope="this"]').click();
      await darkPage.waitForFunction(
        () => {
          const cards = [...document.querySelectorAll('.pb-card')];
          return cards.length > 0 && cards.every((c) => c.classList.contains('lang-it'));
        },
        null,
        { timeout: 10000 }
      );

      // Tutor chat + voice listening
      await darkPage.goto(`${BASE}/#/it/tutor/${encodeURIComponent(threads.itThreadId)}`, {
        waitUntil: 'domcontentloaded',
      });
      await darkPage.waitForSelector('.chat-messages .bubble', { timeout: 20000 });
      await waitEnginesSettled(darkPage);
      await darkShot(darkPage, vp.name, 'tutor');
      await darkPage.locator('#tutor-voice-toggle').click();
      await darkPage.waitForFunction(
        () => {
          const t = document.querySelector('[data-voice-chat-toggle]');
          const s = document.querySelector('[data-voice-mode-status]');
          return t?.getAttribute('aria-pressed') === 'true' && /listening/.test(s?.textContent || '');
        },
        null,
        { timeout: 5000 }
      );
      await darkPage.waitForFunction(
        () => {
          const r = window.__polyFakeRec;
          return r && r.startCalls >= 1;
        },
        null,
        { timeout: 4000 }
      );
      await darkPage.evaluate(() => window.__polyFireInterim('Vorrei ordinare un caffè'));
      await darkPage.waitForFunction(
        () => document.querySelector('[data-voice-status]')?.textContent.includes('heard:'),
        null,
        { timeout: 4000 }
      );
      await darkPage.waitForTimeout(220);
      await darkShot(darkPage, vp.name, 'tutor-voice-listening');
      await darkPage.locator('#tutor-voice-toggle').click();
      await darkPage.waitForFunction(
        () => document.querySelector('[data-voice-chat-toggle]')?.getAttribute('aria-pressed') === 'false',
        null,
        { timeout: 4000 }
      );

      // v2q: Translate button expanded on the tutor bubble (dark, mocked POST).
      await captureTutorTranslated(darkPage, vp.name, darkShot, threads.ruThreadId);

      // Progress
      await darkPage.goto(`${BASE}/#/progress`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('.screen-progress .lp-stats', { timeout: 20000 });
      await darkPage.waitForTimeout(450);
      await darkShot(darkPage, vp.name, 'progress');

      // Settings (Appearance card in view)
      await darkPage.goto(`${BASE}/#/settings`, { waitUntil: 'domcontentloaded' });
      await darkPage.waitForSelector('#theme-options', { timeout: 20000 });
      await darkPage.waitForTimeout(450);
      const darkAppearance = darkPage.locator('.appearance-card');
      if (await darkAppearance.count()) {
        await darkAppearance.scrollIntoViewIfNeeded();
        await darkPage.waitForTimeout(250);
      }
      await darkShot(darkPage, vp.name, 'settings');

      // v2o: Cyrillic alphabet browser + drill + summary (dark)
      await captureAlphabetShots(darkPage, (name) => darkShot(darkPage, vp.name, name), alphabetFixture);

      // Daily session SRS + quiz
      await api('POST', '/api/sessions/daily', {});
      await darkSessionShots(darkPage, vp.name);

      await darkCtx.close();
      if (darkBag.length) {
        console.log(`  [${vp.name}] dark browser diagnostics:`);
        darkBag.forEach((line) => console.log(`    - ${line}`));
        errors.push(...darkBag.map((l) => `[dark ${vp.name}] ${l}`));
      } else {
        console.log(`  [${vp.name}] dark set no console/page errors`);
      }
    }
    if (DB_PATH) restoreTemplate();
  } finally {
    await browser.close();
  }

  console.log('\nScreenshot run complete.');
  if (errors.length) {
    console.log(`Browser diagnostics (${errors.length}):`);
    errors.forEach((e) => console.log('  ' + e));
    process.exitCode = 1;
  }
}

main().catch((err) => {
  console.error('Screenshot script failed:', err.stack || err.message || err);
  process.exitCode = 1;
});
