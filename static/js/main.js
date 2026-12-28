// Poly Potion app entry: theme, service worker, quick-ask, shell boot + TTS delegation.
import { ctx } from './shared/state.js';
import { icon } from './shared/icons.js';
import { lang as langMeta } from './shared/lang.js';
import { toast } from './shared/ui.js';
import { speakText, stopListening, stopSpeaking, watchForVoice } from './shared/speech.js';
import { initQuickAsk } from './shared/quickask.js';
import { initTheme, resolvedTheme, toggleTheme } from './shared/theme.js';
import { initShell } from './shell/shell.js';

function syncThemeButtons() {
  const dark = resolvedTheme() === 'dark';
  const label = dark ? 'Switch to light mode' : 'Switch to dark mode';
  document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
    btn.setAttribute('aria-label', label);
    btn.setAttribute('title', label);
    btn.innerHTML = icon(dark ? 'sun' : 'moon', 19);
  });
}

function registerServiceWorker() {
  // Root-scoped worker at /sw.js controls start_url "/" and scope "/".
  // Remove the earlier /static/-scoped registration if one is still present.
  if (typeof navigator.serviceWorker.getRegistrations === 'function') {
    navigator.serviceWorker
      .getRegistrations()
      .then((regs) => {
        for (const reg of regs) {
          try {
            if (new URL(reg.scope).pathname === '/static/') reg.unregister();
          } catch {
            /* ignore */
          }
        }
      })
      .catch(() => {});
  }
  navigator.serviceWorker
    .register('/sw.js', { scope: '/' })
    .then((reg) => {
      reg.addEventListener('updatefound', () => {
        const worker = reg.installing;
        if (!worker) return;
        worker.addEventListener('statechange', () => {
          // Activate an updated worker in the background; never force a reload.
          if (worker.state === 'installed' && navigator.serviceWorker.controller) {
            try {
              worker.postMessage({ type: 'SKIP_WAITING' });
            } catch {
              /* ignore */
            }
          }
        });
      });
    })
    .catch(() => {
      /* offline shell is best-effort */
    });
}

function bindTtsDelegation() {
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-tts]');
    if (!btn || btn.disabled) return;
    const text = btn.getAttribute('data-tts');
    const code = btn.getAttribute('data-lang') || 'it';
    const slow = btn.getAttribute('data-slow') === '1';
    const baseRate = Number(ctx.settings && ctx.settings.tts_rate) || 0.9;
    const clickToken = (btn.__ttsToken = (btn.__ttsToken || 0) + 1);
    btn.classList.add('is-loading');
    btn.setAttribute('aria-busy', 'true');
    const res = await speakText(text, { langCode: code, slow, rate: baseRate });
    if (btn.isConnected && btn.__ttsToken === clickToken) {
      btn.classList.remove('is-loading');
      btn.removeAttribute('aria-busy');
    }
    const scope = btn.closest('[data-speak-root], [data-tts-scope]');
    const holder = scope && scope.querySelector('[data-voice-notice]');
    if (res && res.ok) {
      if (holder && holder.isConnected) {
        holder.hidden = true;
        holder.textContent = '';
        holder.dataset.voiceWatch = '';
      }
      return;
    }
    const reason = res && res.reason;
    if (reason === 'cancelled') return;
    const name = langMeta(code).name;
    const msg =
      reason === 'no-voice'
        ? `No ${name} voice on this device — read the text instead.`
        : reason === 'unsupported'
        ? 'Audio is not supported in this browser — read the text instead.'
        : reason === 'error'
        ? "Couldn't play audio — try again."
        : null;
    if (!msg) return;
    if (holder) {
      holder.textContent = msg;
      holder.hidden = false;
      if (reason === 'no-voice') {
        holder.dataset.voiceWatch = code;
        watchForVoice(code, () => {
          if (holder.dataset.voiceWatch === code && holder.isConnected) {
            holder.hidden = true;
            holder.textContent = '';
          }
        });
      } else {
        holder.dataset.voiceWatch = '';
      }
    } else {
      toast(msg, reason === 'error' ? 'error' : 'info');
    }
  });
}

async function boot() {
  initTheme();
  if ('serviceWorker' in navigator) registerServiceWorker();
  window.addEventListener('poly-themechange', syncThemeButtons);
  document.addEventListener('click', (e) => {
    const btn = e.target && e.target.closest ? e.target.closest('[data-theme-toggle]') : null;
    if (!btn) return;
    toggleTheme();
  });
  initQuickAsk();
  bindTtsDelegation();
  await initShell();
  syncThemeButtons();
  window.addEventListener('hashchange', () => {
    stopSpeaking();
    stopListening();
  });
}

boot();
