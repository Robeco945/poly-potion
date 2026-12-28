// HTML renderers for the per-lesson drill flow (card stays in ./drill.js).
import { icon } from '../../shared/icons.js';
import { langClass } from '../../shared/lang.js';
import { feedbackHtml } from '../../shared/feedback.js';
import { esc, literalLine, spinner } from '../../shared/ui.js';

const EX_LABEL = {
  multiple_choice: 'Multiple choice',
  fill_blank: 'Fill in the blank',
  write_short: 'Write a short answer',
};
const TYPE_META = {
  meaning_mc: { label: 'Meaning', icon: 'phrasebook' },
  word_mc: { label: 'Which word?', icon: 'core' },
  typed_recall: { label: 'Type it', icon: 'translate' },
  type_meaning: { label: 'Type meaning', icon: 'translate' },
  grammar_mc: { label: 'Grammar', icon: 'edit' },
};

function normalizeText(value) {
  return String(value == null ? '' : value).replace(/\s+/gu, ' ').trim().toLowerCase();
}

function sameAnswer(a, b) {
  return normalizeText(a) === normalizeText(b);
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

function friendlyDrillLine(pct) {
  if (pct >= 85) return 'Excellent recall — this lesson really sticks!';
  if (pct >= 60) return 'Nice work! A few more runs and it\u2019s yours forever.';
  if (pct >= 35) return 'Good start — another run will lock it in.';
  return 'Every run counts — take it again while it\u2019s fresh.';
}

function latinHintHtml(code) {
  if (code === 'ru') {
    return '<p class="muted small drill-translit-hint">No Cyrillic keyboard? Latin letters work too — e.g. ya ne znayu.</p>';
  }
  if (code === 'uk') {
    return '<p class="muted small drill-translit-hint">No Cyrillic keyboard? Latin letters work too — e.g. ya ne znaiu.</p>';
  }
  return '';
}

export function createDrillRenderer({ lesson, code, lm, state, currentQuestion }) {
  function topHtml({ title, backLabel = 'Back to lesson', backDisabled = false }) {
    return `<div class="core-quiz-top">
      <button type="button" class="icon-btn core-back-btn" data-drill-back aria-label="${esc(backLabel)}" title="${esc(backLabel)}"${backDisabled ? ' disabled' : ''}>${icon('arrowLeft', 20)}</button>
      <div class="core-quiz-heading">
        <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Lesson drill</span></p>
        <h1 class="core-quiz-title">${esc(title)}</h1>
      </div>
    </div>`;
  }

  function kindChipHtml(q) {
    const meta =
      q.type === 'exercise'
        ? { label: EX_LABEL[q.exercise_type] || 'Exercise', icon: 'edit' }
        : TYPE_META[q.type] || { label: 'Drill', icon: 'bolt' };
    return `<div class="exercise-head"><span class="kind-chip">${icon(meta.icon, 16)} ${esc(meta.label)}</span></div>`;
  }

  function nextBtnHtml() {
    const isLast = state.idx >= state.questions.length - 1;
    return `<div class="item-actions"><button type="button" class="btn btn-primary" data-drill-next>${isLast ? `See results ${icon('check', 18)}` : `Next ${icon('arrowRight', 18)}`}</button></div>`;
  }

  function checkBtnHtml({ needsSelection = false } = {}) {
    const disabled = (needsSelection && !state.selectedKey) || state.checking ? ' disabled' : '';
    return `<div class="item-actions"><button type="button" class="btn btn-primary" data-drill-check${disabled}>${state.checking ? 'Checking…' : `${icon('check', 18)} Check answer`}</button></div>`;
  }

  // Feedback for vocab/grammar questions: the shared exercise feedback panel
  // conventions (tones, near-miss, accent hints) plus the word/example block
  // with a Listen button, like the alphabet drill's feedback.
  function drillOverrideRowHtml(q) {
    if (!state.checked || !state.result) return '';
    if (q.type !== 'type_meaning' && q.type !== 'typed_recall') return '';
    if (state.overridden) {
      return '<div class="words-override-row drill-override-row"><span class="pill pill-success" data-count-correct-done>Counted as correct</span></div>';
    }
    if (state.result.correct) return '';
    return '<div class="words-override-row drill-override-row"><button type="button" class="btn btn-secondary btn-sm count-correct-btn" data-count-correct>Count as correct</button></div>';
  }

  function vocabFeedbackHtml(q) {
    const res = state.result;
    if (!res) return '';
    const overridable = q.type === 'typed_recall';
    const overridden = overridable && !!state.overridden;
    const ok = !!res.correct || overridden;
    const near = !!res.near_miss && !overridden;
    const accent = !!res.accent_hint && !overridden;
    let tone = 'is-wrong';
    let title = 'Not quite';
    let iconName = 'x';
    if (overridden) {
      tone = 'is-correct';
      title = 'Counted as correct';
      iconName = 'check';
    } else if (ok) {
      tone = accent ? 'is-warn' : 'is-correct';
      title = accent ? 'Correct — mind the accent' : 'Correct!';
      iconName = accent ? 'sparkles' : 'check';
    } else if (near) {
      tone = 'is-warn';
      title = 'So close — check the spelling';
      iconName = 'edit';
    }
    const expected = String(res.expected == null ? '' : res.expected);
    const bits = [];
    if (expected) bits.push(`<p class="fb-expected"><span class="fb-label">Answer</span> <strong>${esc(expected)}</strong></p>`);
    if (ok && res.translit) bits.push(`<p class="fb-note">Accepted Latin letters — the ${esc(lm.name)} answer is shown above.</p>`);
    if (ok && accent) bits.push(`<p class="fb-note">You matched it — just remember the accent marks next time.</p>`);
    if (!ok && near) bits.push(`<p class="fb-note">You were very close — compare letter by letter, and mind the accents/diacritics.</p>`);
    if (res.explanation) bits.push(`<p class="fb-explain">${esc(res.explanation)}</p>`);
    const target = String(res.target == null ? '' : res.target).trim();
    const detail = target
      ? `<div class="drill-fb-word">
          <div class="drill-fb-word-head">
            <span class="muted small">${q.type === 'grammar_mc' ? 'Example' : 'Word'}</span>
            ${audioBtn(res.audio_text || target, code, 'Listen')}
          </div>
          <div class="drill-fb-target" lang="${esc(lm.tts || '')}">${esc(target)}</div>
          ${res.romanization ? `<div class="roman-line">${esc(res.romanization)}</div>` : ''}
          ${res.translation && !sameAnswer(res.translation, expected) ? `<div class="drill-fb-trans">${esc(res.translation)}</div>` : ''}
          ${literalLine(res.literal)}
        </div>`
      : '';
    return `<div class="feedback ${tone}" role="status" aria-live="polite">
      <div class="feedback-head"><span class="feedback-icon">${icon(iconName, 18)}</span><h3>${esc(title)}</h3></div>
      ${bits.join('')}
      ${detail}
      ${overridable ? drillOverrideRowHtml(q) : ''}
    </div>`;
  }

  // meaning_mc / word_mc / grammar_mc: target prompt (or translation prompt)
  // + a–d choice buttons, exactly like the lesson Practice MC markup.
  function mcBodyHtml(q) {
    const p = q.prompt || {};
    const optionsAreTarget = q.type === 'word_mc' || (!p.target && !!p.translation);
    let promptHtml = '';
    if (p.target) {
      promptHtml = `<div class="core-quiz-prompt core-prompt-center">
        <div class="core-quiz-word" lang="${esc(lm.tts || '')}">${esc(p.target)}</div>
        ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
        <div class="core-quiz-audio">${audioBtn(p.audio_text || p.target, code, 'Listen')}</div>
        <p class="core-quiz-ask">What does this mean?</p>
      </div>`;
    } else {
      const ask = q.type === 'word_mc' ? 'Which word means this?' : `How do you say this in ${esc(lm.name)}?`;
      promptHtml = `<div class="core-quiz-prompt core-prompt-center">
        <p class="core-quiz-ask">${ask}</p>
        <div class="core-prompt-translation">${esc(p.translation || '')}</div>
      </div>`;
    }
    const entries = Object.entries(q.options || {});
    const res = state.result;
    const choices = `<div class="choice-list" role="group" aria-label="Answer choices">
      ${entries
        .map(([key, text]) => {
          const selected = state.selectedKey === key;
          const isCorrect = state.checked && res && sameAnswer(text, res.expected);
          const isWrongPick = state.checked && selected && res && !res.correct;
          const cls = `choice-btn${selected ? ' is-selected' : ''}${isCorrect ? ' is-correct' : ''}${isWrongPick ? ' is-wrong' : ''}`;
          return `<button type="button" class="${cls}" data-drill-option="${esc(key)}" aria-pressed="${selected}"${state.checked || state.checking ? ' disabled' : ''}>
            <span class="choice-key">${esc(String(key).toUpperCase())}</span><span class="choice-text"${optionsAreTarget ? ` lang="${esc(lm.tts || '')}"` : ''}>${esc(text)}</span>
          </button>`;
        })
        .join('')}
    </div>`;
    return `${promptHtml}${choices}${state.checked ? vocabFeedbackHtml(q) : checkBtnHtml({ needsSelection: true })}`;
  }

  function typedRecallBodyHtml(q) {
    const p = q.prompt || {};
    const head = `<div class="core-quiz-prompt core-prompt-center">
      <p class="core-quiz-ask">Type this in ${esc(lm.name)}</p>
      <div class="core-prompt-translation">${esc(p.translation || '')}</div>
    </div>`;
    if (!state.checked) {
      const latin = code === 'ru' || code === 'uk';
      const placeholder = latin ? `Type in ${lm.name} — Cyrillic or Latin…` : `Type your answer in ${lm.name}…`;
      return `${head}<div class="answer-row">
        <input class="input" type="text" data-drill-input data-drill-answer value="${esc(state.answer)}" placeholder="${esc(placeholder)}" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Your answer" />
        <button type="button" class="btn btn-primary" data-drill-check${state.checking ? ' disabled' : ''}>${state.checking ? 'Checking…' : `${icon('check', 18)} Check`}</button>
      </div>${latinHintHtml(code)}`;
    }
    return `${head}<p class="given-answer"><span class="fb-label">Your answer</span> <strong>${esc(state.answer || '—')}</strong></p>${vocabFeedbackHtml(q)}`;
  }

  function typeMeaningBodyHtml(q) {
    const p = q.prompt || {};
    const head = `<div class="core-quiz-prompt core-prompt-center">
      <div class="core-quiz-word" lang="${esc(lm.tts || '')}">${esc(p.target || '')}</div>
      ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
      <div class="core-quiz-audio">${audioBtn(p.audio_text || p.target, code, 'Listen')}</div>
      <p class="core-quiz-ask">Type the meaning in English</p>
    </div>`;
    if (!state.checked) {
      return `${head}<div class="answer-row">
        <input class="input" type="text" data-drill-input data-drill-answer value="${esc(state.answer)}" placeholder="Type the meaning in English…" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Type the meaning in English" />
        <button type="button" class="btn btn-primary" data-drill-check${state.checking ? ' disabled' : ''}>${state.checking ? 'Checking…' : `${icon('check', 18)} Check`}</button>
      </div>`;
    }
    return `${head}<p class="given-answer"><span class="fb-label">Your answer</span> <strong>${esc(state.answer || '—')}</strong></p>${typeMeaningFeedbackHtml(q)}`;
  }

  function typeMeaningFeedbackHtml(q) {
    const res = state.result;
    if (!res) return '';
    const overridden = !!state.overridden;
    const ok = !!res.correct || overridden;
    const near = !!res.near_miss && !overridden;
    const accent = !!res.accent_hint && !overridden;
    let tone = 'is-wrong';
    let title = 'Not quite';
    let iconName = 'x';
    if (overridden) {
      tone = 'is-correct';
      title = 'Counted as correct';
      iconName = 'check';
    } else if (ok) {
      tone = accent ? 'is-warn' : 'is-correct';
      title = accent ? 'Correct — mind the accent' : 'Correct!';
      iconName = accent ? 'sparkles' : 'check';
    } else if (near) {
      tone = 'is-warn';
      title = 'So close — check the spelling';
      iconName = 'edit';
    }
    const expected = String(res.expected == null ? '' : res.expected);
    const bits = [];
    if (expected) bits.push(`<p class="fb-expected"><span class="fb-label">Answer</span> <strong>${esc(expected)}</strong></p>`);
    const fullTrans = String(res.expected_full || res.translation || '');
    if (fullTrans && !sameAnswer(fullTrans, expected)) {
      bits.push(`<p class="fb-note drill-full-gloss">Full translation: <strong>${esc(fullTrans)}</strong></p>`);
    }
    if (ok && res.translit) bits.push(`<p class="fb-note">Accepted Latin letters — the ${esc(lm.name)} answer is shown above.</p>`);
    if (ok && accent) bits.push(`<p class="fb-note">You matched it — just remember the accent marks next time.</p>`);
    if (!ok && near) bits.push(`<p class="fb-note">You were very close — compare letter by letter, and mind the accents/diacritics.</p>`);
    if (res.explanation && !sameAnswer(res.explanation, fullTrans) && !sameAnswer(res.explanation, expected)) {
      bits.push(`<p class="fb-explain">${esc(res.explanation)}</p>`);
    }
    const target = String(res.target || (q.prompt && q.prompt.target) || '').trim();
    const detail = target
      ? `<div class="drill-fb-word">
          <div class="drill-fb-word-head">
            <span class="muted small">Word</span>
            ${audioBtn(res.audio_text || target, code, 'Listen')}
          </div>
          <div class="drill-fb-target" lang="${esc(lm.tts || '')}">${esc(target)}</div>
          ${res.romanization ? `<div class="roman-line">${esc(res.romanization)}</div>` : ''}
          ${literalLine(res.literal)}
        </div>`
      : '';
    return `<div class="feedback ${tone}" role="status" aria-live="polite">
      <div class="feedback-head"><span class="feedback-icon">${icon(iconName, 18)}</span><h3>${esc(title)}</h3></div>
      ${bits.join('')}
      ${detail}
      ${drillOverrideRowHtml(q)}
    </div>`;
  }

  // Exercise questions reuse the Practice markup one for one; the check
  // response's `expected` is the choice KEY for MC, so the shared feedbackHtml
  // resolves the human-readable text via the question's choices.
  function exerciseBodyHtml(q) {
    const p = q.payload || {};
    const res = state.result;
    const answerText = q.exercise_type === 'multiple_choice' ? state.selectedKey : state.answer;
    const feedback = state.checked
      ? feedbackHtml(res, {
          exerciseId: q.ref_id,
          answer: answerText,
          choices: q.exercise_type === 'multiple_choice' ? p.choices || [] : undefined,
        })
      : '';
    const prompt = `<h2 class="item-prompt">${esc(q.prompt || '')}</h2>`;
    if (q.exercise_type === 'multiple_choice') {
      const body = `<div class="choice-list" role="group" aria-label="Answer choices">
        ${(p.choices || [])
          .map((c) => {
            const selected = state.selectedKey === c.key;
            const isCorrect = state.checked && res && res.expected === c.key;
            const isWrongPick = state.checked && selected && res && !res.correct;
            return `<button type="button" class="choice-btn${selected ? ' is-selected' : ''}${isCorrect ? ' is-correct' : ''}${isWrongPick ? ' is-wrong' : ''}" data-drill-choice="${esc(c.key)}" aria-pressed="${selected}"${state.checked || state.checking ? ' disabled' : ''}>
              <span class="choice-key">${esc(c.key)}</span><span class="choice-text">${esc(c.text)}</span>
            </button>`;
          })
          .join('')}
      </div>`;
      return `${prompt}${body}${state.checked ? feedback : checkBtnHtml({ needsSelection: true })}`;
    }
    if (q.exercise_type === 'fill_blank') {
      const sentence = esc(p.sentence || '').replace(/___/g, '<span class="blank-slot">___</span>');
      const head = `<p class="sentence">${sentence}</p>
        ${p.translation ? `<p class="muted small">${esc(p.translation)}</p>` : ''}
        ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}`;
      if (!state.checked) {
        return `${prompt}${head}<div class="answer-row">
          <input class="input" type="text" data-drill-input value="${esc(state.answer)}" placeholder="Type the missing word…" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Your answer" />
          <button type="button" class="btn btn-primary" data-drill-check${state.checking ? ' disabled' : ''}>${state.checking ? 'Checking…' : `${icon('check', 18)} Check`}</button>
        </div>`;
      }
      return `${prompt}${head}<p class="given-answer"><span class="fb-label">Your answer</span> <strong>${esc(state.answer || '—')}</strong></p>${feedback}`;
    }
    const head = `${p.context ? `<p class="write-context">${esc(p.context)}</p>` : ''}
      ${p.translation ? `<p class="write-meaning"><span class="muted small">Meaning:</span> <strong>${esc(p.translation)}</strong></p>` : ''}
      ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}`;
    if (!state.checked) {
      return `${prompt}${head}<textarea class="input textarea" rows="2" data-drill-input placeholder="Write your answer in ${esc(lm.name)}…" autocomplete="off" autocapitalize="sentences" spellcheck="false" aria-label="Your answer">${esc(state.answer)}</textarea>
        ${checkBtnHtml()}`;
    }
    return `${prompt}${head}<p class="given-answer"><span class="fb-label">Your answer</span> <strong>${esc(state.answer || '—')}</strong></p>${feedback}`;
  }

  function questionBodyHtml(q) {
    if (q.type === 'exercise') return exerciseBodyHtml(q);
    if (q.type === 'typed_recall') return typedRecallBodyHtml(q);
    if (q.type === 'type_meaning') return typeMeaningBodyHtml(q);
    return mcBodyHtml(q);
  }

  function viewShell(inner) {
    return `<section class="screen screen-lesson-detail drill-view" data-askable data-ask-lang="${esc(code)}" data-ask-source="${esc(('Lesson drill: ' + lesson.title).slice(0, 120))}">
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
      ${topHtml({ title: 'Drill complete' })}
      <div class="card core-quiz-card core-summary-card drill-summary-card">
        <div class="core-summary-score">
          <div class="core-score-big">${correct}<span class="core-score-total">/${total}</span></div>
          <div class="core-score-meta">
            <span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span>
            ${s.is_new_best ? `<span class="pill pill-success">${icon('trophy', 13)} New best!</span>` : ''}
            <span class="small muted">${esc(friendlyDrillLine(pct))}</span>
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
        <p class="core-summary-note small muted">${icon('sparkles', 15)} Every run counts — XP, minutes and your best score for this lesson are saved.</p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-drill-again>${icon('refresh', 18)} Take again</button>
          <button type="button" class="btn btn-secondary btn-lg" data-drill-back>${icon('lessons', 18)} Back to lesson</button>
        </div>
      </div>`);
  }

  function completeErrorHtml() {
    const total = state.questions.length;
    const pct = total ? Math.round((state.correctCount / total) * 100) : 0;
    return viewShell(`
      ${topHtml({ title: 'Drill results' })}
      <div class="card core-quiz-card core-summary-card">
        <div class="core-summary-score">
          <div class="core-score-big">${state.correctCount}<span class="core-score-total">/${total}</span></div>
          <div class="core-score-meta"><span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span></div>
        </div>
        <p class="core-inline-error" role="alert">${icon('x', 16)} <span>${esc(state.completeError || 'Could not save your drill result.')}</span></p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-drill-retry-complete>${icon('refresh', 18)} Retry saving result</button>
          <button type="button" class="btn btn-secondary btn-lg" data-drill-back>${icon('lessons', 18)} Back to lesson</button>
        </div>
      </div>`);
  }

  function loadingHtml() {
    return viewShell(`
      ${topHtml({ title: lesson.title })}
      <div class="card core-quiz-card core-loading-card">${spinner('Mixing your drill questions…')}</div>`);
  }

  function completingHtml() {
    return viewShell(`
      ${topHtml({ title: 'Saving your result…', backLabel: 'Saving result', backDisabled: true })}
      <div class="card core-quiz-card core-loading-card">${spinner('Saving your result…')}</div>`);
  }

  function fatalHtml() {
    const pool = state.errorCode === 'drill_pool_empty';
    return viewShell(`
      ${topHtml({ title: lesson.title })}
      <div class="card core-quiz-card core-error-card error-card" role="alert">
        <div class="error-icon">${icon('x', 22)}</div>
        <div>
          <h2>Couldn\u2019t start the drill</h2>
          <p class="muted">${esc(state.error || 'Not enough content to drill yet.')}</p>
          <div class="core-error-actions">
            ${pool ? '' : `<button type="button" class="btn btn-secondary" data-drill-retry>${icon('refresh', 17)} Try again</button>`}
            <button type="button" class="btn btn-secondary" data-drill-back>${icon('lessons', 17)} Back to lesson</button>
          </div>
        </div>
      </div>`);
  }

  function drillHtml() {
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
          <button type="button" class="btn btn-secondary" data-drill-back>Back to lesson</button>
        </div>`);
    }
    return questionHtml();
  }

  return { drillHtml };
}
