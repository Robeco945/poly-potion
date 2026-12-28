import { api } from '../shared/api.js';
import { ctx } from '../shared/state.js';
import { icon } from '../shared/icons.js';
import { lang as langMeta, langClass, ttsLang } from '../shared/lang.js';
import { countChipsHtml, getQuizCount, setQuizCount, updateCountChipsDom } from '../shared/quizprefs.js';
import { confirmDialog, esc, literalLine, showOffline, spinner } from '../shared/ui.js';

const ALPHABET_LANGS = ['ru', 'uk'];
const QUIZ_MODES = [
  { id: 'mixed', label: 'Mixed' },
  { id: 'letters', label: 'Letters' },
  { id: 'cases', label: 'Sound cases' },
];
const MODE_LABELS = { mixed: 'Mixed', letters: 'Letters', cases: 'Sound cases' };
const TYPE_META = {
  letter_latin: { label: 'Letter \u2192 transcription', icon: 'alphabet' },
  latin_letter: { label: 'Transcription \u2192 letter', icon: 'alphabet' },
  word_letter: { label: 'Which word has the letter?', icon: 'list' },
  case_sound: { label: 'Sound in this sentence', icon: 'volume' },
};

function normalizeText(value) {
  return String(value == null ? '' : value)
    .replace(/\s+/gu, ' ')
    .trim()
    .toLowerCase();
}

function sameAnswer(a, b) {
  return normalizeText(a) === normalizeText(b);
}

function languageLabel(code) {
  const meta = langMeta(code);
  return meta.native || meta.name || code;
}

function displayOf(letter) {
  return `${(letter && letter.upper) || ''}${(letter && letter.lower) || ''}`;
}

function audioBtn(text, code, label = 'Listen', ariaLabel = '') {
  const t = String(text == null ? '' : text).trim();
  if (!t) return '';
  const al = ariaLabel || `${label}: ${t}`;
  return `<button type="button" class="btn btn-secondary btn-sm alphabet-listen-btn" data-tts="${esc(t)}" data-lang="${esc(code)}" aria-label="${esc(al)}" title="${esc(al)}">${icon('volume', 16)} <span>${esc(label)}</span></button>`;
}

function friendlyAlphabetScore(pct) {
  if (pct >= 85) return 'Brilliant — those Cyrillic letters are sticking!';
  if (pct >= 60) return 'Nice work! Keep reading the letters aloud.';
  if (pct >= 35) return 'Good start — a little more drill and the sounds will click.';
  return 'Every round helps — try the letters again soon.';
}

function countsLine(data, letters) {
  const counts = (data && data.counts) || {};
  const letterCount = Number(counts.letters != null ? counts.letters : letters.length) || 0;
  const wordCount =
    Number(
      counts.words != null
        ? counts.words
        : letters.reduce((n, l) => n + ((l && Array.isArray(l.words) && l.words.length) || 0), 0)
    ) || 0;
  const caseCount =
    Number(
      counts.cases != null
        ? counts.cases
        : letters.reduce((n, l) => n + ((l && Array.isArray(l.cases) && l.cases.length) || 0), 0)
    ) || 0;
  return `${letterCount} letters \u00b7 ${wordCount} example word${wordCount === 1 ? '' : 's'} \u00b7 ${caseCount} sound case${caseCount === 1 ? '' : 's'}`;
}

function letterCardHtml(letter, selected, code) {
  const display = displayOf(letter);
  const label = [display, letter.latin, letter.name].filter(Boolean).join(', ');
  return `<button type="button" class="alphabet-letter${selected ? ' is-selected' : ''}" data-alphabet-letter="${esc(letter.id)}" aria-pressed="${selected}" aria-label="${esc(label)}" title="${esc(label)}">
    <span class="alphabet-letter-glyph" lang="${esc(ttsLang(code))}">${esc(display)}</span>
    <span class="alphabet-letter-latin">${esc(letter.latin || '')}</span>
  </button>`;
}

