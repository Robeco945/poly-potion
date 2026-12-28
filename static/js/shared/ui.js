// Shared UI helpers: escaping, toasts, offline overlay, confirm dialogs, error cards.
import { icon } from './icons.js';

export function esc(value) {
  return String(value === undefined || value === null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const TOAST_ICONS = { success: 'check', error: 'x', info: 'sparkles' };

export function toast(message, type = 'info', timeout = 4200) {
  const stack = document.getElementById('toasts');
  if (!stack) return;
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.setAttribute('role', type === 'error' ? 'alert' : 'status');
  el.innerHTML = `<span class="toast-icon">${icon(TOAST_ICONS[type] || 'sparkles', 18)}</span><span class="toast-text">${esc(message)}</span>`;
  stack.appendChild(el);
  while (stack.children.length > 3) stack.firstElementChild.remove();
  setTimeout(() => {
    el.classList.add('is-leaving');
    setTimeout(() => el.remove(), 220);
  }, timeout);
}

let offlineRetry = null;
export function setOfflineRetry(fn) {
  offlineRetry = fn;
}

export function hideOffline() {
  const el = document.getElementById('offline-overlay');
  if (el) {
    el.hidden = true;
    el.innerHTML = '';
  }
}

export function showOffline() {
  const el = document.getElementById('offline-overlay');
  if (!el) return;
  if (!el.hidden && el.firstElementChild) return;
  el.innerHTML = `
    <div class="offline-card card" role="alertdialog" aria-modal="true" aria-labelledby="offline-title">
      <div class="offline-icon">${icon('offline', 36)}</div>
      <h2 id="offline-title">Can't reach Poly Potion — is the desktop on?</h2>
      <p class="muted">Check that the desktop is awake and on your tailnet, then try again.</p>
      <button class="btn btn-primary" type="button" id="offline-retry-btn">${icon('refresh', 18)} Try again</button>
    </div>`;
  el.hidden = false;
  const btn = el.querySelector('#offline-retry-btn');
  btn.addEventListener('click', () => {
    hideOffline();
    if (typeof offlineRetry === 'function') offlineRetry();
  });
  btn.focus();
}

// Renders an inline error card into `container` (non-network errors), or the
// global offline overlay for network failures. Returns the retry button.
export function showLoadError(container, err, retry, title = 'Something went wrong') {
  if (err && err.network) {
    showOffline();
    return null;
  }
  container.innerHTML = `
    <div class="card error-card" role="alert">
      <div class="error-icon">${icon('x', 22)}</div>
      <div>
        <h2>${esc(title)}</h2>
        <p class="muted">${esc((err && err.message) || 'Please try again.')}</p>
        <button class="btn btn-secondary" type="button" data-retry>${icon('refresh', 18)} Try again</button>
      </div>
    </div>`;
  const btn = container.querySelector('[data-retry]');
  if (btn && retry) btn.addEventListener('click', retry);
  return btn;
}

export function confirmDialog({ title, message, confirmLabel = 'Confirm', cancelLabel = 'Cancel', danger = false }) {
  return new Promise((resolve) => {
    const dlg = document.createElement('dialog');
    dlg.className = 'modal';
    dlg.innerHTML = `
      <h2>${esc(title)}</h2>
      <p class="muted">${esc(message)}</p>
      <div class="modal-actions">
        <button class="btn btn-secondary" type="button" data-act="cancel">${esc(cancelLabel)}</button>
        <button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" type="button" data-act="ok">${esc(confirmLabel)}</button>
      </div>`;
    document.body.appendChild(dlg);
    const finish = (val) => {
      if (dlg.open) dlg.close();
      dlg.remove();
      resolve(val);
    };
    dlg.querySelector('[data-act="cancel"]').addEventListener('click', () => finish(false));
    dlg.querySelector('[data-act="ok"]').addEventListener('click', () => finish(true));
    dlg.addEventListener('cancel', (e) => {
      e.preventDefault();
      finish(false);
    });
    dlg.addEventListener('click', (e) => {
      if (e.target === dlg) finish(false);
    });
    if (typeof dlg.showModal === 'function') dlg.showModal();
    else finish(window.confirm(`${title}\n\n${message}`));
    const ok = dlg.querySelector('[data-act="ok"]');
    if (ok) ok.focus();
  });
}

export function greeting(date = new Date()) {
  const h = date.getHours();
  if (h >= 5 && h < 12) return 'Buongiorno!';
  if (h >= 12 && h < 18) return 'Buon pomeriggio!';
  return 'Buonasera!';
}

export function formatInterval(days) {
  if (days === null || days === undefined) return '';
  const d = Number(days);
  if (!Number.isFinite(d)) return '';
  if (d < 1) {
    const mins = Math.max(1, Math.round(d * 24 * 60));
    return `${mins} min`;
  }
  const rounded = Math.round(d * 10) / 10;
  return `${rounded} ${rounded === 1 ? 'day' : 'days'}`;
}

export function debounce(fn, ms = 250) {
  let t = null;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}

export function spinner(label = 'Loading…') {
  return `<div class="loading-row" role="status"><span class="spinner" aria-hidden="true"></span><span>${esc(label)}</span></div>`;
}

export function setButtonLoading(btn, loading, loadingLabel) {
  if (!btn) return;
  if (loading) {
    btn.dataset.label = btn.innerHTML;
    btn.disabled = true;
    btn.classList.add('is-loading');
    btn.innerHTML = `<span class="spinner spinner-sm" aria-hidden="true"></span>${esc(loadingLabel || 'Working…')}`;
  } else {
    btn.disabled = false;
    btn.classList.remove('is-loading');
    if (btn.dataset.label) btn.innerHTML = btn.dataset.label;
  }
}

export function errorMessages(err) {
  if (err && err.payload && Array.isArray(err.payload.messages)) return err.payload.messages;
  if (err && err.payload && Array.isArray(err.payload.errors)) return err.payload.errors;
  return [(err && err.message) || 'Something went wrong'];
}

export function langChip(code, name, nativeName, extra = '') {
  return `<span class="lang-chip lang-${esc(code)} ${extra}"><span class="lang-dot" aria-hidden="true"></span><span>${esc(name || code)}</span>${nativeName ? `<span class="lang-native">${esc(nativeName)}</span>` : ''}</span>`;
}

export function dueLabel(dueAt) {
  if (!dueAt) return '';
  return dueAt;
}

// Word-by-word literal gloss line ("Literally: Un (a) caffè (coffee) …").
// Rendered only when a non-empty literal value is present; escaped user/content
// text. Shared by phrasebook, lesson detail and daily session screens.
export function literalLine(value) {
  const text = value == null ? '' : String(value).trim();
  if (!text) return '';
  return `<p class="literal"><span class="literal-label">Literally:</span> <span class="literal-text">${esc(text)}</span></p>`;
}
