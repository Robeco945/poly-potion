// Test my words quiz flow: start -> typed/MC question -> check -> feedback
// (with client-only "Count as correct" override on typed items) -> summary.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import { getWordsPrefs } from '../../shared/quizprefs.js';
import { confirmDialog, esc, literalLine, showOffline, spinner, toast } from '../../shared/ui.js';

const MC_TYPES = ['meaning_mc', 'word_mc'];
const TYPED_TYPES = ['type_target', 'type_meaning'];
const OPTION_KEYS = ['a', 'b', 'c', 'd'];
const STORAGE_PREFIX = 'poly-potion-words-quiz:';

function storageKey(code) {
  return `${STORAGE_PREFIX}${code}`;
}

function clearSavedWordsQuiz(code) {
  try {
    sessionStorage.removeItem(storageKey(code));
  } catch {
    /* storage unavailable */
  }
}

export function loadSavedWordsQuiz(code) {
  try {
    const raw = sessionStorage.getItem(storageKey(code));
    if (!raw) return null;
    const saved = JSON.parse(raw);
    if (!saved || typeof saved !== 'object' || !Array.isArray(saved.questions) || !saved.questions.length) return null;
    if (!Number.isInteger(saved.idx) || saved.idx < 0 || saved.idx >= saved.questions.length) return null;
    if (!saved.checkedMap || typeof saved.checkedMap !== 'object' || Array.isArray(saved.checkedMap)) return null;
    if (!saved.runPrefs || typeof saved.runPrefs !== 'object') return null;
    return saved;
  } catch {
    return null;
  }
}

function normalizeText(value) {
  return String(value == null ? '' : value).replace(/\s+/gu, ' ').trim().toLowerCase();
}

function sameText(a, b) {
  return normalizeText(a) === normalizeText(b);
}

