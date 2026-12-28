import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { brandMark, icon } from '../../shared/icons.js';
import { LANGUAGES, langClass } from '../../shared/lang.js';
import { errorMessages, esc, setButtonLoading, showOffline, toast } from '../../shared/ui.js';

const PRESETS = [5, 10, 15, 20, 30];

export async function renderOnboarding({ outlet, token }) {
  const allCodes = LANGUAGES.map((l) => l.code);
  const existing = ctx.settings || {};
  const state = {
    step: 1,
    preset: PRESETS.includes(Number(existing.daily_minutes)) ? Number(existing.daily_minutes) : 15,
    customMode: false,
    custom: '',
    active: new Set(Array.isArray(existing.active_languages) && existing.active_languages.length ? existing.active_languages : allCodes),
    minutes: PRESETS.includes(Number(existing.daily_minutes)) ? Number(existing.daily_minutes) : 15,
    error: '',
    busy: false,
  };
  const root = document.createElement('div');
  root.className = 'focus-screen onboard-screen';

  function stepDots() {
    return `<div class="steps" aria-hidden="true">
      <span class="step-dot${state.step >= 1 ? ' is-active' : ''}"></span>
      <span class="step-dot${state.step >= 2 ? ' is-active' : ''}"></span>
    </div>`;
  }

  function errorHtml() {
    return state.error ? `<div class="form-error" role="alert">${icon('x', 16)} <span>${esc(state.error)}</span></div>` : '';
  }

  function stepOne() {
    return `
      <div class="onboard-head">
        ${stepDots()}
        <h1 class="onboard-title">Let\u2019s mix your daily potion.</h1>
        <p class="muted">A few minutes of real conversation every day. How much time feels right?</p>
      </div>
      <div class="minute-grid" role="group" aria-label="Daily minutes">
        ${PRESETS.map(
          (m) => `<button type="button" class="minute-opt${!state.customMode && state.minutes === m ? ' is-selected' : ''}" data-preset="${m}" aria-pressed="${!state.customMode && state.minutes === m}">
            <span class="minute-num">${m}</span><span class="minute-unit">min</span>
          </button>`
        ).join('')}
      </div>
      <label class="field custom-minute-field" for="custom-minutes">
        <span class="label">Or set your own (1–180 minutes)</span>
        <div class="input-suffix">
          <input id="custom-minutes" class="input" type="number" inputmode="numeric" min="1" max="180" step="1" placeholder="e.g. 12" value="${esc(state.custom)}" />
          <span class="suffix">min</span>
        </div>
      </label>
      ${errorHtml()}
      <div class="onboard-actions">
        <button type="button" class="btn btn-primary btn-lg btn-block" data-next>Next ${icon('arrowRight', 18)}</button>
      </div>`;
  }

  function stepTwo() {
    return `
      <div class="onboard-head">
        ${stepDots()}
        <h1 class="onboard-title">Which languages are we brewing?</h1>
        <p class="muted">All five are on by default — toggle off any you don\u2019t want in your daily mix.</p>
      </div>
      <div class="lang-toggle-grid" role="group" aria-label="Active languages">
        ${LANGUAGES.map((l) => {
          const on = state.active.has(l.code);
          return `<button type="button" class="lang-toggle ${langClass(l.code)}${on ? ' is-on' : ''}" data-lang="${l.code}" role="checkbox" aria-checked="${on}">
            <span class="lang-toggle-check">${on ? icon('check', 16) : ''}</span>
            <span class="lang-toggle-text">
              <span class="lang-toggle-name"><span class="lang-dot" aria-hidden="true"></span>${esc(l.name)} <span class="lang-native">${esc(l.native)}</span></span>
              <span class="small muted">${esc(l.level)}</span>
            </span>
          </button>`;
        }).join('')}
      </div>
      ${errorHtml()}
      <div class="onboard-actions onboard-actions-split">
        <button type="button" class="btn btn-secondary btn-lg" data-back>${icon('arrowLeft', 18)} Back</button>
        <button type="button" class="btn btn-primary btn-lg" data-finish ${state.busy ? 'disabled' : ''}>${icon('sparkles', 18)} Start learning</button>
      </div>`;
  }

  function draw() {
    root.innerHTML = `
      <div class="onboard-card card">
        <div class="onboard-brand">${brandMark(40)}<span>Poly Potion</span></div>
        ${state.step === 1 ? stepOne() : stepTwo()}
      </div>`;
    bind();
  }

  function bind() {
    root.querySelectorAll('[data-preset]').forEach((b) => {
      b.addEventListener('click', () => {
        state.preset = Number(b.getAttribute('data-preset'));
        state.customMode = false;
        state.custom = '';
        state.minutes = state.preset;
        state.error = '';
        draw();
      });
    });
    const custom = root.querySelector('#custom-minutes');
    if (custom) {
      custom.addEventListener('input', () => {
        state.custom = custom.value;
        if (custom.value.trim() === '') {
          state.customMode = false;
          state.preset = 15;
          state.minutes = 15;
          root.querySelectorAll('[data-preset]').forEach((b) => {
            const on = Number(b.getAttribute('data-preset')) === 15;
            b.classList.toggle('is-selected', on);
            b.setAttribute('aria-pressed', String(on));
          });
          return;
        }
        state.customMode = true;
        const n = Number(custom.value);
        if (Number.isInteger(n) && n >= 1 && n <= 180) state.minutes = n;
        root.querySelectorAll('[data-preset]').forEach((b) => {
          b.classList.remove('is-selected');
          b.setAttribute('aria-pressed', 'false');
        });
      });
    }
    const next = root.querySelector('[data-next]');
    if (next) {
      next.addEventListener('click', () => {
        state.error = '';
        let minutes = state.minutes;
        if (state.customMode) {
          const raw = state.custom.trim();
          const n = Number(raw);
          if (!raw || !Number.isInteger(n) || n < 1 || n > 180) {
            state.error = 'Enter a whole number of minutes between 1 and 180.';
            draw();
            return;
          }
          minutes = n;
        }
        state.minutes = minutes;
        state.step = 2;
        draw();
      });
    }
    root.querySelectorAll('[data-lang]').forEach((b) => {
      b.addEventListener('click', () => {
        const code = b.getAttribute('data-lang');
        if (state.active.has(code)) state.active.delete(code);
        else state.active.add(code);
        state.error = '';
        draw();
      });
    });
    const back = root.querySelector('[data-back]');
    if (back) {
      back.addEventListener('click', () => {
        state.step = 1;
        state.error = '';
        draw();
      });
    }
    const finish = root.querySelector('[data-finish]');
    if (finish) {
      finish.addEventListener('click', async () => {
        if (state.busy) return;
        state.error = '';
        if (state.active.size === 0) {
          state.error = 'Keep at least one language active — your potion needs an ingredient!';
          draw();
          return;
        }
        const active = allCodes.filter((c) => state.active.has(c));
        state.busy = true;
        setButtonLoading(finish, true, 'Mixing…');
        try {
          const updated = await api('/api/settings', {
            method: 'PUT',
            body: { daily_minutes: state.minutes, active_languages: active, onboarded: true },
          });
          if (!ctx.isActive(token)) return;
          ctx.settings = updated;
          toast('Your potion is ready — benvenuto!', 'success');
          ctx.navigate('#/home');
        } catch (err) {
          state.busy = false;
          if (err && err.network) {
            showOffline();
            if (finish) setButtonLoading(finish, false);
            return;
          }
          state.error = errorMessages(err).join(' ');
          draw();
          if (err && err.status === 400) toast('Please check the highlighted fields', 'error');
        }
      });
    }
  }

  outlet.innerHTML = '';
  outlet.appendChild(root);
  draw();
}
