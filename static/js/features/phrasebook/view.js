// Phrasebook feature entry (#/<lang>/phrasebook): scoped to route.lang by
// default with an explicit This language / All languages scope toggle.
import { api, qs } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { LANGUAGES, lang as langMeta, langClass, situationLabel } from '../../shared/lang.js';
import { debounce, esc, literalLine, showLoadError, showOffline, spinner, toast } from '../../shared/ui.js';

export async function renderPhrasebook({ outlet, route, token }) {
  const routeLang = route.lang && LANGUAGES.some((l) => l.code === route.lang) ? route.lang : '';
  const state = {
    lang: routeLang,
    scope: routeLang ? 'this' : 'all',
    q: '',
    situation: '',
    fav: false,
    pack: '',
    selectedId: null,
  };
  let data = null;
  let loadSeq = 0;

  outlet.innerHTML = `
    <section class="screen screen-phrasebook">
      <div class="screen-head">
        <div>
          <h1 class="screen-title">Phrasebook</h1>
          <p class="screen-sub">Real-life phrases, ready when you need them.</p>
        </div>
      </div>
      <div class="card pb-controls">
        <div class="search-wrap">
          <span class="search-icon" aria-hidden="true">${icon('search', 18)}</span>
          <input id="pb-search" class="input search-input" type="search" placeholder="Search phrases, translations, packs…" aria-label="Search phrases" autocomplete="off" spellcheck="false" />
        </div>
        <div class="chip-row pb-scope-row" role="group" aria-label="Language scope">
          <button type="button" class="chip chip-btn" data-pb-scope="this" aria-pressed="${state.scope === 'this'}">This language</button>
          <button type="button" class="chip chip-btn" data-pb-scope="all" aria-pressed="${state.scope === 'all'}">All languages</button>
        </div>
        <div class="pb-filters">
          <label class="field inline-field" for="pb-situation">
            <span class="label">Situation</span>
            <select id="pb-situation" class="select"><option value="">All situations</option></select>
          </label>
          <label class="field inline-field" for="pb-pack">
            <span class="label">Pack</span>
            <select id="pb-pack" class="select"><option value="">All packs</option></select>
          </label>
          <button type="button" class="chip chip-btn fav-filter" id="pb-fav" aria-pressed="false">${icon('star', 15)} Favourites only</button>
          <button type="button" class="link-btn" id="pb-clear" hidden>Clear filters</button>
        </div>
      </div>
      <div class="pb-layout">
        <div class="pb-main">
          <div class="pb-count small muted" id="pb-count" aria-live="polite"></div>
          <div id="pb-list"></div>
        </div>
        <aside class="pb-aside" id="pb-aside" aria-label="Phrase details"></aside>
      </div>
    </section>`;

  const searchInput = outlet.querySelector('#pb-search');
  const scopeBox = outlet.querySelector('.pb-scope-row');
  const situationSel = outlet.querySelector('#pb-situation');
  const packSel = outlet.querySelector('#pb-pack');
  const favBtn = outlet.querySelector('#pb-fav');
  const clearBtn = outlet.querySelector('#pb-clear');
  const listEl = outlet.querySelector('#pb-list');
  const countEl = outlet.querySelector('#pb-count');
  const asideEl = outlet.querySelector('#pb-aside');

  function langParam() {
    return state.scope === 'all' ? '' : state.lang;
  }

  function hasFilters() {
    return !!(state.q || state.situation || state.fav || state.pack);
  }

  function syncControls() {
    scopeBox.querySelectorAll('[data-pb-scope]').forEach((b) => {
      const on = b.getAttribute('data-pb-scope') === state.scope;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', String(on));
    });
    favBtn.classList.toggle('is-active', state.fav);
    favBtn.setAttribute('aria-pressed', String(state.fav));
    clearBtn.hidden = !hasFilters();
    if (situationSel.value !== state.situation) situationSel.value = state.situation;
    if (packSel.value !== state.pack) packSel.value = state.pack;
  }

  function filteredItems() {
    if (!data) return [];
    let items = data.items || [];
    if (state.pack) items = items.filter((it) => it.pack_id === state.pack);
    return items;
  }

  function findItem(id) {
    return (data && (data.items || []).find((it) => it.id === id)) || null;
  }

  function inlineDetailHtml(it) {
    const pack = ((data && data.packs) || []).find((p) => p.id === it.pack_id);
    const bits = [];
    if (it.notes) bits.push(`<p class="pb-notes">${esc(it.notes)}</p>`);
    if (pack && pack.description) bits.push(`<p class="small muted">${esc(pack.description)}</p>`);
    if ((it.tags || []).length) {
      bits.push(`<div class="tag-row">${it.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join('')}</div>`);
    }
    return bits.length ? `<div class="pb-inline-detail">${bits.join('')}</div>` : '';
  }

  function cardHtml(it) {
    const lm = langMeta(it.language);
    const selected = state.selectedId === it.id;
    const meta = [lm.name, it.pack_title, it.situation ? situationLabel(it.situation) : ''].filter(Boolean).join(' · ');
    const askSource = `Phrasebook: ${it.pack_title || situationLabel(it.situation) || 'Phrase'}`.slice(0, 120);
    return `<article class="card pb-card ${langClass(it.language)}${selected ? ' is-selected' : ''}" data-card-id="${esc(it.id)}" data-askable data-ask-lang="${esc(it.language)}" data-ask-source="${esc(askSource)}">
      <div class="pb-card-main" role="button" tabindex="0" data-pb-select="${esc(it.id)}" aria-expanded="${selected}">
        <span class="pb-meta">${esc(meta)}</span>
        <span class="pb-target" lang="${esc(lm.tts || '')}">${esc(it.target)}</span>
        ${it.romanization ? `<span class="pb-roman">${esc(it.romanization)}</span>` : ''}
        <span class="pb-trans">${esc(it.translation)}</span>
        ${literalLine(it.literal)}
      </div>
      <div class="pb-actions">
        <button type="button" class="btn btn-secondary btn-sm" data-tts="${esc(it.audio_text || it.target)}" data-lang="${esc(it.language)}">${icon('volume', 16)} Listen</button>
        <button type="button" class="icon-btn icon-btn-soft fav-btn${it.favourite ? ' is-on' : ''}" data-pb-fav="${esc(it.id)}" aria-pressed="${it.favourite ? 'true' : 'false'}" aria-label="${it.favourite ? 'Remove from favourites' : 'Add to favourites'}" title="Favourite">${icon('star', 18)}</button>
        <button type="button" class="btn btn-secondary btn-sm save-btn${it.saved_to_srs ? ' is-on' : ''}" data-pb-save="${esc(it.id)}" aria-pressed="${it.saved_to_srs ? 'true' : 'false'}">${icon(it.saved_to_srs ? 'check' : 'plus', 16)} <span>${it.saved_to_srs ? 'In reviews' : 'Add to reviews'}</span></button>
      </div>
      ${inlineDetailHtml(it)}
    </article>`;
  }

  function asideHtml(it) {
    if (!it) {
      return `<div class="card pb-detail pb-detail-empty">
        <div class="empty-icon">${icon('phrasebook', 24)}</div>
        <p class="muted">Pick a phrase to see details, audio and notes.</p>
      </div>`;
    }
    const lm = langMeta(it.language);
    const pack = ((data && data.packs) || []).find((p) => p.id === it.pack_id);
    const askSource = `Phrasebook: ${it.pack_title || situationLabel(it.situation) || 'Phrase'}`.slice(0, 120);
    return `<div class="card pb-detail ${langClass(it.language)}" data-askable data-ask-lang="${esc(it.language)}" data-ask-source="${esc(askSource)}">
      <div class="pb-detail-top">
        <span class="lang-chip ${langClass(it.language)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>
        ${it.pack_title ? `<span class="pill pill-muted">${esc(it.pack_title)}</span>` : ''}
        ${it.situation ? `<span class="pill pill-muted">${esc(situationLabel(it.situation))}</span>` : ''}
      </div>
      <div class="pb-detail-target" lang="${esc(lm.tts || '')}">${esc(it.target)}</div>
      ${it.romanization ? `<div class="roman-line roman-big">${esc(it.romanization)}</div>` : ''}
      <div class="pb-detail-trans">${esc(it.translation)}</div>
      ${literalLine(it.literal)}
      ${it.notes ? `<p class="pb-notes">${esc(it.notes)}</p>` : ''}
      ${pack && pack.description ? `<p class="small muted">${esc(pack.description)}</p>` : ''}
      ${(it.tags || []).length ? `<div class="tag-row">${it.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join('')}</div>` : ''}
      <div class="audio-row">
        <button type="button" class="btn btn-primary btn-sm" data-tts="${esc(it.audio_text || it.target)}" data-lang="${esc(it.language)}">${icon('volume', 16)} Listen</button>
        <button type="button" class="btn btn-secondary btn-sm" data-tts="${esc(it.audio_text || it.target)}" data-lang="${esc(it.language)}" data-slow="1">${icon('volume', 16)} Slow</button>
      </div>
      <div class="pb-detail-actions">
        <button type="button" class="btn btn-secondary btn-sm save-btn${it.saved_to_srs ? ' is-on' : ''}" data-pb-save="${esc(it.id)}" aria-pressed="${it.saved_to_srs ? 'true' : 'false'}">${icon(it.saved_to_srs ? 'check' : 'plus', 16)} <span>${it.saved_to_srs ? 'In reviews' : 'Add to reviews'}</span></button>
        <button type="button" class="btn btn-secondary btn-sm fav-btn${it.favourite ? ' is-on' : ''}" data-pb-fav="${esc(it.id)}" aria-pressed="${it.favourite ? 'true' : 'false'}">${icon('star', 16)} <span>${it.favourite ? 'Favourited' : 'Favourite'}</span></button>
      </div>
    </div>`;
  }

  async function toggleFav(id, btn) {
    if (btn) btn.disabled = true;
    try {
      const res = await api(`/api/phrasebook/${encodeURIComponent(id)}/favourite`, { method: 'POST', body: {} });
      if (!ctx.isActive(token)) return;
      toast(res.favourite ? 'Added to favourites' : 'Removed from favourites', 'info', 2000);
      await refresh();
    } catch (err) {
      if (btn && btn.isConnected) btn.disabled = false;
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not update favourite', 'error');
    }
  }

  async function toggleSave(id, btn) {
    if (btn) btn.disabled = true;
    try {
      const res = await api(`/api/phrasebook/${encodeURIComponent(id)}/save`, { method: 'POST', body: {} });
      if (!ctx.isActive(token)) return;
      if (res.saved_to_srs) {
        const due = Number(res.due_count) || 0;
        toast(`Saved to reviews — ${due} card${due === 1 ? '' : 's'} due today.`, 'success');
      } else {
        toast('Removed from reviews', 'info', 2000);
      }
      await refresh();
    } catch (err) {
      if (btn && btn.isConnected) btn.disabled = false;
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not update reviews', 'error');
    }
  }

  function bindContainer(root) {
    root.querySelectorAll('[data-pb-select]').forEach((b) => {
      let downPos = null;
      const recordDown = (x, y) => {
        downPos = typeof x === 'number' && typeof y === 'number' ? { x, y, t: Date.now() } : null;
      };
      b.addEventListener('pointerdown', (e) => recordDown(e.clientX, e.clientY));
      b.addEventListener('mousedown', (e) => recordDown(e.clientX, e.clientY));
      b.addEventListener(
        'touchstart',
        (e) => {
          const t = e.touches && e.touches[0];
          if (t) recordDown(t.clientX, t.clientY);
        },
        { passive: true }
      );
      const selectionInside = () => {
        try {
          const sel = window.getSelection ? window.getSelection() : null;
          if (!sel || sel.isCollapsed) return false;
          const text = String(sel.toString() || '').trim();
          return text.length >= 2;
        } catch {
          return false;
        }
      };
      const select = (upEvent, { force = false } = {}) => {
        // A click that ends a text selection / drag must not toggle the card
        // (that would re-render the list and destroy the selection before the
        // "Ask tutor" pill can appear). Normal clicks and keyboard activation
        // still toggle exactly as before.
        if (!force) {
          if (selectionInside()) {
            downPos = null;
            return;
          }
          let dragged = false;
          if (downPos && upEvent && typeof upEvent.clientX === 'number') {
            const dx = Math.abs(upEvent.clientX - downPos.x);
            const dy = Math.abs(upEvent.clientY - downPos.y);
            dragged = dx > 6 || dy > 6;
          }
          downPos = null;
          if (dragged) return;
        }
        const id = b.getAttribute('data-pb-select');
        state.selectedId = state.selectedId === id ? null : id;
        renderList();
        renderAside();
      };
      b.addEventListener('click', (e) => select(e));
      b.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          select(null, { force: true });
        }
      });
    });
    root.querySelectorAll('[data-pb-fav]').forEach((b) =>
      b.addEventListener('click', () => toggleFav(b.getAttribute('data-pb-fav'), b))
    );
    root.querySelectorAll('[data-pb-save]').forEach((b) =>
      b.addEventListener('click', () => toggleSave(b.getAttribute('data-pb-save'), b))
    );
    root.querySelectorAll('[data-pb-clear-filters]').forEach((b) =>
      b.addEventListener('click', () => clearFilters())
    );
  }

  function renderList() {
    const items = filteredItems();
    if (state.selectedId && !items.some((it) => it.id === state.selectedId)) state.selectedId = null;
    countEl.textContent = `${items.length} phrase${items.length === 1 ? '' : 's'}`;
    if (!items.length) {
      listEl.innerHTML = `<div class="card empty-state">
        <div class="empty-icon">${icon('search', 24)}</div>
        <h2>No phrases found</h2>
        <p class="muted">Try a different search or clear the filters to see everything.</p>
        <button type="button" class="btn btn-secondary" data-pb-clear-filters>Clear filters</button>
      </div>`;
    } else {
      listEl.innerHTML = `<div class="pb-list">${items.map(cardHtml).join('')}</div>`;
    }
    bindContainer(listEl);
  }

  function renderAside() {
    const it = state.selectedId ? findItem(state.selectedId) : null;
    const inList = it && filteredItems().some((x) => x.id === it.id);
    asideEl.innerHTML = asideHtml(inList ? it : null);
    bindContainer(asideEl);
  }

  function syncSelects() {
    const situations = (data && data.situations) || [];
    if (state.situation && !situations.some((s) => s.situation === state.situation)) state.situation = '';
    situationSel.innerHTML = `<option value="">All situations</option>${situations
      .map((s) => `<option value="${esc(s.situation)}">${esc(situationLabel(s.situation))} (${esc(s.count)})</option>`)
      .join('')}`;
    situationSel.value = state.situation;

    const packs = (data && data.packs) || [];
    if (state.pack && !packs.some((p) => p.id === state.pack)) state.pack = '';
    packSel.innerHTML = `<option value="">All packs</option>${packs
      .map((p) => `<option value="${esc(p.id)}">${esc(p.title)} (${esc(p.item_count)})</option>`)
      .join('')}`;
    packSel.value = state.pack;
  }

  async function refresh() {
    const seq = ++loadSeq;
    syncControls();
    if (!data) {
      listEl.innerHTML = spinner('Finding your phrases…');
      asideEl.innerHTML = '';
    }
    try {
      const res = await api(
        `/api/phrasebook${qs({ lang: langParam(), q: state.q, situation: state.situation, fav: state.fav || undefined })}`
      );
      if (!ctx.isActive(token) || seq !== loadSeq) return;
      data = res;
      syncSelects();
      syncControls();
      renderList();
      renderAside();
    } catch (err) {
      if (!ctx.isActive(token) || seq !== loadSeq) return;
      if (!data) {
        showLoadError(listEl, err, () => refresh(), 'Phrasebook didn\u2019t load');
      } else if (err && err.network) {
        showOffline();
      } else {
        toast((err && err.message) || 'Could not load phrases', 'error');
      }
    }
  }

  function clearFilters() {
    state.q = '';
    state.situation = '';
    state.fav = false;
    state.pack = '';
    state.selectedId = null;
    searchInput.value = '';
    syncControls();
    refresh();
  }

  const debouncedSearch = debounce(() => {
    state.q = searchInput.value.trim();
    refresh();
  }, 250);

  searchInput.addEventListener('input', debouncedSearch);
  scopeBox.querySelectorAll('[data-pb-scope]').forEach((b) =>
    b.addEventListener('click', () => {
      const scope = b.getAttribute('data-pb-scope') === 'all' ? 'all' : 'this';
      if (scope === state.scope) return;
      state.scope = scope;
      state.situation = '';
      state.pack = '';
      state.selectedId = null;
      refresh();
    })
  );
  situationSel.addEventListener('change', () => {
    state.situation = situationSel.value;
    state.pack = '';
    state.selectedId = null;
    refresh();
  });
  packSel.addEventListener('change', () => {
    state.pack = packSel.value;
    state.selectedId = null;
    renderList();
    renderAside();
    syncControls();
  });
  favBtn.addEventListener('click', () => {
    state.fav = !state.fav;
    state.selectedId = null;
    refresh();
  });
  clearBtn.addEventListener('click', clearFilters);

  syncControls();
  await refresh();
}
