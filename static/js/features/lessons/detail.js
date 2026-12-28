// Lesson detail view (#/<lang>/lessons/<id>): lesson content, vocabulary,
// grammar, practice, production and drill cards.
import { api, qs } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass, situationLabel } from '../../shared/lang.js';
import { drillCardHtml, lessonHasDrill, runLessonDrill, updateDrillModeChipsDom } from './drill.js';
import { lessonHasProduction, productionCardHtml, runProductionDrill } from './production.js';
import { setDrillMode, setQuizCount, updateCountChipsDom } from '../../shared/quizprefs.js';
import {
  esc,
  literalLine,
  setButtonLoading,
  showLoadError,
  showOffline,
  spinner,
  toast,
} from '../../shared/ui.js';
import { audioBtn, defaultLang, exampleRow, lineHtml, typeLabel } from './helpers.js';
import { initPractice } from './exercises.js';

export async function renderLessonDetail({ outlet, lessonId, token, routeLang }) {
  outlet.innerHTML = `<section class="screen screen-lesson-detail"><div class="loading-page small-page">${spinner('Opening lesson…')}</div></section>`;

  let lesson;
  try {
    const res = await api(`/api/lessons/${encodeURIComponent(lessonId)}`);
    lesson = res.lesson;
  } catch (err) {
    if (!ctx.isActive(token)) return;
    const backHref = `#/${encodeURIComponent(routeLang || defaultLang())}/lessons`;
    if (err && err.status === 403) {
      outlet.innerHTML = `<section class="screen screen-lesson-detail">
        <a class="back-link" href="${backHref}">${icon('arrowLeft', 18)} All lessons</a>
        <div class="card empty-state">
          <div class="empty-icon">${icon('lock', 26)}</div>
          <h2>This lesson is locked</h2>
          <p class="muted">Finish the previous lesson in this language to unlock it — one step at a time.</p>
          <a class="btn btn-primary" href="${backHref}">Back to lessons</a>
        </div>
      </section>`;
      return;
    }
    if (err && err.status === 404) {
      outlet.innerHTML = `<section class="screen screen-lesson-detail">
        <a class="back-link" href="${backHref}">${icon('arrowLeft', 18)} All lessons</a>
        <div class="card empty-state">
          <div class="empty-icon">${icon('lessons', 26)}</div>
          <h2>Lesson not found</h2>
          <p class="muted">That lesson doesn't seem to exist — pick another from your path.</p>
          <a class="btn btn-primary" href="${backHref}">Back to lessons</a>
        </div>
      </section>`;
      return;
    }
    if (err && err.network) {
      showOffline();
      return;
    }
    outlet.innerHTML = `<section class="screen screen-lesson-detail"><div id="lesson-error"></div></section>`;
    showLoadError(outlet.querySelector('#lesson-error'), err, () => renderLessonDetail({ outlet, lessonId, token, routeLang }), 'Lesson didn\u2019t load');
    return;
  }
  if (!ctx.isActive(token)) return;

  if (routeLang && lesson.language !== routeLang) {
    await ctx.replace(`#/${encodeURIComponent(lesson.language)}/lessons/${encodeURIComponent(lessonId)}`);
    return;
  }

  const code = lesson.language;
  const lm = langMeta(code);

  // Initial saved-to-reviews state + next lesson hint (best effort; never blocks).
  let prefetchedNext = null;
  try {
    const hasPackItems = (lesson.items || []).some((it) => it.pack_id);
    if (hasPackItems) {
      const pb = await api(`/api/phrasebook${qs({ lang: code })}`);
      const map = new Map((pb.items || []).map((it) => [it.id, it]));
      (lesson.items || []).forEach((it) => {
        const found = map.get(it.id);
        it._saved = !!(found && found.saved_to_srs);
        if (found) it.favourite = !!found.favourite;
      });
    }
    if (lesson.completed) {
      const outline = await api(`/api/lessons${qs({ lang: code })}`);
      const flat = [];
      (outline.units || []).forEach((u) => (u.lessons || []).forEach((l) => flat.push(l)));
      const i = flat.findIndex((l) => l.id === lesson.id);
      if (i >= 0 && flat[i + 1] && !flat[i + 1].locked) prefetchedNext = flat[i + 1].id;
    }
  } catch {
    /* non-fatal */
  }
  if (!ctx.isActive(token)) return;

  const exercises = lesson.exercises || [];
  const state = {
    lesson,
    nextLessonId: prefetchedNext,
    completing: false,
  };

  function completeBarHtml() {
    const done = !!lesson.completed;
    const next = state.nextLessonId;
    if (done) {
      return `<div class="complete-state">
        <span class="complete-check">${icon('check', 22)}</span>
        <div class="complete-text">
          <strong>Lesson completed</strong>
          <span class="small muted">${next ? 'The next lesson is unlocked and ready.' : 'Nice work — this lesson is done.'}</span>
        </div>
        <div class="complete-actions">
          ${next ? `<a class="btn btn-primary" href="#/${encodeURIComponent(code)}/lessons/${encodeURIComponent(next)}">Next lesson ${icon('arrowRight', 18)}</a>` : ''}
          <a class="btn btn-secondary" href="#/${encodeURIComponent(code)}/lessons">Back to lessons</a>
        </div>
      </div>`;
    }
    return `<div class="complete-info">
        <strong>Ready to move on?</strong>
        <span class="small muted">Mark this lesson complete to unlock the next one.</span>
      </div>
      <button class="btn btn-primary btn-lg" type="button" data-complete-lesson>${icon('check', 18)} Complete lesson</button>`;
  }

  function dialoguesSection() {
    if (!lesson.dialogues || !lesson.dialogues.length) return '';
    return `<section class="detail-section">
      <h2 class="section-heading">${icon('phrasebook', 20)} Dialogue</h2>
      ${lesson.dialogues
        .map(
          (d) => `<div class="card dialogue-card ${langClass(code)}">
            <div class="dialogue-head">
              <div>
                <h3 class="card-title">${esc(d.title || 'Dialogue')}</h3>
                ${d.description ? `<p class="muted small">${esc(d.description)}</p>` : ''}
              </div>
              <button type="button" class="btn btn-secondary btn-sm" data-toggle-translations aria-pressed="true">Hide translations</button>
            </div>
            ${d.situation ? `<span class="pill pill-muted">${esc(situationLabel(d.situation))}</span>` : ''}
            <div class="dialogue-lines" data-dialogue-lines>
              ${(d.lines || []).map((line) => lineHtml(line, code)).join('')}
            </div>
          </div>`
        )
        .join('')}
    </section>`;
  }

  function scriptSection() {
    if (!lesson.script_modules || !lesson.script_modules.length) return '';
    const drill = code === 'ru' || code === 'uk'
      ? `<a class="btn btn-secondary btn-sm alphabet-script-link" href="#/${encodeURIComponent(code)}/alphabet" data-alphabet-entry="script-lesson">${icon('alphabet', 16)} Drill the alphabet</a>`
      : '';
    return `<section class="detail-section">
      <div class="section-heading-row">
        <h2 class="section-heading">${icon('sparkles', 20)} Script basics</h2>
        ${drill}
      </div>
      ${lesson.script_modules
        .map(
          (m) => `<div class="card script-card ${langClass(code)}">
            <h3 class="card-title">${esc(m.title || 'Script basics')}</h3>
            ${m.description ? `<p class="muted">${esc(m.description)}</p>` : ''}
            ${(m.sections || [])
              .map(
                (sec) => `<section class="script-section">
                  <h4 class="subhead">${esc(sec.title || '')}</h4>
                  <p class="prose">${esc(sec.body || '')}</p>
                  ${(sec.examples || []).map((ex) => exampleRow(ex, code)).join('')}
                </section>`
              )
              .join('')}
          </div>`
        )
        .join('')}
    </section>`;
  }

  function vocabSection() {
    if (!lesson.items || !lesson.items.length) return '';
    return `<section class="detail-section" data-tts-scope>
      <h2 class="section-heading">${icon('list', 20)} Vocabulary</h2>
      <div class="vocab-grid">
        ${lesson.items
          .map(
            (it) => `<div class="card vocab-card ${langClass(code)}" data-vocab-id="${esc(it.id)}">
              <div class="vocab-main">
                <div class="vocab-target" lang="${esc(lm.tts || '')}">${esc(it.target)}</div>
                ${it.romanization ? `<div class="roman-line">${esc(it.romanization)}</div>` : ''}
                <div class="vocab-translation">${esc(it.translation)}</div>
                ${literalLine(it.literal)}
                ${it.notes ? `<div class="small muted vocab-notes">${esc(it.notes)}</div>` : ''}
              </div>
              <div class="vocab-actions">
                <button type="button" class="icon-btn icon-btn-soft" data-tts="${esc(it.audio_text || it.target)}" data-lang="${esc(code)}" aria-label="Play audio for ${esc(it.target)}" title="Listen">${icon('volume', 18)}</button>
                ${
                  it.pack_id
                    ? `<button type="button" class="icon-btn icon-btn-soft fav-btn${it.favourite ? ' is-on' : ''}" data-fav-item="${esc(it.id)}" aria-pressed="${it.favourite ? 'true' : 'false'}" aria-label="${it.favourite ? 'Remove from favourites' : 'Add to favourites'}" title="Favourite">${icon('star', 18)}</button>
                       <button type="button" class="btn btn-secondary btn-sm save-btn${it._saved ? ' is-on' : ''}" data-save-item="${esc(it.id)}">${icon(it._saved ? 'check' : 'plus', 16)} <span>${it._saved ? 'In reviews' : 'Add to reviews'}</span></button>`
                    : ''
                }
              </div>
            </div>`
          )
          .join('')}
      </div>
      <p class="voice-notice" data-voice-notice hidden></p>
    </section>`;
  }

  function grammarSection() {
    if (!lesson.grammar_points || !lesson.grammar_points.length) return '';
    return `<section class="detail-section">
      <h2 class="section-heading">${icon('edit', 20)} Grammar made simple</h2>
      ${lesson.grammar_points
        .map(
          (g) => `<div class="card grammar-card ${langClass(code)}">
            <h3 class="card-title">${esc(g.title || 'Grammar')}</h3>
            <p class="prose">${esc(g.explanation || '')}</p>
            ${
              (g.examples || []).length
                ? `<div class="examples"><h4 class="subhead">Examples</h4>${(g.examples || []).map((ex) => exampleRow(ex, code)).join('')}</div>`
                : ''
            }
          </div>`
        )
        .join('')}
    </section>`;
  }

  function drawCompleteBar() {
    const bar = outlet.querySelector('#complete-bar');
    if (!bar) return;
    bar.innerHTML = completeBarHtml();
    const btn = bar.querySelector('[data-complete-lesson]');
    if (btn) btn.addEventListener('click', completeLesson);
  }

  async function completeLesson() {
    if (state.completing) return;
    state.completing = true;
    const btn = outlet.querySelector('[data-complete-lesson]');
    if (btn) setButtonLoading(btn, true, 'Saving…');
    try {
      const res = await api(`/api/lessons/${encodeURIComponent(lesson.id)}/progress`, {
        method: 'POST',
        body: { action: 'complete' },
      });
      if (!ctx.isActive(token)) return;
      lesson.completed = true;
      state.nextLessonId = res.next_lesson_id || state.nextLessonId || null;
      const statusSlot = outlet.querySelector('#detail-status');
      if (statusSlot) statusSlot.innerHTML = `<span class="pill pill-success">${icon('check', 13)} Completed</span>`;
      drawCompleteBar();
      toast(
        res.already_completed ? 'Already completed — good revision!' : `Lesson complete! +${res.xp_gained || 0} XP`,
        'success'
      );
    } catch (err) {
      state.completing = false;
      if (btn && btn.isConnected) setButtonLoading(btn, false);
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not complete the lesson', 'error');
    }
  }

  outlet.innerHTML = `
    <section class="screen screen-lesson-detail">
      <a class="back-link" href="#/${encodeURIComponent(code)}/lessons">${icon('arrowLeft', 18)} All lessons</a>
      <div class="card detail-head ${langClass(code)}">
        <div class="detail-head-top">
          <span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>
          ${lesson.unit_title ? `<span class="pill pill-muted">${esc(lesson.unit_title)}</span>` : ''}
          <span class="pill pill-muted">${esc(lesson.cefr || 'A1')}</span>
          <span class="pill pill-muted">${esc(typeLabel(lesson.type))}</span>
          <span id="detail-status">${lesson.completed ? `<span class="pill pill-success">${icon('check', 13)} Completed</span>` : ''}</span>
        </div>
        <h1 class="detail-title">${esc(lesson.title)}</h1>
        ${lesson.subtitle ? `<p class="detail-sub">${esc(lesson.subtitle)}</p>` : ''}
        <div class="detail-meta">${icon('clock', 16)} About ${esc(lesson.estimated_minutes || 10)} min</div>
      </div>
      <div class="detail-body" data-askable data-ask-lang="${esc(code)}" data-ask-source="${esc(('Lesson: ' + lesson.title).slice(0, 120))}">
        ${dialoguesSection()}
        ${scriptSection()}
        ${vocabSection()}
        ${grammarSection()}
        ${exercises.length ? `<section class="detail-section" id="practice-section"><div id="practice-inner"></div></section>` : ''}
        ${lessonHasProduction(lesson) ? `<section class="detail-section" id="production-section">${productionCardHtml(lesson)}</section>` : ''}
        ${lessonHasDrill(lesson) ? `<section class="detail-section" id="drill-section">${drillCardHtml(lesson)}</section>` : ''}
        <div class="card complete-bar" id="complete-bar">${completeBarHtml()}</div>
      </div>
    </section>`;

  // bind dialogue translation toggles
  outlet.querySelectorAll('[data-toggle-translations]').forEach((b) => {
    b.addEventListener('click', () => {
      const card = b.closest('.dialogue-card') || outlet;
      const lines = card.querySelector('[data-dialogue-lines]');
      if (!lines) return;
      const hidden = lines.classList.toggle('hide-translations');
      b.setAttribute('aria-pressed', String(!hidden));
      b.textContent = hidden ? 'Show translations' : 'Hide translations';
    });
  });

  // bind vocab favourite / save toggles
  outlet.querySelectorAll('[data-fav-item]').forEach((b) => {
    b.addEventListener('click', async () => {
      const id = b.getAttribute('data-fav-item');
      b.disabled = true;
      try {
        const res = await api(`/api/phrasebook/${encodeURIComponent(id)}/favourite`, { method: 'POST', body: {} });
        if (!ctx.isActive(token)) return;
        const item = (lesson.items || []).find((it) => it.id === id);
        if (item) item.favourite = !!res.favourite;
        b.classList.toggle('is-on', !!res.favourite);
        b.setAttribute('aria-pressed', String(!!res.favourite));
        b.setAttribute('aria-label', res.favourite ? 'Remove from favourites' : 'Add to favourites');
        toast(res.favourite ? 'Added to favourites' : 'Removed from favourites', 'info', 2200);
      } catch (err) {
        if (!ctx.isActive(token)) return;
        if (err && err.network) showOffline();
        else toast((err && err.message) || 'Could not update favourite', 'error');
      } finally {
        b.disabled = false;
      }
    });
  });

  outlet.querySelectorAll('[data-save-item]').forEach((b) => {
    b.addEventListener('click', async () => {
      const id = b.getAttribute('data-save-item');
      b.disabled = true;
      try {
        const res = await api(`/api/phrasebook/${encodeURIComponent(id)}/save`, { method: 'POST', body: {} });
        if (!ctx.isActive(token)) return;
        const item = (lesson.items || []).find((it) => it.id === id);
        if (item) item._saved = !!res.saved_to_srs;
        const on = !!res.saved_to_srs;
        b.classList.toggle('is-on', on);
        b.innerHTML = `${icon(on ? 'check' : 'plus', 16)} <span>${on ? 'In reviews' : 'Add to reviews'}</span>`;
        if (on) toast(`Added to reviews — ${res.due_count} card${res.due_count === 1 ? '' : 's'} due today.`, 'success');
        else toast('Removed from reviews.', 'info', 2200);
      } catch (err) {
        if (!ctx.isActive(token)) return;
        if (err && err.network) showOffline();
        else toast((err && err.message) || 'Could not update reviews', 'error');
      } finally {
        b.disabled = false;
      }
    });
  });

  if (exercises.length && outlet.querySelector('#practice-inner')) {
    initPractice({ outlet, lesson, code, token }).drawPractice();
  }

  const completeBtn = outlet.querySelector('[data-complete-lesson]');
  if (completeBtn) completeBtn.addEventListener('click', completeLesson);

  const productionStartBtn = outlet.querySelector('[data-production-start]');
  if (productionStartBtn) {
    productionStartBtn.addEventListener('click', () => {
      runProductionDrill({
        outlet,
        lesson,
        token,
        onExit: () => renderLessonDetail({ outlet, lessonId, token, routeLang }),
      });
    });
  }

  const drillStartBtn = outlet.querySelector('[data-drill-start]');
  if (drillStartBtn) {
    drillStartBtn.addEventListener('click', () => {
      runLessonDrill({
        outlet,
        lesson,
        token,
        onExit: () => renderLessonDetail({ outlet, lessonId, token, routeLang }),
      });
    });
  }

  outlet.querySelectorAll('[data-drill-count]').forEach((chip) => {
    chip.addEventListener('click', () => {
      if (chip.disabled) return;
      const count = setQuizCount('drill', Number(chip.getAttribute('data-drill-count')));
      const card = chip.closest('.drill-card') || outlet;
      const row = chip.closest('.quiz-count-row') || card;
      updateCountChipsDom(row, 'drill', count);
      const subCount = card.querySelector('[data-drill-sub-count]');
      if (subCount) subCount.textContent = String(count);
    });
  });

  outlet.querySelectorAll('[data-drill-mode]').forEach((chip) => {
    chip.addEventListener('click', () => {
      if (chip.disabled) return;
      const mode = setDrillMode(chip.getAttribute('data-drill-mode'));
      const card = chip.closest('.drill-card') || outlet;
      updateDrillModeChipsDom(card, mode);
    });
  });

  outlet.querySelectorAll('[data-production-count]').forEach((chip) => {
    chip.addEventListener('click', () => {
      if (chip.disabled) return;
      const count = setQuizCount('production', Number(chip.getAttribute('data-production-count')));
      const row = chip.closest('.quiz-count-row') || chip.parentElement;
      updateCountChipsDom(row, 'production', count);
    });
  });
}
