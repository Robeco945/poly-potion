// Alphabet drill quiz: rendering + check/advance/complete/leave flow.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import { confirmDialog, esc, showOffline, spinner } from '../../shared/ui.js';
import {
  MODE_LABELS,
  alphabetFeedbackHtml,
  optionsHtml,
  questionPromptHtml,
  summaryStatsHtml,
} from './helpers.js';

export function createAlphabetQuiz({ state, token, draw, currentQuestion }) {
  function quizTopHtml({ title, step, total, eyebrow, backLabel = 'Leave drill', backDisabled = false }) {
    const langCode = state.quiz ? state.quiz.lang : state.lang;
    const lm = langMeta(langCode);
    return `<div class="core-quiz-top">
      <button type="button" class="icon-btn core-back-btn" data-alphabet-back aria-label="${esc(backLabel)}" title="${esc(backLabel)}" ${backDisabled ? 'disabled' : ''}>${icon('arrowLeft', 20)}</button>
      <div class="core-quiz-heading">
        <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(langCode)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name || langCode)}</span> <span>${esc(eyebrow)}</span></p>
        <h1 class="core-quiz-title">${esc(title)}</h1>
      </div>
    </div>
    ${
      step && total
        ? `<div class="core-quiz-progress" role="progressbar" aria-valuemin="1" aria-valuemax="${esc(total)}" aria-valuenow="${esc(step)}" aria-label="Drill progress"><div class="core-quiz-progress-fill" style="width:${Math.round((Number(step) / Math.max(1, Number(total))) * 100)}%"></div></div>`
        : ''
    }`;
  }

  function summaryHtml() {
    const quiz = state.quiz;
    const s = quiz.summary;
    const modeLabel = MODE_LABELS[quiz.mode] || quiz.mode;
    return `<section class="screen screen-alphabet alphabet-quiz-view core-quiz-view">
      ${quizTopHtml({ title: 'Drill complete', eyebrow: `Alphabet drill \u00b7 ${modeLabel}`, backLabel: 'Back to Alphabet' })}
      <div class="card core-quiz-card core-summary-card alphabet-summary-card">
        ${summaryStatsHtml(s)}
        <p class="core-summary-note small muted">${icon('sparkles', 15)} Progress and minutes are saved on your desktop \u2014 your daily session and Progress screen will include this drill.</p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-alphabet-play-again>${icon('refresh', 18)} Play again</button>
          <button type="button" class="btn btn-secondary btn-lg" data-alphabet-back>${icon('alphabet', 18)} Back to Alphabet</button>
          <a class="btn btn-secondary btn-lg" href="#/home">${icon('home', 18)} Home</a>
        </div>
      </div>
    </section>`;
  }

  function completeErrorHtml() {
    const quiz = state.quiz;
    const total = quiz.questions.length;
    const pct = total ? Math.round((quiz.correctCount / total) * 100) : 0;
    const modeLabel = MODE_LABELS[quiz.mode] || quiz.mode;
    return `<section class="screen screen-alphabet alphabet-quiz-view core-quiz-view">
      ${quizTopHtml({ title: 'Drill results', eyebrow: `Alphabet drill \u00b7 ${modeLabel}`, backLabel: 'Back to Alphabet' })}
      <div class="card core-quiz-card core-summary-card">
        <div class="core-summary-score">
          <div class="core-score-big">${quiz.correctCount}<span class="core-score-total">/${total}</span></div>
          <div class="core-score-meta"><span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span></div>
        </div>
        <p class="core-inline-error" role="alert">${icon('x', 16)} <span>${esc(quiz.completeError || 'Could not save your drill result.')}</span></p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-alphabet-retry-complete>${icon('refresh', 18)} Retry saving result</button>
          <button type="button" class="btn btn-secondary btn-lg" data-alphabet-back>${icon('alphabet', 18)} Back to Alphabet</button>
        </div>
      </div>
    </section>`;
  }

  function quizHtml() {
    const quiz = state.quiz;
    if (!quiz) return '';
    const modeLabel = MODE_LABELS[quiz.mode] || quiz.mode;
    if (quiz.loading) {
      return `<section class="screen screen-alphabet alphabet-quiz-view core-quiz-view">
        ${quizTopHtml({ title: 'Alphabet drill', eyebrow: `Alphabet drill \u00b7 ${modeLabel}`, backLabel: 'Back to Alphabet' })}
        <div class="card core-quiz-card core-loading-card">${spinner('Mixing your letter questions\u2026')}</div>
      </section>`;
    }
    if (quiz.fatal) {
      const pool = quiz.errorCode === 'alphabet_pool_too_small';
      return `<section class="screen screen-alphabet alphabet-quiz-view core-quiz-view">
        ${quizTopHtml({ title: 'Alphabet drill', eyebrow: `Alphabet drill \u00b7 ${modeLabel}`, backLabel: 'Back to Alphabet' })}
        <div class="card core-quiz-card core-error-card error-card" role="alert">
          <div class="error-icon">${icon('x', 22)}</div>
          <div>
            <h2>Couldn\u2019t start the drill</h2>
            <p class="muted">${esc(quiz.error || 'Not enough alphabet content yet for this language — try another language.')}</p>
            <div class="core-error-actions">
              ${!pool ? `<button type="button" class="btn btn-secondary" data-alphabet-quiz-retry>${icon('refresh', 17)} Try again</button>` : ''}
              <button type="button" class="btn btn-secondary" data-alphabet-back>${icon('alphabet', 17)} Back to Alphabet</button>
            </div>
          </div>
        </div>
      </section>`;
    }
    if (quiz.completing) {
      return `<section class="screen screen-alphabet alphabet-quiz-view core-quiz-view">
        ${quizTopHtml({ title: 'Saving your result\u2026', eyebrow: `Alphabet drill \u00b7 ${modeLabel}`, backLabel: 'Saving result', backDisabled: true })}
        <div class="card core-quiz-card core-loading-card">${spinner('Saving your result\u2026')}</div>
      </section>`;
    }
    if (quiz.summary) return summaryHtml();
    if (quiz.completeError) return completeErrorHtml();
    const q = currentQuestion();
    const total = quiz.questions.length;
    if (!q) {
      return `<section class="screen screen-alphabet alphabet-quiz-view core-quiz-view">
        <div class="card core-quiz-card error-card" role="alert"><p class="muted">No question to show.</p><button type="button" class="btn btn-secondary" data-alphabet-back>Back to Alphabet</button></div>
      </section>`;
    }
    const isLast = quiz.idx >= total - 1;
    const nextLabel = isLast ? 'See results' : 'Next';
    const footer = `<div class="core-quiz-footer">
      ${
        !quiz.checked
          ? `<button type="button" class="btn btn-primary btn-lg core-check-btn" data-alphabet-check ${!quiz.selectedKey || quiz.checking ? 'disabled' : ''}>${quiz.checking ? 'Checking\u2026' : `${icon('check', 18)} Check`}</button>`
          : `<button type="button" class="btn btn-primary btn-lg core-next-btn" data-alphabet-next>${esc(nextLabel)} ${icon(isLast ? 'check' : 'arrowRight', 18)}</button>`
      }
    </div>`;
    const feedback = quiz.checked && quiz.result ? alphabetFeedbackHtml(quiz.result, q.type, quiz.lang) : '';
    const errBlock = quiz.checkError
      ? `<p class="core-inline-error" role="alert">${icon('x', 15)} <span>${esc(quiz.checkError)}</span></p>`
      : '';
    return `<section class="screen screen-alphabet alphabet-quiz-view core-quiz-view">
      ${quizTopHtml({ title: `Question ${quiz.idx + 1} of ${total}`, step: quiz.idx + 1, total, eyebrow: `Alphabet drill \u00b7 ${modeLabel}` })}
      <div class="card core-quiz-card">
        ${questionPromptHtml(q, quiz)}
        ${optionsHtml(q, quiz)}
        ${feedback}
        ${errBlock}
        ${footer}
      </div>
    </section>`;
  }

  async function startQuiz(langCode, mode) {
    const safeMode = MODE_LABELS[mode] ? mode : 'mixed';
    state.view = 'quiz';
    state.quizMode = safeMode;
    const quiz = {
      lang: langCode === 'uk' ? 'uk' : 'ru',
      mode: safeMode,
      loading: true,
      fatal: false,
      error: '',
      errorCode: '',
      questions: [],
      idx: 0,
      selectedKey: null,
      checked: false,
      checking: false,
      result: null,
      checkError: '',
      correctCount: 0,
      startedAt: Date.now(),
      completing: false,
      completeError: null,
      summary: null,
    };
    state.quiz = quiz;
    draw();
    window.scrollTo(0, 0);
    try {
      const res = await api(
        `/api/alphabet/quiz?lang=${encodeURIComponent(quiz.lang)}&count=${state.quizCount}&mode=${encodeURIComponent(quiz.mode)}`
      );
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.loading = false;
      quiz.questions = Array.isArray(res.questions) ? res.questions : [];
      quiz.startedAt = Date.now();
      if (!quiz.questions.length) {
        quiz.fatal = true;
        quiz.error = 'No alphabet questions are available yet for this language.';
        draw();
        return;
      }
      draw();
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.loading = false;
      quiz.fatal = true;
      const code = (err && err.code) || '';
      quiz.errorCode = code;
      quiz.error =
        code === 'alphabet_pool_too_small' || (err && err.status === 409)
          ? 'Not enough alphabet content yet for this language — try another language or come back soon.'
          : (err && err.message) || 'Could not start the alphabet drill — try again.';
      draw();
    }
  }

  async function checkChoice() {
    const quiz = state.quiz;
    const q = currentQuestion();
    if (!quiz || !q || quiz.checked || quiz.checking) return;
    if (!quiz.selectedKey) return;
    const choiceText = q.options ? q.options[quiz.selectedKey] : null;
    if (choiceText == null) return;
    const qid = q.qid;
    quiz.checking = true;
    quiz.checkError = '';
    draw({ preserveScroll: true });
    try {
      const res = await api('/api/alphabet/check', {
        method: 'POST',
        body: { lang: quiz.lang, type: q.type, ref_id: q.ref_id, choice_text: String(choiceText) },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checked = true;
      quiz.result = res;
      if (res && res.correct) quiz.correctCount += 1;
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checkError = (err && err.message) || 'Could not check that answer — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  function advanceQuestion() {
    const quiz = state.quiz;
    if (!quiz || !quiz.checked || quiz.checking || quiz.completing) return;
    if (quiz.idx < quiz.questions.length - 1) {
      quiz.idx += 1;
      quiz.selectedKey = null;
      quiz.checked = false;
      quiz.checking = false;
      quiz.result = null;
      quiz.checkError = '';
      draw();
      window.scrollTo(0, 0);
    } else {
      finishQuiz();
    }
  }

  async function finishQuiz() {
    const quiz = state.quiz;
    if (!quiz || quiz.completing || quiz.summary) return;
    quiz.completing = true;
    quiz.completeError = null;
    draw({ preserveScroll: true });
    const total = quiz.questions.length;
    const correct = quiz.correctCount;
    const elapsed = Math.round((Date.now() - quiz.startedAt) / 1000);
    const seconds = Math.max(5, Math.min(3600, elapsed));
    try {
      const res = await api('/api/alphabet/quiz/complete', {
        method: 'POST',
        body: { lang: quiz.lang, total, correct, seconds },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.completing = false;
      quiz.summary = { ...(res || {}), total, correct, seconds };
      draw();
      window.scrollTo(0, 0);
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.completing = false;
      quiz.completeError = (err && err.message) || 'Could not save your drill result.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function leaveQuizOrAlphabet() {
    const quiz = state.quiz;
    if (!quiz) {
      ctx.navigate(`#/${encodeURIComponent(state.lang)}/alphabet`);
      return;
    }
    if (quiz.loading && !quiz.fatal) {
      state.quiz = null;
      state.view = 'browse';
      draw();
      return;
    }
    if (quiz.summary || quiz.completeError) {
      state.quiz = null;
      state.view = 'browse';
      draw();
      window.scrollTo(0, 0);
      return;
    }
    const progressed = quiz.idx > 0 || quiz.checked || !!quiz.selectedKey || quiz.completing;
    if (!progressed) {
      state.quiz = null;
      state.view = 'browse';
      draw();
      window.scrollTo(0, 0);
      return;
    }
    const ok = await confirmDialog({
      title: 'Leave drill?',
      message: 'Your progress in this alphabet drill won\u2019t be saved unless you finish it.',
      confirmLabel: 'Leave drill',
      danger: true,
    });
    if (!ok || !ctx.isActive(token)) return;
    if (state.quiz !== quiz) return;
    state.quiz = null;
    state.view = 'browse';
    draw();
    window.scrollTo(0, 0);
  }

  return { quizHtml, startQuiz, checkChoice, advanceQuestion, finishQuiz, leaveQuizOrAlphabet };
}
