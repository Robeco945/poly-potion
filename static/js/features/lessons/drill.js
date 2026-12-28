// Per-lesson dynamic drill: the "Drill this lesson" card on the lesson detail
// plus the repeatable quiz flow (prompt -> check -> next -> summary).
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import { countChipsHtml, getDrillMode, getQuizCount } from '../../shared/quizprefs.js';
import { bindAiFeedback } from '../../shared/feedback.js';
import { confirmDialog, esc, showOffline, toast } from '../../shared/ui.js';
import { createDrillRenderer } from './drill-html.js';

const DRILLABLE_EXERCISE_TYPES = ['multiple_choice', 'fill_blank', 'write_short'];

// Mirrors the server's pool rule from the lesson payload we already have:
// any vocab, grammar examples or drillable exercises (speak excluded). A lesson
// that slips past this and has no pool still fails gracefully at runtime (409).
export function lessonHasDrill(lesson) {
  if (!lesson) return false;
  if ((lesson.exercises || []).some((e) => DRILLABLE_EXERCISE_TYPES.includes(e.type))) return true;
  if ((lesson.grammar_points || []).some((g) => Array.isArray(g.examples) && g.examples.length)) return true;
  return (lesson.items || []).length > 0;
}

// ---------------------------------------------------------- lesson detail card

const DRILL_MODE_OPTIONS = [
  { id: 'mixed', label: 'Mixed' },
  { id: 'type_meaning', label: 'Type meaning' },
  { id: 'type_target', label: 'Type word' },
];

export function effectiveDrillMode(langCode) {
  const mode = getDrillMode();
  if (langCode === 'zh' && mode === 'type_target') return 'mixed';
  return mode;
}

export function drillModeChipsHtml(lesson) {
  const code = lesson && lesson.language;
  const active = effectiveDrillMode(code);
  const options = DRILL_MODE_OPTIONS.filter((m) => !(code === 'zh' && m.id === 'type_target'));
  return `<div class="chip-row drill-mode-row" role="group" aria-label="Drill mode">
    ${options
      .map((m) => {
        const on = m.id === active;
        return `<button type="button" class="chip chip-btn drill-mode-chip${on ? ' is-active' : ''}" data-drill-mode="${m.id}" aria-pressed="${on}">${m.label}</button>`;
      })
      .join('')}
  </div>`;
}

export function updateDrillModeChipsDom(container, mode) {
  if (!container) return;
  container.querySelectorAll('[data-drill-mode]').forEach((btn) => {
    const on = btn.getAttribute('data-drill-mode') === mode;
    btn.classList.toggle('is-active', on);
    btn.setAttribute('aria-pressed', String(on));
  });
}

export function drillCardHtml(lesson) {
  const code = lesson.language;
  const stats = lesson.drill;
  const count = getQuizCount('drill');
  const attempts = stats ? Number(stats.attempts) || 0 : 0;
  const lastScore = stats && stats.last_score != null ? stats.last_score : 0;
  const statsLine = stats
    ? stats.best_pct != null && stats.last_total != null
      ? `<p class="drill-stats small">${icon('trophy', 14)} Last ${esc(lastScore)}/${esc(stats.last_total)} · Best ${esc(stats.best_pct)}% · ${esc(attempts)} run${attempts === 1 ? '' : 's'}</p>`
      : `<p class="drill-stats small">${icon('trophy', 14)} Last ${esc(lastScore)} · Best ${esc(stats.best != null ? stats.best : 0)} · ${esc(attempts)} run${attempts === 1 ? '' : 's'}</p>`
    : '';
  return `<div class="card drill-card ${langClass(code)}">
    <div class="drill-card-main">
      <span class="drill-card-icon" aria-hidden="true">${icon('bolt', 22)}</span>
      <div class="drill-card-text">
        <h3 class="card-title">Drill this lesson</h3>
        <p class="muted small"><span data-drill-sub-count>${esc(count)}</span> fresh questions from this lesson — retake any time.</p>
        ${statsLine}
      </div>
    </div>
    <div class="drill-card-controls">
      ${drillModeChipsHtml(lesson)}
      ${countChipsHtml('drill', count)}
      <button type="button" class="btn btn-primary drill-start-btn" data-drill-start>${icon('bolt', 17)} Start drill</button>
    </div>
  </div>`;
}

