import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { lang as langMeta, langClass } from '../../shared/lang.js';
import { bindAiFeedback } from '../../shared/feedback.js';
import { wireSpeakPractice } from '../../shared/speak.js';
import {
  confirmDialog,
  esc,
  setButtonLoading,
  showLoadError,
  showOffline,
  toast,
} from '../../shared/ui.js';
import { fmtMinutes, itemHtml, kindLabel } from './items.js';

export async function renderSession({ outlet, token }) {
  const initialSessionId = ctx.pendingSessionId;
  ctx.pendingSessionId = null;
  let session = null;
  let idx = 0;
  let view = 'items';
  let revealed = false;
  let busy = false;
  let completing = false;
  let selectedChoice = null;

  const active = () => ctx.isActive(token);

  async function load() {
    outlet.innerHTML = `<div class="session-shell"><main class="session-body"><div class="session-inner"><div class="loading-page"><div class="spinner"></div><p class="muted">Mixing today\u2019s session…</p></div></div></main></div>`;
    try {
      const data = initialSessionId
        ? await api(`/api/sessions/${encodeURIComponent(initialSessionId)}`)
        : await api('/api/sessions/daily', { method: 'POST', body: {} });
      if (!active()) return;
      session = data;
      busy = false;
      completing = false;
      revealed = false;
      selectedChoice = null;
      const items = session.items || [];
      if (session.status === 'completed') {
        view = 'summary';
        idx = Math.max(0, items.length - 1);
      } else {
        view = 'items';
        if (session.next_seq) {
          const found = items.findIndex((i) => i.seq === session.next_seq);
          idx = found >= 0 ? found : 0;
        } else {
          idx = Math.max(0, items.length - 1);
        }
      }
      draw('top');
    } catch (err) {
      if (!active()) return;
      outlet.innerHTML = `<div class="session-shell"><main class="session-body"><div class="session-inner"><div id="session-error"></div></div></main></div>`;
      showLoadError(outlet.querySelector('#session-error'), err, () => load(), 'Session didn\u2019t load');
    }
  }

  async function refreshSession() {
    try {
      const data = await api(`/api/sessions/${encodeURIComponent(session.id)}`);
      if (!active()) return;
      session = data;
      if (session.status === 'completed') {
        view = 'summary';
        draw('top');
      } else {
        if (idx >= session.items.length) idx = session.items.length - 1;
        draw('result');
      }
    } catch (err) {
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not refresh the session', 'error');
    }
  }

  async function submitAnswer(body, btn, loadingLabel) {
    if (busy || !session || view !== 'items') return;
    const cur = session.items[idx];
    if (!cur || cur.status !== 'pending') return;
    busy = true;
    if (btn && btn.tagName === 'BUTTON') setButtonLoading(btn, true, loadingLabel || 'Saving…');
    try {
      const res = await api(`/api/sessions/${encodeURIComponent(session.id)}/item/${cur.seq}/answer`, {
        method: 'POST',
        body,
      });
      if (!active()) return;
      session = res.session;
      busy = false;
      revealed = false;
      selectedChoice = null;
      draw('result');
      return true;
    } catch (err) {
      busy = false;
      if (btn && btn.tagName === 'BUTTON' && btn.isConnected) setButtonLoading(btn, false);
      if (!active()) return false;
      if (err && err.network) {
        showOffline();
      } else if (err && err.status === 409) {
        await refreshSession();
      } else {
        toast((err && err.message) || 'Could not save your answer', 'error');
      }
      return false;
    }
  }

  async function finishSession(btn) {
    if (completing || !session) return;
    completing = true;
    if (btn) setButtonLoading(btn, true, 'Finishing…');
    try {
      const res = await api(`/api/sessions/${encodeURIComponent(session.id)}/complete`, {
        method: 'POST',
        body: {},
      });
      if (!active()) return;
      session = res;
      view = 'summary';
      draw('top');
    } catch (err) {
      completing = false;
      if (btn && btn.isConnected) setButtonLoading(btn, false);
      if (!active()) return;
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not finish the session', 'error');
    }
  }

  async function finishEarly() {
    if (!session || completing) return;
    const pending = session.items.filter((i) => i.status === 'pending').length;
    if (!pending) {
      await finishSession(outlet.querySelector('[data-next]'));
      return;
    }
    const ok = await confirmDialog({
      title: 'Finish session early?',
      message: `${pending} item${pending === 1 ? '' : 's'} will be skipped. Your progress so far is saved.`,
      confirmLabel: 'Finish early',
    });
    if (ok) await finishSession(outlet.querySelector('[data-next]'));
  }

  function summaryHtml() {
    const s = session;
    const items = s.items || [];
    const done = items.filter((i) => i.status === 'done').length;
    const skipped = items.filter((i) => i.status === 'skipped').length;
    const streak = s.streak || null;
    const already = !!s.already_completed;
    return `<div class="session-shell session-summary-shell">
      <main class="session-body">
        <div class="session-inner">
          <div class="card summary-card">
            <div class="summary-badge">${icon('sparkles', 30)}</div>
            <h1 class="summary-title">${already ? 'Today\u2019s session is complete' : 'Session complete!'}</h1>
            <p class="muted">${already ? 'You already finished today\u2019s potion — come back tomorrow for the next mix.' : 'Bella lì! Here\u2019s what you brewed today.'}</p>
            <div class="summary-stats">
              ${streak ? `<div class="summary-stat"><strong>${esc(streak.current)}</strong><span>day streak</span></div>` : ''}
              <div class="summary-stat"><strong>${esc(fmtMinutes(s.minutes))}</strong><span>minutes</span></div>
              <div class="summary-stat"><strong>${esc(s.xp)}</strong><span>XP earned</span></div>
              <div class="summary-stat"><strong>${done}/${items.length}</strong><span>items done</span></div>
            </div>
            ${streak && streak.best > streak.current ? `<p class="small muted summary-best">Best streak so far: ${esc(streak.best)} days</p>` : ''}
            ${skipped ? `<p class="small muted">${skipped} item${skipped === 1 ? '' : 's'} skipped — they\u2019ll be waiting next time.</p>` : ''}
            <h2 class="subhead summary-list-title">Your session</h2>
            <ul class="summary-list${items.length > 6 ? ' is-long' : ''}">
              ${items
                .map(
                  (it) => `<li class="summary-item ${it.status === 'done' ? 'is-done' : 'is-skipped'}">
                    <span class="summary-tick">${it.status === 'done' ? icon('check', 15) : icon('x', 14)}</span>
                    <span class="summary-kind">${esc(kindLabel(it))}</span>
                    <span class="summary-item-status small muted">${it.status === 'done' ? 'Done' : 'Skipped'}</span>
                  </li>`
                )
                .join('')}
            </ul>
            <div class="summary-actions">
              <a class="btn btn-primary btn-lg" href="#/${encodeURIComponent(s.language)}" data-session-done>${icon('home', 18)} Back to ${esc(langMeta(s.language).name)}</a>
              <a class="btn btn-secondary btn-lg" href="#/progress">${icon('progress', 18)} View progress</a>
            </div>
          </div>
        </div>
      </main>
    </div>`;
  }

  function headerHtml() {
    const n = session.items.length;
    const pending = session.items.filter((i) => i.status === 'pending').length;
    const pct = n ? Math.round(((idx + 1) / n) * 100) : 0;
    const title = session.kind === 'review' ? 'Review' : 'Daily session';
    return `<header class="session-head">
      <div class="session-head-inner">
        <button class="icon-btn" type="button" data-exit aria-label="Leave session (progress is saved)" title="Leave session — progress is saved">${icon('arrowLeft', 20)}</button>
        <div class="session-head-text">
          <h1 class="session-title">${title} <span class="muted">· ${esc(langMeta(session.language).name)}</span></h1>
          <div class="session-sub">Item ${idx + 1} of ${n}</div>
        </div>
        ${pending > 0 ? `<button class="btn btn-ghost btn-sm finish-early" type="button" data-finish-early>Finish early</button>` : '<span class="finish-early-spacer"></span>'}
      </div>
      <div class="session-progress" role="progressbar" aria-valuemin="1" aria-valuemax="${n}" aria-valuenow="${idx + 1}" aria-label="Session progress">
        <div class="session-progress-fill" style="width:${pct}%"></div>
      </div>
    </header>`;
  }

  function footerHtml(item) {
    const n = session.items.length;
    const allDone = session.items.every((i) => i.status !== 'pending');
    const isLast = idx === n - 1 || allDone;
    const nextLabel = isLast ? 'Finish session' : 'Next';
    const blocked = item.status !== 'done';
    return `<footer class="session-footer">
      <div class="session-footer-inner">
        <button class="btn btn-secondary" type="button" data-prev ${idx === 0 ? 'disabled' : ''}>${icon('arrowLeft', 18)} Previous</button>
        <span class="footer-hint small muted" aria-live="polite">${blocked ? 'Finish this item to continue' : ''}</span>
        <button class="btn btn-primary" type="button" data-next ${blocked ? 'disabled' : ''}>${esc(nextLabel)} ${icon(isLast ? 'check' : 'arrowRight', 18)}</button>
      </div>
    </footer>`;
  }

  function draw(scrollMode = 'top') {
    if (view === 'summary') {
      outlet.innerHTML = summaryHtml();
      window.scrollTo(0, 0);
      return;
    }
    const items = session.items || [];
    if (!items.length) {
      outlet.innerHTML = `<div class="session-shell"><main class="session-body"><div class="session-inner"><div class="card summary-card"><h1 class="summary-title">Nothing to practise today</h1><p class="muted">Your session is empty — try adding a phrase or adjusting your settings.</p><div class="summary-actions"><a class="btn btn-primary" href="#/home">Back to home</a></div></div></div></main></div>`;
      return;
    }
    if (idx < 0) idx = 0;
    if (idx >= items.length) idx = items.length - 1;
    const item = items[idx];
    const state = { revealed };
    outlet.innerHTML = `<div class="session-shell ${langClass(session.language)}">
      ${headerHtml()}
      <main class="session-body">
        <div class="session-inner" data-askable data-ask-lang="${esc(session.language)}" data-ask-source="${esc(((session.kind === 'review' ? 'Review' : 'Daily session') + ' · ' + kindLabel(item)).slice(0, 120))}">${itemHtml(item, state)}</div>
      </main>
      ${footerHtml(item)}
    </div>`;
    bind(item);
    if (scrollMode === 'top') {
      window.scrollTo(0, 0);
    } else if (scrollMode === 'result') {
      const target = outlet.querySelector('.feedback, .srs-result, .speak-done, .done-banner, .session-card');
      if (target && typeof target.scrollIntoView === 'function') {
        const top = target.getBoundingClientRect().top + window.scrollY - 90;
        window.scrollTo(0, Math.max(0, top));
      }
    }
  }

  function bind(item) {
    const root = outlet;
    bindAiFeedback(root);

    root.querySelectorAll('[data-exit]').forEach((b) =>
      b.addEventListener('click', () => ctx.navigate(`#/${encodeURIComponent(session.language)}`))
    );
    root.querySelectorAll('[data-finish-early]').forEach((b) => b.addEventListener('click', finishEarly));

    root.querySelectorAll('[data-prev]').forEach((b) =>
      b.addEventListener('click', () => {
        if (idx > 0) {
          idx -= 1;
          revealed = false;
          selectedChoice = null;
          draw('top');
        }
      })
    );

    root.querySelectorAll('[data-next]').forEach((b) =>
      b.addEventListener('click', async () => {
        if (item.status !== 'done' || completing) return;
        const allDone = session.items.every((i) => i.status !== 'pending');
        if (allDone) {
          await finishSession(b);
        } else if (idx < session.items.length - 1) {
          idx += 1;
          revealed = false;
          selectedChoice = null;
          draw('top');
        }
      })
    );

    root.querySelectorAll('[data-reveal]').forEach((b) =>
      b.addEventListener('click', () => {
        revealed = true;
        draw('keep');
      })
    );

    root.querySelectorAll('[data-grade]').forEach((b) =>
      b.addEventListener('click', () => {
        const grade = b.getAttribute('data-grade');
        submitAnswer({ grade }, b, 'Saving…');
      })
    );

    root.querySelectorAll('[data-item-done]').forEach((b) =>
      b.addEventListener('click', () => submitAnswer({}, b, 'Saving…'))
    );

    root.querySelectorAll('[data-toggle-translations]').forEach((b) => {
      b.addEventListener('click', () => {
        const lines = root.querySelector('[data-dialogue-lines]');
        if (!lines) return;
        const hidden = lines.classList.toggle('hide-translations');
        b.setAttribute('aria-pressed', String(!hidden));
        b.textContent = hidden ? 'Show translations' : 'Hide translations';
      });
    });

    // Multiple choice
    const choices = root.querySelectorAll('[data-choice]');
    const checkBtn = root.querySelector('[data-check]');
    if (choices.length) {
      choices.forEach((c) =>
        c.addEventListener('click', () => {
          selectedChoice = c.getAttribute('data-choice');
          choices.forEach((other) => {
            const on = other === c;
            other.classList.toggle('is-selected', on);
            other.setAttribute('aria-pressed', String(on));
          });
          if (checkBtn) checkBtn.disabled = false;
        })
      );
    }

    const input = root.querySelector('[data-answer-input]');
    if (input) {
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && (input.tagName !== 'TEXTAREA' || e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          if (checkBtn) checkBtn.click();
        }
      });
    }
    if (checkBtn) {
      checkBtn.addEventListener('click', () => {
        const p = item.payload || {};
        let answer = '';
        if (p.exercise_type === 'multiple_choice') {
          if (!selectedChoice) {
            toast('Pick an answer first', 'info');
            return;
          }
          answer = selectedChoice;
        } else {
          answer = input ? input.value.trim() : '';
          if (!answer) {
            toast('Type your answer first', 'info');
            if (input) input.focus();
            return;
          }
        }
        submitAnswer({ answer }, checkBtn, 'Checking…');
      });
    }

    // Speak practice widget
    if (item.kind === 'speak' && item.status !== 'done') {
      const scope = root.querySelector('.item-speak');
      if (scope) {
        wireSpeakPractice(scope, {
          langCode: item.language,
          target: (item.payload && item.payload.target) || '',
          onAnswer: async (payload) => {
            const ok = await submitAnswer(payload, null, 'Saving…');
            if (!ok) throw new Error('answer not saved');
          },
        });
      }
    }
  }

  await load();
}
