// Lesson practice exercises (multiple choice, fill-in, short writing, speak)
// mounted inside the lesson detail view.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import { bindAiFeedback, feedbackHtml } from '../../shared/feedback.js';
import { speakPracticeHtml, wireSpeakPractice } from '../../shared/speak.js';
import { esc, literalLine, setButtonLoading, showOffline, toast } from '../../shared/ui.js';

const EX_LABEL = {
  multiple_choice: 'Multiple choice',
  fill_blank: 'Fill in the blank',
  write_short: 'Write a short answer',
  speak: 'Speak aloud',
};

export function initPractice({ outlet, lesson, code, token }) {
  const lm = langMeta(code);
  const exercises = lesson.exercises || [];
  const practiceEl = outlet.querySelector('#practice-inner');
  const state = {
    cur: 0,
    exStates: exercises.map(() => ({
      selected: null,
      answer: '',
      result: null,
      checked: false,
      selfRating: null,
      heard: null,
    })),
  };

  function exerciseHeadingHtml(ex) {
    return `<div class="exercise-head">
      <span class="kind-chip">${icon('edit', 16)} ${esc(EX_LABEL[ex.type] || 'Exercise')}</span>
      <span class="small muted">${state.cur + 1} / ${exercises.length}</span>
    </div>`;
  }

  function exerciseCardHtml() {
    const ex = exercises[state.cur];
    const st = state.exStates[state.cur];
    const p = ex.payload || {};
    let body = '';
    if (ex.type === 'multiple_choice') {
      body = `<div class="choice-list" role="group" aria-label="Answer choices">
        ${(p.choices || [])
          .map((c) => {
            const selected = st.selected === c.key;
            const isCorrect = st.checked && st.result && st.result.expected === c.key;
            const isWrongPick = st.checked && selected && st.result && !st.result.correct;
            return `<button type="button" class="choice-btn${selected ? ' is-selected' : ''}${isCorrect ? ' is-correct' : ''}${isWrongPick ? ' is-wrong' : ''}" data-choice="${esc(c.key)}" aria-pressed="${selected}" ${st.checked ? 'disabled' : ''}>
              <span class="choice-key">${esc(c.key)}</span><span class="choice-text">${esc(c.text)}</span>
            </button>`;
          })
          .join('')}
      </div>`;
      if (!st.checked) {
        body += `<div class="item-actions"><button type="button" class="btn btn-primary" data-ex-check ${st.selected ? '' : 'disabled'}>${icon('check', 18)} Check answer</button></div>`;
      } else {
        body += feedbackHtml(st.result, { exerciseId: ex.id, answer: st.selected, choices: p.choices });
      }
    } else if (ex.type === 'fill_blank') {
      const sentence = esc(p.sentence || '').replace(/___/g, '<span class="blank-slot">___</span>');
      body = `<p class="sentence">${sentence}</p>
        ${p.translation ? `<p class="muted small">${esc(p.translation)}</p>` : ''}
        ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}`;
      if (!st.checked) {
        body += `<div class="answer-row">
          <input class="input" type="text" data-ex-input value="${esc(st.answer)}" placeholder="Type the missing word…" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Your answer" />
          <button type="button" class="btn btn-primary" data-ex-check>${icon('check', 18)} Check</button>
        </div>`;
      } else {
        body += `<p class="given-answer"><span class="fb-label">Your answer</span> <strong>${esc(st.answer || '—')}</strong></p>
          ${feedbackHtml(st.result, { exerciseId: ex.id, answer: st.answer })}`;
      }
    } else if (ex.type === 'write_short') {
      body = `${p.context ? `<p class="write-context">${esc(p.context)}</p>` : ''}
        ${p.translation ? `<p class="write-meaning"><span class="muted small">Meaning:</span> <strong>${esc(p.translation)}</strong></p>` : ''}
        ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}`;
      if (!st.checked) {
        body += `<textarea class="input textarea" rows="2" data-ex-input placeholder="Write your answer in ${esc(lm.name)}…" autocomplete="off" autocapitalize="sentences" spellcheck="false" aria-label="Your answer">${esc(st.answer)}</textarea>
          <div class="item-actions"><button type="button" class="btn btn-primary" data-ex-check>${icon('check', 18)} Check answer</button></div>`;
      } else {
        body += `<p class="given-answer"><span class="fb-label">Your answer</span> <strong>${esc(st.answer || '—')}</strong></p>
          ${feedbackHtml(st.result, { exerciseId: ex.id, answer: st.answer })}`;
      }
    } else if (ex.type === 'speak') {
      body = `<div class="speak-target" lang="${esc(lm.tts || '')}">${esc(p.target || '')}</div>
        ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
        <p class="translation-big">${esc(p.translation || '')}</p>
        ${literalLine(p.literal)}
        ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}`;
      if (!st.checked) {
        body += speakPracticeHtml({ langCode: code, audioText: p.audio_text || p.target || '' });
      } else if (st.result) {
        body += `<p class="given-answer"><span class="fb-label">I heard</span> <strong>${esc(st.heard || '—')}</strong></p>
          ${feedbackHtml(st.result, { exerciseId: ex.id, answer: st.heard || '' })}`;
      } else if (st.selfRating) {
        const labels = { 1: 'Again — need practice', 2: 'Good', 3: 'Easy — got it!' };
        body += `<div class="feedback is-correct" role="status">
          <div class="feedback-head"><span class="feedback-icon">${icon('check', 18)}</span><h3>Nice work!</h3></div>
          <p class="fb-explain">Self-rated: ${esc(labels[st.selfRating] || st.selfRating)}. Say it once more tomorrow to make it stick.</p>
        </div>`;
      }
    }
    return `<article class="exercise-card-inner">
      ${exerciseHeadingHtml(ex)}
      <h2 class="item-prompt">${esc(ex.prompt || '')}</h2>
      ${body}
    </article>`;
  }

  function practiceInnerHtml() {
    const total = exercises.length;
    const cur = state.cur;
    const dots = exercises
      .map((ex, i) => {
        const st = state.exStates[i];
        return `<button type="button" class="practice-dot${i === cur ? ' is-current' : ''}${st.checked ? ' is-done' : ''}" data-dot="${i}" aria-label="Exercise ${i + 1}${st.checked ? ' (done)' : ''}" title="Exercise ${i + 1}: ${esc(EX_LABEL[ex.type] || '')}">${st.checked ? icon('check', 13) : i + 1}</button>`;
      })
      .join('');
    return `<div class="section-head">
        <h2 class="section-heading">${icon('edit', 20)} Practice</h2>
        <span class="small muted">Exercise ${cur + 1} of ${total}</span>
      </div>
      <div class="practice-dots" aria-label="Exercises">${dots}</div>
      <div class="card exercise-card ${langClass(code)}">${exerciseCardHtml()}</div>
      <div class="exercise-nav">
        <button type="button" class="btn btn-secondary" data-ex-prev ${cur === 0 ? 'disabled' : ''}>${icon('arrowLeft', 18)} Previous</button>
        <button type="button" class="btn btn-secondary" data-ex-next ${cur === total - 1 ? 'disabled' : ''}>Next ${icon('arrowRight', 18)}</button>
      </div>`;
  }

  async function checkExercise(btn) {
    const ex = exercises[state.cur];
    const st = state.exStates[state.cur];
    const p = ex.payload || {};
    let answer;
    if (ex.type === 'multiple_choice') {
      if (!st.selected) {
        toast('Pick an answer first', 'info');
        return;
      }
      answer = st.selected;
    } else {
      answer = (st.answer || '').trim();
      if (!answer) {
        toast('Type your answer first', 'info');
        return;
      }
    }
    const checkBtn = btn || practiceEl.querySelector('[data-ex-check]');
    if (checkBtn) setButtonLoading(checkBtn, true, 'Checking…');
    try {
      const res = await api(`/api/exercises/${encodeURIComponent(ex.id)}/check`, {
        method: 'POST',
        body: { answer },
      });
      if (!ctx.isActive(token)) return;
      st.answer = answer;
      st.result = res;
      st.checked = true;
      drawPractice();
    } catch (err) {
      if (checkBtn && checkBtn.isConnected) setButtonLoading(checkBtn, false);
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not check that answer', 'error');
    }
  }

  function bindPractice() {
    const ex = exercises[state.cur];
    const st = state.exStates[state.cur];
    if (!ex) return;
    practiceEl.querySelectorAll('.practice-dot').forEach((d) =>
      d.addEventListener('click', () => {
        state.cur = Number(d.getAttribute('data-dot'));
        drawPractice();
      })
    );
    const prev = practiceEl.querySelector('[data-ex-prev]');
    if (prev)
      prev.addEventListener('click', () => {
        if (state.cur > 0) {
          state.cur -= 1;
          drawPractice();
        }
      });
    const next = practiceEl.querySelector('[data-ex-next]');
    if (next)
      next.addEventListener('click', () => {
        if (state.cur < exercises.length - 1) {
          state.cur += 1;
          drawPractice();
        }
      });

    practiceEl.querySelectorAll('.choice-btn').forEach((c) =>
      c.addEventListener('click', () => {
        if (st.checked) return;
        st.selected = c.getAttribute('data-choice');
        practiceEl.querySelectorAll('.choice-btn').forEach((other) => {
          const on = other === c;
          other.classList.toggle('is-selected', on);
          other.setAttribute('aria-pressed', String(on));
        });
        const checkBtn = practiceEl.querySelector('[data-ex-check]');
        if (checkBtn) checkBtn.disabled = false;
      })
    );

    const input = practiceEl.querySelector('[data-ex-input]');
    if (input) {
      input.addEventListener('input', () => {
        st.answer = input.value;
      });
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && (input.tagName !== 'TEXTAREA' || e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          checkExercise();
        }
      });
    }

    const checkBtn = practiceEl.querySelector('[data-ex-check]');
    if (checkBtn) checkBtn.addEventListener('click', () => checkExercise(checkBtn));

    bindAiFeedback(practiceEl);

    if (ex.type === 'speak' && !st.checked) {
      const p = ex.payload || {};
      wireSpeakPractice(practiceEl, {
        langCode: code,
        target: p.target || '',
        onAnswer: async (payload) => {
          if (payload.score !== undefined && payload.score !== null) {
            try {
              const res = await api(`/api/exercises/${encodeURIComponent(ex.id)}/check`, {
                method: 'POST',
                body: { answer: payload.transcript || '' },
              });
              if (!ctx.isActive(token)) return;
              st.result = res;
              st.heard = payload.transcript || '';
              st.checked = true;
              drawPractice();
            } catch (err) {
              if (err && err.network) showOffline();
              else toast((err && err.message) || 'Could not check that answer', 'error');
              throw err;
            }
          } else {
            st.selfRating = payload.self_rating;
            st.checked = true;
            drawPractice();
          }
        },
      });
    }
  }

  function drawPractice() {
    if (!practiceEl) return;
    practiceEl.innerHTML = practiceInnerHtml();
    bindPractice();
  }

  return { drawPractice };
}