function fmtMinutes(value) {
  const n = Number(value) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function audioBtn(text, code, label = 'Listen') {
  const t = String(text == null ? '' : text).trim();
  if (!t) return '';
  return `<button type="button" class="btn btn-secondary btn-sm words-listen-btn" data-tts="${esc(t)}" data-lang="${esc(code)}" aria-label="${esc(label)}: ${esc(t)}">${icon('volume', 16)} <span>${esc(label)}</span></button>`;
}

function directionLabel(value) {
  if (value === 'to_target') return 'English → Word';
  if (value === 'both') return 'Both directions';
  return 'Word → English';
}

function formatLabel(value) {
  return value === 'mc' ? 'Multiple choice' : 'Type freehand';
}

function friendlyScoreLine(pct) {
  if (pct >= 85) return 'Brilliant recall — those words are sticking!';
  if (pct >= 60) return 'Nice work — your weak words are catching up.';
  if (pct >= 35) return 'Good start — another run will lock them in.';
  return 'Every run counts — take it again while it’s fresh.';
}

function placeholderFor(code, lm) {
  if (code === 'zh') return 'Type in Chinese (Hanzi or pinyin)…';
  if (code === 'ru' || code === 'uk') return `Type in ${lm.name} — Cyrillic or Latin…`;
  return `Type in ${lm.name}…`;
}

function latinHintHtml(code) {
  if (code === 'ru') return '<p class="muted small drill-translit-hint">No Cyrillic keyboard? Latin letters work too — e.g. ya ne znayu.</p>';
  if (code === 'uk') return '<p class="muted small drill-translit-hint">No Cyrillic keyboard? Latin letters work too — e.g. ya ne znaiu.</p>';
  return '';
}

function tierTilesHtml(counts) {
  const c = counts || {};
  const tiers = [['struggling', 'Missed last time'], ['untested', 'Untested'], ['learning', 'Learning'], ['solid', 'Solid']];
  return `<div class="words-count-grid words-summary-tiers">${tiers
    .map(([key, label]) => `<div class="words-count-tile" data-words-count-tier="${key}"><strong>${Number(c[key]) || 0}</strong><span class="small muted">${label}</span></div>`)
    .join('')}</div>`;
}

export function createWordsQuiz({ outlet, langCode, token, onExitBrowse }) {
  const code = langCode;
  const lm = langMeta(code);
  const state = {
    status: 'idle',
    runPrefs: { count: 10, direction: 'to_meaning', format: 'type', include_started: false, include_phrases: false },
    questions: [], idx: 0, selectedKey: null, answer: '', checkedMap: {},
    checking: false, checkError: '', completing: false, completeError: '', summary: null,
    errorMessage: '', errorCode: '', startedAt: Date.now(), attempt: 0,
  };
  let alive = true;

  function isAlive() {
    return alive && outlet.isConnected && ctx.isActive(token);
  }
  function currentQuestion() {
    return state.questions[state.idx] || null;
  }
  function isMc(q) {
    return !!q && MC_TYPES.includes(q.type);
  }
  function isTyped(q) {
    return !!q && TYPED_TYPES.includes(q.type);
  }
  function currentEntry() {
    return state.checkedMap[state.idx] || null;
  }
  function correctCount() {
    return Object.values(state.checkedMap).reduce((n, entry) => n + (entry && entry.correct ? 1 : 0), 0);
  }
  function resultsPayload() {
    return state.questions.map((q, i) => ({ kind: q.kind, ref_id: q.ref_id, correct: !!(state.checkedMap[i] && state.checkedMap[i].correct) }));
  }

  function topHtml(title, { backAttr = 'data-words-leave', backLabel = 'Leave word test', backDisabled = false, step = 0, total = 0 } = {}) {
    return `<div class="core-quiz-top">
      <button type="button" class="icon-btn core-back-btn" ${backAttr} aria-label="${esc(backLabel)}" title="${esc(backLabel)}"${backDisabled ? ' disabled' : ''}>${icon('arrowLeft', 20)}</button>
      <div class="core-quiz-heading">
        <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>${esc(`${directionLabel(state.runPrefs.direction)} · ${formatLabel(state.runPrefs.format)}`)}</span></p>
        <h1 class="core-quiz-title">${esc(title)}</h1>
      </div>
    </div>${step && total ? `<div class="core-quiz-progress" role="progressbar" aria-valuemin="1" aria-valuemax="${total}" aria-valuenow="${step}" aria-label="Quiz progress"><div class="core-quiz-progress-fill" style="width:${Math.round((step / Math.max(1, total)) * 100)}%"></div></div>` : ''}`;
  }

  function viewShell(inner) {
    return `<section class="screen words-screen words-quiz-view core-quiz-view" data-lang="${esc(code)}">${inner}</section>`;
  }

  function loadingHtml() {
    return viewShell(`${topHtml('Test my words')}<div class="card core-quiz-card core-loading-card">${spinner('Mixing your words…')}</div>`);
  }

  function completingHtml() {
    return viewShell(`${topHtml('Saving your result…', { backLabel: 'Saving result', backDisabled: true })}<div class="card core-quiz-card core-loading-card">${spinner('Saving your result…')}</div>`);
  }

  function fatalHtml() {
    const poolEmpty = state.errorCode === 'vocab_pool_empty';
    return viewShell(`${topHtml('Test my words', { backLabel: 'Back to words' })}
      <div class="card core-quiz-card core-error-card error-card words-fatal-card" role="alert">
        <div class="error-icon">${icon('x', 22)}</div>
        <div>
          <h2>Couldn’t start the word test</h2>
          <p class="muted">${esc(state.errorMessage || 'Could not load word questions — try again.')}</p>
          <div class="core-error-actions">
            ${poolEmpty ? '' : `<button type="button" class="btn btn-secondary" data-words-retry>${icon('refresh', 17)} Try again</button>`}
            <button type="button" class="btn btn-secondary" data-words-back>Back to words</button>
          </div>
        </div>
      </div>`);
  }

  function kindMeta(q) {
    if (q.type === 'type_meaning') return { label: 'Type the meaning', icon: 'edit' };
    if (q.type === 'type_target') return { label: 'Type the word', icon: 'translate' };
    if (q.type === 'meaning_mc') return { label: 'Meaning', icon: 'phrasebook' };
    return { label: 'Which word?', icon: 'core' };
  }

  function promptHtml(q) {
    const p = q.prompt || {};
    if (q.type === 'type_meaning' || q.type === 'meaning_mc') {
      const ask = q.type === 'type_meaning' ? 'Type the meaning in English' : 'What does this mean?';
      return `<div class="core-quiz-prompt core-prompt-center">
        <div class="core-quiz-word" lang="${esc(lm.tts || '')}">${esc(p.target || '')}</div>
        ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
        <div class="core-quiz-audio">${audioBtn(p.audio_text || p.target, code, 'Listen')}</div>
        <p class="core-quiz-ask">${esc(ask)}</p>
      </div>`;
    }
    const ask = q.type === 'word_mc' ? 'Which word means this?' : `Type this in ${lm.name}`;
    return `<div class="core-quiz-prompt core-prompt-center">
      <p class="core-quiz-ask">${esc(ask)}</p>
      <div class="core-prompt-translation">${esc(p.translation || '')}</div>
    </div>`;
  }

  function optionsHtml(q) {
    const options = q.options || {};
    const keys = [...OPTION_KEYS.filter((k) => options[k] != null), ...Object.keys(options).filter((k) => !OPTION_KEYS.includes(k))];
    const entry = currentEntry();
    const res = entry && entry.res;
    const checked = !!entry;
    return `<div class="choice-list words-choice-list" role="group" aria-label="Answer choices">${keys
      .map((key, i) => {
        const text = String(options[key] == null ? '' : options[key]);
        const selected = state.selectedKey === key;
        const correctOpt = checked && res && (sameText(text, res.expected) || String(text) === String(res.expected));
        const wrongPick = checked && selected && entry && !entry.correct;
        const cls = `choice-btn${selected ? ' is-selected' : ''}${correctOpt ? ' is-correct' : ''}${wrongPick ? ' is-wrong' : ''}`;
        const letter = OPTION_KEYS.includes(key) ? key.toUpperCase() : String.fromCharCode(65 + i);
        return `<button type="button" class="${cls}" data-words-option="${esc(key)}" aria-pressed="${selected}"${checked || state.checking ? ' disabled' : ''}>
          <span class="choice-key">${esc(letter)}</span><span class="choice-text"${q.type === 'word_mc' ? ` lang="${esc(lm.tts || '')}"` : ''}>${esc(text)}</span>
        </button>`;
      })
      .join('')}</div>`;
  }

  function feedbackHtml(q) {
    const entry = currentEntry();
    if (!entry || !entry.res) return '';
    const res = entry.res;
    const ok = !!entry.correct;
    const accent = !!res.accent_hint && !entry.overridden;
    let tone = 'is-wrong';
    let title = 'Not quite';
    let iconName = 'x';
    if (entry.overridden) {
      tone = 'is-correct'; title = 'Counted as correct'; iconName = 'check';
    } else if (ok) {
      tone = accent ? 'is-warn' : 'is-correct'; title = accent ? 'Correct — mind the accent' : 'Correct!'; iconName = accent ? 'sparkles' : 'check';
    } else if (res.near_miss) {
      tone = 'is-warn'; title = 'So close — check the spelling'; iconName = 'edit';
    }
    const bits = [];
    const expected = String(res.expected == null ? '' : res.expected);
    if (expected) bits.push(`<p class="fb-expected"><span class="fb-label">Answer</span> <strong>${esc(expected)}</strong></p>`);
    const fullTrans = String(res.expected_full || res.translation || '');
    if (fullTrans && !sameText(fullTrans, expected)) bits.push(`<p class="fb-note words-full-gloss">Full translation: <strong>${esc(fullTrans)}</strong></p>`);
    if (res.translit) bits.push(`<p class="fb-note">Accepted Latin letters — the ${esc(lm.name)} answer is shown above.</p>`);
    if (res.pinyin) bits.push(`<p class="fb-note">Accepted: pinyin — the Hanzi answer is shown above.</p>`);
    if (ok && accent) bits.push('<p class="fb-note">You matched it — just remember the accent marks next time.</p>');
    if (!ok && res.near_miss) bits.push('<p class="fb-note">You were very close — compare letter by letter, and mind the accents/diacritics.</p>');
    if (res.explanation && !sameText(res.explanation, res.literal) && !sameText(res.explanation, fullTrans) && !sameText(res.explanation, expected)) {
      bits.push(`<p class="fb-explain">${esc(res.explanation)}</p>`);
    }
    const target = String(res.target || (q.prompt && q.prompt.target) || '').trim();
    const detail = target ? `<div class="drill-fb-word">
        <div class="drill-fb-word-head"><span class="muted small">Word</span>${audioBtn(res.audio_text || target, code, 'Listen')}</div>
        <div class="drill-fb-target" lang="${esc(lm.tts || '')}">${esc(target)}</div>
        ${res.romanization ? `<div class="roman-line">${esc(res.romanization)}</div>` : ''}
        ${literalLine(res.literal)}
      </div>` : '';
    let overrideBlock = '';
    if (isTyped(q) && !entry.correct && !entry.overridden) {
      overrideBlock = '<div class="words-override-row"><button type="button" class="btn btn-secondary btn-sm count-correct-btn" data-count-correct>Count as correct</button></div>';
    } else if (entry.overridden) {
      overrideBlock = '<div class="words-override-row"><span class="pill pill-success" data-count-correct-done>Counted as correct</span></div>';
    }
    return `<div class="feedback ${tone} words-feedback" role="status" aria-live="polite">
      <div class="feedback-head"><span class="feedback-icon">${icon(iconName, 18)}</span><h3>${esc(title)}</h3></div>
      ${bits.join('')}
      ${detail}
      ${overrideBlock}
    </div>`;
  }

  function questionHtml() {
    const q = currentQuestion();
    const total = state.questions.length;
    const entry = currentEntry();
    const checked = !!entry;
    const meta = kindMeta(q);
    const isLast = state.idx >= total - 1;
    const canCheck = !state.checking && (isMc(q) ? !!state.selectedKey : !!(state.answer || '').trim());
    let body = '';
    if (isMc(q)) {
      body = optionsHtml(q);
    } else if (!checked) {
      const isMeaning = q.type === 'type_meaning';
      const placeholder = isMeaning ? 'Type the meaning in English…' : placeholderFor(code, lm);
      body = `<div class="words-answer-row"><input class="input words-answer-input" type="text" data-words-answer value="${esc(state.answer)}" placeholder="${esc(placeholder)}" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${esc(isMeaning ? 'Type the meaning in English' : `Your answer in ${lm.name}`)}"${isMeaning ? ' lang="en"' : ''} /></div>${isMeaning ? '' : latinHintHtml(code)}`;
    } else {
      body = `<p class="given-answer words-given-answer"><span class="fb-label">Your answer</span> <strong>${esc(entry.userAnswer || '—')}</strong></p>`;
    }
    const footerBtn = checked
      ? `<button type="button" class="btn btn-primary btn-lg core-next-btn" data-words-next>${isLast ? 'See results' : 'Next'} ${icon(isLast ? 'check' : 'arrowRight', 18)}</button>`
      : `<button type="button" class="btn btn-primary btn-lg core-check-btn" data-words-check${canCheck ? '' : ' disabled'}>${state.checking ? 'Checking…' : `${icon('check', 18)} Check`}</button>`;
    return viewShell(`${topHtml(`Question ${state.idx + 1} of ${total}`, { step: state.idx + 1, total })}
      <div class="card core-quiz-card words-question-card ${langClass(code)}">
        <div class="exercise-head"><span class="kind-chip">${icon(meta.icon, 16)} ${esc(meta.label)}</span><span class="small muted">${state.idx + 1} / ${total}</span></div>
        ${promptHtml(q)}
        ${body}
        ${checked ? feedbackHtml(q) : ''}
        ${state.checkError ? `<p class="core-inline-error" role="alert">${icon('x', 15)} <span>${esc(state.checkError)}</span></p>` : ''}
        <div class="core-quiz-footer">${footerBtn}</div>
      </div>`);
  }

  function summaryStatsHtml(s) {
    const total = Number(s.total) || state.questions.length;
    const correct = Number(s.correct) || 0;
    const pct = total ? Math.round((correct / total) * 100) : 0;
    const xp = Number(s.xp_gained) || 0;
    const minutes = Number(s.minutes_credited) || 0;
    const streak = s.streak || {};
    const goal = s.daily_goal || {};
    const goalN = Number(goal.goal) || 0;
    const minutesToday = Number(goal.minutes_today) || 0;
    const met = !!goal.met || minutesToday >= goalN;
    return `<div class="core-summary-score">
        <div class="core-score-big words-score">${correct}<span class="core-score-total">/${total}</span></div>
        <div class="core-score-meta"><span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span><span class="small muted">${esc(friendlyScoreLine(pct))}</span></div>
      </div>
      <div class="core-summary-grid">
        <div class="core-stat"><span class="core-stat-label">XP earned</span><strong>+${esc(xp)} XP</strong></div>
        <div class="core-stat"><span class="core-stat-label">Minutes credited</span><strong>${esc(fmtMinutes(minutes))} min</strong></div>
        <div class="core-stat"><span class="core-stat-label">Streak</span><strong>${esc(streak.current != null ? streak.current : 0)} day${Number(streak.current) === 1 ? '' : 's'}</strong><span class="small muted">best ${esc(streak.best != null ? streak.best : 0)}</span></div>
        <div class="core-stat"><span class="core-stat-label">Daily goal</span><strong>${met ? 'Daily goal met' : `${esc(fmtMinutes(Math.max(0, goalN - minutesToday)))} min to goal`}</strong><span class="small muted">${esc(fmtMinutes(minutesToday))} / ${esc(goalN)} min today</span></div>
      </div>`;
  }

  function summaryHtml() {
    return viewShell(`${topHtml('Words complete', { backLabel: 'Back to words' })}
      <div class="card core-quiz-card core-summary-card words-summary-card-result">
        ${summaryStatsHtml(state.summary || {})}
        ${tierTilesHtml((state.summary || {}).counts)}
        <p class="core-summary-note small muted">${icon('sparkles', 15)} XP, minutes and word mastery are saved — tricky words come back sooner.</p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-words-again>${icon('refresh', 18)} Take again</button>
          <button type="button" class="btn btn-secondary btn-lg" data-words-back>Back to words</button>
        </div>
      </div>`);
  }

  function completeErrorHtml() {
    const total = state.questions.length;
    const correct = correctCount();
    const pct = total ? Math.round((correct / total) * 100) : 0;
    return viewShell(`${topHtml('Word test results', { backLabel: 'Back to words' })}
      <div class="card core-quiz-card core-summary-card words-summary-card-result">
        <div class="core-summary-score"><div class="core-score-big words-score">${correct}<span class="core-score-total">/${total}</span></div><div class="core-score-meta"><span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span></div></div>
        <p class="core-inline-error" role="alert">${icon('x', 16)} <span>${esc(state.completeError || 'Could not save your result.')}</span></p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-words-retry-complete>${icon('refresh', 18)} Retry saving result</button>
          <button type="button" class="btn btn-secondary btn-lg" data-words-back>Back to words</button>
        </div>
      </div>`);
  }

  function viewHtml() {
    if (state.status === 'loading' || state.status === 'idle') return loadingHtml();
    if (state.status === 'fatal') return fatalHtml();
    if (state.completing || state.status === 'completing') return completingHtml();
    if (state.summary || state.status === 'summary') return summaryHtml();
    if (state.completeError || state.status === 'complete_error') return completeErrorHtml();
    return questionHtml();
  }

  function persistState() {
    if (state.status !== 'active' || !state.questions.length) return;
    try {
      sessionStorage.setItem(
        storageKey(code),
        JSON.stringify({
          runPrefs: state.runPrefs,
          questions: state.questions,
          idx: state.idx,
          selectedKey: state.selectedKey,
          answer: state.answer,
          checkedMap: state.checkedMap,
          startedAt: state.startedAt,
        })
      );
    } catch {
      /* storage unavailable — in-memory quiz still works for this view */
    }
  }

  function draw({ preserveScroll = false } = {}) {
    if (!isAlive()) return;
    const y = preserveScroll ? window.scrollY : 0;
    outlet.innerHTML = viewHtml();
    persistState();
    if (preserveScroll) window.scrollTo(0, y);
  }

  function resume(saved) {
    if (!isAlive() || !saved) return;
    state.attempt += 1;
    const rp = saved.runPrefs || {};
    Object.assign(state, {
      status: 'active',
      runPrefs: {
        count: rp.count,
        direction: rp.direction || 'to_meaning',
        format: rp.format || 'type',
        include_started: !!rp.include_started,
        include_phrases: !!rp.include_phrases,
      },
      questions: saved.questions,
      idx: saved.idx,
      selectedKey: saved.selectedKey || null,
      answer: typeof saved.answer === 'string' ? saved.answer : '',
      checkedMap: saved.checkedMap || {},
      checking: false, checkError: '', completing: false, completeError: '', summary: null,
      errorMessage: '', errorCode: '',
      startedAt: Number(saved.startedAt) || Date.now(),
    });
    draw();
    window.scrollTo(0, 0);
  }

  function exitToBrowse() {
    if (!alive) return;
    clearSavedWordsQuiz(code);
    dispose();
    if (typeof onExitBrowse === 'function') onExitBrowse();
  }

  async function start() {
    if (!isAlive()) return;
    const p = getWordsPrefs();
    state.runPrefs = { count: p.count, direction: p.direction, format: p.format, include_started: !!p.include_started, include_phrases: !!p.include_phrases };
    state.attempt += 1;
    clearSavedWordsQuiz(code);
    const attempt = state.attempt;
    Object.assign(state, {
      status: 'loading', questions: [], idx: 0, selectedKey: null, answer: '', checkedMap: {},
      checking: false, checkError: '', completing: false, completeError: '', summary: null,
      errorMessage: '', errorCode: '', startedAt: Date.now(),
    });
    draw();
    window.scrollTo(0, 0);
    const url = `/api/languages/${encodeURIComponent(code)}/words/quiz?style=${encodeURIComponent(state.runPrefs.format)}&direction=${encodeURIComponent(state.runPrefs.direction)}&count=${state.runPrefs.count}&include_started=${state.runPrefs.include_started ? 1 : 0}&include_phrases=${state.runPrefs.include_phrases ? 1 : 0}`;
    try {
      const res = await api(url);
      if (!isAlive() || state.attempt !== attempt) return;
      state.questions = Array.isArray(res.questions) ? res.questions : [];
      state.startedAt = Date.now();
      if (!state.questions.length) {
        state.status = 'fatal';
        state.errorCode = 'vocab_pool_empty';
        state.errorMessage = 'This pool has no questions for that mode — try another direction or format.';
        draw();
        return;
      }
      state.status = 'active';
      draw();
      window.scrollTo(0, 0);
    } catch (err) {
      if (!isAlive() || state.attempt !== attempt) return;
      state.status = 'fatal';
      state.errorCode = (err && err.code) || '';
      state.errorMessage = state.errorCode === 'vocab_pool_empty' || (err && err.status === 409)
        ? 'This pool has no questions for that mode — try another direction or format.'
        : (err && err.message) || 'Could not load word questions — try again.';
      if (err && err.network) showOffline();
      draw();
    }
  }

  async function check() {
    const q = currentQuestion();
    if (!q || currentEntry() || state.checking || state.completing || !isAlive()) return;
    let body;
    let givenText = '';
    if (isMc(q)) {
      if (!state.selectedKey) {
        toast('Pick an answer first', 'info');
        return;
      }
      const choiceText = String((q.options || {})[state.selectedKey] || '');
      givenText = choiceText;
      body = { kind: q.kind, ref_id: q.ref_id, type: q.type, choice_text: choiceText };
    } else {
      const typed = (state.answer || '').trim();
      if (!typed) {
        toast('Type your answer first', 'info');
        return;
      }
      givenText = typed;
      body = { kind: q.kind, ref_id: q.ref_id, type: q.type, answer: typed };
    }
    state.checking = true;
    state.checkError = '';
    const checkBtn = outlet.querySelector('[data-words-check]');
    if (checkBtn) {
      checkBtn.disabled = true;
      checkBtn.textContent = 'Checking…';
    }
    const qIndex = state.idx;
    const attempt = state.attempt;
    const selKey = state.selectedKey;
    try {
      const res = await api(`/api/languages/${encodeURIComponent(code)}/words/quiz/check`, { method: 'POST', body });
      if (!isAlive() || state.attempt !== attempt || state.idx !== qIndex) return;
      state.checking = false;
      state.checkedMap[qIndex] = { correct: !!(res && res.correct === true), overridden: false, res: res || {}, userAnswer: givenText, selectedKey: selKey };
      draw({ preserveScroll: true });
    } catch (err) {
      if (!isAlive() || state.attempt !== attempt || state.idx !== qIndex) return;
      state.checking = false;
      state.checkError = (err && err.message) || 'Could not check that answer — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  function advance() {
    if (!currentEntry() || state.checking || state.completing) return;
    if (state.idx < state.questions.length - 1) {
      state.idx += 1;
      state.selectedKey = null;
      state.answer = '';
      state.checkError = '';
      draw();
      window.scrollTo(0, 0);
    } else {
      finish();
    }
  }

  function overrideCurrent() {
    const q = currentQuestion();
    const entry = currentEntry();
    if (!q || !isTyped(q) || !entry || entry.correct || entry.overridden) return;
    entry.overridden = true;
    entry.correct = true;
    draw({ preserveScroll: true });
  }

  async function finish() {
    if (state.completing || state.summary || !state.questions.length || !isAlive()) return;
    const results = resultsPayload();
    const total = state.questions.length;
    const correct = results.filter((r) => r.correct).length;
    const seconds = Math.max(5, Math.min(3600, Math.round((Date.now() - state.startedAt) / 1000)));
    const body = {
      total, correct, seconds,
      style: state.runPrefs.format, direction: state.runPrefs.direction,
      include_started: !!state.runPrefs.include_started, include_phrases: !!state.runPrefs.include_phrases,
      results,
    };
    state.completing = true;
    state.status = 'completing';
    state.completeError = '';
    draw({ preserveScroll: true });
    const attempt = state.attempt;
    try {
      const res = await api(`/api/languages/${encodeURIComponent(code)}/words/quiz/complete`, { method: 'POST', body });
      if (!isAlive() || state.attempt !== attempt) return;
      state.completing = false;
      state.summary = res || {};
      state.status = 'summary';
      clearSavedWordsQuiz(code);
      draw();
      window.scrollTo(0, 0);
    } catch (err) {
      if (!isAlive() || state.attempt !== attempt) return;
      state.completing = false;
      state.completeError = (err && err.message) || 'Could not save your word test result.';
      state.status = 'complete_error';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function leave() {
    if (state.completing) return;
    if (state.status === 'loading' || state.status === 'fatal' || state.summary || state.completeError) {
      exitToBrowse();
      return;
    }
    const progressed = state.idx > 0 || !!currentEntry() || !!state.selectedKey || (state.answer || '').trim().length > 0 || state.checking;
    if (!progressed) {
      exitToBrowse();
      return;
    }
    const ok = await confirmDialog({
      title: 'Leave word test?',
      message: 'Your progress in this word test won’t be saved unless you finish it.',
      confirmLabel: 'Leave test',
      danger: true,
    });
    if (!ok || !isAlive()) return;
    exitToBrowse();
  }

  function handleClick(e) {
    const t = e.target;
    if (!t || !t.closest || !isAlive()) return;
    if (t.closest('[data-words-leave]')) return leave();
    if (t.closest('[data-words-back]')) return exitToBrowse();
    if (t.closest('[data-words-again]') || t.closest('[data-words-retry]')) return start();
    if (t.closest('[data-words-retry-complete]')) return finish();
    if (t.closest('[data-words-check]')) return check();
    if (t.closest('[data-words-next]')) return advance();
    if (t.closest('[data-count-correct]')) return overrideCurrent();
    const opt = t.closest('[data-words-option]');
    if (opt) {
      if (state.status !== 'active' || currentEntry() || state.checking || opt.disabled) return;
      state.selectedKey = opt.getAttribute('data-words-option');
      persistState();
      const root = opt.closest('.words-choice-list') || outlet;
      root.querySelectorAll('[data-words-option]').forEach((btn) => {
        const on = btn.getAttribute('data-words-option') === state.selectedKey;
        btn.classList.toggle('is-selected', on);
        btn.setAttribute('aria-pressed', String(on));
      });
      const checkBtn = outlet.querySelector('[data-words-check]');
      if (checkBtn) checkBtn.disabled = !state.selectedKey || state.checking;
    }
  }

  function handleInput(e) {
    const target = e.target;
    if (!target || !target.matches || !target.matches('[data-words-answer]')) return;
    if (state.status !== 'active' || currentEntry() || state.checking) return;
    state.answer = target.value;
    persistState();
    const checkBtn = outlet.querySelector('[data-words-check]');
    if (checkBtn) checkBtn.disabled = !state.answer.trim() || state.checking;
  }

  function handleKeydown(e) {
    if (e.key !== 'Enter') return;
    const target = e.target;
    if (!target || !target.matches || !target.matches('[data-words-answer]')) return;
    e.preventDefault();
    if (state.status !== 'active' || state.checking || state.completing) return;
    if (!currentEntry()) check();
    else advance();
  }

  function dispose() {
    alive = false;
  }

  return { start, resume, handleClick, handleInput, handleKeydown, dispose };
}
