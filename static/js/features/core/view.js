// Core 100 feature entry (#/<lang>/core): browse words/patterns and mount the
// Mix & Match quiz controller from ./quiz.js.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { LANGUAGES, ttsLang } from '../../shared/lang.js';
import { countChipsHtml, getCoreMode, getQuizCount, setCoreMode, setQuizCount, updateCountChipsDom } from '../../shared/quizprefs.js';
import { esc, literalLine, showOffline, spinner, toast } from '../../shared/ui.js';
import {
  CORE_QUIZ_MODES,
  audioBtn,
  builderHtml,
  groupLabel,
  shuffleArray,
  wordFormsData,
  wordFormsHtml,
} from './helpers.js';
import { createCoreQuiz } from './quiz.js';

export async function renderCore({ outlet, route, token }) {
  outlet.innerHTML = `<section class="screen screen-core"><div class="loading-page small-page">${spinner('Gathering your core words…')}</div></section>`;

  const knownCodes = LANGUAGES.map((l) => l.code);
  let initialLang = knownCodes.includes(route.lang) ? route.lang : knownCodes.includes(route.id) ? route.id : null;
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

  let controller = null;

  function currentQuestion() {
    const q = state.quiz;
    if (!q || !q.questions || !q.questions.length) return null;
    return q.questions[q.idx] || null;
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
        <button type="button" class="btn btn-secondary btn-sm core-save-btn${saved ? ' is-on' : ''}" data-core-save="${esc(w.id)}" aria-pressed="${saved}" aria-label="${saved ? 'Remove from reviews' : 'Add to reviews'}: ${esc(w.word)}">${icon(saved ? 'check' : 'plus', 16)} <span>${saved ? 'In reviews' : 'Add to reviews'}</span></button>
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

  function groupCount(g, words) {
    if (typeof g.count === 'number' && g.count > 0) return g.count;
    return words.filter((w) => w.group === g.id).length;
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
        ${coreQuizSetupHtml()}
        <div class="card core-loading-card">${spinner('Loading Core 100…')}</div>
      </section>`;
    }
    if (state.error) {
      const msg = (state.error && state.error.message) || 'Could not load the core words.';
      return `<section class="screen screen-core">
        ${coreHeaderHtml()}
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
      ${coreQuizSetupHtml()}
      ${tabs}
      <div id="core-tab-panel" role="tabpanel" class="core-tab-panel core-tab-${esc(state.tab)}">
        ${state.tab === 'words' ? wordsHtml() : patternsHtml()}
      </div>
    </section>`;
  }

  function draw({ preserveScroll = false } = {}) {
    const y = preserveScroll ? window.scrollY : 0;
    if (state.loading && !state.data && state.view === 'browse') {
      outlet.innerHTML = `<section class="screen screen-core"><div class="loading-page small-page">${spinner('Gathering your core words…')}</div></section>`;
      return;
    }
    outlet.innerHTML = state.view === 'quiz' ? controller.quizHtml() : browseHtml();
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
      btn.setAttribute('aria-label', `${saved ? 'Remove from reviews' : 'Add to reviews'}: ${word.word}`);
      btn.innerHTML = `${icon(saved ? 'check' : 'plus', 16)} <span>${saved ? 'In reviews' : 'Add to reviews'}</span>`;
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

  function bindScreen() {
    const root = outlet.querySelector('.screen-core');
    if (!root) return;
    root.addEventListener('click', async (e) => {
      const t = e.target;
      if (!t || !t.closest) return;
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
        if (state.data && !state.loading) controller.startQuiz(state.lang);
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
        if (!quiz || !quiz.checked || quiz.overridden || !quiz.result || quiz.result.correct || !(cq && (cq.type === 'type_meaning' || cq.type === 'type_target'))) return;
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
        if (cq && (cq.type === 'type_meaning' || cq.type === 'type_target')) controller.checkTyped();
        else controller.checkChoice();
        return;
      }
      if (t.closest('[data-core-next]')) {
        controller.advanceQuestion();
        return;
      }
      if (t.closest('[data-quiz-retry]')) {
        if (state.quiz) controller.startQuiz(state.quiz.lang);
        return;
      }
      if (t.closest('[data-core-retry-complete]')) {
        controller.finishQuiz();
        return;
      }
      if (t.closest('[data-core-play-again]')) {
        const lang = state.quiz ? state.quiz.lang : state.lang;
        controller.startQuiz(lang);
        return;
      }
      if (t.closest('[data-core-back]')) {
        controller.leaveQuizOrCore();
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
        if (!quiz.checked) controller.checkTyped();
        else controller.advanceQuestion();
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

  controller = createCoreQuiz({ state, token, draw, currentQuestion });

  // Load the chosen language's core data.
  state.loading = true;
  state.error = null;
  try {
    const data = await api(`/api/core?lang=${encodeURIComponent(state.lang)}`);
    if (!ctx.isActive(token)) return;
    state.data = data;
    state.loading = false;
    state.error = null;
  } catch (err) {
    if (!ctx.isActive(token)) return;
    state.loading = false;
    state.error = err || { message: 'Could not load the core words. Please try again.' };
  }
  draw();
}
