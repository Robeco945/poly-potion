// Shared constants, pure helpers and HTML builders for the Core feature.
import { icon } from '../../shared/icons.js';
import { lang as langMeta, ttsLang } from '../../shared/lang.js';
import { esc, literalLine } from '../../shared/ui.js';

export const CORE_QUIZ_MODES = [
  { id: 'mixed', label: 'Mixed' },
  { id: 'meaning', label: 'Meaning' },
  { id: 'build', label: 'Build' },
  { id: 'type_meaning', label: 'Type meaning' },
  { id: 'type_target', label: 'Type word' },
];
export const TYPE_META = {
  meaning_mc: { label: 'Meaning', icon: 'phrasebook' },
  word_mc: { label: 'Which word?', icon: 'core' },
  gap_fill: { label: 'Fill the gap', icon: 'edit' },
  sentence_build: { label: 'Build the sentence', icon: 'core' },
  type_meaning: { label: 'Type meaning', icon: 'translate' },
  type_target: { label: 'Type word', icon: 'edit' },
};
const GROUP_LABELS = {
  pronouns: 'Pronouns',
  'question-words': 'Question words',
  connectors: 'Connectors',
  politeness: 'Politeness',
  'core-verbs': 'Core verbs',
  'grammar-words': 'Grammar words',
  'time-numbers': 'Time & numbers',
  'everyday-nouns': 'Everyday nouns',
  'describing-words': 'Describing words',
};
const POS_LABELS = {
  verb: 'Verb',
  noun: 'Noun',
  adjective: 'Adjective',
  adverb: 'Adverb',
  pronoun: 'Pronoun',
  preposition: 'Preposition',
  particle: 'Particle',
  connector: 'Connector',
  phrase: 'Phrase',
  number: 'Number',
  determiner: 'Determiner',
  interjection: 'Interjection',
};

export function normalizeText(value) {
  return String(value == null ? '' : value)
    .replace(/\s+/gu, ' ')
    .trim()
    .toLowerCase();
}

export function sameAnswer(a, b) {
  return normalizeText(a) === normalizeText(b);
}