// ------------------------------------------------------------- drill quiz flow

export async function runLessonDrill({ outlet, lesson, token, onExit }) {
  const code = lesson.language;
  const lm = langMeta(code);
  const lessonId = lesson.id;
  const state = {
    loading: true,
    fatal: false,
    error: '',
    errorCode: '',
    questions: [],
    idx: 0,
    seed: null,
    selectedKey: null,
    answer: '',
    checked: false,
    checking: false,
    result: null,
    overridden: false,
    checkError: '',
    correctCount: 0,
    wordResults: [],
    startedAt: Date.now(),
    completing: false,
    completeError: null,
    summary: null,
  };
  let exited = false;

  function currentQuestion() {
    if (!state.questions.length) return null;
    return state.questions[state.idx] || null;
  }

  function exitToLesson() {
    if (exited) return;
    exited = true;
    onExit();
  }

  const renderer = createDrillRenderer({ lesson, code, lm, state, currentQuestion });

  function draw({ preserveScroll = false } = {}) {
    if (exited) return;
    const y = preserveScroll ? window.scrollY : 0;
    outlet.innerHTML = renderer.drillHtml();
    bindDrill();
    if (preserveScroll) window.scrollTo(0, y);
  }

  async function checkDrill() {
    const q = currentQuestion();
    if (!q || state.checked || state.checking) return;
    const isMc =
      q.type === 'meaning_mc' ||
      q.type === 'word_mc' ||
      q.type === 'grammar_mc' ||
      (q.type === 'exercise' && q.exercise_type === 'multiple_choice');
    let answer;
    if (isMc) {
      if (!state.selectedKey) {
        toast('Pick an answer first', 'info');
        return;
      }
      answer =
        q.type === 'exercise'
          ? state.selectedKey
          : String((q.options || {})[state.selectedKey] || '');
    } else {
      answer = (state.answer || '').trim();
      if (!answer) {
        toast('Type your answer first', 'info');
        return;
      }
    }
    state.checking = true;
    state.checkError = '';
    draw({ preserveScroll: true });
    try {
      const res = await api(`/api/lessons/${encodeURIComponent(lessonId)}/drill/check`, {
        method: 'POST',
        body: { type: q.type, ref_id: q.ref_id, answer, seed: state.seed },
      });
      if (!ctx.isActive(token) || exited || currentQuestion() !== q) return;
      state.checking = false;
      state.checked = true;
      state.result = res;
      if (res && res.correct) state.correctCount += 1;
      if (q.type === 'meaning_mc' || q.type === 'word_mc' || q.type === 'typed_recall' || q.type === 'type_meaning') {
        state.wordResults.push({ kind: 'item', ref_id: q.ref_id, correct: !!(res && res.correct) });
      }
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token) || exited) return;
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
      state.selectedKey = null;
      state.answer = '';
      state.checked = false;
      state.checking = false;
      state.result = null;
      state.overridden = false;
      state.checkError = '';
      draw();
      window.scrollTo(0, 0);
    } else {
      finishDrill();
    }
  }

  async function finishDrill() {
    if (state.completing || state.summary) return;
    state.completing = true;
    state.completeError = null;
    draw({ preserveScroll: true });
    const total = state.questions.length;
    const correct = state.correctCount;
    const elapsed = Math.round((Date.now() - state.startedAt) / 1000);
    const seconds = Math.max(5, Math.min(3600, elapsed));
    try {
      const res = await api(`/api/lessons/${encodeURIComponent(lessonId)}/drill/complete`, {
        method: 'POST',
        body: { correct, total, seconds, results: state.wordResults },
      });
      if (!ctx.isActive(token) || exited) return;
      state.completing = false;
      state.summary = { ...(res || {}), total, correct, seconds };
      draw();
      window.scrollTo(0, 0);
    } catch (err) {
      if (!ctx.isActive(token) || exited) return;
      state.completing = false;
      state.completeError = (err && err.message) || 'Could not save your drill result.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function startDrill() {
    Object.assign(state, {
      loading: true,
      fatal: false,
      error: '',
      errorCode: '',
      questions: [],
      idx: 0,
      seed: null,
      selectedKey: null,
      answer: '',
      checked: false,
      checking: false,
      result: null,
      overridden: false,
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
      const count = getQuizCount('drill');
      const mode = effectiveDrillMode(code);
      const res = await api(
        `/api/lessons/${encodeURIComponent(lessonId)}/drill?count=${count}&mode=${encodeURIComponent(mode)}`
      );
      if (!ctx.isActive(token) || exited) return;
      state.loading = false;
      state.questions = Array.isArray(res.questions) ? res.questions : [];
      state.seed = res.seed != null ? res.seed : null;
      state.startedAt = Date.now();
      if (!state.questions.length) {
        state.fatal = true;
        state.error = 'No drill questions are available yet for this lesson.';
        draw();
        return;
      }
      draw();
    } catch (err) {
      if (!ctx.isActive(token) || exited) return;
      state.loading = false;
      state.fatal = true;
      const errCode = (err && err.code) || '';
      state.errorCode = errCode;
      state.error =
        errCode === 'drill_pool_empty' || (err && err.status === 409)
          ? 'Not enough content to drill yet — this lesson needs more vocabulary, grammar or exercises first.'
          : (err && err.message) || 'Could not start the drill — try again.';
      if (err && err.network) showOffline();
      draw();
    }
  }

  async function leaveDrill() {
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
      state.idx > 0 || state.checked || !!state.selectedKey || (state.answer || '').trim().length > 0 || state.completing;
    if (!progressed) {
      exitToLesson();
      window.scrollTo(0, 0);
      return;
    }
    const ok = await confirmDialog({
      title: 'Leave drill?',
      message: 'Your progress in this drill won\u2019t be saved unless you finish it.',
      confirmLabel: 'Leave drill',
      danger: true,
    });
    if (!ok || !ctx.isActive(token) || exited) return;
    exitToLesson();
    window.scrollTo(0, 0);
  }

  function bindDrill() {
    const root = outlet.querySelector('.drill-view');
    if (!root) return;
    root.addEventListener('click', (e) => {
      const t = e.target;
      if (!t || !t.closest) return;
      if (t.closest('[data-drill-back]')) {
        leaveDrill();
        return;
      }
      if (t.closest('[data-drill-retry]') || t.closest('[data-drill-again]')) {
        startDrill();
        return;
      }
      if (t.closest('[data-drill-retry-complete]')) {
        finishDrill();
        return;
      }
      if (t.closest('[data-count-correct]')) {
        const q = currentQuestion();
        if (!state.checked || state.overridden || !q) return;
        if (q.type !== 'type_meaning' && q.type !== 'typed_recall') return;
        if (state.result && state.result.correct) return;
        state.overridden = true;
        state.correctCount += 1;
        const entry = state.wordResults.find((r) => r.kind === 'item' && r.ref_id === q.ref_id);
        if (entry) entry.correct = true;
        else state.wordResults.push({ kind: 'item', ref_id: q.ref_id, correct: true });
        draw({ preserveScroll: true });
        return;
      }
      if (t.closest('[data-drill-check]')) {
        checkDrill();
        return;
      }
      if (t.closest('[data-drill-next]')) {
        advanceQuestion();
        return;
      }
      const optBtn = t.closest('[data-drill-option]');
      if (optBtn) {
        if (state.checked || state.checking) return;
        state.selectedKey = optBtn.getAttribute('data-drill-option');
        draw({ preserveScroll: true });
        return;
      }
      const choiceBtn = t.closest('[data-drill-choice]');
      if (choiceBtn) {
        if (state.checked || state.checking) return;
        state.selectedKey = choiceBtn.getAttribute('data-drill-choice');
        draw({ preserveScroll: true });
      }
    });
    const input = root.querySelector('[data-drill-input]');
    if (input) {
      input.addEventListener('input', () => {
        state.answer = input.value;
      });
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && (input.tagName !== 'TEXTAREA' || e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          checkDrill();
        }
      });
    }
    bindAiFeedback(root);
  }

  await startDrill();
}
