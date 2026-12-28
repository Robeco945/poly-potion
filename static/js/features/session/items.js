import { icon } from '../../shared/icons.js';
import { formatDate, lang as langMeta, langClass, situationLabel } from '../../shared/lang.js';
import { feedbackHtml } from '../../shared/feedback.js';
import { speakPracticeHtml } from '../../shared/speak.js';
import { esc, formatInterval, literalLine } from '../../shared/ui.js';

const EX_LABEL = {
  multiple_choice: 'Multiple choice',
  fill_blank: 'Fill in the blank',
  write_short: 'Write a short answer',
  speak: 'Speak aloud',
};

const GRADE_LABEL = { again: 'Again', hard: 'Hard', good: 'Good', easy: 'Easy' };

export function fmtMinutes(m) {
  const n = Number(m) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function langChip(code) {
  const lm = langMeta(code);
  return `<span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>`;
}

function audioBtn(text, code, label = 'Listen', { slow = false, small = true } = {}) {
  return `<button type="button" class="btn btn-secondary${small ? ' btn-sm' : ''}" data-tts="${esc(text)}" data-lang="${esc(code)}"${slow ? ' data-slow="1"' : ''}>${icon('volume', 16)} ${esc(label)}</button>`;
}

export function kindLabel(item) {
  const p = item.payload || {};
  switch (item.kind) {
    case 'srs':
      return 'Review';
    case 'dialogue':
      return p.mode === 'phrase' ? 'Phrase' : 'Dialogue';
    case 'grammar':
      return 'Grammar';
    case 'script':
      return 'Script tip';
    case 'quiz':
    case 'write':
      return EX_LABEL[p.exercise_type] || 'Quiz';
    case 'speak':
      return 'Speak aloud';
    default:
      return 'Practice';
  }
}

function kindChip(item) {
  const icons = {
    srs: 'phrasebook',
    dialogue: 'phrasebook',
    grammar: 'edit',
    script: 'sparkles',
    quiz: 'edit',
    write: 'edit',
    speak: 'mic',
  };
  return `<span class="kind-chip">${icon(icons[item.kind] || 'sparkles', 16)} ${esc(kindLabel(item))}</span>`;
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

function doneButton(label = 'Done') {
  return `<div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-item-done>${icon('check', 18)} ${esc(label)}</button></div>`;
}

function doneBanner(text) {
  return `<div class="done-banner">${icon('check', 18)} <span>${esc(text)}</span></div>`;
}

function srsHtml(item, state) {
  const p = item.payload || {};
  const code = p.language || item.language;
  const done = item.status === 'done';
  const res = item.result || {};
  const audio = p.audio_text || p.front || '';
  const backBlock = `
    <div class="srs-back">
      <div class="srs-divider" aria-hidden="true"></div>
      <div class="srs-answer">${esc(p.back || '')}</div>
      ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
      ${literalLine(p.literal)}
    </div>`;
  let body = '';
  if (done) {
    const interval = res.interval_days != null ? `Next review in ${formatInterval(res.interval_days)}` : 'Review saved';
    const due = res.due_at ? ` · ${formatDate(res.due_at)}` : '';
    body = `${backBlock}
      <div class="srs-result">
        <span class="pill pill-success">${icon('check', 14)} Rated ${esc(GRADE_LABEL[res.grade] || res.grade || 'done')}</span>
        <span class="small muted">${esc(interval + due)}</span>
      </div>`;
  } else if (state.revealed) {
    body = `${backBlock}
      <p class="small muted grade-hint">How well did you remember it?</p>
      <div class="grade-grid">
        ${[
          ['again', 'Again', 'Soon'],
          ['hard', 'Hard', 'Bit sooner'],
          ['good', 'Good', 'On track'],
          ['easy', 'Easy', 'Longest'],
        ]
          .map(
            ([g, label, sub]) =>
              `<button type="button" class="btn grade-btn grade-${g}" data-grade="${g}"><span class="grade-title">${label}</span><span class="grade-sub">${sub}</span></button>`
          )
          .join('')}
      </div>`;
  } else {
    body = `<div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-reveal>Show answer</button></div>`;
  }
  return `<article class="card session-card item-srs ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <p class="prompt-line">${done ? 'Reviewed card' : 'Do you remember what this means?'}</p>
    <div class="srs-front" lang="${esc(langMeta(code).tts || '')}">${esc(p.front || '')}</div>
    <div class="audio-row">${audioBtn(audio, code, 'Listen')}</div>
    ${body}
  </article>`;
}

function dialogueHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  if (p.mode === 'phrase') {
    return `<article class="card session-card item-dialogue ${langClass(code)}">
      <div class="item-head">${kindChip(item)}${langChip(code)}</div>
      <p class="prompt-line">${p.pack_title ? esc(p.pack_title) : 'Useful phrase'}</p>
      <div class="srs-front" lang="${esc(langMeta(code).tts || '')}">${esc(p.target || '')}</div>
      ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
      <p class="translation-big">${esc(p.translation || '')}</p>
      ${literalLine(p.literal)}
      <div class="audio-row">${audioBtn(p.audio_text || p.target || '', code, 'Listen')}</div>
      ${done ? doneBanner('Phrase seen') : doneButton('Mark as done')}
    </article>`;
  }
  const lines = (p.lines || [])
    .map(
      (line) => `<div class="dialogue-line">
        <div class="line-head">
          <span class="line-speaker">${esc(line.speaker || 'Speaker')}</span>
          ${audioBtn(line.audio_text || line.target || '', code, 'Listen')}
        </div>
        <div class="line-target" lang="${esc(langMeta(code).tts || '')}">${esc(line.target || '')}</div>
        ${line.romanization ? `<div class="line-roman">${esc(line.romanization)}</div>` : ''}
        <div class="line-translation">${esc(line.translation || '')}</div>
        ${literalLine(line.literal)}
        ${line.notes ? `<div class="line-notes">${esc(line.notes)}</div>` : ''}
      </div>`
    )
    .join('');
  return `<article class="card session-card item-dialogue ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <div class="dialogue-head">
      <div>
        <h2 class="item-title">${esc(p.title || 'Dialogue')}</h2>
        ${p.description ? `<p class="muted small">${esc(p.description)}</p>` : ''}
      </div>
      <button type="button" class="btn btn-secondary btn-sm" data-toggle-translations aria-pressed="true">Hide translations</button>
    </div>
    ${p.situation ? `<span class="pill pill-muted">${esc(situationLabel(p.situation))}</span>` : ''}
    <div class="dialogue-lines" data-dialogue-lines>${lines}</div>
    ${done ? doneBanner('Dialogue read') : doneButton('I\u2019ve read it')}
  </article>`;
}

function grammarHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  const examples = (p.examples || []).map((ex) => exampleRow(ex, code)).join('');
  return `<article class="card session-card item-grammar ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-title">${esc(p.title || 'Grammar point')}</h2>
    <p class="prose explanation">${esc(p.explanation || '')}</p>
    ${examples ? `<div class="examples"><h3 class="subhead">Examples</h3>${examples}</div>` : ''}
    ${done ? doneBanner('Grammar point seen') : doneButton('Got it')}
  </article>`;
}

function scriptHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  const sections = (p.sections || [])
    .map(
      (sec) => `<section class="script-section">
        <h3 class="subhead">${esc(sec.title || '')}</h3>
        <p class="prose">${esc(sec.body || '')}</p>
        ${(sec.examples || []).map((ex) => exampleRow(ex, code)).join('')}
      </section>`
    )
    .join('');
  return `<article class="card session-card item-script ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-title">${esc(p.title || 'Script tip')}</h2>
    ${p.description ? `<p class="muted">${esc(p.description)}</p>` : ''}
    <div class="script-sections">${sections}</div>
    ${done ? doneBanner('Script tip seen') : doneButton('Got it')}
  </article>`;
}

function exercisePendingHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const type = p.exercise_type;
  let body = '';
  if (type === 'multiple_choice') {
    body = `<div class="choice-list" role="group" aria-label="Answer choices">
      ${(p.choices || [])
        .map(
          (c) => `<button type="button" class="choice-btn" data-choice="${esc(c.key)}" aria-pressed="false">
            <span class="choice-key">${esc(c.key)}</span><span class="choice-text">${esc(c.text)}</span>
          </button>`
        )
        .join('')}
    </div>
    <div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-check disabled>${icon('check', 18)} Check answer</button></div>`;
  } else if (type === 'fill_blank') {
    const sentence = esc(p.sentence || '').replace(/___/g, '<span class="blank-slot">___</span>');
    body = `<p class="sentence">${sentence}</p>
      ${p.translation ? `<p class="muted small">${esc(p.translation)}</p>` : ''}
      ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}
      <div class="answer-row">
        <input class="input" type="text" data-answer-input placeholder="Type the missing word…" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Your answer" />
        <button type="button" class="btn btn-primary" data-check>${icon('check', 18)} Check</button>
      </div>`;
  } else if (type === 'write_short') {
    body = `${p.context ? `<p class="write-context">${esc(p.context)}</p>` : ''}
      ${p.translation ? `<p class="write-meaning"><span class="muted small">Meaning:</span> <strong>${esc(p.translation)}</strong></p>` : ''}
      ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}
      <textarea class="input textarea" rows="2" data-answer-input placeholder="Write your answer in ${esc(langMeta(code).name)}…" autocomplete="off" autocapitalize="sentences" spellcheck="false" aria-label="Your answer"></textarea>
      <div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-check>${icon('check', 18)} Check answer</button></div>`;
  } else {
    body = `<p class="muted">This exercise type isn\u2019t supported in the session view yet.</p>`;
  }
  return `<article class="card session-card item-${esc(item.kind)} ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-prompt">${esc(p.prompt || '')}</h2>
    ${body}
  </article>`;
}

function exerciseDoneHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const type = p.exercise_type;
  const ans = item.response && item.response.answer != null ? String(item.response.answer) : '';
  let given = esc(ans || '—');
  if (type === 'multiple_choice') {
    const c = (p.choices || []).find((ch) => ch.key === ans);
    if (c) given = `${esc(c.text)} <span class="muted small">(${esc(ans)})</span>`;
  }
  let extra = '';
  if (type === 'fill_blank' && p.sentence) {
    extra = `<p class="sentence">${esc(p.sentence).replace(/___/g, `<span class="blank-slot">${esc(ans || '___')}</span>`)}</p>`;
  } else if (type === 'write_short') {
    extra = `${p.context ? `<p class="write-context">${esc(p.context)}</p>` : ''}
      ${p.translation ? `<p class="write-meaning"><span class="muted small">Meaning:</span> <strong>${esc(p.translation)}</strong></p>` : ''}`;
  }
  return `<article class="card session-card item-${esc(item.kind)} ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-prompt">${esc(p.prompt || '')}</h2>
    ${extra}
    <p class="given-answer"><span class="fb-label">Your answer</span> <strong>${given}</strong></p>
    ${feedbackHtml(item.result || {}, { exerciseId: p.exercise_id, answer: ans, choices: p.choices })}
  </article>`;
}

function speakHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  const res = item.result || {};
  const target = p.target || '';
  const audioText = p.audio_text || target;
  const head = `<div class="item-head">${kindChip(item)}${langChip(code)}</div>`;
  const targetBlock = `<p class="prompt-line">${esc(p.prompt || 'Say it aloud')}</p>
    <div class="speak-target" lang="${esc(langMeta(code).tts || '')}">${esc(target)}</div>
    ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
    <p class="translation-big">${esc(p.translation || '')}</p>
    ${literalLine(p.literal)}
    ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}`;
  if (done) {
    let resultBlock = '';
    if (res.score !== null && res.score !== undefined) {
      resultBlock = `<div class="speak-done">
        <span class="pill ${res.passed ? 'pill-success' : 'pill-warn'}">${icon(res.passed ? 'check' : 'mic', 14)} Score ${esc(res.score)}/100</span>
        ${res.transcript ? `<span class="small muted">I heard: “${esc(res.transcript)}”</span>` : ''}
      </div>`;
    } else if (res.self_rating) {
      const labels = { 1: 'Again — need practice', 2: 'Good', 3: 'Easy — got it!' };
      resultBlock = `<div class="speak-done"><span class="pill pill-success">${icon('check', 14)} Self-rated: ${esc(labels[res.self_rating] || res.self_rating)}</span></div>`;
    }
    return `<article class="card session-card item-speak ${langClass(code)}">
      ${head}${targetBlock}
      <div class="audio-row">${audioBtn(audioText, code, 'Play', { small: false })}${audioBtn(audioText, code, 'Slow', { slow: true, small: false })}</div>
      ${resultBlock}
    </article>`;
  }
  return `<article class="card session-card item-speak ${langClass(code)}">
    ${head}${targetBlock}
    ${speakPracticeHtml({ langCode: code, audioText })}
  </article>`;
}

export function itemHtml(item, state) {
  switch (item.kind) {
    case 'srs':
      return srsHtml(item, state);
    case 'dialogue':
      return dialogueHtml(item);
    case 'grammar':
      return grammarHtml(item);
    case 'script':
      return scriptHtml(item);
    case 'quiz':
    case 'write':
      return item.status === 'done' ? exerciseDoneHtml(item) : exercisePendingHtml(item);
    case 'speak':
      return speakHtml(item);
    default:
      return `<article class="card session-card"><p>Unsupported item.</p></article>`;
  }
}

