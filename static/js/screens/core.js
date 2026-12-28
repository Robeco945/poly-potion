import { api } from '../api.js';
import { ctx } from '../state.js';
import { icon } from '../icons.js';
import { LANGUAGES, lang as langMeta, langClass, ttsLang } from '../lang.js';
import { countChipsHtml, getCoreMode, getQuizCount, setCoreMode, setQuizCount, updateCountChipsDom } from '../quizprefs.js';
import {
  confirmDialog,
  esc,
  literalLine,
  showOffline,
  spinner,
  toast,
} from '../ui.js';

const CORE_QUIZ_MODES = [
  { id: 'mixed', label: 'Mixed' },
  { id: 'meaning', label: 'Meaning' },
  { id: 'build', label: 'Build' },
  { id: 'type_meaning', label: 'Type meaning' },
  { id: 'type_target', label: 'Type word' },
];
const TYPE_META = {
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

function normalizeText(value) {
  return String(value == null ? '' : value)
    .replace(/\s+/gu, ' ')
    .trim()
    .toLowerCase();
}

function sameAnswer(a, b) {
  return normalizeText(a) === normalizeText(b);
}

function fmtMinutes(value) {
  const n = Number(value) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function shuffleArray(list) {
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

function isTypedCore(q) {
  return !!q && (q.type === 'type_meaning' || q.type === 'type_target');
}

function groupLabel(id) {
  return GROUP_LABELS[id] || String(id || 'Words').replace(/[-_]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

function audioBtn(text, code, label = 'Listen', cls = 'btn btn-secondary btn-sm') {
  const t = String(text == null ? '' : text).trim();
  if (!t) return '';
  return `<button type="button" class="${esc(cls)}" data-tts="${esc(t)}" data-lang="${esc(code)}" aria-label="${esc(label)}: ${esc(t)}">${icon('volume', 16)} <span>${esc(label)}</span></button>`;
}

function posLabel(pos) {
  const key = String(pos == null ? '' : pos).trim().toLowerCase();
  if (!key) return '';
  return POS_LABELS[key] || `${key.charAt(0).toUpperCase()}${key.slice(1)}`;
}

function wordFormsData(w) {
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

function wordFormsHtml(w, code, open) {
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

function coreFeedbackHtml(res, type, langCode, { allowRetry = false, overridden = false } = {}) {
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

function builderHtml(builder, { allowRetry = false, langCode, promptText = '', promptHint = '' } = {}) {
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

function gapSentenceHtml(sentence) {
  return esc(sentence || '').replace(/_{2,}/gu, '<span class="gap-blank">___</span>');
}

export async function renderCore({ outlet, route, token }) {
  outlet.innerHTML = `<section class="screen screen-core"><div class="loading-page small-page">${spinner('Gathering your core words…')}</div></section>`;

  const knownCodes = LANGUAGES.map((l) => l.code);
  let initialLang = knownCodes.includes(route.id) ? route.id : null;
  if (!initialLang) {
    try {
      const home = await api('/api/home');
      if (!ctx.isActive(token)) return;
      ctx.home = home;
      if (home && knownCodes.includes(home.main_language)) initialLang = home.main_language;
    } catch {
      /* fall back to active/settings below */
    }
  }
  if (!ctx.isActive(token)) return;
  if (!initialLang) {
    const active =
      (ctx.settings && Array.isArray(ctx.settings.active_languages) && ctx.settings.active_languages) || knownCodes;
    initialLang = active.find((c) => knownCodes.includes(c)) || 'it';
  }

  const state = {
    lang: initialLang,
    data: null,
    loading: true,
    error: null,
    tab: 'words',
    view: 'browse',
    quizMode: getCoreMode(),
    quizCount: getQuizCount('core'),
    quiz: null,
    exampleBuild: null,
    openForms: new Set(),
  };

  function currentQuestion() {
    const q = state.quiz;
    if (!q || !q.questions || !q.questions.length) return null;
    return q.questions[q.idx] || null;
  }

  function makeBuilderFromTiles(tiles) {
    return {
      tiles: (tiles || []).map((t, i) => ({ id: String(t.id == null ? `t${i}` : t.id), text: String(t.text == null ? '' : t.text) })),
      placed: [],
      checked: false,
      checking: false,
      result: null,
      error: '',
    };
  }

  function makeQuizBuilder(q) {
    return makeBuilderFromTiles((q && q.tiles) || []);
  }

  function findExample(id) {
    const patterns = (state.data && state.data.patterns) || [];
    for (const p of patterns) {
      for (const ex of p.examples || []) {
        if (ex.id === id) return ex;
      }
    }
    return null;
  }

  async function loadCore(langCode) {
    state.lang = langCode;
    state.loading = true;
    state.error = null;
    state.exampleBuild = null;
    state.openForms = new Set();
    draw();
    try {
      const data = await api(`/api/core?lang=${encodeURIComponent(langCode)}`);
      if (!ctx.isActive(token)) return;
      state.data = data;
      state.lang = langCode;
      state.loading = false;
      state.error = null;
      state.view = 'browse';
      state.quiz = null;
      try {
        history.replaceState(null, '', `#/core/${encodeURIComponent(langCode)}`);
      } catch {
        /* ignore */
      }
      draw();
    } catch (err) {
      if (!ctx.isActive(token)) return;
      state.loading = false;
      state.error = err || { message: 'Could not load the core words. Please try again.' };
      draw();
    }
  }

  function wordCardHtml(w, code) {
    const saved = !!w.saved_to_srs;
    const formsOpen = state.openForms.has(w.id);
    const forms = wordFormsData(w);
    const hasForms = forms.groups.length > 0 || forms.examples.length > 0;
    const formsToggle = hasForms
      ? `<button type="button" class="btn btn-secondary btn-sm core-forms-toggle${formsOpen ? ' is-open' : ''}" id="core-forms-btn-${esc(w.id)}" data-core-forms-toggle="${esc(w.id)}" aria-expanded="${formsOpen}" aria-controls="core-forms-${esc(w.id)}" aria-label="${formsOpen ? 'Hide' : 'Show'} forms of ${esc(w.word)}">${icon('chevronRight', 16, 'core-forms-chevron')} <span>Forms</span></button>`
      : '';
    return `<article class="card core-word-card" data-core-word="${esc(w.id)}">
      <div class="core-word-main">
        <div class="core-word-top">
          <strong class="core-word-text" lang="${esc(ttsLang(code))}">${esc(w.word)}</strong>
          ${w.romanization ? `<span class="core-word-roman">${esc(w.romanization)}</span>` : ''}
        </div>
        <div class="core-word-trans">${esc(w.translation)}</div>
        ${literalLine(w.literal)}
      </div>
      <div class="core-word-actions">
        ${audioBtn(w.audio_text || w.word, code, 'Listen', 'btn btn-secondary btn-sm core-listen-btn')}
        ${formsToggle}
        <button type="button" class="btn btn-secondary btn-sm core-save-btn${saved ? ' is-on' : ''}" data-core-save="${esc(w.id)}" aria-pressed="${saved}" aria-label="${saved ? 'Remove from reviews' : 'Add to SRS'}: ${esc(w.word)}">${icon(saved ? 'check' : 'plus', 16)} <span>${saved ? 'In reviews' : 'Add to SRS'}</span></button>
      </div>
      ${wordFormsHtml(w, code, formsOpen)}
    </article>`;
  }

  function exampleHtml(ex, code) {
    const open = !!(state.exampleBuild && state.exampleBuild.exId === ex.id);
    return `<div class="core-example${open ? ' is-building' : ''}" data-core-example="${esc(ex.id)}">
      <div class="core-example-main">
        <div class="core-example-target" lang="${esc(ttsLang(code))}">${esc(ex.target || '')}</div>
        ${ex.romanization ? `<div class="roman-line">${esc(ex.romanization)}</div>` : ''}
        <div class="core-example-trans">${esc(ex.translation || '')}</div>
        ${literalLine(ex.literal)}
      </div>
      <div class="core-example-actions">
        ${audioBtn(ex.target || '', code, 'Listen')}
        <button type="button" class="btn btn-secondary btn-sm core-build-btn${open ? ' is-on' : ''}" data-core-build="${esc(ex.id)}" aria-pressed="${open}">${icon('edit', 16)} <span>${open ? 'Building…' : 'Build this'}</span></button>
      </div>
      ${open ? builderHtml(state.exampleBuild, { allowRetry: true, langCode: code, promptText: ex.translation || 'Build this sentence', promptHint: 'Tap the tiles in order, then Check' }) : ''}
    </div>`;
  }

  function wordsHtml() {
    const d = state.data;
    const code = d.lang || state.lang;
    const words = d.words || [];
    const groups = (d.groups || []).filter((g) => groupCount(g, words) > 0);
    if (!words.length) {
      return `<div class="card empty-inline"><p class="muted">Core words for this language aren’t available yet.</p></div>`;
    }
    return groups
      .map((g) => {
        const list = words.filter((w) => w.group === g.id);
        return `<section class="core-group" data-askable data-ask-lang="${esc(code)}" data-ask-source="${esc(`Core: ${g.label || groupLabel(g.id)}`)}">
          <div class="core-group-head">
            <h2 class="core-group-title">${esc(g.label || groupLabel(g.id))}</h2>
            <span class="pill pill-muted">${list.length} word${list.length === 1 ? '' : 's'}</span>
          </div>
          <div class="core-word-grid">${list.map((w) => wordCardHtml(w, code)).join('')}</div>
        </section>`;
      })
      .join('');
  }

  function groupCount(g, words) {
    if (typeof g.count === 'number' && g.count > 0) return g.count;
    return words.filter((w) => w.group === g.id).length;
  }

  function patternsHtml() {
    const d = state.data;
    const code = d.lang || state.lang;
    const patterns = d.patterns || [];
    if (!patterns.length) {
      return `<div class="card empty-inline"><p class="muted">Sentence patterns for this language aren’t available yet.</p></div>`;
    }
    return patterns
      .map(
        (p) => `<article class="card core-pattern-card" data-core-pattern="${esc(p.id)}" data-askable data-ask-lang="${esc(code)}" data-ask-source="${esc(`Core: ${p.title || 'Pattern'}`)}">
          <div class="core-pattern-head">
            <h3 class="core-pattern-title">${esc(p.title || 'Pattern')}</h3>
            ${p.formula ? `<span class="core-formula">${esc(p.formula)}</span>` : ''}
          </div>
          ${p.grammar_note ? `<p class="prose core-pattern-note">${esc(p.grammar_note)}</p>` : ''}
          <div class="core-examples">
            ${(p.examples || []).map((ex) => exampleHtml(ex, code)).join('')}
          </div>
        </article>`
      )
      .join('');
  }

  function langRowHtml() {
    return `<div class="chip-row core-lang-row" role="group" aria-label="Core language">
      ${LANGUAGES.map((l) => {
        const on = l.code === state.lang;
        return `<button type="button" class="chip chip-btn ${langClass(l.code)}${on ? ' is-active' : ''}" data-core-lang="${l.code}" aria-pressed="${on}" ${state.loading ? 'disabled' : ''}><span class="lang-dot" aria-hidden="true"></span>${esc(l.name)}</button>`;
      }).join('')}
    </div>`;
  }

  function coreHeaderHtml() {
    return `<div class="screen-head core-head">
      <div class="core-head-text">
        <p class="eyebrow">Core 100 · mix &amp; match</p>
        <h1 class="screen-title">Core 100</h1>
        <p class="screen-sub">The 100 words that build most everyday sentences — mix &amp; match them into your own.</p>
      </div>
    </div>`;
  }

  function coreModeLabel() {
    const found = CORE_QUIZ_MODES.find((m) => m.id === state.quizMode);
    return (found || CORE_QUIZ_MODES[0]).label;
  }

  function coreQuizSetupHtml() {
    const hasData = !!(state.data && !state.loading);
    return `<div class="card core-quiz-setup">
      <div class="chip-row core-mode-row" role="group" aria-label="Quiz mode">
        ${CORE_QUIZ_MODES.map((m) => {
          const on = state.quizMode === m.id;
          return `<button type="button" class="chip chip-btn core-mode-chip${on ? ' is-active' : ''}" data-core-mode="${m.id}" aria-pressed="${on}"${hasData ? '' : ' disabled'}>${m.label}</button>`;
        }).join('')}
      </div>
      ${countChipsHtml('core', state.quizCount, { disabled: !hasData })}
      <div class="core-quiz-setup-actions">
        <button type="button" class="btn btn-primary btn-lg core-quiz-cta" data-core-quiz-start ${hasData ? '' : 'disabled'}>
          ${icon('sparkles', 18)} <span>Mix &amp; Match quiz</span>
        </button>
        <span class="small muted core-quiz-setup-summary">${esc(state.quizCount)} questions · ${esc(coreModeLabel())}</span>
      </div>
    </div>`;
  }

  function browseHtml() {
    if (state.loading) {
      return `<section class="screen screen-core">
        ${coreHeaderHtml()}
        ${langRowHtml()}
        ${coreQuizSetupHtml()}
        <div class="card core-loading-card">${spinner('Loading Core 100…')}</div>
      </section>`;
    }
    if (state.error) {
      const msg = (state.error && state.error.message) || 'Could not load the core words.';
      return `<section class="screen screen-core">
        ${coreHeaderHtml()}
        ${langRowHtml()}
        ${coreQuizSetupHtml()}
        <div class="card core-error-card error-card" role="alert">
          <div class="error-icon">${icon('x', 22)}</div>
          <div>
            <h2>Couldn’t load Core 100</h2>
            <p class="muted">${esc(msg)}</p>
            <div class="core-error-actions">
              <button type="button" class="btn btn-secondary" data-core-retry>${icon('refresh', 17)} Try again</button>
              <a class="btn btn-secondary" href="#/home">${icon('home', 17)} Home</a>
            </div>
          </div>
        </div>
      </section>`;
    }
    const d = state.data || {};
    const counts = d.counts || {};
    const wordCount = Number(counts.words != null ? counts.words : d.total) || 0;
    const patternCount = Number(counts.patterns != null ? counts.patterns : (d.patterns || []).length) || 0;
    const groupCountN = (d.groups || []).filter((g) => groupCount(g, d.words || []) > 0).length;
    const countsLine = `${wordCount} word${wordCount === 1 ? '' : 's'} · ${groupCountN} group${groupCountN === 1 ? '' : 's'} · ${patternCount} pattern${patternCount === 1 ? '' : 's'}`;
    const tabs = `<div class="core-tabs-row">
      <div class="core-tabs" role="tablist" aria-label="Core views">
        <button type="button" class="core-tab${state.tab === 'words' ? ' is-active' : ''}" role="tab" aria-selected="${state.tab === 'words'}" aria-controls="core-tab-panel" tabindex="${state.tab === 'words' ? '0' : '-1'}" data-core-tab="words">${icon('list', 16)} <span>Words</span><span class="core-tab-count">${wordCount}</span></button>
        <button type="button" class="core-tab${state.tab === 'patterns' ? ' is-active' : ''}" role="tab" aria-selected="${state.tab === 'patterns'}" aria-controls="core-tab-panel" tabindex="${state.tab === 'patterns' ? '0' : '-1'}" data-core-tab="patterns">${icon('core', 16)} <span>Patterns</span><span class="core-tab-count">${patternCount}</span></button>
      </div>
      <span class="small muted core-counts">${esc(countsLine)}</span>
    </div>`;
    return `<section class="screen screen-core">
      ${coreHeaderHtml()}
      ${langRowHtml()}
      ${coreQuizSetupHtml()}
      ${tabs}
      <div id="core-tab-panel" role="tabpanel" class="core-tab-panel core-tab-${esc(state.tab)}">
        ${state.tab === 'words' ? wordsHtml() : patternsHtml()}
      </div>
    </section>`;
  }

  function optionsHtml(q, quiz) {
    const entries = Object.entries(q.options || {});
    const checked = !!quiz.checked;
    const result = quiz.result;
    return `<div class="core-options" role="group" aria-label="Answer choices">
      ${entries
        .map(([key, text]) => {
          const selected = quiz.selectedKey === key;
          const isCorrectOption = checked && result && sameAnswer(text, result.expected);
          const isWrongPick = checked && selected && result && !result.correct;
          const cls = `core-option${selected ? ' is-selected' : ''}${isCorrectOption ? ' is-correct' : ''}${isWrongPick ? ' is-wrong' : ''}`;
          return `<button type="button" class="${cls}" data-core-option="${esc(key)}" aria-pressed="${selected}" ${checked || quiz.checking ? 'disabled' : ''}>
            <span class="core-option-key">${esc(String(key).toUpperCase())}</span>
            <span class="core-option-text">${esc(text)}</span>
            ${isCorrectOption ? `<span class="core-option-mark is-ok">${icon('check', 17)}</span>` : ''}
            ${isWrongPick ? `<span class="core-option-mark is-bad">${icon('x', 17)}</span>` : ''}
          </button>`;
        })
        .join('')}
    </div>`;
  }

  function typedInputHtml(q, quiz) {
    const code = quiz.lang;
    const lm = langMeta(code);
    const placeholder =
      q.type === 'type_meaning'
        ? 'Type the meaning in English…'
        : code === 'ru'
          ? 'Type in Russian — Cyrillic or Latin…'
          : code === 'uk'
            ? 'Type in Ukrainian — Cyrillic or Latin…'
            : code === 'zh'
              ? 'Type in Chinese (Hanzi or pinyin)…'
              : `Type in ${lm.name}…`;
    if (quiz.checked) {
      const shown = quiz.typedSnapshot != null ? quiz.typedSnapshot : quiz.answer;
      return `<p class="given-answer core-given-answer"><span class="fb-label">Your answer</span> <strong>${esc(shown || '—')}</strong></p>`;
    }
    let hintHtml = '';
    if (q.type === 'type_target' && (code === 'ru' || code === 'uk')) {
      hintHtml = `<p class="muted small drill-translit-hint core-typed-hint">No Cyrillic keyboard? Latin letters work too — e.g. ${code === 'uk' ? 'ya ne znaiu' : 'ya ne znayu'}.</p>`;
    } else if (q.type === 'type_target' && code === 'zh') {
      hintHtml = '<p class="muted small drill-translit-hint core-typed-hint">Type in Hanzi or pinyin — pinyin without tone marks works too.</p>';
    }
    return `<div class="core-typed-input-row"><input type="text" class="input core-typed-input" data-core-answer value="${esc(quiz.answer || '')}" placeholder="${esc(placeholder)}" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${esc(q.type === 'type_meaning' ? 'Type the meaning in English' : `Type the word in ${lm.name}`)}"${quiz.checking ? ' disabled' : ''} /></div>${hintHtml}`;
  }

  function questionPromptHtml(q, quiz) {
    const p = q.prompt || {};
    const code = quiz.lang;
    const meta = TYPE_META[q.type] || { label: 'Quiz', icon: 'sparkles' };
    const kindChip = `<div class="core-quiz-kind"><span class="kind-chip">${icon(meta.icon, 15)} ${esc(meta.label)}</span>${q.type === 'meaning_mc' || q.type === 'word_mc' || q.type === 'gap_fill' ? '' : ''}</div>`;
    if (q.type === 'meaning_mc') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <div class="core-quiz-word" lang="${esc(ttsLang(code))}">${esc(p.word || '')}</div>
        ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
        ${p.audio_text || p.word ? `<div class="core-quiz-audio">${audioBtn(p.audio_text || p.word, code, 'Listen')}</div>` : ''}
        <p class="core-quiz-ask">What does this mean?</p>
      </div>`;
    }
    if (q.type === 'word_mc') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <p class="core-quiz-ask">Which word means this?</p>
        <div class="core-prompt-translation">${esc(p.translation || '')}</div>
        ${p.group ? `<span class="pill pill-muted core-quiz-group">${esc(groupLabel(p.group))}</span>` : ''}
      </div>`;
    }
    if (q.type === 'type_meaning') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <div class="core-quiz-word" lang="${esc(ttsLang(code))}">${esc(p.word || '')}</div>
        ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
        ${p.audio_text || p.word ? `<div class="core-quiz-audio">${audioBtn(p.audio_text || p.word, code, 'Listen')}</div>` : ''}
        <p class="core-quiz-ask">Type the meaning in English</p>
      </div>`;
    }
    if (q.type === 'type_target') {
      return `${kindChip}<div class="core-quiz-prompt core-prompt-center">
        <p class="core-quiz-ask">Type the word in ${esc(langMeta(code).name)}</p>
        <div class="core-prompt-translation">${esc(p.translation || '')}</div>
        ${p.group ? `<span class="pill pill-muted core-quiz-group">${esc(groupLabel(p.group))}</span>` : ''}
      </div>`;
    }
    if (q.type === 'gap_fill') {
      return `${kindChip}<div class="core-quiz-prompt">
        <p class="core-quiz-ask">Fill in the missing word</p>
        <div class="core-gap-sentence" lang="${esc(ttsLang(code))}">${gapSentenceHtml(p.sentence || '')}</div>
        ${p.translation ? `<div class="core-gap-trans">${esc(p.translation)}</div>` : ''}
      </div>`;
    }
    if (q.type === 'sentence_build') {
      return `${kindChip}<div class="core-quiz-prompt core-build-prompt">
        <p class="core-quiz-ask">Build the sentence</p>
        ${builderHtml(quiz.builder, {
          allowRetry: false,
          langCode: code,
          promptText: p.translation || '',
          promptHint: `Tap the tiles in order${p.word_count ? ` · ${p.word_count} word${Number(p.word_count) === 1 ? '' : 's'}` : ''}`,
        })}
      </div>`;
    }
    return kindChip;
  }

  function quizTopHtml({ title, step, total, progress, eyebrow = 'Mix & Match', backLabel = 'Leave quiz' }) {
    return `<div class="core-quiz-top">
      <button type="button" class="icon-btn core-back-btn" data-core-back aria-label="${esc(backLabel)}" title="${esc(backLabel)}">${icon('arrowLeft', 20)}</button>
      <div class="core-quiz-heading">
        <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(state.quiz ? state.quiz.lang : state.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(langMeta(state.quiz ? state.quiz.lang : state.lang).name)}</span> <span>${esc(eyebrow)}</span></p>
        <h1 class="core-quiz-title">${esc(title)}</h1>
      </div>
    </div>
    ${step && total ? `<div class="core-quiz-progress" role="progressbar" aria-valuemin="1" aria-valuemax="${esc(total)}" aria-valuenow="${esc(step)}" aria-label="Quiz progress"><div class="core-quiz-progress-fill" style="width:${Math.round((Number(step) / Math.max(1, Number(total))) * 100)}%"></div></div>` : ''}`;
  }

  function quizHtml() {
    const quiz = state.quiz;
    if (!quiz) return browseHtml();
    const lm = langMeta(quiz.lang);
    if (quiz.loading) {
      return `<section class="screen screen-core core-quiz-view">
        <div class="core-quiz-top">
          <button type="button" class="icon-btn core-back-btn" data-core-back aria-label="Back to Core" title="Back to Core">${icon('arrowLeft', 20)}</button>
          <div class="core-quiz-heading">
            <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(quiz.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Mix &amp; Match</span></p>
            <h1 class="core-quiz-title">Mix &amp; Match quiz</h1>
          </div>
        </div>
        <div class="card core-quiz-card core-loading-card">${spinner('Mixing your questions…')}</div>
      </section>`;
    }
    if (quiz.fatal) {
      return `<section class="screen screen-core core-quiz-view">
        <div class="core-quiz-top">
          <button type="button" class="icon-btn core-back-btn" data-core-back aria-label="Back to Core" title="Back to Core">${icon('arrowLeft', 20)}</button>
          <div class="core-quiz-heading">
            <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(quiz.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Mix &amp; Match</span></p>
            <h1 class="core-quiz-title">Mix &amp; Match quiz</h1>
          </div>
        </div>
        <div class="card core-quiz-card core-error-card error-card" role="alert">
          <div class="error-icon">${icon('x', 22)}</div>
          <div>
            <h2>Couldn’t start the quiz</h2>
            <p class="muted">${esc(quiz.error || 'Not enough core content yet for this language — pick another language.')}</p>
            <div class="core-error-actions">
              ${quiz.errorCode !== 'core_pool_too_small' ? `<button type="button" class="btn btn-secondary" data-quiz-retry>${icon('refresh', 17)} Try again</button>` : ''}
              <button type="button" class="btn btn-secondary" data-core-back>${icon('core', 17)} Back to Core</button>
            </div>
          </div>
        </div>
      </section>`;
    }
    if (quiz.completing) {
      return `<section class="screen screen-core core-quiz-view">
        <div class="core-quiz-top">
          <button type="button" class="icon-btn core-back-btn" data-core-back disabled aria-label="Saving result" title="Saving result">${icon('arrowLeft', 20)}</button>
          <div class="core-quiz-heading">
            <p class="eyebrow core-quiz-eyebrow"><span class="lang-chip ${langClass(quiz.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span> <span>Mix &amp; Match</span></p>
            <h1 class="core-quiz-title">Saving your result…</h1>
          </div>
        </div>
        <div class="card core-quiz-card core-loading-card">${spinner('Saving your result…')}</div>
      </section>`;
    }
    if (quiz.summary) return summaryHtml();
    if (quiz.completeError) return completeErrorHtml();
    const q = currentQuestion();
    const total = quiz.questions.length;
    if (!q) {
      return `<section class="screen screen-core core-quiz-view"><div class="card core-quiz-card error-card" role="alert"><p class="muted">No question to show.</p><button type="button" class="btn btn-secondary" data-core-back>Back to Core</button></div></section>`;
    }
    const isLast = quiz.idx >= total - 1;
    const nextLabel = isLast ? 'See results' : 'Next';
    const typed = isTypedCore(q);
    const checkDisabled = typed
      ? !String(quiz.answer || '').trim() || quiz.checked || quiz.checking
      : !quiz.selectedKey || quiz.checked || quiz.checking;
    const footer = `<div class="core-quiz-footer">
      ${
        q.type !== 'sentence_build'
          ? `<button type="button" class="btn btn-primary btn-lg core-check-btn" data-core-check ${checkDisabled ? 'disabled' : ''}>${quiz.checking ? 'Checking…' : `${icon('check', 18)} Check`}</button>`
          : ''
      }
      ${
        quiz.checked
          ? `<button type="button" class="btn btn-primary btn-lg core-next-btn" data-core-next>${esc(nextLabel)} ${icon(isLast ? 'check' : 'arrowRight', 18)}</button>`
          : ''
      }
    </div>`;
    const feedback =
      q.type !== 'sentence_build' && quiz.checked && quiz.result
        ? coreFeedbackHtml(quiz.result, q.type, quiz.lang, { allowRetry: false, overridden: typed && quiz.overridden })
        : '';
    const errBlock = quiz.checkError
      ? `<p class="core-inline-error" role="alert">${icon('x', 15)} <span>${esc(quiz.checkError)}</span></p>`
      : '';
    return `<section class="screen screen-core core-quiz-view">
      ${quizTopHtml({ title: `Question ${quiz.idx + 1} of ${total}`, step: quiz.idx + 1, total })}
      <div class="card core-quiz-card">
        ${questionPromptHtml(q, quiz)}
        ${q.type === 'sentence_build' ? '' : typed ? typedInputHtml(q, quiz) : optionsHtml(q, quiz)}
        ${feedback}
        ${errBlock}
        ${footer}
      </div>
    </section>`;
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

  function summaryHtml() {
    const quiz = state.quiz;
    const s = quiz.summary;
    return `<section class="screen screen-core core-quiz-view">
      ${quizTopHtml({ title: 'Quiz complete', eyebrow: 'Mix & Match', backLabel: 'Back to Core' })}
      <div class="card core-quiz-card core-summary-card">
        ${summaryStatsHtml(s)}
        <p class="core-summary-note small muted">${icon('sparkles', 15)} Progress and minutes are saved on your desktop — your daily session and Progress screen will include this quiz.</p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-core-play-again>${icon('refresh', 18)} Play again</button>
          <button type="button" class="btn btn-secondary btn-lg" data-core-back>${icon('core', 18)} Back to Core</button>
          <a class="btn btn-secondary btn-lg" href="#/home">${icon('home', 18)} Home</a>
        </div>
      </div>
    </section>`;
  }

  function completeErrorHtml() {
    const quiz = state.quiz;
    const total = quiz.questions.length;
    const pct = total ? Math.round((quiz.correctCount / total) * 100) : 0;
    return `<section class="screen screen-core core-quiz-view">
      ${quizTopHtml({ title: 'Quiz results', eyebrow: 'Mix & Match', backLabel: 'Back to Core' })}
      <div class="card core-quiz-card core-summary-card">
        <div class="core-summary-score">
          <div class="core-score-big">${quiz.correctCount}<span class="core-score-total">/${total}</span></div>
          <div class="core-score-meta"><span class="pill ${pct >= 60 ? 'pill-success' : 'pill-warn'}">${pct}% correct</span></div>
        </div>
        <p class="core-inline-error" role="alert">${icon('x', 16)} <span>${esc(quiz.completeError || 'Could not save your quiz result.')}</span></p>
        <div class="core-summary-actions">
          <button type="button" class="btn btn-primary btn-lg" data-core-retry-complete>${icon('refresh', 18)} Retry saving result</button>
          <button type="button" class="btn btn-secondary btn-lg" data-core-back>${icon('core', 18)} Back to Core</button>
        </div>
      </div>
    </section>`;
  }

  function draw({ preserveScroll = false } = {}) {
    const y = preserveScroll ? window.scrollY : 0;
    if (state.loading && !state.data && state.view === 'browse') {
      outlet.innerHTML = `<section class="screen screen-core"><div class="loading-page small-page">${spinner('Gathering your core words…')}</div></section>`;
      return;
    }
    outlet.innerHTML = state.view === 'quiz' ? quizHtml() : browseHtml();
    bindScreen();
    if (preserveScroll) window.scrollTo(0, y);
  }

  async function toggleSave(btn) {
    const id = btn.getAttribute('data-core-save');
    const word = state.data && (state.data.words || []).find((w) => w.id === id);
    if (!word) return;
    if (btn.dataset.busy === '1') return;
    btn.dataset.busy = '1';
    btn.disabled = true;
    try {
      const res = await api(`/api/core/words/${encodeURIComponent(id)}/save`, { method: 'POST' });
      if (!ctx.isActive(token)) return;
      const saved = !!(res && res.saved_to_srs);
      word.saved_to_srs = saved;
      btn.classList.toggle('is-on', saved);
      btn.setAttribute('aria-pressed', String(saved));
      btn.setAttribute('aria-label', `${saved ? 'Remove from reviews' : 'Add to SRS'}: ${word.word}`);
      btn.innerHTML = `${icon(saved ? 'check' : 'plus', 16)} <span>${saved ? 'In reviews' : 'Add to SRS'}</span>`;
      toast(saved ? 'Added to your reviews' : 'Removed from your reviews', saved ? 'success' : 'info', 2200);
    } catch (err) {
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not update your reviews', 'error');
    } finally {
      btn.dataset.busy = '';
      if (btn.isConnected) btn.disabled = false;
    }
  }

  function startExampleBuild(exId) {
    if (state.exampleBuild && state.exampleBuild.exId === exId) {
      state.exampleBuild = null;
      draw({ preserveScroll: true });
      return;
    }
    const ex = findExample(exId);
    if (!ex || !Array.isArray(ex.tokens) || !ex.tokens.length) return;
    const tiles = shuffleArray(ex.tokens.map((text, i) => ({ id: `ex-${i}`, text: String(text) })));
    state.exampleBuild = {
      exId,
      tiles,
      placed: [],
      checked: false,
      checking: false,
      result: null,
      error: '',
    };
    draw({ preserveScroll: true });
  }

  function activeBuilder() {
    if (state.quiz && state.quiz.builder && currentQuestion() && currentQuestion().type === 'sentence_build') {
      return { builder: state.quiz.builder, quiz: state.quiz };
    }
    return { builder: state.exampleBuild, quiz: null };
  }

  async function checkQuizChoice() {
    const quiz = state.quiz;
    const q = currentQuestion();
    if (!quiz || !q || q.type === 'sentence_build' || quiz.checked || quiz.checking) return;
    if (!quiz.selectedKey) return;
    const choiceText = q.options ? q.options[quiz.selectedKey] : null;
    if (choiceText == null) return;
    const qid = q.qid;
    quiz.checking = true;
    quiz.checkError = '';
    draw({ preserveScroll: true });
    try {
      const res = await api('/api/core/check', {
        method: 'POST',
        body: { lang: quiz.lang, type: q.type, ref_id: q.ref_id, choice_text: String(choiceText) },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checked = true;
      quiz.result = res;
      if (res && res.correct) quiz.correctCount += 1;
      if (q.type === 'meaning_mc' || q.type === 'word_mc') {
        quiz.wordResults.push({ kind: 'core_word', ref_id: q.ref_id, correct: !!(res && res.correct) });
      }
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checkError = (err && err.message) || 'Could not check that answer — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function checkQuizTyped() {
    const quiz = state.quiz;
    const q = currentQuestion();
    if (!quiz || !q || !isTypedCore(q) || quiz.checked || quiz.checking) return;
    const answer = String(quiz.answer || '').trim();
    if (!answer) {
      toast('Type your answer first', 'info');
      return;
    }
    const qid = q.qid;
    quiz.checking = true;
    quiz.checkError = '';
    draw({ preserveScroll: true });
    try {
      const res = await api('/api/core/check', {
        method: 'POST',
        body: { lang: quiz.lang, type: q.type, ref_id: q.ref_id, answer },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checked = true;
      quiz.typedSnapshot = answer;
      quiz.result = res;
      if (res && res.correct) quiz.correctCount += 1;
      quiz.wordResults.push({ kind: 'core_word', ref_id: q.ref_id, correct: !!(res && res.correct) });
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz || !currentQuestion() || currentQuestion().qid !== qid) return;
      quiz.checking = false;
      quiz.checkError = (err && err.message) || 'Could not check that answer — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function checkBuilder(builder, quizRef, refId, qid) {
    if (!builder || builder.checked || builder.checking || !builder.placed.length) return;
    const isQuiz = !!quizRef;
    const lang = isQuiz ? quizRef.lang : state.lang;
    const tokens = builder.placed.map((t) => t.text);
    builder.checking = true;
    builder.error = '';
    draw({ preserveScroll: true });
    try {
      const res = await api('/api/core/check', {
        method: 'POST',
        body: { lang, type: 'sentence_build', ref_id: refId, tokens },
      });
      if (!ctx.isActive(token)) return;
      if (isQuiz) {
        if (state.quiz !== quizRef || !currentQuestion() || currentQuestion().qid !== qid) return;
      } else if (state.exampleBuild !== builder) return;
      builder.checking = false;
      builder.checked = true;
      builder.result = res;
      if (isQuiz) {
        quizRef.checked = true;
        quizRef.result = res;
        if (res && res.correct) quizRef.correctCount += 1;
      }
      draw({ preserveScroll: true });
    } catch (err) {
      if (!ctx.isActive(token)) return;
      if (isQuiz) {
        if (state.quiz !== quizRef || !currentQuestion() || currentQuestion().qid !== qid) return;
      } else if (state.exampleBuild !== builder) return;
      builder.checking = false;
      builder.error = (err && err.message) || 'Could not check that sentence — try again.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function startQuiz(langCode) {
    state.view = 'quiz';
    state.exampleBuild = null;
    const quiz = {
      lang: langCode,
      loading: true,
      fatal: false,
      error: '',
      errorCode: '',
      questions: [],
      idx: 0,
      selectedKey: null,
      answer: '',
      overridden: false,
      typedSnapshot: null,
      checked: false,
      checking: false,
      result: null,
      checkError: '',
      builder: null,
      correctCount: 0,
      wordResults: [],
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
        `/api/core/quiz?lang=${encodeURIComponent(langCode)}&count=${encodeURIComponent(state.quizCount)}&mode=${encodeURIComponent(state.quizMode)}`
      );
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.loading = false;
      quiz.questions = Array.isArray(res.questions) ? res.questions : [];
      quiz.startedAt = Date.now();
      if (!quiz.questions.length) {
        quiz.fatal = true;
        quiz.error = 'No quiz questions are available yet for this language.';
        draw();
        return;
      }
      quiz.builder = quiz.questions[0].type === 'sentence_build' ? makeQuizBuilder(quiz.questions[0]) : null;
      draw();
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.loading = false;
      quiz.fatal = true;
      const code = (err && err.code) || '';
      quiz.errorCode = code;
      quiz.error =
        code === 'core_pool_too_small' || (err && err.status === 409)
          ? 'Not enough core content yet for this language — pick another language.'
          : (err && err.message) || 'Could not start the quiz — try again.';
      draw();
    }
  }

  function advanceQuestion() {
    const quiz = state.quiz;
    if (!quiz || !quiz.checked || quiz.checking || quiz.completing) return;
    if (quiz.idx < quiz.questions.length - 1) {
      quiz.idx += 1;
      quiz.selectedKey = null;
      quiz.answer = '';
      quiz.overridden = false;
      quiz.typedSnapshot = null;
      quiz.checked = false;
      quiz.checking = false;
      quiz.result = null;
      quiz.checkError = '';
      quiz.builder = quiz.questions[quiz.idx].type === 'sentence_build' ? makeQuizBuilder(quiz.questions[quiz.idx]) : null;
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
      const res = await api('/api/core/quiz/complete', {
        method: 'POST',
        body: { lang: quiz.lang, total, correct, seconds, results: quiz.wordResults },
      });
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.completing = false;
      quiz.summary = { ...(res || {}), total, correct, seconds };
      draw();
      window.scrollTo(0, 0);
    } catch (err) {
      if (!ctx.isActive(token) || state.quiz !== quiz) return;
      quiz.completing = false;
      quiz.completeError = (err && err.message) || 'Could not save your quiz result.';
      if (err && err.network) showOffline();
      draw({ preserveScroll: true });
    }
  }

  async function leaveQuizOrCore() {
    const quiz = state.quiz;
    if (!quiz) {
      ctx.navigate('#/home');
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
    const progressed =
      quiz.idx > 0 ||
      quiz.checked ||
      !!quiz.selectedKey ||
      !!(quiz.builder && quiz.builder.placed.length) ||
      String(quiz.answer || '').trim().length > 0 ||
      quiz.completing;
    if (!progressed) {
      state.quiz = null;
      state.view = 'browse';
      draw();
      window.scrollTo(0, 0);
      return;
    }
    const ok = await confirmDialog({
      title: 'Leave quiz?',
      message: 'Your progress in this quiz won’t be saved unless you finish it.',
      confirmLabel: 'Leave quiz',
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
    const root = outlet.querySelector('.screen-core');
    if (!root) return;
    root.addEventListener('click', async (e) => {
      const t = e.target;
      if (!t || !t.closest) return;
      const langBtn = t.closest('[data-core-lang]');
      if (langBtn) {
        if (state.loading || state.view === 'quiz') return;
        const code = langBtn.getAttribute('data-core-lang');
        if (code && code !== state.lang) loadCore(code);
        return;
      }
      const tabBtn = t.closest('[data-core-tab]');
      if (tabBtn) {
        if (state.loading || state.view === 'quiz') return;
        const tab = tabBtn.getAttribute('data-core-tab') === 'patterns' ? 'patterns' : 'words';
        if (tab === state.tab) return;
        state.tab = tab;
        state.exampleBuild = null;
        draw();
        window.scrollTo(0, 0);
        return;
      }
      if (t.closest('[data-core-retry]')) {
        loadCore(state.lang);
        return;
      }
      const modeChip = t.closest('[data-core-mode]');
      if (modeChip) {
        if (modeChip.disabled || state.loading || state.view === 'quiz') return;
        const modeId = modeChip.getAttribute('data-core-mode');
        if (!CORE_QUIZ_MODES.some((m) => m.id === modeId)) return;
        state.quizMode = modeId;
        setCoreMode(modeId);
        const setup = modeChip.closest('.core-quiz-setup') || root;
        setup.querySelectorAll('.core-mode-chip').forEach((btn) => {
          const on = btn.getAttribute('data-core-mode') === state.quizMode;
          btn.classList.toggle('is-active', on);
          btn.setAttribute('aria-pressed', String(on));
        });
        const summary = setup.querySelector('.core-quiz-setup-summary');
        if (summary) summary.textContent = `${state.quizCount} questions · ${coreModeLabel()}`;
        return;
      }
      const countChip = t.closest('[data-core-count]');
      if (countChip) {
        if (countChip.disabled || state.loading || state.view === 'quiz') return;
        state.quizCount = setQuizCount('core', Number(countChip.getAttribute('data-core-count')));
        const setup = countChip.closest('.core-quiz-setup') || root;
        updateCountChipsDom(setup, 'core', state.quizCount);
        const summary = setup.querySelector('.core-quiz-setup-summary');
        if (summary) summary.textContent = `${state.quizCount} questions · ${coreModeLabel()}`;
        return;
      }
      if (t.closest('[data-core-quiz-start]')) {
        if (state.data && !state.loading) startQuiz(state.lang);
        return;
      }
      const saveBtn = t.closest('[data-core-save]');
      if (saveBtn) {
        toggleSave(saveBtn);
        return;
      }
      const formsBtn = t.closest('[data-core-forms-toggle]');
      if (formsBtn) {
        const id = formsBtn.getAttribute('data-core-forms-toggle');
        const panel = id ? document.getElementById(`core-forms-${id}`) : null;
        if (!id || !panel) return;
        const willOpen = formsBtn.getAttribute('aria-expanded') !== 'true';
        if (willOpen) state.openForms.add(id);
        else state.openForms.delete(id);
        formsBtn.setAttribute('aria-expanded', String(willOpen));
        formsBtn.classList.toggle('is-open', willOpen);
        const word = state.data && (state.data.words || []).find((w) => w.id === id);
        const wordText = word && word.word ? word.word : '';
        formsBtn.setAttribute('aria-label', `${willOpen ? 'Hide' : 'Show'} forms of ${wordText}`);
        panel.hidden = !willOpen;
        return;
      }
      const buildBtn = t.closest('[data-core-build]');
      if (buildBtn) {
        startExampleBuild(buildBtn.getAttribute('data-core-build'));
        return;
      }
      const addBtn = t.closest('[data-builder-add]');
      if (addBtn) {
        const { builder } = activeBuilder();
        if (!builder || builder.checked || builder.checking) return;
        const id = addBtn.getAttribute('data-builder-add');
        const tile = builder.tiles.find((x) => x.id === id);
        if (!tile) return;
        if (!builder.placed.some((x) => x.id === id)) builder.placed.push(tile);
        draw({ preserveScroll: true });
        return;
      }
      const remBtn = t.closest('[data-builder-remove]');
      if (remBtn) {
        const { builder } = activeBuilder();
        if (!builder || builder.checked || builder.checking) return;
        const id = remBtn.getAttribute('data-builder-remove');
        builder.placed = builder.placed.filter((x) => x.id !== id);
        draw({ preserveScroll: true });
        return;
      }
      if (t.closest('[data-builder-undo]')) {
        const { builder } = activeBuilder();
        if (!builder || builder.checked || builder.checking || !builder.placed.length) return;
        builder.placed.pop();
        draw({ preserveScroll: true });
        return;
      }
      if (t.closest('[data-builder-clear]')) {
        const { builder } = activeBuilder();
        if (!builder || builder.checked || builder.checking) return;
        builder.placed = [];
        draw({ preserveScroll: true });
        return;
      }
      if (t.closest('[data-builder-retry]')) {
        if (state.exampleBuild) {
          state.exampleBuild.placed = [];
          state.exampleBuild.checked = false;
          state.exampleBuild.checking = false;
          state.exampleBuild.result = null;
          state.exampleBuild.error = '';
          draw({ preserveScroll: true });
        }
        return;
      }
      if (t.closest('[data-builder-check]')) {
        const { builder, quiz } = activeBuilder();
        if (!builder || builder.checked || builder.checking || !builder.placed.length) return;
        if (quiz) {
          const q = currentQuestion();
          if (!q) return;
          checkBuilder(builder, quiz, q.ref_id, q.qid);
        } else if (state.exampleBuild) {
          checkBuilder(builder, null, builder.exId, null);
        }
        return;
      }
      const optBtn = t.closest('[data-core-option]');
      if (optBtn) {
        const quiz = state.quiz;
        if (!quiz || quiz.checked || quiz.checking) return;
        quiz.selectedKey = optBtn.getAttribute('data-core-option');
        draw({ preserveScroll: true });
        return;
      }
      if (t.closest('[data-count-correct]')) {
        const quiz = state.quiz;
        const cq = currentQuestion();
        if (!quiz || !quiz.checked || quiz.overridden || !quiz.result || quiz.result.correct || !isTypedCore(cq)) return;
        quiz.overridden = true;
        quiz.correctCount += 1;
        const entry = quiz.wordResults.find((r) => r.kind === 'core_word' && r.ref_id === cq.ref_id);
        if (entry) entry.correct = true;
        else quiz.wordResults.push({ kind: 'core_word', ref_id: cq.ref_id, correct: true });
        draw({ preserveScroll: true });
        return;
      }
      if (t.closest('[data-core-check]')) {
        const cq = currentQuestion();
        if (cq && isTypedCore(cq)) checkQuizTyped();
        else checkQuizChoice();
        return;
      }
      if (t.closest('[data-core-next]')) {
        advanceQuestion();
        return;
      }
      if (t.closest('[data-quiz-retry]')) {
        if (state.quiz) startQuiz(state.quiz.lang);
        return;
      }
      if (t.closest('[data-core-retry-complete]')) {
        finishQuiz();
        return;
      }
      if (t.closest('[data-core-play-again]')) {
        const lang = state.quiz ? state.quiz.lang : state.lang;
        startQuiz(lang);
        return;
      }
      if (t.closest('[data-core-back]')) {
        leaveQuizOrCore();
      }
    });
    root.addEventListener('input', (e) => {
      const inp = e.target && e.target.closest ? e.target.closest('[data-core-answer]') : null;
      if (!inp) return;
      const quiz = state.quiz;
      if (!quiz || quiz.checked || quiz.checking) return;
      quiz.answer = inp.value;
      const btn = root.querySelector('[data-core-check]');
      if (btn) btn.disabled = !inp.value.trim() || quiz.checking || quiz.checked;
    });
    root.addEventListener('keydown', (e) => {
      const ansInp = e.target && e.target.closest ? e.target.closest('[data-core-answer]') : null;
      if (ansInp && e.key === 'Enter') {
        e.preventDefault();
        const quiz = state.quiz;
        if (!quiz || quiz.checking || quiz.completing) return;
        if (!quiz.checked) checkQuizTyped();
        else advanceQuestion();
        return;
      }
      const tabBtn = e.target && e.target.closest ? e.target.closest('[data-core-tab]') : null;
      if (!tabBtn) return;
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      const tabs = Array.from(root.querySelectorAll('[data-core-tab]'));
      if (tabs.length < 2) return;
      e.preventDefault();
      const i = tabs.indexOf(tabBtn);
      const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
      next.click();
      next.focus();
    });
  }

  // Load the chosen language's core data (also handles retry/language switches).
  state.loading = true;
  state.error = null;
  try {
    const data = await api(`/api/core?lang=${encodeURIComponent(state.lang)}`);
    if (!ctx.isActive(token)) return;
    state.data = data;
    state.loading = false;
    state.error = null;
    try {
      history.replaceState(null, '', `#/core/${encodeURIComponent(state.lang)}`);
    } catch {
      /* ignore */
    }
  } catch (err) {
    if (!ctx.isActive(token)) return;
    state.loading = false;
    state.error = err || { message: 'Could not load the core words. Please try again.' };
  }
  draw();
}
