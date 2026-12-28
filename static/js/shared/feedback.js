// Shared exercise feedback panel + optional AI tutor feedback wiring.
import { api } from './api.js';
import { icon } from './icons.js';
import { esc, setButtonLoading, showOffline } from './ui.js';

export function feedbackHtml(result, { exerciseId, answer, choices } = {}) {
  if (!result) return '';
  const correct = !!result.correct;
  const near = !!result.near_miss;
  const accent = !!result.accent_hint;
  let tone = 'is-wrong';
  let title = 'Not quite';
  let iconName = 'x';
  if (correct) {
    tone = accent ? 'is-warn' : 'is-correct';
    title = accent ? 'Correct — mind the accent' : 'Correct!';
    iconName = accent ? 'sparkles' : 'check';
  } else if (near) {
    tone = 'is-warn';
    title = 'So close — check the spelling';
    iconName = 'edit';
  }
  let expected = esc(result.expected ?? '');
  if (Array.isArray(choices) && choices.length && result.expected != null) {
    const choice = choices.find((c) => c.key === result.expected);
    if (choice) expected = `${esc(choice.text)} <span class="muted small">(${esc(choice.key)})</span>`;
  }
  const bits = [];
  if (result.expected !== undefined && result.expected !== null && result.expected !== '') {
    bits.push(`<p class="fb-expected"><span class="fb-label">Answer</span> <strong>${expected}</strong></p>`);
  }
  if (correct && accent) {
    bits.push(`<p class="fb-note">You matched it — just remember the accent marks next time.</p>`);
  }
  if (!correct && near) {
    bits.push(`<p class="fb-note">You were very close. Compare letter by letter with the answer above.</p>`);
  }
  if (result.explanation) {
    bits.push(`<p class="fb-explain">${esc(result.explanation)}</p>`);
  }
  const isTextAnswer = typeof answer === 'string' && answer.trim().length > 0;
  const canAskTutor = !!exerciseId && isTextAnswer && !(Array.isArray(choices) && choices.length);
  return `<div class="feedback ${tone}" role="status">
    <div class="feedback-head"><span class="feedback-icon">${icon(iconName, 18)}</span><h3>${esc(title)}</h3></div>
    ${bits.join('')}
    ${
      canAskTutor
        ? `<div class="ai-feedback-zone" data-ai-zone data-exercise-id="${esc(exerciseId)}" data-answer="${esc(answer)}">
            <button type="button" class="btn btn-secondary btn-sm" data-ai-feedback>${icon('sparkles', 16)} Ask the tutor for feedback</button>
          </div>`
        : ''
    }
  </div>`;
}

export function bindAiFeedback(root) {
  root.querySelectorAll('[data-ai-feedback]').forEach((btn) => {
    if (btn.dataset.bound) return;
    btn.dataset.bound = '1';
    btn.addEventListener('click', async () => {
      const zone = btn.closest('[data-ai-zone]');
      if (!zone) return;
      const exerciseId = zone.getAttribute('data-exercise-id');
      const answer = zone.getAttribute('data-answer') || '';
      setButtonLoading(btn, true, 'Asking the tutor…');
      try {
        const res = await api(`/api/exercises/${encodeURIComponent(exerciseId)}/ai-feedback`, {
          method: 'POST',
          body: { answer },
        });
        zone.innerHTML = `<div class="ai-feedback">
          <div class="bubble-meta">${icon('sparkles', 15)} Tutor feedback <span class="engine-badge">${esc(res.engine || 'ai')}</span></div>
          <p>${esc(res.feedback || '')}</p>
        </div>`;
      } catch (err) {
        if (err && err.network) {
          setButtonLoading(btn, false);
          showOffline();
          return;
        }
        setButtonLoading(btn, false);
        const msg =
          err && err.status === 503 && err.payload && err.payload.message
            ? err.payload.message
            : 'The tutor engines are all napping right now. Your answer was still checked above — try again in a moment.';
        let note = zone.querySelector('.ai-error');
        if (!note) {
          note = document.createElement('p');
          note.className = 'ai-error small';
          zone.appendChild(note);
        }
        note.textContent = msg;
      }
    });
  });
}