function wordCardHtml(word, code) {
  const w = word || {};
  const target = String(w.target == null ? '' : w.target).trim();
  if (!target && !w.translation) return '';
  return `<article class="alphabet-word-card">
    <div class="alphabet-word-main">
      ${target ? `<div class="alphabet-word-target" lang="${esc(ttsLang(code))}">${esc(target)}</div>` : ''}
      ${w.romanization ? `<div class="roman-line">${esc(w.romanization)}</div>` : ''}
      ${w.translation ? `<div class="alphabet-word-trans">${esc(w.translation)}</div>` : ''}
      ${literalLine(w.literal)}
    </div>
    ${target ? audioBtn(target, code, 'Listen', `Listen to ${target}`) : ''}
  </article>`;
}

function caseCardHtml(item, code) {
  const c = item || {};
  const ex = c.example || {};
  const target = String(ex.target == null ? '' : ex.target).trim();
  const sound = String(c.sound == null ? '' : c.sound).trim();
  return `<article class="alphabet-case-card">
    <div class="alphabet-case-head">
      <h4 class="alphabet-case-context">${esc(c.context || 'Sound in context')}</h4>
      ${sound ? `<span class="pill alphabet-sound-chip">${esc(sound)}</span>` : ''}
    </div>
    ${c.rule ? `<p class="alphabet-case-rule">${esc(c.rule)}</p>` : ''}
    ${
      target
        ? `<div class="alphabet-case-example">
            <div class="alphabet-case-example-target" lang="${esc(ttsLang(code))}">${esc(target)}</div>
            ${ex.romanization ? `<div class="roman-line">${esc(ex.romanization)}</div>` : ''}
            ${ex.translation ? `<div class="alphabet-case-example-trans">${esc(ex.translation)}</div>` : ''}
            ${literalLine(ex.literal)}
            ${audioBtn(target, code, 'Listen', `Listen: ${target}`)}
          </div>`
        : ''
    }
  </article>`;
}

function letterDetailHtml(letter, code) {
  if (!letter) return '';
  const display = displayOf(letter);
  const words = Array.isArray(letter.words) ? letter.words : [];
  const cases = Array.isArray(letter.cases) ? letter.cases : [];
  const listenText = letter.name || display;
  return `<section class="card alphabet-detail" id="alphabet-detail" data-askable data-ask-lang="${esc(code)}" data-ask-source="${esc(('Alphabet: ' + display).slice(0, 120))}" aria-label="Letter ${esc(display)}">
    <div class="alphabet-detail-head">
      <div class="alphabet-detail-top">
        <div class="alphabet-detail-glyph" lang="${esc(ttsLang(code))}">${esc(display)}</div>
        <div class="alphabet-detail-info">
          <div class="alphabet-detail-title-row">
            <h2 class="alphabet-detail-name">${esc(letter.name || display)}</h2>
            ${letter.latin ? `<span class="pill pill-primary alphabet-latin-chip">${esc(letter.latin)}</span>` : ''}
          </div>
          ${letter.pronunciation ? `<p class="alphabet-pronunciation">${esc(letter.pronunciation)}</p>` : ''}
        </div>
      </div>
      ${listenText ? audioBtn(listenText, code, 'Listen', `Listen to ${listenText}`) : ''}
    </div>
    ${
      letter.note
        ? `<p class="alphabet-letter-note">${icon('sparkles', 15)} <span>${esc(letter.note)}</span></p>`
        : ''
    }
    ${
      words.length
        ? `<div class="alphabet-subsection">
            <h3 class="alphabet-subtitle">${icon('list', 16)} Example words <span class="small muted">(${words.length})</span></h3>
            <div class="alphabet-words">${words.map((w) => wordCardHtml(w, code)).join('')}</div>
          </div>`
        : ''
    }
    ${
      cases.length
        ? `<div class="alphabet-subsection alphabet-cases-section">
            <h3 class="alphabet-subtitle">${icon('volume', 16)} Sound in context <span class="small muted">(${cases.length})</span></h3>
            <div class="alphabet-cases">${cases.map((c) => caseCardHtml(c, code)).join('')}</div>
          </div>`
        : ''
    }
  </section>`;
}

