// Alphabet feature entry (#/ru|uk/alphabet): 33-letter grid, letter detail,
// notes and drill setup, mounting the quiz controller from ./quiz.js.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta } from '../../shared/lang.js';
import { countChipsHtml, getQuizCount, setQuizCount, updateCountChipsDom } from '../../shared/quizprefs.js';
import { esc, showOffline, spinner } from '../../shared/ui.js';
import {
  QUIZ_MODES,
  countsLine,
  letterCardHtml,
  letterDetailHtml,
  notesHtml,
} from './helpers.js';
import { createAlphabetQuiz } from './quiz.js';

export async function renderAlphabet({ outlet, route, token }) {
  const initialLang = route.lang === 'uk' || route.id === 'uk' ? 'uk' : 'ru';
  const state = {
    lang: initialLang,
    data: null,
    loading: true,
    error: null,
    selectedId: null,
    showNotes: false,
    view: 'browse',
    quizMode: 'mixed',
    quizCount: getQuizCount('alphabet'),
    quiz: null,
  };

  let controller = null;

  outlet.innerHTML = `<section class="screen screen-alphabet"><div class="loading-page small-page">${spinner('Opening the alphabet…')}</div></section>`;

  function currentQuestion() {
    const quiz = state.quiz;
    if (!quiz || !quiz.questions || !quiz.questions.length) return null;
    return quiz.questions[quiz.idx] || null;
  }

  function headerHtml({ letters, hasLetters }) {
    const data = state.data;
    const title = (data && data.title) || 'Cyrillic alphabet';
    const note = (data && data.note) || '';
    return `<a class="back-link" href="#/${esc(state.lang)}/lessons">${icon('arrowLeft', 18)} All lessons</a>
      <div class="screen-head alphabet-head">
        <div class="alphabet-head-text">
          <p class="eyebrow">Cyrillic \u00b7 reading &amp; listening</p>
          <h1 class="screen-title">${esc(title)}</h1>
          ${note ? `<p class="alphabet-note">${esc(note)}</p>` : ''}
        </div>
        <div class="alphabet-head-actions">
          <div class="alphabet-mode-row" role="group" aria-label="Drill mode">
            ${QUIZ_MODES.map((m) => {
              const on = state.quizMode === m.id;
              return `<button type="button" class="chip chip-btn alphabet-mode-chip${on ? ' is-active' : ''}" data-alphabet-mode="${m.id}" aria-pressed="${on}" ${hasLetters ? '' : 'disabled'}>${esc(m.label)}</button>`;
            }).join('')}
          </div>
          ${countChipsHtml('alphabet', state.quizCount, { disabled: !hasLetters })}
          <button type="button" class="btn btn-primary btn-lg alphabet-drill-cta" data-alphabet-quiz-start ${hasLetters ? '' : 'disabled'}>
            ${icon('sparkles', 18)} <span>Drill the alphabet</span>
          </button>
        </div>
      </div>`;
  }

  function browseHtml() {
    const data = state.data;
    const code = state.lang;
    const letters = data && data.available !== false && Array.isArray(data.letters) ? data.letters : [];
    const hasLetters = !state.loading && !state.error && !!data && data.available !== false && letters.length > 0;
    const header = headerHtml({ letters, hasLetters });
    const toolbar = `<div class="alphabet-toolbar">
      ${hasLetters ? `<span class="small muted alphabet-counts">${esc(countsLine(data, letters))}</span>` : ''}
    </div>`;

    if (state.loading) {
      return `<section class="screen screen-alphabet">
        ${header}
        ${toolbar}
        <div class="card core-loading-card alphabet-loading-card">${spinner('Loading the alphabet\u2026')}</div>
      </section>`;
    }
    if (state.error) {
      const msg = (state.error && state.error.message) || 'Could not load the alphabet.';
      return `<section class="screen screen-alphabet">
        ${header}
        ${toolbar}
        <div class="card error-card alphabet-error-card" role="alert">
          <div class="error-icon">${icon('x', 22)}</div>
          <div>
            <h2>Couldn\u2019t load the alphabet</h2>
            <p class="muted">${esc(msg)}</p>
            <div class="core-error-actions">
              <button type="button" class="btn btn-secondary" data-alphabet-retry>${icon('refresh', 17)} Try again</button>
              <a class="btn btn-secondary" href="#/${esc(state.lang)}/lessons">${icon('alphabet', 17)} Lessons</a>
            </div>
          </div>
        </div>
      </section>`;
    }
    if (!data || data.available === false || !letters.length) {
      return `<section class="screen screen-alphabet">
        ${header}
        ${toolbar}
        <div class="card empty-state">
          <div class="empty-icon">${icon('alphabet', 26)}</div>
          <h2>Alphabet isn\u2019t ready yet</h2>
          <p class="muted">Cyrillic letters for this language haven\u2019t been added yet — try Русский or Українська.</p>
          <a class="btn btn-secondary" href="#/${esc(state.lang)}/lessons">${icon('arrowLeft', 17)} Back to lessons</a>
        </div>
      </section>`;
    }
    const selected = letters.find((l) => l.id === state.selectedId) || letters[0];
    if (!state.selectedId && selected) state.selectedId = selected.id;
    return `<section class="screen screen-alphabet">
      ${header}
      ${toolbar}
      ${notesHtml(data.special_notes, state.showNotes)}
      <div class="alphabet-layout">
        <div class="card alphabet-grid-card alphabet-grid-col">
          <div class="alphabet-grid-head">
            <h2 class="alphabet-grid-title">${esc(letters.length)} letters</h2>
            <span class="small muted">Tap a letter for sounds &amp; examples</span>
          </div>
          <div class="alphabet-grid" role="group" aria-label="${esc(langMeta(code).native || langMeta(code).name || code)} letters">
            ${letters.map((l) => letterCardHtml(l, selected && l.id === selected.id, code)).join('')}
          </div>
        </div>
        ${letterDetailHtml(selected, code)}
      </div>
    </section>`;
  }

  function draw({ preserveScroll = false } = {}) {
    const y = preserveScroll ? window.scrollY : 0;
    outlet.innerHTML = state.view === 'quiz' ? controller.quizHtml() : browseHtml();
    bindScreen();
    try {
      window.dispatchEvent(new Event('poly-quickask-refresh'));
    } catch {
      /* ignore */
    }
    if (preserveScroll) window.scrollTo(0, y);
  }

  async function fetchAlphabet(code) {
    const langCode = code === 'uk' ? 'uk' : 'ru';
    state.lang = langCode;
    state.loading = true;
    state.error = null;
    state.data = null;
    state.selectedId = null;
    state.view = 'browse';
    state.quiz = null;
    draw();
    try {
      const data = await api(`/api/alphabet?lang=${encodeURIComponent(langCode)}`);
      if (!ctx.isActive(token)) return;
      state.data = data;
      state.loading = false;
      state.error = null;
      const letters = data && data.available !== false && Array.isArray(data.letters) ? data.letters : [];
      state.selectedId = letters[0] ? letters[0].id : null;
      state.view = 'browse';
      state.quiz = null;
      draw();
    } catch (err) {
      if (!ctx.isActive(token)) return;
      state.loading = false;
      state.error = err || { message: 'Could not load the alphabet.' };
      if (err && err.network) showOffline();
      draw();
    }
  }

  function bindScreen() {
    const root = outlet.querySelector('.screen-alphabet');
    if (!root) return;
    root.addEventListener('click', (e) => {
      const t = e.target;
      if (!t || !t.closest) return;
      const notesBtn = t.closest('[data-alphabet-notes-toggle]');
      if (notesBtn) {
        const panel = document.getElementById('alphabet-notes-panel');
        if (!panel) return;
        const open = notesBtn.getAttribute('aria-expanded') !== 'true';
        state.showNotes = open;
        notesBtn.setAttribute('aria-expanded', String(open));
        notesBtn.classList.toggle('is-open', open);
        panel.hidden = !open;
        return;
      }
      const countBtn = t.closest('[data-alphabet-count]');
      if (countBtn) {
        if (countBtn.disabled || state.loading || state.view === 'quiz') return;
        state.quizCount = setQuizCount('alphabet', Number(countBtn.getAttribute('data-alphabet-count')));
        const row = countBtn.closest('.alphabet-count-row') || root;
        updateCountChipsDom(row, 'alphabet', state.quizCount);
        return;
      }
      const modeBtn = t.closest('[data-alphabet-mode]');
      if (modeBtn) {
        if (state.loading || state.view === 'quiz') return;
        const mode = modeBtn.getAttribute('data-alphabet-mode');
        if (mode && mode !== state.quizMode && QUIZ_MODES.some((m) => m.id === mode)) {
          state.quizMode = mode;
          draw({ preserveScroll: true });
        }
        return;
      }
      const letterBtn = t.closest('[data-alphabet-letter]');
      if (letterBtn) {
        if (state.loading || state.view === 'quiz') return;
        const id = letterBtn.getAttribute('data-alphabet-letter');
        if (!id || id === state.selectedId) return;
        state.selectedId = id;
        draw({ preserveScroll: true });
        if (window.matchMedia && window.matchMedia('(max-width: 1023px)').matches) {
          const detail = outlet.querySelector('#alphabet-detail');
          if (detail) {
            const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            try {
              detail.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
            } catch {
              detail.scrollIntoView();
            }
          }
        }
        return;
      }
      if (t.closest('[data-alphabet-retry]')) {
        fetchAlphabet(state.lang);
        return;
      }
      if (t.closest('[data-alphabet-quiz-start]')) {
        if (!state.loading && state.data && state.data.available !== false && (state.data.letters || []).length) {
          controller.startQuiz(state.lang, state.quizMode);
        }
        return;
      }
      if (t.closest('[data-alphabet-back]')) {
        controller.leaveQuizOrAlphabet();
        return;
      }
      const optBtn = t.closest('[data-alphabet-option]');
      if (optBtn) {
        const quiz = state.quiz;
        if (!quiz || quiz.checked || quiz.checking) return;
        quiz.selectedKey = optBtn.getAttribute('data-alphabet-option');
        draw({ preserveScroll: true });
        return;
      }
      if (t.closest('[data-alphabet-check]')) {
        controller.checkChoice();
        return;
      }
      if (t.closest('[data-alphabet-next]')) {
        controller.advanceQuestion();
        return;
      }
      if (t.closest('[data-alphabet-quiz-retry]')) {
        if (state.quiz) controller.startQuiz(state.quiz.lang, state.quiz.mode);
        return;
      }
      if (t.closest('[data-alphabet-retry-complete]')) {
        controller.finishQuiz();
        return;
      }
      if (t.closest('[data-alphabet-play-again]')) {
        const quiz = state.quiz;
        const lang = quiz ? quiz.lang : state.lang;
        const mode = quiz ? quiz.mode : state.quizMode;
        controller.startQuiz(lang, mode);
      }
    });
  }

  controller = createAlphabetQuiz({ state, token, draw, currentQuestion });

  await fetchAlphabet(initialLang);
}
