// Lessons feature entry: lesson list scoped to route.lang (canonical
// #/<lang>/lessons) plus delegation to the lesson detail view.
import { api, qs } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import { esc, showLoadError, spinner } from '../../shared/ui.js';
import { defaultLang, typeLabel } from './helpers.js';
import { renderLessonDetail } from './detail.js';

function lessonCard(lesson) {
  const locked = !!lesson.locked;
  const completed = !!lesson.completed;
  const inProgress = lesson.progress && lesson.progress.status === 'in_progress';
  const status = locked
    ? `<span class="pill pill-muted">${icon('lock', 13)} Locked</span>`
    : completed
    ? `<span class="pill pill-success">${icon('check', 13)} Completed</span>`
    : inProgress
    ? `<span class="pill pill-warn">In progress</span>`
    : `<span class="pill pill-primary">Start</span>`;
  const inner = `
    <div class="lesson-card-top">
      <h3 class="lesson-card-title">${esc(lesson.title)}</h3>
      ${status}
    </div>
    ${lesson.subtitle ? `<p class="lesson-card-sub">${esc(lesson.subtitle)}</p>` : ''}
    <div class="lesson-meta">
      <span class="pill pill-muted">${esc(lesson.cefr || 'A1')}</span>
      <span class="pill pill-muted">${esc(typeLabel(lesson.type))}</span>
      <span class="lesson-minutes">${icon('clock', 14)} ${esc(lesson.estimated_minutes || 10)} min</span>
    </div>
    ${locked ? `<p class="lesson-locked-hint">${icon('lock', 14)} Finish the previous lesson to unlock</p>` : ''}`;
  if (locked) {
    return `<div class="lesson-card is-locked ${langClass(lesson.language)}" aria-disabled="true">${inner}</div>`;
  }
  return `<a class="lesson-card ${langClass(lesson.language)}" href="#/${encodeURIComponent(lesson.language)}/lessons/${encodeURIComponent(lesson.id)}">${inner}<span class="lesson-go">${icon('chevronRight', 18)}</span></a>`;
}

function wordsEntryHtml(code) {
  const lm = langMeta(code);
  return `<a class="card words-entry-card ${langClass(code)}" data-open-words href="#/${encodeURIComponent(code)}/words">
    <span class="words-entry-icon alphabet-promo-icon" aria-hidden="true">${icon('sparkles', 24)}</span>
    <span class="words-entry-text"><strong>Test my words</strong><span class="small muted">Practise all your learned ${esc(lm.name)} words — type freehand, not just multiple choice.</span></span>
    <span class="words-entry-chevron" aria-hidden="true">${icon('chevronRight', 20)}</span>
  </a>`;
}

function outlineHtml(outline, code) {
  const wordsEntry = wordsEntryHtml(code);
  const alphabetPromo = code === 'ru' || code === 'uk'
    ? `<a class="card alphabet-promo ${langClass(code)}" href="#/${encodeURIComponent(code)}/alphabet" data-alphabet-entry="lessons">
        <span class="alphabet-promo-icon">${icon('alphabet', 26)}</span>
        <span class="alphabet-promo-text">
          <strong>Cyrillic alphabet drill</strong>
          <span class="muted small">Learn the 33 letters, their sounds and example words — with audio and contextual sound cases.</span>
        </span>
        <span class="alphabet-promo-cta">Open alphabet ${icon('chevronRight', 17)}</span>
      </a>`
    : '';
  if (!outline.units || !outline.units.length) {
    return `${wordsEntry}${alphabetPromo}<div class="card empty-state">
      <div class="empty-icon">${icon('lessons', 26)}</div>
      <h2>Lessons are still in the cauldron</h2>
      <p class="muted">New ${esc(outline.name || 'language')} lessons are being mixed right now — check back soon.</p>
    </div>`;
  }
  return `${wordsEntry}${alphabetPromo}${outline.units
    .map(
      (unit) => `<section class="unit">
        <div class="unit-head">
          <div>
            <h2 class="unit-title">${esc(unit.title)}</h2>
            ${unit.description ? `<p class="muted small">${esc(unit.description)}</p>` : ''}
          </div>
          ${unit.cefr ? `<span class="pill pill-muted">${esc(unit.cefr)}</span>` : ''}
        </div>
        <div class="lesson-grid">${(unit.lessons || []).map(lessonCard).join('')}</div>
      </section>`
    )
    .join('')}`;
}

export async function renderLessons({ outlet, route, token }) {
  if (route.id) return renderLessonDetail({ outlet, lessonId: route.id, token, routeLang: route.lang });

  const langCode = route.lang || defaultLang();
  outlet.innerHTML = `
    <section class="screen screen-lessons">
      <div class="screen-head">
        <div>
          <h1 class="screen-title">Lessons</h1>
          <p class="screen-sub">Follow your path, one friendly step at a time.</p>
        </div>
      </div>
      <div id="lessons-body"><div class="loading-page small-page">${spinner('Opening your path…')}</div></div>
    </section>`;
  const body = outlet.querySelector('#lessons-body');

  let outline;
  try {
    outline = await api(`/api/lessons${qs({ lang: langCode })}`);
  } catch (err) {
    if (!ctx.isActive(token)) return;
    showLoadError(body, err, () => renderLessons({ outlet, route, token }), 'Lessons didn\u2019t load');
    return;
  }
  if (!ctx.isActive(token)) return;
  body.innerHTML = outlineHtml(outline, langCode);
}