function notesHtml(notes, open) {
  const items = (Array.isArray(notes) ? notes : []).map((n) => String(n == null ? '' : n).trim()).filter(Boolean);
  if (!items.length) return '';
  return `<div class="card alphabet-notes-card">
    <button type="button" class="alphabet-notes-toggle${open ? ' is-open' : ''}" data-alphabet-notes-toggle aria-expanded="${open}" aria-controls="alphabet-notes-panel">
      ${icon('sparkles', 18)} <span>How to read Cyrillic</span> ${icon('chevronRight', 18, 'alphabet-chevron')}
    </button>
    <div class="alphabet-notes-panel" id="alphabet-notes-panel"${open ? '' : ' hidden'}>
      <ul class="alphabet-notes-list">${items.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>
    </div>
  </div>`;
}

function isSignPrompt(prompt) {
  const p = prompt || {};
  const glyphs = String(p.letter == null ? '' : p.letter);
  const name = String(p.name == null ? '' : p.name);
  return /[ьъЬЪ]/u.test(glyphs) || /знак/iu.test(name);
}

function optionTextHtml(type, text, code) {
  if (type === 'case_sound') return `<span class="alphabet-sound-chip">${esc(text)}</span>`;
  if (type === 'latin_letter') return `<span class="alphabet-option-letter" lang="${esc(ttsLang(code))}">${esc(text)}</span>`;
  if (type === 'word_letter') return `<span class="alphabet-option-word" lang="${esc(ttsLang(code))}">${esc(text)}</span>`;
  return `<span class="alphabet-option-latin">${esc(text)}</span>`;
}

function questionPromptHtml(q, quiz) {
  const p = q.prompt || {};
  const code = quiz.lang;
  const meta = TYPE_META[q.type] || { label: 'Alphabet drill', icon: 'alphabet' };
  const kind = `<div class="core-quiz-kind"><span class="kind-chip">${icon(meta.icon, 15)} ${esc(meta.label)}</span></div>`;
  if (q.type === 'letter_latin') {
    const ask = isSignPrompt(p) ? 'What is this sign called?' : 'What is the Latin transcription?';
    return `${kind}<div class="core-quiz-prompt core-prompt-center">
      <div class="core-quiz-word alphabet-quiz-glyph" lang="${esc(ttsLang(code))}">${esc(p.letter || '')}</div>
      ${p.name ? `<div class="small muted">${esc(p.name)}</div>` : ''}
      <p class="core-quiz-ask">${ask}</p>
    </div>`;
  }
  if (q.type === 'latin_letter') {
    return `${kind}<div class="core-quiz-prompt core-prompt-center">
      <div class="core-quiz-word alphabet-quiz-latin">${esc(p.latin || '')}</div>
      <p class="core-quiz-ask">Which letter is this?</p>
    </div>`;
  }
  if (q.type === 'word_letter') {
    return `${kind}<div class="core-quiz-prompt core-prompt-center">
      <div class="core-quiz-word alphabet-quiz-glyph" lang="${esc(ttsLang(code))}">${esc(p.letter || '')}</div>
      <p class="core-quiz-ask">Which word has this letter?</p>
    </div>`;
  }
  if (q.type === 'case_sound') {
    return `${kind}<div class="core-quiz-prompt">
      <div class="alphabet-case-prompt" lang="${esc(ttsLang(code))}">${esc(p.sentence || '')}</div>
      ${p.romanization ? `<div class="roman-line">${esc(p.romanization)}</div>` : ''}
      <p class="core-quiz-ask">How does <strong lang="${esc(ttsLang(code))}">${esc(p.letter || '')}</strong> sound in this sentence?</p>
    </div>`;
  }
  return kind;
}

