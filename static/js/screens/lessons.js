import { api, qs } from '../shared/api.js';
import { ctx } from '../shared/state.js';
import { icon } from '../shared/icons.js';
import { LANGUAGES, DAYS, formatDate, lang as langMeta, langClass, situationLabel } from '../shared/lang.js';
import { bindAiFeedback, feedbackHtml } from '../shared/feedback.js';
import { speakPracticeHtml, wireSpeakPractice } from '../shared/speak.js';
import { drillCardHtml, lessonHasDrill, runLessonDrill, updateDrillModeChipsDom } from '../drill.js';
import { lessonHasProduction, productionCardHtml, runProductionDrill } from '../production.js';
import { setDrillMode, setQuizCount, updateCountChipsDom } from '../shared/quizprefs.js';
import {
  esc,
  literalLine,
  setButtonLoading,
  showLoadError,
  showOffline,
  spinner,
  toast,
} from '../shared/ui.js';

const EX_LABEL = {
  multiple_choice: 'Multiple choice',
  fill_blank: 'Fill in the blank',
  write_short: 'Write a short answer',
  speak: 'Speak aloud',
};

function defaultLang() {
  if (ctx.home && ctx.home.main_language) return ctx.home.main_language;
  const sched = ctx.settings && ctx.settings.schedule;
  if (sched) {
    const key = DAYS[(new Date().getDay() + 6) % 7];
    if (sched[key] && LANGUAGES.some((l) => l.code === sched[key])) return sched[key];
  }
  return 'it';
}

function audioBtn(text, code, label = 'Listen') {
  return `<button type="button" class="btn btn-secondary btn-sm" data-tts="${esc(text)}" data-lang="${esc(code)}">${icon('volume', 16)} ${esc(label)}</button>`;
}

function exampleRow(ex, code) {
  return `<div class="example-row">
    <div class="example-text">
      <div class="example-target">${esc(ex.target || '')}</div>
      ${ex.romanization ? `<div class="line-roman">${esc(ex.romanization)}</div>` : ''}
      <div class="example-translation">${esc(ex.translation || '')}</div>
      ${literalLine(ex.literal)}
    </div>
    ${ex.target ? audioBtn(ex.audio_text || ex.target, code, 'Listen') : ''}
  </div>`;
}

function lineHtml(line, code) {
  return `<div class="dialogue-line">
    <div class="line-head">
      <span class="line-speaker">${esc(line.speaker || 'Speaker')}</span>
      ${audioBtn(line.audio_text || line.target || '', code, 'Listen')}
    </div>
    <div class="line-target" lang="${esc(langMeta(code).tts || '')}">${esc(line.target || '')}</div>
    ${line.romanization ? `<div class="line-roman">${esc(line.romanization)}</div>` : ''}
    <div class="line-translation">${esc(line.translation || '')}</div>
    ${literalLine(line.literal)}
    ${line.notes ? `<div class="line-notes">${esc(line.notes)}</div>` : ''}
  </div>`;
}

function typeLabel(type) {
  if (type === 'speaking_pack') return 'Speaking pack';
  if (type === 'script') return 'Script basics';
  return 'Lesson';
}

// ---------------------------------------------------------------- list view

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

  let langCode = route.lang || defaultLang();
  outlet.innerHTML = `
    <section class="screen screen-lessons">
      <div class="screen-head">
        <div>
          <h1 class="screen-title">Lessons</h1>
          <p class="screen-sub">Follow your path, one friendly step at a time.</p>
        </div>
      </div>
      <div class="lang-tabs" role="group" aria-label="Choose language">
        ${LANGUAGES.map(
          (l) => `<button type="button" class="lang-tab ${langClass(l.code)}" data-lang-tab="${l.code}">
            <span class="lang-dot" aria-hidden="true"></span><span>${esc(l.name)}</span>
          </button>`
        ).join('')}
      </div>
      <div id="lessons-body"></div>
    </section>`;
  const body = outlet.querySelector('#lessons-body');

  async function load(code) {
    langCode = code;
    outlet.querySelectorAll('[data-lang-tab]').forEach((b) => {
      const on = b.getAttribute('data-lang-tab') === langCode;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', String(on));
    });
    body.innerHTML = `<div class="loading-page small-page">${spinner('Opening your path…')}</div>`;
    let outline;
    try {
      outline = await api(`/api/lessons${qs({ lang: langCode })}`);
    } catch (err) {
      if (!ctx.isActive(token)) return;
      showLoadError(body, err, () => load(langCode), 'Lessons didn\u2019t load');
      return;
    }
    if (!ctx.isActive(token)) return;
    body.innerHTML = outlineHtml(outline, langCode);
  }

  outlet.querySelectorAll('[data-lang-tab]').forEach((b) =>
    b.addEventListener('click', () => {
      const code = b.getAttribute('data-lang-tab');
      if (code && code !== langCode) ctx.navigate(`#/${encodeURIComponent(code)}/lessons`);
    })
  );

  await load(langCode);
}

// -------------------------------------------------------------- detail view

async function renderLessonDetail({ outlet, lessonId, token, routeLang }) {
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

  // Initial saved-to-SRS state + next lesson hint (best effort; never blocks).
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
    cur: 0,
    exStates: exercises.map(() => ({
      selected: null,
      answer: '',
      result: null,
      checked: false,
      selfRating: null,
      heard: null,
    })),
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
                       <button type="button" class="btn btn-secondary btn-sm save-btn${it._saved ? ' is-on' : ''}" data-save-item="${esc(it.id)}">${icon(it._saved ? 'check' : 'plus', 16)} <span>${it._saved ? 'In reviews' : 'Add to SRS'}</span></button>`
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
        b.innerHTML = `${icon(on ? 'check' : 'plus', 16)} <span>${on ? 'In reviews' : 'Add to SRS'}</span>`;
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

  const practiceEl = outlet.querySelector('#practice-inner');
  if (exercises.length && practiceEl) {
    drawPractice();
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
