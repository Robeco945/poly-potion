// Shared constants and HTML builders for the Cyrillic alphabet feature.
import { icon } from '../../shared/icons.js';
import { lang as langMeta, ttsLang } from '../../shared/lang.js';
import { esc, literalLine } from '../../shared/ui.js';

export const QUIZ_MODES = [
  { id: 'mixed', label: 'Mixed' },
  { id: 'letters', label: 'Letters' },
  { id: 'cases', label: 'Sound cases' },
];
export const MODE_LABELS = { mixed: 'Mixed', letters: 'Letters', cases: 'Sound cases' };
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

export function countsLine(data, letters) {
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

export function letterCardHtml(letter, selected, code) {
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

export function letterDetailHtml(letter, code) {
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

export function notesHtml(notes, open) {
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

export function questionPromptHtml(q, quiz) {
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

export function optionsHtml(q, quiz) {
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

export function alphabetFeedbackHtml(res, type, langCode) {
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

export function summaryStatsHtml(s) {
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
