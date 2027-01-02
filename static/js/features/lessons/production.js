// Per-lesson production drill ("Build from scratch"): the card on the lesson
// detail plus the free-recall flow (English prompt -> typed target).
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import { countChipsHtml, getQuizCount } from '../../shared/quizprefs.js';
import { confirmDialog, esc, literalLine, showOffline, spinner } from '../../shared/ui.js';

const KIND_META = {
  produce_word: { label: 'Word', icon: 'translate' },
  produce_sentence: { label: 'Sentence', icon: 'phrasebook' },
};

function normalizeText(value) {
  return String(value == null ? '' : value).replace(/\s+/gu, ' ').trim().toLowerCase();
}

function fmtMinutes(value) {
  const n = Number(value) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function audioBtn(text, code, label = 'Listen') {
  const t = String(text == null ? '' : text).trim();
  if (!t) return '';
  return `<button type="button" class="btn btn-secondary btn-sm" data-tts="${esc(t)}" data-lang="${esc(code)}" aria-label="${esc(label)}: ${esc(t)}">${icon('volume', 16)} <span>${esc(label)}</span></button>`;
}

function friendlyProductionLine(pct) {
  if (pct >= 85) return 'Excellent recall — you can build these from scratch!';
  if (pct >= 60) return 'Nice work! A few more runs and it\u2019s yours forever.';
  if (pct >= 35) return 'Good start — another run will lock it in.';
  return 'Every run counts — take it again while it\u2019s fresh.';
}

// Mirrors the server's production pool rule from the lesson payload we
// already have: any vocab item, grammar example or dialogue line. A lesson
// that slips past this and has no pool still fails gracefully at runtime (409).
export function lessonHasProduction(lesson) {
  if (!lesson) return false;
  if ((lesson.items || []).length > 0) return true;
  if ((lesson.grammar_points || []).some((g) => Array.isArray(g.examples) && g.examples.length)) return true;
  if ((lesson.dialogues || []).some((d) => Array.isArray(d.lines) && d.lines.length)) return true;
  return false;
}

// ---------------------------------------------------------- lesson detail card

export function productionCardHtml(lesson) {
  const code = lesson.language;
  const lm = langMeta(code);
  const stats = lesson.production;
  const count = getQuizCount('production');
  const attempts = stats ? Number(stats.attempts) || 0 : 0;
  const lastScore = stats && stats.last_score != null ? stats.last_score : 0;
  const statsLine = stats
    ? stats.best_pct != null && stats.last_total != null
      ? `<p class="production-stats small">${icon('trophy', 14)} Last ${esc(lastScore)}/${esc(stats.last_total)} · Best ${esc(stats.best_pct)}% · ${esc(attempts)} run${attempts === 1 ? '' : 's'}</p>`
      : `<p class="production-stats small">${icon('trophy', 14)} Last ${esc(lastScore)} · Best ${esc(stats.best != null ? stats.best : 0)} · ${esc(attempts)} run${attempts === 1 ? '' : 's'}</p>`
    : '';
  return `<div class="card production-card ${langClass(code)}">
    <div class="production-card-main">
      <span class="production-card-icon" aria-hidden="true">${icon('edit', 22)}</span>
      <div class="production-card-text">
        <h3 class="card-title">Build from scratch</h3>
        <p class="muted small">Type the words and the sentences in ${esc(lm.name)} from their English meaning — no choices, just recall.</p>
        ${statsLine}
      </div>
    </div>
    <div class="production-card-controls">
      ${countChipsHtml('production', count)}
      <button type="button" class="btn btn-primary production-start-btn" data-production-start>${icon('edit', 17)} Start from scratch</button>
    </div>
  </div>`;
}

// --------------------------------------------------------- production flow

export async function runProductionDrill({ outlet, lesson, token, onExit }) {
  const code = lesson.language;
  const lm = langMeta(code);
  const lessonId = lesson.id;
  const state = {
    attempt: 0,
    loading: true,
    fatal: false,
    poolEmpty: false,
    error: '',
    errorCode: '',
    questions: [],
    idx: 0,
    seed: null,
    answer: '',
    checked: false,
    checking: false,
    result: null,
    checkError: '',
    correctCount: 0,
    wordResults: [],
    startedAt: Date.now(),
    completing: false,
    completeError: null,
    summary: null,
  };
  let exited = false;

  function placeholderFor() {
    if (code === 'zh') return 'Type in Chinese (Hanzi or pinyin)…';
    if (code === 'ru' || code === 'uk') return `Type in ${lm.name} — Cyrillic or Latin…`;
    return `Type in ${lm.name}…`;
  }

  function translitHintHtml() {
    if (code === 'ru') {
      return '<p class="muted small drill-translit-hint">No Cyrillic keyboard? Latin letters work too — e.g. ya ne znayu.</p>';
    }
    if (code === 'uk') {
      return '<p class="muted small drill-translit-hint">No Cyrillic keyboard? Latin letters work too — e.g. ya ne znaiu.</p>';
    }
    return '';
  }

  function currentQuestion() {
    if (!state.questions.length) return null;
    return state.questions[state.idx] || null;
  }

  function exitToLesson() {
    if (exited) return;
    exited = true;
    onExit();
  }

  function topHtml({ title, backLabel = 'Back to lesson', backDisabled = false }) {
    return `<div class="core-quiz-top">
      <button type="button" class="icon-btn core-back-btn" data-production-back aria-label="${esc(backLabel)}" title="${esc(backLabel)}"${backDisabled ? ' disabled' : ''}>${icon('arrowLeft', 20)}</button>
      <div class="core-quiz-heading">
        <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Build from scratch</span></p>
        <h1 class="core-quiz-title">${esc(title)}</h1>
      </div>
    </div>`;
  }

  function kindChipHtml(q) {
    const meta = KIND_META[q.type] || { label: 'Question', icon: 'edit' };
    return `<div class="exercise-head"><span class="kind-chip">${icon(meta.icon, 16)} ${esc(meta.label)}</span></div>`;
  }

  function nextBtnHtml() {
    const isLast = state.idx >= state.questions.length - 1;
    return `<div class="item-actions"><button type="button" class="btn btn-primary" data-production-next>${isLast ? `See results ${icon('check', 18)}` : `Next ${icon('arrowRight', 18)}`}</button></div>`;
  }

  function checkBtnHtml() {
    const disabled = !(state.answer || '').trim() || state.checking ? ' disabled' : '';
    return `<button type="button" class="btn btn-primary" data-production-check aria-label="Check answer"${disabled}>${state.checking ? 'Checking…' : `${icon('check', 18)} Check`}</button>`;
  }

  function wordDiffHtml(diff) {
    if (!diff || !Array.isArray(diff.tokens) || !diff.tokens.length) return '';
    const missing = Array.isArray(diff.missing) ? diff.missing : [];
    const substituted = Array.isArray(diff.substituted) ? diff.substituted : [];
    const extra = Array.isArray(diff.extra) ? diff.extra : [];
    if (!missing.length && !substituted.length && !extra.length) return '';
    const chips = diff.tokens
      .map((tok) => {
        const status = tok.status || 'correct';
        const got = status === 'substituted' && tok.got ? ` title="You wrote: ${esc(tok.got)}"` : '';
        return `<span class="sentence-diff-chip is-${esc(status)}"${got} lang="${esc(lm.tts || '')}">${esc(tok.word || '')}${status === 'substituted' && tok.got ? `<span class="sentence-diff-got"> → ${esc(tok.got)}</span>` : ''}</span>`;
      })
      .join('');
    const notes = [];
    if (missing.length) {
      notes.push(`<span class="sentence-diff-note is-missing">Forgot <strong>${missing.map((w) => esc(w)).join('</strong>, <strong>')}</strong></span>`);
    }
    if (substituted.length) {
      notes.push(
        `<span class="sentence-diff-note is-substituted">Swapped ${substituted
          .map((p) => `<strong>${esc(p.expected)}</strong> → <strong>${esc(p.got)}</strong>`)
          .join(' · ')}</span>`
      );
    }
    if (extra.length) {
      notes.push(`<span class="sentence-diff-note is-extra">Extra <strong>${extra.map((w) => esc(w)).join('</strong>, <strong>')}</strong></span>`);
    }
    return `<div class="sentence-diff" data-sentence-diff>
      <div class="sentence-diff-head"><span class="muted small">Word check</span></div>
      <div class="sentence-diff-tokens">${chips}</div>
      <div class="sentence-diff-notes">${notes.join('')}</div>
    </div>`;
  }

  function productionFeedbackHtml() {
    const res = state.result;
    if (!res) return '';
    const ok = !!res.correct;
    const near = !!res.near_miss;
    const accent = !!res.accent_hint;
    let tone = 'is-wrong';
    let title = 'Not quite';
    let iconName = 'x';
    if (ok) {
      tone = accent ? 'is-warn' : 'is-correct';
      title = accent ? 'Correct — mind the accent' : 'Correct!';
      iconName = accent ? 'sparkles' : 'check';
    } else if (near) {
      tone = 'is-warn';
      title = 'So close — check the spelling';
      iconName = 'edit';
    }
    const expected = String(res.expected != null ? res.expected : res.target != null ? res.target : '');
    const target = String(res.target != null && res.target !== '' ? res.target : expected).trim();
    const bits = [];
    if (ok && accent) bits.push(`<p class="fb-note">You matched it — just remember the accent marks next time.</p>`);
    if (!ok && near) {
      bits.push(`<p class="fb-note">You were very close — compare letter by letter, and mind the accents/diacritics.</p>`);
    }
    const diffHtml = wordDiffHtml(res.word_diff);
    const detail = target
      ? `<div class="drill-fb-word">
          <div class="drill-fb-word-head">
            <span class="muted small">Answer</span>
            ${audioBtn(res.audio_text || target, code, 'Listen')}
          </div>
          <div class="drill-fb-target production-fb-answer" lang="${esc(lm.tts || '')}">${esc(target)}</div>
          ${res.pinyin ? `<p class="fb-note">Accepted: pinyin — the Hanzi answer is shown above.</p>` : ''}
          ${res.translit ? `<p class="fb-note">Accepted Latin letters — the ${esc(lm.name)} answer is shown above.</p>` : ''}
          ${res.romanization ? `<div class="roman-line">${esc(res.romanization)}</div>` : ''}
          ${res.translation ? `<div class="drill-fb-trans">${esc(res.translation)}</div>` : ''}
          ${literalLine(res.literal)}
        </div>`
      : '';
    const grammar = [];
    if (res.title) grammar.push(`<p class="production-fb-title">${esc(res.title)}</p>`);
    if (res.explanation && normalizeText(res.explanation) !== normalizeText(res.literal)) {
      grammar.push(`<p class="fb-explain">${esc(res.explanation)}</p>`);
    }
    return `<div class="feedback ${tone}" role="status" aria-live="polite">
      <div class="feedback-head"><span class="feedback-icon">${icon(iconName, 18)}</span><h3>${esc(title)}</h3></div>
      ${bits.join('')}
      ${diffHtml}
      ${detail}
      ${grammar.join('')}
    </div>`;
  }

  function questionBodyHtml(q) {
    const p = q.prompt || {};
    const ask = q.type === 'produce_sentence' ? `Type the sentence in ${lm.name}` : `Type the word in ${lm.name}`;
    const head = `<div class="core-quiz-prompt core-prompt-center">
      <p class="core-quiz-ask">${esc(ask)}</p>
      <div class="core-prompt-translation">${esc(p.translation || '')}</div>
    </div>`;
    if (state.checked) {
      return `${head}
        <p class="given-answer"><span class="fb-label">Your answer</span> <strong>${esc(state.answer || '—')}</strong></p>
        ${productionFeedbackHtml()}`;
    }
    const placeholder = placeholderFor();
    if (q.type === 'produce_sentence') {
      return `${head}
        <textarea class="input textarea" rows="2" data-production-input placeholder="${esc(placeholder)}" autocomplete="off" autocapitalize="sentences" spellcheck="false" aria-label="Your answer in ${esc(lm.name)}">${esc(state.answer)}</textarea>
        ${translitHintHtml()}
        <div class="item-actions">${checkBtnHtml()}</div>`;
    }
    return `${head}
      <div class="answer-row">
        <input class="input" type="text" data-production-input value="${esc(state.answer)}" placeholder="${esc(placeholder)}" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Your answer in ${esc(lm.name)}" />
        ${checkBtnHtml()}
      </div>${translitHintHtml()}`;
  }

  function viewShell(inner) {
    return `<section class="screen screen-lesson-detail production-view" data-askable data-ask-lang="${esc(code)}" data-ask-source="${esc(('Lesson production: ' + lesson.title).slice(0, 120))}">
      ${inner}
    </section>`;
  }

  function questionHtml() {
    const q = currentQuestion();
    const total = state.questions.length;
    const dots = state.questions
      .map((_, i) => `<span class="practice-dot${i === state.idx ? ' is-current' : ''}${i < state.idx ? ' is-done' : ''}">${i < state.idx ? icon('check', 13) : i + 1}</span>`)
      .join('');
    return viewShell(`
      ${topHtml({ title: lesson.title })}
      <div class="drill-progress-row">
        <div class="practice-dots" role="img" aria-label="Question ${state.idx + 1} of ${total}">${dots}</div>
        <span class="small muted" aria-live="polite">${state.idx + 1} / ${total}</span>
      </div>
      <div class="card exercise-card ${langClass(code)}">
        <article class="exercise-card-inner">
          ${kindChipHtml(q)}
          ${questionBodyHtml(q)}
          ${state.checked ? nextBtnHtml() : ''}
          ${state.checkError ? `<p class="core-inline-error" role="alert">${icon('x', 15)} <span>${esc(state.checkError)}</span></p>` : ''}
        </article>
      </div>`);
  }

  function summaryHtml() {
    const s = state.summary;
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
    const runs = Number(s.attempts) || 0;
    const bestLine =
      s.best_pct != null && s.last_total != null
        ? `Best ${esc(s.best_pct)}% · ${esc(runs)} run${runs === 1 ? '' : 's'}`
        : `Best ${esc(s.best != null ? s.best : 0)} · ${esc(runs)} run${runs === 1 ? '' : 's'}`;
    return viewShell(`
      ${topHtml({ title: 'Build complete' })}
      <div class="card core-quiz-card core-summary-card production-summary-card">
        <div class="core-summary-score">
          <div class="core-score-big">${correct}<span class="core-score-total">/${total}</span></div>
          <div class="core-score-meta">
            <span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span>
            ${s.is_new_best ? `<span class="pill pill-success">${icon('trophy', 13)} New best!</span>` : ''}
            <span class="small muted">${esc(friendlyProductionLine(pct))}</span>
            <span class="small muted">${bestLine}</span>
          </div>
        </div>
        <div class="core-summary-grid">
          <div class="core-stat">
            <span class="core-stat-label">XP earned</span>
            <strong>+${esc(xp)} XP</strong>
          </div>
          <div class="core-stat">
            <span class="core-stat-label">Minutes credited</span>
            <strong>${esc(fmtMinutes(minutes))} min</strong>
          </div>
          <div class="core-stat">
            <span class="core-stat-label">Streak</span>
            <strong>${esc(streak.current != null ? streak.current : 0)} day${Number(streak.current) === 1 ? '' : 's'}</strong>
            <span class="small muted">best ${esc(streak.best != null ? streak.best : 0)}</span>
          </div>
          <div class="core-stat">
            <span class="core-stat-label">Daily goal</span>
            <strong>${met ? 'Daily goal met' : `${esc(fmtMinutes(Math.max(0, goalN - minutesToday)))} min to goal`}</strong>
            <span class="small muted">${esc(fmtMinutes(minutesToday))} / ${esc(goalN)} min today</span>
          </div>
        </div>
        <p class="core-summary-note small muted">${icon('sparkles', 15)} Every run counts — missed and swapped words from sentences are tracked so they come back sooner.</p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-production-again>${icon('refresh', 18)} Take again</button>
          <button type="button" class="btn btn-secondary btn-lg" data-production-back>${icon('lessons', 18)} Back to lesson</button>
        </div>
      </div>`);
  }

  function completeErrorHtml() {
    const total = state.questions.length;
    const pct = total ? Math.round((state.correctCount / total) * 100) : 0;
    return viewShell(`
      ${topHtml({ title: 'Build from scratch results' })}
      <div class="card core-quiz-card core-summary-card">
        <div class="core-summary-score">
          <div class="core-score-big">${state.correctCount}<span class="core-score-total">/${total}</span></div>
          <div class="core-score-meta"><span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span></div>
        </div>
        <p class="core-inline-error" role="alert">${icon('x', 16)} <span>${esc(state.completeError || 'Could not save your build-from-scratch result.')}</span></p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-production-retry-complete>${icon('refresh', 18)} Retry saving result</button>
          <button type="button" class="btn btn-secondary btn-lg" data-production-back>${icon('lessons', 18)} Back to lesson</button>
        </div>
      </div>`);
  }

  function loadingHtml() {
    return viewShell(`
      ${topHtml({ title: lesson.title })}
      <div class="card core-quiz-card core-loading-card">${spinner('Building your questions…')}</div>`);
  }

  function completingHtml() {
    return viewShell(`
      ${topHtml({ title: 'Saving your result…', backLabel: 'Saving result', backDisabled: true })}
      <div class="card core-quiz-card core-loading-card">${spinner('Saving your result…')}</div>`);
  }

  function fatalHtml() {
    const pool = state.poolEmpty;
    return viewShell(`
      ${topHtml({ title: lesson.title })}
      <div class="card core-quiz-card core-error-card error-card" role="alert">
        <div class="error-icon">${icon('x', 22)}</div>
        <div>
          <h2>${pool ? 'Nothing to build from scratch yet' : 'Couldn\u2019t start build-from-scratch'}</h2>
          <p class="muted">${esc(pool ? 'This lesson needs some words or sentences first.' : state.error || 'Could not start build-from-scratch — try again.')}</p>
          <div class="core-error-actions">
            ${pool ? '' : `<button type="button" class="btn btn-secondary" data-production-retry>${icon('refresh', 17)} Try again</button>`}
            <button type="button" class="btn btn-secondary" data-production-back>${icon('lessons', 17)} Back to lesson</button>
          </div>
        </div>
      </div>`);
  }

  function productionHtml() {
    if (state.loading) return loadingHtml();
    if (state.fatal) return fatalHtml();
    if (state.completing) return completingHtml();
    if (state.summary) return summaryHtml();
    if (state.completeError) return completeErrorHtml();
    if (!currentQuestion()) {
      return viewShell(`
        ${topHtml({ title: lesson.title })}
        <div class="card core-quiz-card error-card" role="alert">
          <p class="muted">No question to show.</p>
          <button type="button" class="btn btn-secondary" data-production-back>Back to lesson</button>
        </div>`);
    }
    return questionHtml();
  }

  function draw({ preserveScroll = false } = {}) {
    if (exited) return;
    const y = preserveScroll ? window.scrollY : 0;
    outlet.innerHTML = productionHtml();
    bindProduction();
    if (preserveScroll) window.scrollTo(0, y);
  }

  async function checkProduction() {
    const q = currentQuestion();
    if (!q || state.checked || state.checking) return;
    const answer = (state.answer || '').trim();
    if (!answer) return;
    const attempt = state.attempt;
    state.checking = true;
    state.checkError = '';
    draw({ preserveScroll: true });
    try {
      const res = await api(`/api/lessons/${encodeURIComponent(lessonId)}/production/check`, {
        method: 'POST',
        body: { type: q.type, ref_id: q.ref_id, answer },
      });
      if (!ctx.isActive(token) || exited || state.attempt !== attempt || currentQuestion() !== q) return;
      state.checking = false;
      state.checked = true;
      state.result = res;
      if (res && res.correct) state.correctCount += 1;
      if (q.type === 'produce_word') {
        state.wordResults.push({ kind: 'item', ref_id: q.ref_id, correct: !!(res && res.correct) });
      }
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token) || exited || state.attempt !== attempt || currentQuestion() !== q) return;
      state.checking = false;
      state.checkError = (err && err.message) || 'Could not check that answer — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  function advanceQuestion() {
    if (!state.checked || state.checking || state.completing) return;
    if (state.idx < state.questions.length - 1) {
      state.idx += 1;
      state.answer = '';
      state.checked = false;
      state.checking = false;
      state.result = null;
      state.checkError = '';
      draw();
      window.scrollTo(0, 0);
    } else {
      finishProduction();
    }
  }

  async function finishProduction() {
    if (state.completing || state.summary) return;
    const attempt = state.attempt;
    state.completing = true;
    state.completeError = null;
    draw({ preserveScroll: true });
    const total = state.questions.length;
    const correct = state.correctCount;
    const elapsed = Math.round((Date.now() - state.startedAt) / 1000);
    const seconds = Math.max(5, Math.min(3600, elapsed));
    try {
      const res = await api(`/api/lessons/${encodeURIComponent(lessonId)}/production/complete`, {
        method: 'POST',
        body: { correct, total, seconds, results: state.wordResults },
      });
      if (!ctx.isActive(token) || exited || state.attempt !== attempt) return;
      state.completing = false;
      state.summary = { ...(res || {}), total, correct, seconds };
      draw();
      window.scrollTo(0, 0);
    } catch (err) {
      if (!ctx.isActive(token) || exited || state.attempt !== attempt) return;
      state.completing = false;
      state.completeError = (err && err.message) || 'Could not save your build-from-scratch result.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function startProduction() {
    const attempt = (state.attempt || 0) + 1;
    Object.assign(state, {
      attempt,
      loading: true,
      fatal: false,
      poolEmpty: false,
      error: '',
      errorCode: '',
      questions: [],
      idx: 0,
      seed: null,
      answer: '',
      checked: false,
      checking: false,
      result: null,
      checkError: '',
      correctCount: 0,
      wordResults: [],
      startedAt: Date.now(),
      completing: false,
      completeError: null,
      summary: null,
    });
    draw();
    window.scrollTo(0, 0);
    try {
      const count = getQuizCount('production');
      const res = await api(`/api/lessons/${encodeURIComponent(lessonId)}/production?count=${count}`);
      if (!ctx.isActive(token) || exited || state.attempt !== attempt) return;
      state.loading = false;
      state.questions = Array.isArray(res.questions) ? res.questions : [];
      state.seed = res.seed != null ? res.seed : null;
      state.startedAt = Date.now();
      if (!state.questions.length) {
        state.fatal = true;
        state.error = 'No build-from-scratch questions are available yet for this lesson.';
        draw();
        return;
      }
      draw();
    } catch (err) {
      if (!ctx.isActive(token) || exited || state.attempt !== attempt) return;
      state.loading = false;
      state.fatal = true;
      const errCode = (err && err.code) || '';
      state.errorCode = errCode;
      state.poolEmpty = errCode === 'production_pool_empty' || (err && err.status === 409);
      state.error = state.poolEmpty
        ? 'This lesson needs some words or sentences first.'
        : (err && err.message) || 'Could not start build-from-scratch — try again.';
      if (err && err.network) showOffline();
      draw();
    }
  }

  async function leaveProduction() {
    if (state.loading && !state.fatal) {
      exitToLesson();
      return;
    }
    if (state.summary || state.completeError) {
      exitToLesson();
      window.scrollTo(0, 0);
      return;
    }
    const progressed =
      state.idx > 0 || state.checked || (state.answer || '').trim().length > 0 || state.checking || state.completing;
    if (!progressed) {
      exitToLesson();
      window.scrollTo(0, 0);
      return;
    }
    const ok = await confirmDialog({
      title: 'Leave build-from-scratch?',
      message: 'Your progress in this build-from-scratch run won\u2019t be saved unless you finish it.',
      confirmLabel: 'Leave run',
      danger: true,
    });
    if (!ok || !ctx.isActive(token) || exited) return;
    exitToLesson();
    window.scrollTo(0, 0);
  }

  function bindProduction() {
    const root = outlet.querySelector('.production-view');
    if (!root) return;
    root.addEventListener('click', (e) => {
      const t = e.target;
      if (!t || !t.closest) return;
      if (t.closest('[data-production-back]')) {
        leaveProduction();
        return;
      }
      if (t.closest('[data-production-retry]') || t.closest('[data-production-again]')) {
        startProduction();
        return;
      }
      if (t.closest('[data-production-retry-complete]')) {
        finishProduction();
        return;
      }
      if (t.closest('[data-production-check]')) {
        checkProduction();
        return;
      }
      if (t.closest('[data-production-next]')) {
        advanceQuestion();
        return;
      }
    });
    const input = root.querySelector('[data-production-input]');
    if (input) {
      const checkBtn = root.querySelector('[data-production-check]');
      input.addEventListener('input', () => {
        state.answer = input.value;
        if (checkBtn) checkBtn.disabled = !(input.value || '').trim() || state.checking;
      });
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && (input.tagName !== 'TEXTAREA' || e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          checkProduction();
        }
      });
    }
  }

  await startProduction();
}
