// Test my words browse view (#/<lang>/words): summary tiers, Direction/Format/
// count/pool controls, searchable/filterable word list with Mark known, and
// mount/teardown of the quiz flow in ./quiz.js.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import {
  countChipsHtml,
  getWordsPrefs,
  updateCountChipsDom,
  updateWordsPrefs,
} from '../../shared/quizprefs.js';
import { esc, showOffline, spinner, toast } from '../../shared/ui.js';
import { createWordsQuiz, loadSavedWordsQuiz } from './quiz.js';

const WORD_CODES = ['it', 'fi', 'ru', 'uk', 'zh'];
const DIRECTIONS = [
  ['to_meaning', 'Word → English'],
  ['to_target', 'English → Word'],
  ['both', 'Both'],
];
const FORMATS = [
  ['type', 'Type freehand'],
  ['mc', 'Multiple choice'],
];
const FILTERS = [
  ['all', 'All'],
  ['struggling', 'Missed last time'],
  ['untested', 'Untested'],
  ['learning', 'Learning'],
  ['solid', 'Solid'],
];
const TIER_META = {
  struggling: { label: 'Missed last time', pill: 'pill-warn' },
  untested: { label: 'Untested', pill: 'pill-muted' },
  learning: { label: 'Learning', pill: 'pill' },
  solid: { label: 'Solid', pill: 'pill-success' },
};