function optionsHtml(q, quiz) {
  const entries = Object.entries(q.options || {});
  const checked = !!quiz.checked;
  const result = quiz.result;
  return `<div class="core-options alphabet-options" role="group" aria-label="Answer choices">
    ${entries
      .map(([key, text]) => {
        const selected = quiz.selectedKey === key;
        const isCorrectOption = checked && result && sameAnswer(text, result.expected);
        const isWrongPick = checked && selected && result && !result.correct;
        const cls = `core-option alphabet-option${selected ? ' is-selected' : ''}${isCorrectOption ? ' is-correct' : ''}${isWrongPick ? ' is-wrong' : ''}`;
        return `<button type="button" class="${cls}" data-alphabet-option="${esc(key)}" aria-pressed="${selected}" ${checked || quiz.checking ? 'disabled' : ''}>
          <span class="core-option-key">${esc(String(key).toUpperCase())}</span>
          <span class="core-option-text">${optionTextHtml(q.type, text, quiz.lang)}</span>
          ${isCorrectOption ? `<span class="core-option-mark is-ok">${icon('check', 17)}</span>` : ''}
          ${isWrongPick ? `<span class="core-option-mark is-bad">${icon('x', 17)}</span>` : ''}
        </button>`;
      })
      .join('')}
  </div>`;
}

function wordFeedbackBlock(word, code, label) {
  const w = word || {};
  const target = String(w.target == null ? '' : w.target).trim();
  if (!target && !w.translation) return '';
  return `<div class="alphabet-feedback-word">
    <div class="alphabet-feedback-subhead">
      <span class="muted small">${esc(label || 'Word')}</span>
      ${target ? audioBtn(target, code, 'Listen', `Listen to ${target}`) : ''}
    </div>
    ${target ? `<div class="alphabet-feedback-word-target" lang="${esc(ttsLang(code))}">${esc(target)}</div>` : ''}
    ${w.romanization ? `<div class="roman-line">${esc(w.romanization)}</div>` : ''}
    ${w.translation ? `<div class="alphabet-feedback-word-trans">${esc(w.translation)}</div>` : ''}
    ${literalLine(w.literal)}
  </div>`;
}

function exampleFeedbackBlock(example, code, label, audioText) {
  const ex = example || {};
  const target = String(ex.target == null ? '' : ex.target).trim();
  if (!target) return '';
  return `<div class="alphabet-feedback-example">
    <div class="alphabet-feedback-subhead">
      <span class="muted small">${esc(label || 'Example sentence')}</span>
      ${audioBtn(audioText || target, code, 'Listen', `Listen: ${target}`)}
    </div>
    <div class="alphabet-feedback-sentence" lang="${esc(ttsLang(code))}">${esc(target)}</div>
    ${ex.romanization ? `<div class="roman-line">${esc(ex.romanization)}</div>` : ''}
    ${ex.translation ? `<div class="alphabet-feedback-example-trans">${esc(ex.translation)}</div>` : ''}
    ${literalLine(ex.literal)}
  </div>`;
}

function letterFeedbackBlock(letter, code, { showExample = true } = {}) {
  if (!letter) return '';
  const display = displayOf(letter);
  const listenText = letter.audio_text || letter.lower || display;
  return `<div class="alphabet-feedback-letter">
    <div class="alphabet-feedback-letter-head">
      <strong class="alphabet-feedback-glyph" lang="${esc(ttsLang(code))}">${esc(display)}</strong>
      <div class="alphabet-feedback-letter-meta">
        ${letter.name ? `<span class="alphabet-feedback-name">${esc(letter.name)}</span>` : ''}
        ${letter.latin ? `<span class="pill pill-muted alphabet-feedback-latin">${esc(letter.latin)}</span>` : ''}
      </div>
      ${listenText ? audioBtn(listenText, code, 'Listen', `Listen to ${listenText}`) : ''}
    </div>
    ${letter.pronunciation ? `<p class="small muted alphabet-feedback-pron">${esc(letter.pronunciation)}</p>` : ''}
    ${showExample && letter.example_word ? wordFeedbackBlock(letter.example_word, code, 'Example word') : ''}
  </div>`;
}