export function fmtMinutes(value) {
  const n = Number(value) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

export function shuffleArray(list) {
  const arr = list.slice();
  for (let i = arr.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

function friendlyScoreLine(pct) {
  if (pct >= 85) return 'Brilliant mixing — those words are really sticking!';
  if (pct >= 60) return 'Nice mixing! Keep combining those core words.';
  if (pct >= 35) return 'Good start — a little more mixing and they\u2019ll click.';
  return 'Every try builds the pattern — give it another mix soon.';
}

export function isTypedCore(q) {
  return !!q && (q.type === 'type_meaning' || q.type === 'type_target');
}

export function groupLabel(id) {
  return GROUP_LABELS[id] || String(id || 'Words').replace(/[-_]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function audioBtn(text, code, label = 'Listen', cls = 'btn btn-secondary btn-sm') {
  const t = String(text == null ? '' : text).trim();
  if (!t) return '';
  return `<button type="button" class="${esc(cls)}" data-tts="${esc(t)}" data-lang="${esc(code)}" aria-label="${esc(label)}: ${esc(t)}">${icon('volume', 16)} <span>${esc(label)}</span></button>`;
}

function posLabel(pos) {
  const key = String(pos == null ? '' : pos).trim().toLowerCase();
  if (!key) return '';
  return POS_LABELS[key] || `${key.charAt(0).toUpperCase()}${key.slice(1)}`;
}

export function wordFormsData(w) {
  const groups = (Array.isArray(w && w.form_groups) ? w.form_groups : [])
    .map((g) => ({
      label: String(g && g.label != null ? g.label : '').trim(),
      forms: (Array.isArray(g && g.forms) ? g.forms : []).filter((f) => f && String(f.form == null ? '' : f.form).trim()),
    }))
    .filter((g) => g.forms.length);
  const examples = (Array.isArray(w && w.examples) ? w.examples : []).filter(
    (ex) =>
      ex &&
      (String(ex.target == null ? '' : ex.target).trim() || String(ex.translation == null ? '' : ex.translation).trim())
  );
  return { groups, examples };
}

function formGroupHtml(group, code) {
  const forms = group.forms
    .map((f) => {
      const form = String(f.form == null ? '' : f.form).trim();
      const label = String(f.label == null ? '' : f.label).trim();
      const roman = f.romanization == null ? '' : String(f.romanization).trim();
      const note = f.note == null ? '' : String(f.note).trim();
      const wide = Boolean(note && note.length > 24) || form.length > 18 || label.length > 16;
      return `<li class="core-form${wide ? ' is-wide' : ''}">
        <div class="core-form-head">
          <span class="core-form-label">${esc(label)}</span>
          <button type="button" class="icon-btn core-form-listen" data-tts="${esc(form)}" data-lang="${esc(code)}" aria-label="Listen to ${esc(form)}" title="Listen to ${esc(form)}">${icon('volume', 17)}</button>
        </div>
        <span class="core-form-value" lang="${esc(ttsLang(code))}">${esc(form)}</span>
        ${roman ? `<span class="core-form-roman">${esc(roman)}</span>` : ''}
        ${note ? `<span class="core-form-note">${esc(note)}</span>` : ''}
      </li>`;
    })
    .join('');
  return `<div class="core-form-group">
    <h3 class="core-form-group-title">${esc(group.label || 'Forms')}</h3>
    <ul class="core-forms-grid">${forms}</ul>
  </div>`;
}

function wordExampleHtml(ex, code) {
  const target = String(ex.target == null ? '' : ex.target).trim();
  const translation = String(ex.translation == null ? '' : ex.translation).trim();
  const roman = ex.romanization == null ? '' : String(ex.romanization).trim();
  return `<article class="core-word-example">
    <div class="core-example-main">
      ${target ? `<div class="core-example-target" lang="${esc(ttsLang(code))}">${esc(target)}</div>` : ''}
      ${roman ? `<div class="roman-line">${esc(roman)}</div>` : ''}
      ${translation ? `<div class="core-example-trans">${esc(translation)}</div>` : ''}
      ${literalLine(ex.literal)}
    </div>
    ${target ? `<div class="core-word-example-actions">${audioBtn(target, code, 'Listen')}</div>` : ''}
  </article>`;
}

export function wordFormsHtml(w, code, open) {
  const { groups, examples } = wordFormsData(w);
  if (!groups.length && !examples.length) return '';
  const formCount = groups.reduce((n, g) => n + g.forms.length, 0);
  const metaBits = [];
  if (groups.length) {
    metaBits.push(`${groups.length} group${groups.length === 1 ? '' : 's'} · ${formCount} form${formCount === 1 ? '' : 's'}`);
  }
  if (examples.length) metaBits.push(`${examples.length} example${examples.length === 1 ? '' : 's'}`);
  const pos = posLabel(w.pos);
  const groupsHtml = groups.map((g) => formGroupHtml(g, code)).join('');
  const examplesHtml = examples.length
    ? `<div class="core-word-examples-sec">
        <h3 class="core-forms-section-title">Examples</h3>
        <div class="core-word-examples">${examples.map((ex) => wordExampleHtml(ex, code)).join('')}</div>
      </div>`
    : '';
  return `<div class="core-forms-panel" id="core-forms-${esc(w.id)}" role="region" aria-label="Forms and examples: ${esc(w.word)}"${open ? '' : ' hidden'}>
    <div class="core-forms-head">
      ${pos ? `<span class="pill pill-primary core-pos-chip">${esc(pos)}</span>` : ''}
      <span class="small muted core-forms-meta">${esc(metaBits.join(' · '))}</span>
    </div>
    ${groupsHtml}
    ${examplesHtml}
  </div>`;
}

export function coreFeedbackHtml(res, type, langCode, { allowRetry = false, overridden = false } = {}) {
  if (!res) return '';
  if (type === 'type_meaning' || type === 'type_target') {
    return typedCoreFeedbackHtml(res, type, langCode, { overridden });
  }
  const ok = !!res.correct;
  const expected = Array.isArray(res.expected) ? res.expected.join(' ') : String(res.expected == null ? '' : res.expected);
  let primary = expected;
  if (type === 'sentence_build') primary = String(res.target || expected || '');
  else if (type === 'gap_fill') primary = expected;
  else if (type === 'word_mc') primary = String(res.word || expected || '');
  else if (type === 'meaning_mc') primary = String(res.expected == null ? '' : res.expected);
  const primaryLabel = type === 'sentence_build' ? 'Expected sentence' : type === 'word_mc' ? 'Correct word' : 'Answer';
  const wordLine =
    type === 'meaning_mc' && res.word
      ? `<p class="core-feedback-word"><span class="muted small">Word:</span> <strong>${esc(res.word)}</strong>${res.romanization ? ` <span class="roman-line">${esc(res.romanization)}</span>` : ''}</p>`
      : '';
  const fullLine =
    type === 'gap_fill' && res.target
      ? `<p class="core-feedback-full"><span class="muted small">Full sentence:</span> <strong>${esc(res.target)}</strong></p>`
      : '';
  const translation =
    res.translation && normalizeText(res.translation) !== normalizeText(primary)
      ? `<p class="core-feedback-trans">${esc(res.translation || '')}</p>`
      : '';
  const roman =
    res.romanization && !(type === 'meaning_mc' && wordLine)
      ? `<div class="roman-line">${esc(res.romanization)}</div>`
      : '';
  const listenText =
    type === 'meaning_mc' || type === 'word_mc'
      ? res.audio_text || res.word || res.expected || ''
      : res.target || res.audio_text || res.word || expected;
  const retryBtn = allowRetry
    ? `<button type="button" class="btn btn-secondary btn-sm" data-builder-retry>${icon('refresh', 15)} Try again</button>`
    : '';
  const listen = listenText ? audioBtn(listenText, langCode, 'Listen') : '';
  return `<div class="core-feedback ${ok ? 'is-correct' : 'is-wrong'}" role="status" aria-live="polite">
    <div class="core-feedback-head">
      <span class="core-feedback-icon">${icon(ok ? 'check' : 'x', 18)}</span>
      <strong>${ok ? 'Correct!' : 'Not quite yet'}</strong>
    </div>
    ${primary ? `<p class="core-feedback-main"><span class="muted small">${primaryLabel}:</span> <strong>${esc(primary)}</strong></p>` : ''}
    ${fullLine}
    ${wordLine}
    ${translation}
    ${roman}
    ${literalLine(res.literal)}
    ${listen || retryBtn ? `<div class="core-feedback-actions">${listen}${retryBtn}</div>` : ''}
  </div>`;
}

function typedCoreFeedbackHtml(res, type, langCode, { overridden = false } = {}) {
  if (!res) return '';
  const over = !!overridden;
  const ok = !!res.correct || over;
  const near = !!res.near_miss && !over;
  const accent = !!res.accent_hint && !over;
  let tone = 'is-wrong';
  let title = 'Not quite';
  let iconName = 'x';
  if (over) {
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
  const expected = String(res.expected == null ? res.target || res.word || '' : res.expected);
  const fullTrans = String(res.expected_full || res.translation || '');
  const wordTarget = String(res.word || res.target || '').trim();
  const lines = [];
  if (expected) {
    const langAttr = type === 'type_target' ? ` lang="${esc(ttsLang(langCode))}"` : '';
    lines.push(`<p class="core-feedback-main"><span class="muted small">Answer:</span> <strong${langAttr}>${esc(expected)}</strong></p>`);
  }
  if (fullTrans && !sameAnswer(fullTrans, expected)) {
    lines.push(`<p class="core-feedback-full"><span class="muted small">Full translation:</span> <strong>${esc(fullTrans)}</strong></p>`);
  }
  if (type === 'type_meaning' && wordTarget) {
    lines.push(`<p class="core-feedback-word"><span class="muted small">Word:</span> <strong lang="${esc(ttsLang(langCode))}">${esc(wordTarget)}</strong>${res.romanization ? ` <span class="roman-line">${esc(res.romanization)}</span>` : ''}</p>`);
  } else if (res.romanization) {
    lines.push(`<div class="roman-line">${esc(res.romanization)}</div>`);
  }
  if (res.pinyin) lines.push('<p class="core-feedback-note">Accepted: pinyin — the Hanzi answer is shown above.</p>');
  if (res.translit) lines.push(`<p class="core-feedback-note">Accepted Latin letters — the ${esc(langMeta(langCode).name)} answer is shown above.</p>`);
  if (ok && accent) lines.push('<p class="core-feedback-note">You matched it — just mind the accent marks next time.</p>');
  if (!ok && near) lines.push('<p class="core-feedback-note">You were very close — compare spelling carefully, and mind the accents.</p>');
  lines.push(literalLine(res.literal));
  const listenText = res.audio_text || wordTarget || expected;
  const listen = listenText ? audioBtn(listenText, langCode, 'Listen') : '';
  let overrideBlock = '';
  if (over) {
    overrideBlock = '<div class="words-override-row core-override-row"><span class="pill pill-success" data-count-correct-done>Counted as correct</span></div>';
  } else if (!res.correct) {
    overrideBlock = '<div class="words-override-row core-override-row"><button type="button" class="btn btn-secondary btn-sm count-correct-btn" data-count-correct>Count as correct</button></div>';
  }
  return `<div class="core-feedback ${tone}" role="status" aria-live="polite">
    <div class="core-feedback-head">
      <span class="core-feedback-icon">${icon(iconName, 18)}</span>
      <strong>${esc(title)}</strong>
    </div>
    ${lines.join('')}
    ${listen ? `<div class="core-feedback-actions">${listen}</div>` : ''}
    ${overrideBlock}
  </div>`;
}

export function builderHtml(builder, { allowRetry = false, langCode, promptText = '', promptHint = '' } = {}) {
  if (!builder) return '';
  const placedIds = new Set(builder.placed.map((t) => t.id));
  const bank = builder.tiles.filter((t) => !placedIds.has(t.id));
  const locked = builder.checked || builder.checking;
  const placed = builder.placed.length
    ? builder.placed
        .map(
          (t) =>
            `<button type="button" class="builder-token is-placed" data-builder-remove="${esc(t.id)}" ${locked ? 'disabled' : ''}>${esc(t.text)}</button>`
        )
        .join('')
    : `<span class="builder-placeholder">Tap the tiles below in the right order…</span>`;
  const tiles = bank.length
    ? bank
        .map(
          (t) =>
            `<button type="button" class="builder-tile" data-builder-add="${esc(t.id)}" ${locked ? 'disabled' : ''}>${esc(t.text)}</button>`
        )
        .join('')
    : `<span class="small muted">All tiles placed.</span>`;
  return `<div class="core-builder${builder.checked ? ' is-checked' : ''}" data-core-builder>
    ${promptText ? `<div class="core-builder-prompt"><div class="core-builder-sentence">${esc(promptText)}</div>${promptHint ? `<span class="small muted">${esc(promptHint)}</span>` : ''}</div>` : ''}
    <div class="builder-answer" role="group" aria-label="Your sentence">${placed}</div>
    <div class="builder-bank" role="group" aria-label="Word tiles">${tiles}</div>
    <div class="builder-controls">
      <button type="button" class="btn btn-secondary btn-sm" data-builder-undo ${locked || !builder.placed.length ? 'disabled' : ''}>${icon('arrowLeft', 15)} Undo</button>
      <button type="button" class="btn btn-secondary btn-sm" data-builder-clear ${locked || !builder.placed.length ? 'disabled' : ''}>${icon('x', 15)} Clear</button>
      <button type="button" class="btn btn-primary btn-sm" data-builder-check ${locked || !builder.placed.length ? 'disabled' : ''}>${builder.checking ? 'Checking…' : `${icon('check', 16)} Check`}</button>
    </div>
    ${builder.error ? `<p class="core-inline-error" role="alert">${icon('x', 15)} <span>${esc(builder.error)}</span></p>` : ''}
    ${builder.checked && builder.result ? coreFeedbackHtml(builder.result, 'sentence_build', langCode, { allowRetry }) : ''}
  </div>`;
}

export function gapSentenceHtml(sentence) {
  return esc(sentence || '').replace(/_{2,}/gu, '<span class="gap-blank">___</span>');
}

export function makeBuilderFromTiles(tiles) {
  return {
    tiles: (tiles || []).map((t, i) => ({ id: String(t.id == null ? `t${i}` : t.id), text: String(t.text == null ? '' : t.text) })),
    placed: [],
    checked: false,
    checking: false,
    result: null,
    error: '',
  };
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
  return `<div class="core-summary-score">
      <div class="core-score-big">${correct}<span class="core-score-total">/${total}</span></div>
      <div class="core-score-meta">
        <span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span>
        <span class="small muted">${esc(friendlyScoreLine(pct))}</span>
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
    </div>`;
}