export async function renderWords({ outlet, route, token }) {
  const langCode = WORD_CODES.includes(route.lang) ? route.lang : WORD_CODES.includes(route.section) ? route.section : 'ru';
  const lm = langMeta(langCode);
  const tts = lm.tts || '';
  let alive = true;
  let activeQuiz = null;
  let listSeq = 0;
  let slipSeq = 0;
  const knownBusy = new Set();
  const state = {
    prefs: getWordsPrefs(),
    words: [],
    counts: { struggling: 0, untested: 0, learning: 0, solid: 0 },
    total: 0,
    lessonCount: 0,
    listLoading: true,
    listError: '',
    loaded: false,
    search: '',
    filter: 'all',
    sentenceWords: [],
    sentenceTotal: 0,
    sentenceSlipping: 0,
    sentenceLoading: true,
    sentenceLoaded: false,
    sentenceError: '',
  };

  const isAlive = () => alive && outlet.isConnected && ctx.isActive(token);

  function tierTilesHtml(counts) {
    const c = counts || {};
    const tiers = [
      ['struggling', TIER_META.struggling.label],
      ['untested', TIER_META.untested.label],
      ['learning', TIER_META.learning.label],
      ['solid', TIER_META.solid.label],
    ];
    return `<div class="words-count-grid">${tiers
      .map(
        ([key, label]) =>
          `<div class="words-count-tile" data-words-count-tier="${key}"><strong>${Number(c[key]) || 0}</strong><span class="small muted">${label}</span></div>`
      )
      .join('')}</div>`;
  }

  function summaryInnerHtml() {
    return `<div class="words-total-row">
        <div class="words-total-block"><strong class="words-total">${state.total}</strong><span class="muted small">words in this pool</span></div>
        <span class="small muted">From ${state.lessonCount} ${state.lessonCount === 1 ? 'lesson' : 'lessons'} in scope</span>
      </div>${tierTilesHtml(state.counts)}`;
  }

  function slipRowHtml(w) {
    const outcome = w.last_outcome;
    let action = 'Used correctly';
    if (outcome === 'missing') action = `Forgot <strong>${esc(w.display)}</strong>`;
    else if (outcome === 'substituted' && w.last_got) {
      action = `Swapped <strong>${esc(w.display)}</strong> → <strong>${esc(w.last_got)}</strong>`;
    }
    const context = w.last_target ? ` · in “${esc(w.last_target)}”` : '';
    const pills = [];
    if (w.missed) pills.push(`<span class="pill pill-warn">${esc(w.missed)} missed</span>`);
    if (w.substituted) pills.push(`<span class="pill pill-warn">${esc(w.substituted)} swapped</span>`);
    if (w.correct) pills.push(`<span class="pill pill-success">${esc(w.correct)} right</span>`);
    const practice = w.last_lesson_id
      ? `<a class="btn btn-secondary btn-sm" data-slip-practice href="#/${esc(langCode)}/lessons/${esc(w.last_lesson_id)}" title="Open the lesson — sentence practice brings slipping words back first">Practise</a>`
      : '';
    return `<article class="slip-row" data-slip-word="${esc(w.word)}" data-slip-outcome="${esc(outcome || '')}">
      <div class="slip-row-main">
        <div class="slip-word" lang="${esc(tts)}"><strong>${esc(w.display)}</strong>${pills.length ? `<span class="slip-pills">${pills.join('')}</span>` : ''}</div>
        <div class="small muted slip-context">${action}${context}</div>
      </div>
      ${practice}
    </article>`;
  }

  function slipBodyInner() {
    if (state.sentenceLoading && !state.sentenceLoaded) return spinner('Checking sentence words…');
    if (state.sentenceError) {
      return `<div class="words-list-error" role="alert"><div class="core-inline-error">${icon('x', 15)} <span>${esc(state.sentenceError)}</span></div><button type="button" class="btn btn-secondary btn-sm" data-words-slip-retry>${icon('refresh', 15)} Retry</button></div>`;
    }
    if (!state.sentenceWords.length) {
      return '<p class="muted small words-slip-empty">No slipping sentence words yet. Missing or swapped words in Build from scratch are tracked here and come back first in future sentence practice.</p>';
    }
    return `<div class="slip-rows">${state.sentenceWords.map(slipRowHtml).join('')}</div>`;
  }

  function slipCountText() {
    if (!state.sentenceLoaded || state.sentenceError) return '';
    return `${state.sentenceSlipping} slipping · ${state.sentenceTotal} tracked`;
  }

  function filteredWords() {
    const q = (state.search || '').trim().toLowerCase();
    return state.words.filter((w) => {
      if (state.filter !== 'all' && w.tier !== state.filter) return false;
      if (!q) return true;
      const hay = `${w.target || ''} ${w.translation || ''} ${w.romanization || ''}`.toLowerCase();
      return hay.includes(q);
    });
  }

  function rowHtml(w) {
    const tierMeta = TIER_META[w.tier] || TIER_META.untested;
    const known = !!(w.mastery && w.mastery.known_override);
    return `<article class="word-row" data-word-ref="${esc(w.kind)}:${esc(w.ref_id)}" data-kind="${esc(w.kind)}" data-ref-id="${esc(w.ref_id)}" data-tier="${esc(w.tier)}">
      <div class="word-row-main">
        <div class="word-row-target" lang="${esc(tts)}"><strong>${esc(w.target)}</strong></div>
        ${w.romanization ? `<div class="roman-line word-row-roman">${esc(w.romanization)}</div>` : ''}
        <div class="word-row-translation">${esc(w.translation)}</div>
      </div>
      <div class="word-row-side">
        <span class="pill ${tierMeta.pill}">${esc(tierMeta.label)}</span>
        <button type="button" class="btn btn-secondary btn-sm" data-words-known aria-pressed="${known}" data-kind="${esc(w.kind)}" data-ref-id="${esc(w.ref_id)}">${known ? 'Unmark known' : 'Mark known'}</button>
      </div>
    </article>`;
  }

  function rowsHtml() {
    const rows = filteredWords();
    if (!rows.length) {
      if (state.total > 0) {
        return '<div class="words-no-match"><p class="muted small">No words match your search or filter.</p><button type="button" class="btn btn-secondary btn-sm" data-words-clear-filters>Clear search &amp; filters</button></div>';
      }
      return '';
    }
    return rows.map(rowHtml).join('');
  }

  function choiceRowHtml(label, groupClass, groupAria, attr, options, current) {
    return `<div class="chip-row ${groupClass}" role="group" aria-label="${esc(groupAria)}"><span class="small muted quiz-count-label">${esc(label)}</span>${options
      .map(([val, text]) => {
        const on = current === val;
        return `<button type="button" class="chip chip-btn${on ? ' is-active' : ''}" ${attr}="${val}" aria-pressed="${on}">${esc(text)}</button>`;
      })
      .join('')}</div>`;
  }

  function poolRowHtml() {
    const incS = !!state.prefs.include_started;
    const incP = !!state.prefs.include_phrases;
    return `<div class="chip-row words-pool-row" role="group" aria-label="Pool options">
      <button type="button" class="chip chip-btn${incS ? ' is-active' : ''}" data-words-toggle="started" aria-pressed="${incS}">Include started lessons</button>
      <button type="button" class="chip chip-btn${incP ? ' is-active' : ''}" data-words-toggle="phrases" aria-pressed="${incP}">Include phrases</button>
    </div>`;
  }

  function filterRowHtml() {
    return `<div class="chip-row words-filter-row" role="group" aria-label="Filter by status">${FILTERS.map(
      ([val, label]) =>
        `<button type="button" class="chip chip-btn${state.filter === val ? ' is-active' : ''}" data-words-filter="${val}" aria-pressed="${state.filter === val}">${esc(label)}</button>`
    ).join('')}</div>`;
  }

  function startDisabled() {
    return state.total === 0 || (!state.loaded && state.listLoading);
  }

  function browseHtml() {
    return `<section class="screen words-screen" data-lang="${esc(langCode)}">
      <div class="screen-head">
        <div>
          <p class="eyebrow">${esc(lm.name)} · Vocabulary</p>
          <h1 class="screen-title">Test my words</h1>
          <p class="screen-sub">All your learned ${esc(lm.name)} words in one pool — weak words first, freehand by default.</p>
        </div>
      </div>
      <div class="card words-summary-card" data-words-summary-card>
        <div class="words-summary-body" data-words-summary-body>${state.loaded ? summaryInnerHtml() : spinner('Loading your learned words…')}</div>
      </div>
      <div class="card words-slip-card" data-words-slip-card>
        <div class="words-list-head">
          <h2 class="card-title">Words slipping in sentences</h2>
          <span class="small muted" data-words-slip-count>${esc(slipCountText())}</span>
        </div>
        <p class="small muted words-slip-intro">Word-level misses from full sentences: forgotten words and swapped words are tracked here, and sentences containing them are prioritised next time.</p>
        <div class="words-slip-body" data-words-slip-body>${slipBodyInner()}</div>
      </div>
      <div class="card words-setup-card">
        ${choiceRowHtml('Direction', 'words-direction-row', 'Direction', 'data-words-direction', DIRECTIONS, state.prefs.direction)}
        ${choiceRowHtml('Format', 'words-format-row', 'Answer format', 'data-words-format', FORMATS, state.prefs.format)}
        ${countChipsHtml('words', state.prefs.count, { includeAll: true })}
        ${poolRowHtml()}
        <div class="words-start-row">
          <button type="button" class="btn btn-primary btn-lg words-start-btn" data-words-start${startDisabled() ? ' disabled' : ''}>Test my words</button>
        </div>
        <p class="small muted words-empty-note" data-words-empty-note${state.loaded && !state.listLoading && state.total === 0 ? '' : ' hidden'}>No learned words in this pool yet — complete a lesson or save words to reviews first.</p>
        <div class="words-list-error" data-words-list-error${state.listError ? '' : ' hidden'}></div>
      </div>
      <div class="card words-list-card">
        <div class="words-list-head">
          <h2 class="card-title">Your words</h2>
          <span class="small muted" data-words-filtered-count></span>
        </div>
        <input type="search" class="input words-search" data-words-search placeholder="Search your words…" aria-label="Search your learned words" value="${esc(state.search)}" autocomplete="off" />
        ${filterRowHtml()}
        <div class="words-rows" data-words-rows>${state.loaded ? rowsHtml() : ''}</div>
      </div>
    </section>`;
  }

  function syncChipsDom() {
    outlet.querySelectorAll('[data-words-direction]').forEach((btn) => {
      const on = btn.getAttribute('data-words-direction') === state.prefs.direction;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    outlet.querySelectorAll('[data-words-format]').forEach((btn) => {
      const on = btn.getAttribute('data-words-format') === state.prefs.format;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    outlet.querySelectorAll('[data-words-toggle]').forEach((btn) => {
      const key = btn.getAttribute('data-words-toggle');
      const on = key === 'started' ? !!state.prefs.include_started : !!state.prefs.include_phrases;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    outlet.querySelectorAll('[data-words-filter]').forEach((btn) => {
      const on = btn.getAttribute('data-words-filter') === state.filter;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    updateCountChipsDom(outlet, 'words', state.prefs.count);
  }

  function updateRowsOnly() {
    const rowsBox = outlet.querySelector('[data-words-rows]');
    if (rowsBox) rowsBox.innerHTML = state.loaded ? rowsHtml() : '';
    const countEl = outlet.querySelector('[data-words-filtered-count]');
    if (countEl) {
      countEl.textContent =
        state.loaded && (state.search.trim() || state.filter !== 'all') ? `showing ${filteredWords().length} of ${state.total}` : '';
    }
  }

  function updateBrowseRegions() {
    if (activeQuiz) return;
    const sumBox = outlet.querySelector('[data-words-summary-body]');
    if (sumBox) {
      sumBox.innerHTML = state.loaded ? summaryInnerHtml() : spinner('Loading your learned words…');
    }
    const startBtn = outlet.querySelector('[data-words-start]');
    if (startBtn) startBtn.disabled = startDisabled();
    const emptyNote = outlet.querySelector('[data-words-empty-note]');
    if (emptyNote) emptyNote.hidden = !(state.loaded && !state.listLoading && state.total === 0);
    const errBox = outlet.querySelector('[data-words-list-error]');
    if (errBox) {
      if (state.listError) {
        errBox.hidden = false;
        errBox.innerHTML = `<div class="core-inline-error" role="alert">${icon('x', 15)} <span>${esc(state.listError)}</span></div><button type="button" class="btn btn-secondary btn-sm" data-words-retry-list>${icon('refresh', 15)} Retry</button>`;
      } else {
        errBox.hidden = true;
        errBox.innerHTML = '';
      }
    }
    updateRowsOnly();
  }

  function updateSlipRegion() {
    const body = outlet.querySelector('[data-words-slip-body]');
    if (body) body.innerHTML = slipBodyInner();
    const count = outlet.querySelector('[data-words-slip-count]');
    if (count) count.textContent = slipCountText();
  }

  function mountBrowse() {
    if (!isAlive()) return;
    outlet.innerHTML = browseHtml();
    updateBrowseRegions();
    syncChipsDom();
  }

  async function loadSentenceSlips() {
    const seq = ++slipSeq;
    state.sentenceLoading = true;
    state.sentenceError = '';
    if (!activeQuiz) updateSlipRegion();
    try {
      const data = await api(
        `/api/languages/${encodeURIComponent(langCode)}/sentence-words?only_mistakes=1&limit=12`
      );
      if (seq !== slipSeq || !isAlive()) return;
      state.sentenceLoading = false;
      state.sentenceLoaded = true;
      state.sentenceWords = Array.isArray(data.words) ? data.words : [];
      state.sentenceTotal = Number(data.total) || 0;
      state.sentenceSlipping = Number(data.slipping) || 0;
      updateSlipRegion();
    } catch (err) {
      if (seq !== slipSeq || !isAlive()) return;
      state.sentenceLoading = false;
      state.sentenceError = (err && err.message) || 'Could not load sentence words — try again.';
      if (err && err.network) showOffline();
      updateSlipRegion();
    }
  }

  async function loadWordsList() {
    const seq = ++listSeq;
    const incS = state.prefs.include_started ? 1 : 0;
    const incP = state.prefs.include_phrases ? 1 : 0;
    state.listLoading = true;
    state.listError = '';
    if (!activeQuiz) updateBrowseRegions();
    try {
      const data = await api(
        `/api/languages/${encodeURIComponent(langCode)}/words?include_started=${incS}&include_phrases=${incP}`
      );
      if (seq !== listSeq || !isAlive()) return;
      state.listLoading = false;
      state.loaded = true;
      state.words = Array.isArray(data.words) ? data.words : [];
      state.total = Number(data.total) || 0;
      state.lessonCount = Number(data.lesson_count) || 0;
      state.counts = data.counts || { struggling: 0, untested: 0, learning: 0, solid: 0 };
      updateBrowseRegions();
    } catch (err) {
      if (seq !== listSeq || !isAlive()) return;
      state.listLoading = false;
      state.listError = (err && err.message) || 'Could not load your words — try again.';
      if (err && err.network) showOffline();
      updateBrowseRegions();
    }
  }

  async function markKnown(btn) {
    const kind = btn.getAttribute('data-kind');
    const refId = btn.getAttribute('data-ref-id');
    const key = `${kind}:${refId}`;
    const word = state.words.find((w) => w.kind === kind && String(w.ref_id) === String(refId));
    if (!word || btn.disabled || knownBusy.has(key)) return;
    const currentKnown = !!(word.mastery && word.mastery.known_override);
    const nextKnown = !currentKnown;
    knownBusy.add(key);
    btn.disabled = true;
    try {
      await api(`/api/languages/${encodeURIComponent(langCode)}/words/known`, {
        method: 'POST',
        body: { kind, ref_id: refId, known: nextKnown },
      });
      if (!isAlive()) return;
      await loadWordsList();
    } catch (err) {
      if (!isAlive()) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not update word', 'error');
      if (btn.isConnected) btn.disabled = false;
    } finally {
      knownBusy.delete(key);
    }
  }

  function openQuiz(savedState = null) {
    if (activeQuiz || (!savedState && startDisabled())) return;
    activeQuiz = createWordsQuiz({
      outlet,
      langCode,
      token,
      onExitBrowse: () => {
        activeQuiz = null;
        mountBrowse();
        loadWordsList();
        loadSentenceSlips();
      },
    });
    if (savedState) activeQuiz.resume(savedState);
    else activeQuiz.start();
  }

  outlet.addEventListener('click', (e) => {
    if (!isAlive()) return;
    if (activeQuiz) {
      activeQuiz.handleClick(e);
      return;
    }
    const t = e.target;
    if (!t || !t.closest) return;

    const dirBtn = t.closest('[data-words-direction]');
    if (dirBtn) {
      state.prefs = updateWordsPrefs({ direction: dirBtn.getAttribute('data-words-direction') });
      syncChipsDom();
      return;
    }
    const fmtBtn = t.closest('[data-words-format]');
    if (fmtBtn) {
      state.prefs = updateWordsPrefs({ format: fmtBtn.getAttribute('data-words-format') });
      syncChipsDom();
      return;
    }
    const countBtn = t.closest('[data-words-count]');
    if (countBtn) {
      const raw = countBtn.getAttribute('data-words-count');
      const count = raw === 'all' ? 'all' : Number(raw);
      state.prefs = updateWordsPrefs({ count });
      syncChipsDom();
      return;
    }
    const toggleBtn = t.closest('[data-words-toggle]');
    if (toggleBtn) {
      const key = toggleBtn.getAttribute('data-words-toggle');
      if (key === 'started') state.prefs = updateWordsPrefs({ include_started: !state.prefs.include_started });
      else if (key === 'phrases') state.prefs = updateWordsPrefs({ include_phrases: !state.prefs.include_phrases });
      else return;
      syncChipsDom();
      loadWordsList();
      return;
    }
    const filterBtn = t.closest('[data-words-filter]');
    if (filterBtn) {
      state.filter = filterBtn.getAttribute('data-words-filter') || 'all';
      syncChipsDom();
      updateRowsOnly();
      return;
    }
    if (t.closest('[data-words-clear-filters]')) {
      state.search = '';
      state.filter = 'all';
      const searchInput = outlet.querySelector('[data-words-search]');
      if (searchInput) searchInput.value = '';
      syncChipsDom();
      updateRowsOnly();
      return;
    }
    if (t.closest('[data-words-retry-list]')) {
      loadWordsList();
      return;
    }
    if (t.closest('[data-words-slip-retry]')) {
      loadSentenceSlips();
      return;
    }
    const knownBtn = t.closest('[data-words-known]');
    if (knownBtn) {
      markKnown(knownBtn);
      return;
    }
    const startBtn = t.closest('[data-words-start]');
    if (startBtn) {
      if (!startBtn.disabled) openQuiz();
    }
  });

  outlet.addEventListener('input', (e) => {
    if (!isAlive()) return;
    if (activeQuiz) {
      activeQuiz.handleInput(e);
      return;
    }
    if (e.target && e.target.matches && e.target.matches('[data-words-search]')) {
      state.search = e.target.value;
      updateRowsOnly();
    }
  });

  outlet.addEventListener('keydown', (e) => {
    if (!isAlive() || !activeQuiz) return;
    activeQuiz.handleKeydown(e);
  });

  const savedQuiz = loadSavedWordsQuiz(langCode);
  if (savedQuiz) {
    openQuiz(savedQuiz);
    return;
  }
  mountBrowse();
  await Promise.all([loadWordsList(), loadSentenceSlips()]);
}
