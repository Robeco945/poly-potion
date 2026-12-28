// Tutor memory panel ("Tutor remembers"): scoped by language with opt-in all.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { formatDate, lang as langMeta, langClass } from '../../shared/lang.js';
import { confirmDialog, esc, showOffline, spinner, toast } from '../../shared/ui.js';

const MEMORY_KIND_LABELS = { quick_ask: 'Quick ask', chat: 'Chat', note: 'Note' };

function memoryKindLabel(kind) {
  return MEMORY_KIND_LABELS[kind] || kind || 'Note';
}

export function createMemoryPanel({ outlet, token, routeLang, getChatLang }) {
  const state = {
    loaded: false,
    loading: true,
    error: '',
    items: [],
    scope: routeLang ? 'this' : 'all',
    noteDraft: '',
    noteError: '',
    adding: false,
    clearing: false,
    deleting: new Set(),
    openSide: false,
    openChat: false,
  };
  let reqSeq = 0;

  function visibleItems() {
    const items = state.items || [];
    if (state.scope === 'all' || !routeLang) return items;
    return items.filter((it) => !it.lang || it.lang === routeLang);
  }

  function displayCount() {
    return state.loaded ? visibleItems().length : '…';
  }

  async function start() {
    try {
      const res = await api('/api/chat/memory');
      if (!ctx.isActive(token)) return;
      const items = Array.isArray(res && res.items) ? res.items : [];
      state.items = items;
      state.loaded = true;
      state.loading = false;
      state.error = '';
    } catch (err) {
      state.loading = false;
      state.loaded = false;
      state.error = (err && err.message) || 'Couldn\u2019t load tutor memory.';
    }
  }

  function memoryItemHtml(it) {
    const id = String(it.id);
    const busy = state.deleting.has(id) || state.clearing;
    const lm = it.lang ? langMeta(it.lang) : null;
    const text = String(it.text || '');
    const short = text.length > 64 ? `${text.slice(0, 61)}…` : text;
    return `<li class="memory-item" data-memory-id="${esc(id)}">
      <div class="memory-item-top">
        <p class="memory-text">${esc(text)}</p>
        <button type="button" class="icon-btn icon-btn-soft memory-del" data-memory-delete="${esc(id)}" aria-label="Delete memory: ${esc(short)}" title="Delete" ${busy ? 'disabled' : ''}>${icon('trash', 15)}</button>
      </div>
      <div class="memory-meta">
        <span class="memory-kind">${esc(memoryKindLabel(it.kind))}</span>
        ${lm ? `<span class="memory-lang ${langClass(it.lang)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>` : ''}
        ${it.created_at ? `<span class="memory-date">${esc(formatDate(it.created_at))}</span>` : ''}
      </div>
    </li>`;
  }

  function scopeRowHtml() {
    const thisOn = state.scope === 'this';
    return `<div class="chip-row memory-scope-row" role="group" aria-label="Memory language scope">
      <button type="button" class="chip chip-btn${thisOn ? ' is-active' : ''}" data-tutor-memory-scope="this" aria-pressed="${thisOn}">This language</button>
      <button type="button" class="chip chip-btn${!thisOn ? ' is-active' : ''}" data-tutor-memory-scope="all" aria-pressed="${!thisOn}">All languages</button>
    </div>`;
  }

  function memoryBodyHtml() {
    if (state.loading && !state.loaded) {
      return `${scopeRowHtml()}<div class="memory-loading small muted">${spinner('Loading memory…')}</div>`;
    }
    const errorBlock = state.error
      ? `<div class="memory-error" role="alert">${icon('x', 15)} <span>${esc(state.error)}</span> <button type="button" class="btn btn-secondary btn-sm" data-memory-retry>${icon('refresh', 14)} Retry</button></div>`
      : '';
    if (!state.loaded && state.error) return `${scopeRowHtml()}${errorBlock}`;
    const items = visibleItems();
    const allItems = state.items || [];
    let emptyCopy = 'Nothing remembered yet — questions you ask will appear here.';
    if (!items.length && allItems.length && state.scope === 'this' && routeLang) {
      emptyCopy = 'No notes for this language yet — switch to All languages to see the rest.';
    }
    const list = items.length
      ? `<ul class="memory-list">${items.map(memoryItemHtml).join('')}</ul>`
      : `<p class="small muted memory-empty">${emptyCopy}</p>`;
    const clearBtn = allItems.length
      ? `<div class="memory-foot"><button type="button" class="btn btn-ghost btn-sm memory-clear" data-memory-clear ${state.clearing ? 'disabled' : ''}>${icon('trash', 14)} ${state.clearing ? 'Clearing…' : 'Clear all'}</button></div>`
      : '';
    return `<p class="tiny muted memory-caption">Tutor uses these to remember what you\u2019ve asked.</p>
      ${scopeRowHtml()}
      ${errorBlock}
      <form class="memory-add" data-memory-form novalidate>
        <input class="input memory-input" type="text" maxlength="400" placeholder="Tell the tutor to remember something…" aria-label="Remember a note" value="${esc(state.noteDraft)}" data-memory-input autocomplete="off" />
        <button type="submit" class="btn btn-primary btn-sm memory-add-btn" data-memory-add ${state.adding ? 'disabled' : ''}>${state.adding ? 'Adding…' : 'Add'}</button>
      </form>
      ${state.noteError ? `<p class="memory-error" role="alert">${icon('x', 14)} <span>${esc(state.noteError)}</span></p>` : ''}
      ${list}
      ${clearBtn}`;
  }

  function sidebarHtml() {
    return `<section class="memory-section" aria-label="Tutor memory">
      <button type="button" class="memory-toggle" data-memory-toggle="side" aria-expanded="${state.openSide}" aria-controls="memory-side-body">
        <span class="memory-toggle-label">${icon('sparkles', 15)} <span>Tutor remembers</span></span>
        <span class="memory-toggle-right"><span class="memory-count" data-memory-count>${displayCount()}</span>${icon('chevronRight', 15, 'memory-chev')}</span>
      </button>
      <div class="memory-body" id="memory-side-body" data-memory-body="side" ${state.openSide ? '' : 'hidden'}>${state.openSide ? memoryBodyHtml() : ''}</div>
    </section>`;
  }

  function chatPanelHtml() {
    return `<section class="memory-panel chat-memory-panel" id="chat-memory-panel" data-memory-body="chat" aria-label="Tutor memory" ${state.openChat ? '' : 'hidden'}>${state.openChat ? memoryBodyHtml() : ''}</section>`;
  }

  function updateDom() {
    const screen = outlet.querySelector('.screen-tutor');
    if (!screen) return;
    screen.querySelectorAll('[data-memory-toggle]').forEach((btn) => {
      const scope = btn.getAttribute('data-memory-toggle');
      const open = scope === 'chat' ? state.openChat : state.openSide;
      btn.setAttribute('aria-expanded', String(open));
    });
    screen.querySelectorAll('[data-memory-body]').forEach((body) => {
      const scope = body.getAttribute('data-memory-body');
      const open = scope === 'chat' ? state.openChat : state.openSide;
      body.hidden = !open;
      if (open) body.innerHTML = memoryBodyHtml();
      else body.innerHTML = '';
    });
    screen.querySelectorAll('[data-memory-count]').forEach((el) => {
      el.textContent = displayCount();
    });
  }

  async function refresh({ showLoading = false } = {}) {
    const seq = ++reqSeq;
    if (showLoading && !state.loaded) {
      state.loading = true;
      state.error = '';
      updateDom();
    }
    try {
      const res = await api('/api/chat/memory');
      if (!ctx.isActive(token) || seq !== reqSeq) return;
      const items = Array.isArray(res && res.items) ? res.items : [];
      state.items = items;
      state.loaded = true;
      state.loading = false;
      state.error = '';
    } catch (err) {
      if (!ctx.isActive(token) || seq !== reqSeq) return;
      state.loading = false;
      state.error = (err && err.message) || 'Couldn\u2019t load tutor memory.';
      if (!showLoading && state.loaded) {
        // keep showing the existing items; error block is informational
      } else {
        state.loaded = false;
      }
    }
    updateDom();
  }

  function setOpen(scope, open) {
    if (scope === 'chat') state.openChat = open;
    else state.openSide = open;
    updateDom();
    if (open) refresh({ showLoading: !state.loaded });
  }

  function setScope(scope) {
    if (scope !== 'this' && scope !== 'all') return;
    if (state.scope === scope) return;
    state.scope = scope;
    updateDom();
  }

  function addLanguage() {
    return routeLang || (getChatLang ? getChatLang() : null) || null;
  }

  async function addFromForm(form) {
    if (state.adding) return;
    const input = form ? form.querySelector('[data-memory-input]') : null;
    if (input) state.noteDraft = input.value;
    const text = String(state.noteDraft || '').trim();
    if (!text) {
      state.noteError = 'Type something to remember first.';
      updateDom();
      return;
    }
    if (text.length > 400) {
      state.noteError = 'Notes can be up to 400 characters.';
      updateDom();
      return;
    }
    state.noteError = '';
    state.adding = true;
    updateDom();
    try {
      const lang = addLanguage();
      const res = await api('/api/chat/memory', {
        method: 'POST',
        body: { text, lang, kind: 'note' },
      });
      if (!ctx.isActive(token)) return;
      const item = res && res.item;
      if (item) {
        const id = String(item.id);
        state.items = [item, ...state.items.filter((x) => String(x.id) !== id)];
      }
      state.noteDraft = '';
      state.noteError = '';
    } catch (err) {
      if (!ctx.isActive(token)) return;
      state.noteError = (err && err.message) || 'Couldn\u2019t save that note — try again.';
      if (err && err.network) showOffline();
    } finally {
      state.adding = false;
      updateDom();
    }
  }

  async function deleteItem(id) {
    const key = String(id);
    if (!key || state.deleting.has(key) || state.clearing) return;
    state.deleting.add(key);
    updateDom();
    try {
      await api(`/api/chat/memory/${encodeURIComponent(key)}`, { method: 'DELETE' });
      if (!ctx.isActive(token)) return;
      state.items = state.items.filter((it) => String(it.id) !== key);
    } catch (err) {
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Couldn\u2019t delete that memory entry', 'error');
    } finally {
      state.deleting.delete(key);
      updateDom();
    }
  }

  async function clearAll() {
    if (state.clearing) return;
    const ok = await confirmDialog({
      title: 'Clear all tutor memory?',
      message: 'This removes every remembered question and note. The tutor will start fresh.',
      confirmLabel: 'Clear all',
      danger: true,
    });
    if (!ok) return;
    state.clearing = true;
    updateDom();
    try {
      await api('/api/chat/memory', { method: 'DELETE' });
      if (!ctx.isActive(token)) return;
      state.items = [];
      toast('Tutor memory cleared', 'info', 2200);
    } catch (err) {
      if (!ctx.isActive(token)) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Couldn\u2019t clear tutor memory', 'error');
    } finally {
      state.clearing = false;
      updateDom();
    }
  }

  function bind(screen) {
    if (!screen) return;
    screen.addEventListener('click', (e) => {
      const toggle = e.target.closest('[data-memory-toggle]');
      if (toggle) {
        const scope = toggle.getAttribute('data-memory-toggle') === 'chat' ? 'chat' : 'side';
        const open = scope === 'chat' ? state.openChat : state.openSide;
        setOpen(scope, !open);
        return;
      }
      const scopeBtn = e.target.closest('[data-tutor-memory-scope]');
      if (scopeBtn) {
        setScope(scopeBtn.getAttribute('data-tutor-memory-scope'));
        return;
      }
      if (e.target.closest('[data-memory-retry]')) {
        refresh({ showLoading: true });
        return;
      }
      const del = e.target.closest('[data-memory-delete]');
      if (del) {
        deleteItem(del.getAttribute('data-memory-delete'));
        return;
      }
      if (e.target.closest('[data-memory-clear]')) {
        clearAll();
      }
    });
    screen.addEventListener('submit', (e) => {
      const form = e.target.closest('[data-memory-form]');
      if (!form) return;
      e.preventDefault();
      addFromForm(form);
    });
    screen.addEventListener('input', (e) => {
      const input = e.target.closest('[data-memory-input]');
      if (!input) return;
      state.noteDraft = input.value;
    });
  }

  return {
    start,
    sidebarHtml,
    chatPanelHtml,
    bind,
    updateDom,
    refresh,
    setOpen,
    setScope,
    addFromForm,
    deleteItem,
    clearAll,
    isOpen: (scope) => (scope === 'chat' ? state.openChat : state.openSide),
    countText: () => displayCount(),
  };
}