function alphabetFeedbackHtml(res, type, langCode) {
  if (!res) return '';
  const ok = !!res.correct;
  const expected = String(res.expected == null ? '' : res.expected);
  const letterBlock = res.letter ? letterFeedbackBlock(res.letter, langCode, { showExample: !res.word }) : '';
  const wordBlock = res.word ? wordFeedbackBlock(res.word, langCode, 'Word') : '';
  const c = res.case || null;
  const explanation = res.explanation || (c && c.rule) || '';
  const caseBlock = c
    ? `<div class="alphabet-feedback-case">
        <div class="alphabet-case-head">
          <strong class="alphabet-case-context">${esc(c.context || 'Sound in context')}</strong>
          ${c.sound ? `<span class="pill alphabet-sound-chip">${esc(c.sound)}</span>` : ''}
        </div>
        ${explanation ? `<p class="alphabet-feedback-rule">${esc(explanation)}</p>` : ''}
        ${exampleFeedbackBlock(c.example, langCode, 'Example sentence', res.audio_text)}
      </div>`
    : '';
  const answerLabel = type === 'word_letter' ? 'Expected word' : 'Answer';
  return `<div class="core-feedback ${ok ? 'is-correct' : 'is-wrong'} alphabet-feedback" role="status" aria-live="polite">
    <div class="core-feedback-head">
      <span class="core-feedback-icon">${icon(ok ? 'check' : 'x', 18)}</span>
      <strong>${ok ? 'Correct!' : 'Not quite yet'}</strong>
    </div>
    ${expected ? `<p class="core-feedback-main"><span class="muted small">${answerLabel}:</span> <strong>${esc(expected)}</strong></p>` : ''}
    ${letterBlock}
    ${wordBlock}
    ${caseBlock}
  </div>`;
}

