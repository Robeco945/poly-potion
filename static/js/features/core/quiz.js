// Core Mix & Match quiz: rendering + check/advance/complete/leave flow.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass, ttsLang } from '../../shared/lang.js';
import { confirmDialog, esc, showOffline, spinner, toast } from '../../shared/ui.js';
import {
  TYPE_META,
  audioBtn,
  builderHtml,
  coreFeedbackHtml,
  gapSentenceHtml,
  groupLabel,
  isTypedCore,
  makeBuilderFromTiles,
  sameAnswer,
  summaryStatsHtml,
} from './helpers.js';

export function createCoreQuiz({ state, token, draw, currentQuestion }) {
  function makeQuizBuilder(q) {
    return makeBuilderFromTiles((q && q.tiles) || []);
  }

  function optionsHtml(q, quiz) {
    const entries = Object.entries(q.options || {});
    const checked = !!quiz.checked;
    const result = quiz.result;
    return `<div class="core-options" role="group" aria-label="Answer choices">
      ${entries
        .map(([key, text]) => {
          const selected = quiz.selectedKey === key;
          const isCorrectOption = checked && result && sameAnswer(text, result.expected);
          const isWrongPick = checked && selected && result && !result.correct;
          const cls = `core-option${selected ? ' is-selected' : ''}${isCorrectOption ? ' is-correct' : ''}${isWrongPick ? ' is-wrong' : ''}`;
          return `<button type="button" class="${cls}" data-core-option="${esc(key)}" aria-pressed="${selected}" ${checked || quiz.checking ? 'disabled' : ''}>
            <span class="core-option-key">${esc(String(key).toUpperCase())}</span>
            <span class="core-option-text">${esc(text)}</span>
            ${isCorrectOption ? `<span class="core-option-mark is-ok">${icon('check', 17)}</span>` : ''}
            ${isWrongPick ? `<span class="core-option-mark is-bad">${icon('x', 17)}</span>` : ''}
          </button>`;
        })
        .join('')}
    </div>`;
  }

  function typedInputHtml(q, quiz) {
    const code = quiz.lang;
    const lm = langMeta(code);
    const placeholder =
      q.type === 'type_meaning'
        ? 'Type the meaning in English…'
        : code === 'ru'
          ? 'Type in Russian — Cyrillic or Latin…'
          : code === 'uk'
            ? 'Type in Ukrainian — Cyrillic or Latin…'
            : code === 'zh'
              ? 'Type in Chinese (Hanzi or pinyin)…'
              : `Type in ${lm.name}…`;
    if (quiz.checked) {
      const shown = quiz.typedSnapshot != null ? quiz.typedSnapshot : quiz.answer;
      return `<p class="given-answer core-given-answer"><span class="fb-label">Your answer</span> <strong>${esc(shown || '—')}</strong></p>`;
    }
    let hintHtml = '';
    if (q.type === 'type_target' && (code === 'ru' || code === 'uk')) {
      hintHtml = `<p class="muted small drill-translit-hint core-typed-hint">No Cyrillic keyboard? Latin letters work too — e.g. ${code === 'uk' ? 'ya ne znaiu' : 'ya ne znayu'}.</p>`;
    } else if (q.type === 'type_target' && code === 'zh') {
      hintHtml = '<p class="muted small drill-translit-hint core-typed-hint">Type in Hanzi or pinyin — pinyin without tone marks works too.</p>';
    }
    return `<div class="core-typed-input-row"><input type="text" class="input core-typed-input" data-core-answer value="${esc(quiz.answer || '')}" placeholder="${esc(placeholder)}" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${esc(q.type === 'type_meaning' ? 'Type the meaning in English' : `Type the word in ${lm.name}`)}"${quiz.checking ? ' disabled' : ''} /></div>${hintHtml}`;
  }

  function questionPromptHtml(q, quiz) {
    const p = q.prompt || {};
    const code = quiz.lang;
    const meta = TYPE_META[q.type] || { label: 'Quiz', icon: 'sparkles' };
    const kindChip = `<div class="core-quiz-kind"><span class="kind-chip">${icon(meta.icon, 15)} ${esc(meta.label)}</span>${q.type === 'meaning_mc' || q.type === 'word_mc' || q.type === 'gap_fill' ? '' : ''}</div>`;
    if (q.type === 'meaning_mc') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <div class="core-quiz-word" lang="${esc(ttsLang(code))}">${esc(p.word || '')}</div>
        ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
        ${p.audio_text || p.word ? `<div class="core-quiz-audio">${audioBtn(p.audio_text || p.word, code, 'Listen')}</div>` : ''}
        <p class="core-quiz-ask">What does this mean?</p>
      </div>`;
    }
    if (q.type === 'word_mc') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <p class="core-quiz-ask">Which word means this?</p>
        <div class="core-prompt-translation">${esc(p.translation || '')}</div>
        ${p.group ? `<span class="pill pill-muted core-quiz-group">${esc(groupLabel(p.group))}</span>` : ''}
      </div>`;
    }
    if (q.type === 'type_meaning') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <div class="core-quiz-word" lang="${esc(ttsLang(code))}">${esc(p.word || '')}</div>
        ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
        ${p.audio_text || p.word ? `<div class="core-quiz-audio">${audioBtn(p.audio_text || p.word, code, 'Listen')}</div>` : ''}
        <p class="core-quiz-ask">Type the meaning in English</p>
      </div>`;
    }
    if (q.type === 'type_target') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <p class="core-quiz-ask">Type the word in ${esc(langMeta(code).name)}</p>
        <div class="core-prompt-translation">${esc(p.translation || '')}</div>
        ${p.group ? `<span class="pill pill-muted core-quiz-group">${esc(groupLabel(p.group))}</span>` : ''}
      </div>`;
    }
    if (q.type === 'gap_fill') {
      return `${kindChip}<div class="core-quiz-prompt">
        <p class="core-quiz-ask">Fill in the missing word</p>
        <div class="core-gap-sentence" lang="${esc(ttsLang(code))}">${gapSentenceHtml(p.sentence || '')}</div>
        ${p.translation ? `<div class="core-gap-trans">${esc(p.translation)}</div>` : ''}
      </div>`;
    }
    if (q.type === 'sentence_build') {
      return `${kindChip}<div class="core-quiz-prompt core-build-prompt">
        <p class="core-quiz-ask">Build the sentence</p>
        ${builderHtml(quiz.builder, {
          allowRetry: false,
          langCode: code,
          promptText: p.translation || '',
          promptHint: `Tap the tiles in order${p.word_count ? ` · ${p.word_count} word${Number(p.word_count) === 1 ? '' : 's'}` : ''}`,
        })}
      </div>`;
    }
    return kindChip;
  }

  function quizTopHtml({ title, step, total, progress, eyebrow = 'Mix & Match', backLabel = 'Leave quiz' }) {
    return `<div class="core-quiz-top">
      <button type="button" class="icon-btn core-back-btn" data-core-back aria-label="${esc(backLabel)}" title="${esc(backLabel)}">${icon('arrowLeft', 20)}</button>
      <div class="core-quiz-heading">
        <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(state.quiz ? state.quiz.lang : state.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(langMeta(state.quiz ? state.quiz.lang : state.lang).name)}</span> <span>${esc(eyebrow)}</span></p>
        <h1 class="core-quiz-title">${esc(title)}</h1>
      </div>
    </div>
    ${step && total ? `<div class="core-quiz-progress" role="progressbar" aria-valuemin="1" aria-valuemax="${esc(total)}" aria-valuenow="${esc(step)}" aria-label="Quiz progress"><div class="core-quiz-progress-fill" style="width:${Math.round((Number(step) / Math.max(1, Number(total))) * 100)}%"></div></div>` : ''}`;
  }

  function summaryHtml() {
    const quiz = state.quiz;
    const s = quiz.summary;
    return `<section class="screen screen-core core-quiz-view">
      ${quizTopHtml({ title: 'Quiz complete', eyebrow: 'Mix & Match', backLabel: 'Back to Core' })}
      <div class="card core-quiz-card core-summary-card">
        ${summaryStatsHtml(s)}
        <p class="core-summary-note small muted">${icon('sparkles', 15)} Progress and minutes are saved on your desktop — your daily session and Progress screen will include this quiz.</p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-core-play-again>${icon('refresh', 18)} Play again</button>
          <button type="button" class="btn btn-secondary btn-lg" data-core-back>${icon('core', 18)} Back to Core</button>
          <a class="btn btn-secondary btn-lg" href="#/home">${icon('home', 18)} Home</a>
        </div>
      </div>
    </section>`;
  }

  function completeErrorHtml() {
    const quiz = state.quiz;
    const total = quiz.questions.length;
    const pct = total ? Math.round((quiz.correctCount / total) * 100) : 0;
    return `<section class="screen screen-core core-quiz-view">
      ${quizTopHtml({ title: 'Quiz results', eyebrow: 'Mix & Match', backLabel: 'Back to Core' })}
      <div class="card core-quiz-card core-summary-card">
        <div class="core-summary-score">
          <div class="core-score-big">${quiz.correctCount}<span class="core-score-total">/${total}</span></div>
          <div class="core-score-meta"><span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span></div>
        </div>
        <p class="core-inline-error" role="alert">${icon('x', 16)} <span>${esc(quiz.completeError || 'Could not save your quiz result.')}</span></p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-core-retry-complete>${icon('refresh', 18)} Retry saving result</button>
          <button type="button" class="btn btn-secondary btn-lg" data-core-back>${icon('core', 18)} Back to Core</button>
        </div>
      </div>
    </section>`;
  }

  function quizHtml() {
    const quiz = state.quiz;
    if (!quiz) return '';
    const lm = langMeta(quiz.lang);
    if (quiz.loading) {
      return `<section class="screen screen-core core-quiz-view">
        <div class="core-quiz-top">
          <button type="button" class="icon-btn core-back-btn" data-core-back aria-label="Back to Core" title="Back to Core">${icon('arrowLeft', 20)}</button>
          <div class="core-quiz-heading">
            <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(quiz.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Mix &amp; Match</span></p>
            <h1 class="core-quiz-title">Mix &amp; Match quiz</h1>
          </div>
        </div>
        <div class="card core-quiz-card core-loading-card">${spinner('Mixing your questions…')}</div>
      </section>`;
    }
    if (quiz.fatal) {
      return `<section class="screen screen-core core-quiz-view">
        <div class="core-quiz-top">
          <button type="button" class="icon-btn core-back-btn" data-core-back aria-label="Back to Core" title="Back to Core">${icon('arrowLeft', 20)}</button>
          <div class="core-quiz-heading">
            <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(quiz.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Mix &amp; Match</span></p>
            <h1 class="core-quiz-title">Mix &amp; Match quiz</h1>
          </div>
        </div>
        <div class="card core-quiz-card core-error-card error-card" role="alert">
          <div class="error-icon">${icon('x', 22)}</div>
          <div>
            <h2>Couldn’t start the quiz</h2>
            <p class="muted">${esc(quiz.error || 'Not enough core content yet for this language — pick another language.')}</p>
            <div class="core-error-actions">
              ${quiz.errorCode !== 'core_pool_too_small' ? `<button type="button" class="btn btn-secondary" data-quiz-retry>${icon('refresh', 17)} Try again</button>` : ''}
              <button type="button" class="btn btn-secondary" data-core-back>${icon('core', 17)} Back to Core</button>
            </div>
          </div>
        </div>
      </section>`;
    }
    if (quiz.completing) {
      return `<section class="screen screen-core core-quiz-view">
        <div class="core-quiz-top">
          <button type="button" class="icon-btn core-back-btn" data-core-back disabled aria-label="Saving result" title="Saving result">${icon('arrowLeft', 20)}</button>
          <div class="core-quiz-heading">
            <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(quiz.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Mix &amp; Match</span></p>
            <h1 class="core-quiz-title">Saving your result…</h1>
          </div>
        </div>
        <div class="card core-quiz-card core-loading-card">${spinner('Saving your result…')}</div>
      </section>`;
    }
    if (quiz.summary) return summaryHtml();
    if (quiz.completeError) return completeErrorHtml();
    const q = currentQuestion();
    const total = quiz.questions.length;
    if (!q) {
      return `<section class="screen screen-core core-quiz-view"><div class="card core-quiz-card error-card" role="alert"><p class="muted">No question to show.</p><button type="button" class="btn btn-secondary" data-core-back>Back to Core</button></div></section>`;
    }
    const isLast = quiz.idx >= total - 1;
    const nextLabel = isLast ? 'See results' : 'Next';
    const typed = isTypedCore(q);
    const checkDisabled = typed
      ? !String(quiz.answer || '').trim() || quiz.checked || quiz.checking
      : !quiz.selectedKey || quiz.checked || quiz.checking;
    const footer = `<div class="core-quiz-footer">
      ${
        q.type !== 'sentence_build'
          ? `<button type="button" class="btn btn-primary btn-lg core-check-btn" data-core-check ${checkDisabled ? 'disabled' : ''}>${quiz.checking ? 'Checking…' : `${icon('check', 18)} Check`}</button>`
          : ''
      }
      ${
        quiz.checked
          ? `<button type="button" class="btn btn-primary btn-lg core-next-btn" data-core-next>${esc(nextLabel)} ${icon(isLast ? 'check' : 'arrowRight', 18)}</button>`
          : ''
      }
    </div>`;
    const feedback =
      q.type !== 'sentence_build' && quiz.checked && quiz.result
        ? coreFeedbackHtml(quiz.result, q.type, quiz.lang, { allowRetry: false, overridden: typed && quiz.overridden })
        : '';
    const errBlock = quiz.checkError
      ? `<p class="core-inline-error" role="alert">${icon('x', 15)} <span>${esc(quiz.checkError)}</span></p>`
      : '';
    return `<section class="screen screen-core core-quiz-view">
      ${quizTopHtml({ title: `Question ${quiz.idx + 1} of ${total}`, step: quiz.idx + 1, total })}
      <div class="card core-quiz-card">
        ${questionPromptHtml(q, quiz)}
        ${q.type === 'sentence_build' ? '' : typed ? typedInputHtml(q, quiz) : optionsHtml(q, quiz)}
        ${feedback}
        ${errBlock}
        ${footer}
      </div>
    </section>`;
  }

  async function checkQuizChoice() {
    const quiz = state.quiz;
    const q = currentQuestion();
    if (!quiz || !q || q.type === 'sentence_build' || quiz.checked || quiz.checking) return;
    if (!quiz.selectedKey) return;
    const choiceText = q.options ? q.options[quiz.selectedKey] : null;
    if (choiceText == null) return;
    const qid = q.qid;
    quiz.checking = true;
    quiz.checkError = '';
    draw({ preserveScroll: true });
    try {
      const res = await api('/api/core/check', {
        method: 'POST',
        body: { lang: quiz.lang, type: q.type, ref_id: q.ref_id, choice_text: String(choiceText) },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checked = true;
      quiz.result = res;
      if (res && res.correct) quiz.correctCount += 1;
      if (q.type === 'meaning_mc' || q.type === 'word_mc') {
        quiz.wordResults.push({ kind: 'core_word', ref_id: q.ref_id, correct: !!(res && res.correct) });
      }
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checkError = (err && err.message) || 'Could not check that answer — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function checkQuizTyped() {
    const quiz = state.quiz;
    const q = currentQuestion();
    if (!quiz || !q || !isTypedCore(q) || quiz.checked || quiz.checking) return;
    const answer = String(quiz.answer || '').trim();
    if (!answer) {
      toast('Type your answer first', 'info');
      return;
    }
    const qid = q.qid;
    quiz.checking = true;
    quiz.checkError = '';
    draw({ preserveScroll: true });
    try {
      const res = await api('/api/core/check', {
        method: 'POST',
        body: { lang: quiz.lang, type: q.type, ref_id: q.ref_id, answer },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checked = true;
      quiz.typedSnapshot = answer;
      quiz.result = res;
      if (res && res.correct) quiz.correctCount += 1;
      quiz.wordResults.push({ kind: 'core_word', ref_id: q.ref_id, correct: !!(res && res.correct) });
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checkError = (err && err.message) || 'Could not check that answer — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function startQuiz(langCode) {
    state.view = 'quiz';
    state.exampleBuild = null;
    const quiz = {
      lang: langCode,
      loading: true,
      fatal: false,
      error: '',
      errorCode: '',
      questions: [],
      idx: 0,
      selectedKey: null,
      answer: '',
      overridden: false,
      typedSnapshot: null,
      checked: false,
      checking: false,
      result: null,
      checkError: '',
      builder: null,
      correctCount: 0,
      wordResults: [],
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
        `/api/core/quiz?lang=${encodeURIComponent(langCode)}&count=${encodeURIComponent(state.quizCount)}&mode=${encodeURIComponent(state.quizMode)}`
      );
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.loading = false;
      quiz.questions = Array.isArray(res.questions) ? res.questions : [];
      quiz.startedAt = Date.now();
      if (!quiz.questions.length) {
        quiz.fatal = true;
        quiz.error = 'No quiz questions are available yet for this language.';
        draw();
        return;
      }
      quiz.builder = quiz.questions[0].type === 'sentence_build' ? makeQuizBuilder(quiz.questions[0]) : null;
      draw();
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.loading = false;
      quiz.fatal = true;
      const code = (err && err.code) || '';
      quiz.errorCode = code;
      quiz.error =
        code === 'core_pool_too_small' || (err && err.status === 409)
          ? 'Not enough core content yet for this language — pick another language.'
          : (err && err.message) || 'Could not start the quiz — try again.';
      draw();
    }
  }

  function advanceQuestion() {
    const quiz = state.quiz;
    if (!quiz || !quiz.checked || quiz.checking || quiz.completing) return;
    if (quiz.idx < quiz.questions.length - 1) {
      quiz.idx += 1;
      quiz.selectedKey = null;
      quiz.answer = '';
      quiz.overridden = false;
      quiz.typedSnapshot = null;
      quiz.checked = false;
      quiz.checking = false;
      quiz.result = null;
      quiz.checkError = '';
      quiz.builder = quiz.questions[quiz.idx].type === 'sentence_build' ? makeQuizBuilder(quiz.questions[quiz.idx]) : null;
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
      const res = await api('/api/core/quiz/complete', {
        method: 'POST',
        body: { lang: quiz.lang, total, correct, seconds, results: quiz.wordResults },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.completing = false;
      quiz.summary = { ...(res || {}), total, correct, seconds };
      draw();
      window.scrollTo(0, 0);
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.completing = false;
      quiz.completeError = (err && err.message) || 'Could not save your quiz result.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function leaveQuizOrCore() {
    const quiz = state.quiz;
    if (!quiz) {
      ctx.navigate('#/home');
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
    const progressed =
      quiz.idx > 0 ||
      quiz.checked ||
      !!quiz.selectedKey ||
      !!(quiz.builder && quiz.builder.placed.length) ||
      String(quiz.answer || '').trim().length > 0 ||
      quiz.completing;
    if (!progressed) {
      state.quiz = null;
      state.view = 'browse';
      draw();
      window.scrollTo(0, 0);
      return;
    }
    const ok = await confirmDialog({
      title: 'Leave quiz?',
      message: 'Your progress in this quiz won’t be saved unless you finish it.',
      confirmLabel: 'Leave quiz',
      danger: true,
    });
    if (!ok || !ctx.isActive(token)) return;
    if (state.quiz !== quiz) return;
    state.quiz = null;
    state.view = 'browse';
    draw();
    window.scrollTo(0, 0);
  }

  return {
    quizHtml,
    startQuiz,
    checkChoice: checkQuizChoice,
    checkTyped: checkQuizTyped,
    advanceQuestion,
    finishQuiz,
    leaveQuizOrCore,
  };
}