function summaryStatsHtml(s) {
  const total = Number(s.total) || 0;
  const correct = Number(s.correct) || 0;
  const pct = total ? Math.round((correct / total) * 100) : 0;
  const xp = Number(s.xp_gained) || 0;
  const minutes = Number(s.minutes_credited) || 0;
  const streak = s.streak || {};
  const goal = s.daily_goal || {};
  const goalN = Number(goal.goal) || 0;
  const minutesToday = Number(goal.minutes_today) || 0;
  const met = !!goal.met || minutesToday >= goalN;
  const fmt = (value) => {
    const n = Number(value) || 0;
    return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
  };
  return `<div class="core-summary-score">
      <div class="core-score-big">${correct}<span class="core-score-total">/${total}</span></div>
      <div class="core-score-meta">
        <span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span>
        <span class="small muted">${esc(friendlyAlphabetScore(pct))}</span>
      </div>
    </div>
    <div class="core-summary-grid">
      <div class="core-stat">
        <span class="core-stat-label">XP earned</span>
        <strong>+${esc(xp)} XP</strong>
      </div>
      <div class="core-stat">
        <span class="core-stat-label">Minutes credited</span>
        <strong>${esc(fmt(minutes))} min</strong>
      </div>
      <div class="core-stat">
        <span class="core-stat-label">Streak</span>
        <strong>${esc(streak.current != null ? streak.current : 0)} day${Number(streak.current) === 1 ? '' : 's'}</strong>
        <span class="small muted">best ${esc(streak.best != null ? streak.best : 0)}</span>
      </div>
      <div class="core-stat">
        <span class="core-stat-label">Daily goal</span>
        <strong>${met ? 'Daily goal met' : `${esc(fmt(Math.max(0, goalN - minutesToday)))} min to goal`}</strong>
        <span class="small muted">${esc(fmt(minutesToday))} / ${esc(goalN)} min today</span>
      </div>
    </div>`;
}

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
    const chips = `<div class="alphabet-toolbar">
      <div class="chip-row alphabet-lang-row" role="group" aria-label="Alphabet language">
        ${ALPHABET_LANGS.map((langCode) => {
          const on = langCode === state.lang;
          const meta = langMeta(langCode);
          return `<button type="button" class="chip chip-btn ${langClass(langCode)}${on ? ' is-active' : ''}" data-alphabet-lang="${langCode}" aria-pressed="${on}" ${state.loading ? 'disabled' : ''}><span class="lang-dot" aria-hidden="true"></span>${esc(meta.native || meta.name || langCode)}</button>`;
        }).join('')}
      </div>
      ${hasLetters ? `<span class="small muted alphabet-counts">${esc(countsLine(data, letters))}</span>` : ''}
    </div>`;

    if (state.loading) {
      return `<section class="screen screen-alphabet">
        ${header}
        ${chips}
        <div class="card core-loading-card alphabet-loading-card">${spinner('Loading the alphabet\u2026')}</div>
      </section>`;
    }
    if (state.error) {
      const msg = (state.error && state.error.message) || 'Could not load the alphabet.';
      return `<section class="screen screen-alphabet">
        ${header}
        ${chips}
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
        ${chips}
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
      ${chips}
      ${notesHtml(data.special_notes, state.showNotes)}
      <div class="alphabet-layout">
        <div class="card alphabet-grid-card alphabet-grid-col">
          <div class="alphabet-grid-head">
            <h2 class="alphabet-grid-title">${esc(letters.length)} letters</h2>
            <span class="small muted">Tap a letter for sounds &amp; examples</span>
          </div>
          <div class="alphabet-grid" role="group" aria-label="${esc(languageLabel(code))} letters">
            ${letters.map((l) => letterCardHtml(l, selected && l.id === selected.id, code)).join('')}
          </div>
        </div>
        ${letterDetailHtml(selected, code)}
      </div>
    </section>`;
  }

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
    if (!quiz) return browseHtml();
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

  function draw({ preserveScroll = false } = {}) {
    const y = preserveScroll ? window.scrollY : 0;
    outlet.innerHTML = state.view === 'quiz' ? quizHtml() : browseHtml();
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

  function bindScreen() {
    const root = outlet.querySelector('.screen-alphabet');
    if (!root) return;
    root.addEventListener('click', (e) => {
      const t = e.target;
      if (!t || !t.closest) return;
      const langBtn = t.closest('[data-alphabet-lang]');
      if (langBtn) {
        if (state.loading || state.view === 'quiz') return;
        const code = langBtn.getAttribute('data-alphabet-lang');
        if (code && code !== state.lang) ctx.navigate(`#/${encodeURIComponent(code)}/alphabet`);
        return;
      }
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
        if (mode && mode !== state.quizMode && MODE_LABELS[mode]) {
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
          startQuiz(state.lang, state.quizMode);
        }
        return;
      }
      if (t.closest('[data-alphabet-back]')) {
        leaveQuizOrAlphabet();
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
        checkChoice();
        return;
      }
      if (t.closest('[data-alphabet-next]')) {
        advanceQuestion();
        return;
      }
      if (t.closest('[data-alphabet-quiz-retry]')) {
        if (state.quiz) startQuiz(state.quiz.lang, state.quiz.mode);
        return;
      }
      if (t.closest('[data-alphabet-retry-complete]')) {
        finishQuiz();
        return;
      }
      if (t.closest('[data-alphabet-play-again]')) {
        const quiz = state.quiz;
        const lang = quiz ? quiz.lang : state.lang;
        const mode = quiz ? quiz.mode : state.quizMode;
        startQuiz(lang, mode);
      }
    });
  }

  await fetchAlphabet(initialLang);
}
