import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { DAYS, DAY_LABELS, LANGUAGES, lang as langMeta, langClass, ttsLang } from '../../shared/lang.js';
import { speakText, watchForVoice } from '../../shared/speech.js';
import {
  THEME_CHANGE_EVENT,
  getThemePref,
  resolveTheme,
  setThemePref,
} from '../../shared/theme.js';
import {
  errorMessages,
  esc,
  setButtonLoading,
  showLoadError,
  showOffline,
  spinner,
  toast,
} from '../../shared/ui.js';

const PRESETS = [5, 10, 15, 20, 30];
let settingsThemeAbort = null;

const AI_OPTIONS = [
  { value: 'auto', title: 'Auto (recommended)', desc: 'Tries opencode, then DeepSeek, then Ollama.' },
  { value: 'opencode', title: 'opencode', desc: 'Local opencode tutor agent first, with fallbacks.' },
  { value: 'deepseek', title: 'DeepSeek', desc: 'DeepSeek API first — only when a key is configured.' },
  { value: 'ollama', title: 'Ollama', desc: 'Local Ollama model first, with fallbacks.' },
];

export async function renderSettings({ outlet, token }) {
  outlet.innerHTML = `<section class="screen screen-settings"><div class="loading-page small-page">${spinner('Opening settings…')}</div></section>`;

  let saved;
  let engines = null;
  let health = null;
  try {
    const [s, e, h] = await Promise.all([
      api('/api/settings'),
      api('/api/chat/engines').catch(() => null),
      api('/healthz').catch(() => null),
    ]);
    saved = s;
    engines = e;
    health = h;
  } catch (err) {
    if (!ctx.isActive(token)) return;
    outlet.innerHTML = `<section class="screen screen-settings"><div id="settings-error-slot"></div></section>`;
    showLoadError(
      outlet.querySelector('#settings-error-slot'),
      err,
      () => renderSettings({ outlet, token }),
      'Settings didn\u2019t load'
    );
    return;
  }
  if (!ctx.isActive(token)) return;
  ctx.settings = saved;

  const allCodes = LANGUAGES.map((l) => l.code);
  const draft = {
    daily_minutes: Number(saved.daily_minutes) || 15,
    preset: PRESETS.includes(Number(saved.daily_minutes)) ? Number(saved.daily_minutes) : null,
    custom: PRESETS.includes(Number(saved.daily_minutes)) ? '' : String(saved.daily_minutes),
    active_languages: allCodes.filter((c) => (saved.active_languages || []).includes(c)),
    schedule: { ...saved.schedule },
    tts_rate: Number(saved.tts_rate) || 0.9,
    tutor_autoplay: saved.tutor_autoplay !== false,
    ai_engine: saved.ai_engine || 'auto',
  };
  // Make sure schedule only references active languages.
  Object.keys(draft.schedule).forEach((day) => {
    if (!draft.active_languages.includes(draft.schedule[day])) {
      draft.schedule[day] = draft.active_languages[0] || 'it';
    }
  });

  let dirty = false;
  let saving = false;
  let testLang = 'it';

  const engineMap = new Map(((engines && engines.engines) || []).map((e) => [e.id, e]));

  function activeLangs() {
    return allCodes.filter((c) => draft.active_languages.includes(c));
  }

  function engineStatusHtml(id) {
    if (!engines) return '';
    if (id === 'auto') {
      const order = engines.order || [];
      return order.length ? `<span class="engine-state is-up"><span class="engine-dot"></span>Will try ${esc(order.join(' → '))}</span>` : `<span class="engine-state is-down"><span class="engine-dot"></span>No engine online right now</span>`;
    }
    const e = engineMap.get(id);
    if (!e) return '';
    return `<span class="engine-state ${e.available ? 'is-up' : 'is-down'}"><span class="engine-dot"></span>${esc(e.available ? 'Available' : 'Unavailable')}${e.detail ? ` · ${esc(e.detail)}` : ''}</span>`;
  }

  function activeListHtml() {
    return activeLangs()
      .map((code) => {
        const l = langMeta(code);
        return `<button type="button" class="lang-toggle is-on ${langClass(code)}" data-active-lang="${code}" role="checkbox" aria-checked="true">
          <span class="lang-toggle-check">${icon('check', 16)}</span>
          <span class="lang-toggle-text">
            <span class="lang-toggle-name"><span class="lang-dot" aria-hidden="true"></span>${esc(l.name)} <span class="lang-native">${esc(l.native)}</span></span>
            <span class="small muted">${esc(l.level)}</span>
          </span>
        </button>`;
      })
      .join('');
  }

  function inactiveListHtml() {
    return allCodes
      .filter((code) => !draft.active_languages.includes(code))
      .map((code) => {
        const l = langMeta(code);
        return `<button type="button" class="lang-toggle ${langClass(code)}" data-active-lang="${code}" role="checkbox" aria-checked="false">
          <span class="lang-toggle-check"></span>
          <span class="lang-toggle-text">
            <span class="lang-toggle-name"><span class="lang-dot" aria-hidden="true"></span>${esc(l.name)} <span class="lang-native">${esc(l.native)}</span></span>
            <span class="small muted">${esc(l.level)}</span>
          </span>
        </button>`;
      })
      .join('');
  }

  function scheduleRowsHtml() {
    const options = activeLangs();
    return DAYS.map((day) => {
      const cur = draft.schedule[day] || options[0];
      return `<div class="day-row">
        <label class="day-label" for="sched-${day}">${esc(DAY_LABELS[day])}</label>
        <div class="day-select-wrap ${langClass(cur)}">
          <span class="lang-dot" aria-hidden="true"></span>
          <select id="sched-${day}" class="select day-select" data-sched-day="${day}" aria-label="${esc(DAY_LABELS[day])} main language">
            ${options.map((c) => `<option value="${c}" ${c === cur ? 'selected' : ''}>${esc(langMeta(c).name)}</option>`).join('')}
          </select>
        </div>
      </div>`;
    }).join('');
  }

  function aiOptionsHtml() {
    return AI_OPTIONS.map(
      (o) => `<label class="radio-opt${draft.ai_engine === o.value ? ' is-selected' : ''}">
        <input type="radio" name="ai-engine" value="${o.value}" ${draft.ai_engine === o.value ? 'checked' : ''} />
        <span class="radio-body">
          <span class="radio-title">${esc(o.title)}</span>
          <span class="small muted">${esc(o.desc)}</span>
          ${engineStatusHtml(o.value)}
        </span>
      </label>`
    ).join('');
  }

  function hourseHtml() {
    const v = Number(draft.tts_rate) || 0.9;
    return `${v.toFixed(2)}×`;
  }

  outlet.innerHTML = `
    <section class="screen screen-settings">
      <div class="screen-head">
        <div>
          <h1 class="screen-title">Settings</h1>
          <p class="screen-sub">Tune your potion — it adapts to how you learn.</p>
        </div>
      </div>

      <form class="settings-form" id="settings-form" novalidate>
        <div class="form-error" id="settings-form-error" hidden role="alert"></div>

        <div class="settings-grid">
          <section class="card settings-card">
            <h2 class="settings-title">${icon('clock', 19)} Daily goal</h2>
            <p class="small muted">Used to fit your daily session length.</p>
            <div class="minute-grid" role="group" aria-label="Daily minutes">
              ${PRESETS.map(
                (m) => `<button type="button" class="minute-opt${draft.preset === m ? ' is-selected' : ''}" data-set-preset="${m}" aria-pressed="${draft.preset === m}">
                  <span class="minute-num">${m}</span><span class="minute-unit">min</span>
                </button>`
              ).join('')}
            </div>
            <label class="field custom-minute-field" for="set-minutes-custom">
              <span class="label">Or set your own (1–180 minutes)</span>
              <div class="input-suffix">
                <input id="set-minutes-custom" class="input" type="number" inputmode="numeric" min="1" max="180" step="1" placeholder="e.g. 12" value="${esc(draft.custom)}" />
                <span class="suffix">min</span>
              </div>
            </label>
          </section>

          <section class="card settings-card">
            <h2 class="settings-title">${icon('phrasebook', 19)} Active languages</h2>
            <p class="small muted">Due reviews from all languages still appear daily. Keep at least one on.</p>
            <div class="lang-toggle-list" id="active-lang-list"></div>
            <div class="lang-toggle-list inactive-list" id="inactive-lang-list"></div>
          </section>

          <section class="card settings-card is-wide">
            <h2 class="settings-title">${icon('list', 19)} Weekly schedule</h2>
            <p class="small muted">Suggests a language for each day on Home — any language can still be studied.</p>
            <div class="schedule-grid" id="schedule-rows"></div>
          </section>

          <section class="card settings-card appearance-card">
            <h2 class="settings-title">${icon('sun', 19)} Appearance</h2>
            <p class="small muted">Choose how Poly Potion looks. System follows your device’s light or dark mode.</p>
            <div class="theme-options" id="theme-options" role="radiogroup" aria-label="Appearance">
              ${[
                ['auto', 'System', 'Follows your device', 'refresh'],
                ['light', 'Light', 'Warm cream', 'sun'],
                ['dark', 'Dark', 'Cosy plum', 'moon'],
              ]
                .map(([value, title, desc, ic]) => {
                  const on = getThemePref() === value;
                  return `<button type="button" class="theme-opt${on ? ' is-active' : ''}" data-theme-choice="${value}" role="radio" aria-checked="${on}">
                    <span class="theme-opt-icon">${icon(ic, 17)}</span>
                    <span class="theme-opt-text"><strong>${esc(title)}</strong><span>${esc(desc)}</span></span>
                  </button>`;
                })
                .join('')}
            </div>
            <p class="small muted appearance-status" id="appearance-status" role="status" aria-live="polite"></p>
          </section>

          <section class="card settings-card">
            <h2 class="settings-title">${icon('volume', 19)} Speech</h2>
            <p class="small muted">Playback speed for the tutor voice. Slow mode always plays at 0.7×.</p>
            <div class="range-row">
              <input id="tts-rate" class="range" type="range" min="0.5" max="2" step="0.05" value="${esc(draft.tts_rate)}" aria-label="Text-to-speech rate" />
              <output class="range-value" id="tts-rate-val" for="tts-rate">${hourseHtml()}</output>
            </div>
            <div class="range-scale small muted"><span>0.5× slow</span><span>1.0× natural</span><span>2.0× fast</span></div>
            <div class="test-voice">
              <label class="field inline-field" for="test-lang">
                <span class="label">Test voice</span>
                <select id="test-lang" class="select">
                  ${LANGUAGES.map((l) => `<option value="${l.code}" ${l.code === testLang ? 'selected' : ''}>${esc(l.name)}</option>`).join('')}
                </select>
              </label>
              <button type="button" class="btn btn-secondary" id="test-voice-btn">${icon('volume', 17)} Play test</button>
            </div>
            <p class="voice-notice" id="tts-notice" hidden></p>
            <label class="switch settings-switch" for="tutor-autoplay">
              <input id="tutor-autoplay" type="checkbox" ${draft.tutor_autoplay ? 'checked' : ''} />
              <span class="switch-ui" aria-hidden="true"></span>
              <span class="switch-text">
                <span class="label">Speak tutor replies and my messages automatically</span>
                <span class="small muted">When off, press Play on any message in the tutor chat.</span>
              </span>
            </label>
          </section>

          <section class="card settings-card">
            <h2 class="settings-title">${icon('sparkles', 19)} AI tutor engine</h2>
            <p class="small muted">Preference order for chat and optional exercise feedback. If the first choice is unavailable, the next one is tried.</p>
            <div class="radio-list" id="ai-options">${aiOptionsHtml()}</div>
          </section>

          <section class="card settings-card">
            <h2 class="settings-title">${icon('download', 19)} Your data</h2>
            <p class="small muted">All progress lives on the desktop and syncs automatically between phone and desktop. Download a full JSON backup any time.</p>
            <button type="button" class="btn btn-secondary" id="download-export">${icon('download', 17)} Download JSON export</button>
          </section>

          <section class="card settings-card about-card">
            <h2 class="settings-title">${icon('sparkles', 19)} About Poly Potion</h2>
            <p class="small muted">A friendly daily language potion for Italian, Finnish, Russian, Ukrainian and Chinese — dialogues, SRS reviews, speaking practice and a tutor for real conversation.</p>
            ${health ? `<p class="tiny muted">Version ${esc(health.version || '')}${health.seed_version ? ` · content ${esc(health.seed_version)}` : ''}</p>` : ''}
          </section>
        </div>
      </form>

      <div class="save-bar" id="save-bar">
        <span class="save-note small muted" id="save-note">No unsaved changes</span>
        <button type="button" class="btn btn-primary" id="save-settings" disabled>${icon('check', 18)} Save changes</button>
      </div>
    </section>`;

  const form = outlet.querySelector('#settings-form');
  const formError = outlet.querySelector('#settings-form-error');
  const saveBtn = outlet.querySelector('#save-settings');
  const saveNote = outlet.querySelector('#save-note');
  const saveBar = outlet.querySelector('#save-bar');
  const activeList = outlet.querySelector('#active-lang-list');
  const inactiveList = outlet.querySelector('#inactive-lang-list');
  const scheduleRows = outlet.querySelector('#schedule-rows');
  const minuteInput = outlet.querySelector('#set-minutes-custom');
  const rateInput = outlet.querySelector('#tts-rate');
  const rateVal = outlet.querySelector('#tts-rate-val');
  const ttsNotice = outlet.querySelector('#tts-notice');

  function setFormError(lines) {
    if (!lines || !lines.length) {
      formError.hidden = true;
      formError.innerHTML = '';
      return;
    }
    formError.innerHTML = `${icon('x', 16)} <span>${lines.map(esc).join(' ')}</span>`;
    formError.hidden = false;
  }

  function markDirty() {
    dirty = true;
    saveBtn.disabled = saving;
    saveNote.textContent = 'Unsaved changes';
    saveBar.classList.add('is-dirty');
  }

  function syncMinutePresets() {
    outlet.querySelectorAll('[data-set-preset]').forEach((b) => {
      const on = draft.preset === Number(b.getAttribute('data-set-preset'));
      b.classList.toggle('is-selected', on);
      b.setAttribute('aria-pressed', String(on));
    });
  }

  function bindLangToggles() {
    outlet.querySelectorAll('[data-active-lang]').forEach((b) =>
      b.addEventListener('click', () => {
        const code = b.getAttribute('data-active-lang');
        const isOn = draft.active_languages.includes(code);
        if (isOn) {
          if (draft.active_languages.length <= 1) {
            setFormError(['Keep at least one language active — your potion needs an ingredient!']);
            toast('Keep at least one language active', 'info');
            return;
          }
          draft.active_languages = draft.active_languages.filter((c) => c !== code);
          const fallback = activeLangs()[0];
          DAYS.forEach((day) => {
            if (draft.schedule[day] === code) draft.schedule[day] = fallback;
          });
        } else {
          draft.active_languages = allCodes.filter((c) => c === code || draft.active_languages.includes(c));
        }
        setFormError([]);
        markDirty();
        renderLangControls();
      })
    );
  }

  function bindSchedule() {
    scheduleRows.querySelectorAll('[data-sched-day]').forEach((sel) => {
      sel.addEventListener('change', () => {
        const day = sel.getAttribute('data-sched-day');
        draft.schedule[day] = sel.value;
        const wrap = sel.closest('.day-select-wrap');
        if (wrap) wrap.className = `day-select-wrap ${langClass(sel.value)}`;
        markDirty();
      });
    });
  }

  function renderLangControls() {
    activeList.innerHTML = activeListHtml();
    inactiveList.innerHTML = inactiveListHtml();
    inactiveList.hidden = !inactiveList.innerHTML;
    scheduleRows.innerHTML = scheduleRowsHtml();
    bindLangToggles();
    bindSchedule();
  }

  // Daily goal controls
  outlet.querySelectorAll('[data-set-preset]').forEach((b) =>
    b.addEventListener('click', () => {
      const m = Number(b.getAttribute('data-set-preset'));
      draft.daily_minutes = m;
      draft.preset = m;
      draft.custom = '';
      minuteInput.value = '';
      syncMinutePresets();
      setFormError([]);
      markDirty();
    })
  );
  minuteInput.addEventListener('input', () => {
    draft.custom = minuteInput.value;
    if (minuteInput.value.trim() === '') {
      draft.preset = null;
      syncMinutePresets();
      markDirty();
      return;
    }
    draft.preset = null;
    syncMinutePresets();
    const n = Number(minuteInput.value);
    if (Number.isInteger(n) && n >= 1 && n <= 180) draft.daily_minutes = n;
    markDirty();
  });

  // Speech controls
  rateInput.addEventListener('input', () => {
    draft.tts_rate = Number(rateInput.value);
    rateVal.textContent = hourseHtml();
    ttsNotice.hidden = true;
    markDirty();
  });
  const autoplayInput = outlet.querySelector('#tutor-autoplay');
  if (autoplayInput) {
    autoplayInput.addEventListener('change', () => {
      draft.tutor_autoplay = autoplayInput.checked;
      markDirty();
    });
  }
  outlet.querySelector('#test-lang').addEventListener('change', (e) => {
    testLang = e.target.value;
    ttsNotice.hidden = true;
    if (stopTestVoiceWatch) {
      stopTestVoiceWatch();
      stopTestVoiceWatch = null;
    }
  });
  let stopTestVoiceWatch = null;
  const hideTestNoticeWhenVoiceArrives = (langCode) => {
    if (stopTestVoiceWatch) stopTestVoiceWatch();
    stopTestVoiceWatch = watchForVoice(langCode, () => {
      if (ttsNotice && ttsNotice.isConnected) {
        ttsNotice.hidden = true;
        ttsNotice.textContent = '';
      }
      stopTestVoiceWatch = null;
    });
  };
  outlet.querySelector('#test-voice-btn').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    const lm = langMeta(testLang);
    const sample = lm.sample || 'Hello!';
    const clickedLang = testLang;
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    const res = await speakText(sample, { langCode: clickedLang, rate: draft.tts_rate });
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    if (stopTestVoiceWatch) {
      stopTestVoiceWatch();
      stopTestVoiceWatch = null;
    }
    if (res && res.ok) {
      ttsNotice.hidden = true;
    } else if (res && res.reason === 'cancelled') {
      return;
    } else {
      const reason = res && res.reason;
      ttsNotice.textContent =
        reason === 'no-voice'
          ? `No ${lm.name} voice on this device — read the text instead.`
          : reason === 'unsupported'
          ? `Audio isn't supported in this browser — read the text instead.`
          : `Couldn't play audio for ${lm.name} — try again.`;
      ttsNotice.hidden = false;
      if (reason === 'no-voice' && clickedLang === testLang) hideTestNoticeWhenVoiceArrives(clickedLang);
    }
  });

  // AI engine radios
  outlet.querySelector('#ai-options').addEventListener('change', (e) => {
    const input = e.target.closest('input[name="ai-engine"]');
    if (!input) return;
    draft.ai_engine = input.value;
    outlet.querySelectorAll('#ai-options .radio-opt').forEach((label) => {
      const radio = label.querySelector('input');
      label.classList.toggle('is-selected', radio.checked);
    });
    markDirty();
  });

  // Export download
  outlet.querySelector('#download-export').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    setButtonLoading(btn, true, 'Preparing export…');
    try {
      const data = await api('/api/export');
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const ymd = String(data.exported_at || new Date().toISOString()).slice(0, 10);
      const a = document.createElement('a');
      const url = URL.createObjectURL(blob);
      a.href = url;
      a.download = `poly-potion-export-${ymd}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast('Export downloaded', 'success');
    } catch (err) {
      if (err && err.network) showOffline();
      else toast((err && err.message) || 'Could not prepare the export', 'error');
    } finally {
      setButtonLoading(btn, false);
    }
  });

  function collectPayload() {
    const errors = [];
    let minutes = draft.daily_minutes;
    if (draft.preset === null) {
      const raw = minuteInput.value.trim();
      const n = Number(raw);
      if (!raw || !Number.isInteger(n) || n < 1 || n > 180) {
        errors.push('Enter a whole number of daily minutes between 1 and 180.');
      } else {
        minutes = n;
      }
    }
    if (!Number.isInteger(minutes) || minutes < 1 || minutes > 180) {
      if (!errors.length) errors.push('Daily minutes must be between 1 and 180.');
    }
    if (!draft.active_languages.length) errors.push('Keep at least one language active.');
    const schedule = {};
    DAYS.forEach((day) => {
      const v = draft.schedule[day];
      schedule[day] = draft.active_languages.includes(v) ? v : draft.active_languages[0];
    });
    const rate = Number(Number(draft.tts_rate).toFixed(2));
    if (!(rate >= 0.5 && rate <= 2)) errors.push('Speech rate must be between 0.5 and 2.0.');
    return {
      errors,
      payload: {
        daily_minutes: minutes,
        active_languages: allCodes.filter((c) => draft.active_languages.includes(c)),
        schedule,
        tts_rate: rate,
        tutor_autoplay: !!draft.tutor_autoplay,
        ai_engine: draft.ai_engine,
      },
    };
  }

  saveBtn.addEventListener('click', async () => {
    if (saving) return;
    const { errors, payload } = collectPayload();
    if (errors.length) {
      setFormError(errors);
      toast('Please fix the highlighted settings first', 'error');
      saveBar.scrollIntoView({ block: 'nearest' });
      return;
    }
    setFormError([]);
    saving = true;
    setButtonLoading(saveBtn, true, 'Saving…');
    try {
      const updated = await api('/api/settings', { method: 'PUT', body: payload });
      if (!ctx.isActive(token)) return;
      ctx.settings = updated;
      saved = updated;
      dirty = false;
      saving = false;
      setButtonLoading(saveBtn, false);
      saveBtn.disabled = true;
      saveNote.textContent = 'All changes saved';
      saveBar.classList.remove('is-dirty');
      // Reflect server-normalised values in the draft.
      draft.daily_minutes = Number(updated.daily_minutes) || draft.daily_minutes;
      draft.active_languages = allCodes.filter((c) => (updated.active_languages || []).includes(c));
      draft.schedule = { ...updated.schedule };
      draft.tts_rate = Number(updated.tts_rate) || draft.tts_rate;
      draft.tutor_autoplay = updated.tutor_autoplay !== false;
      draft.ai_engine = updated.ai_engine || draft.ai_engine;
      if (autoplayInput) autoplayInput.checked = draft.tutor_autoplay;
      toast('Settings saved', 'success');
    } catch (err) {
      saving = false;
      if (!ctx.isActive(token)) return;
      if (saveBtn.isConnected) setButtonLoading(saveBtn, false);
      if (err && err.network) {
        showOffline();
        return;
      }
      const lines = errorMessages(err);
      setFormError(lines);
      toast('Could not save — please check the highlighted settings', 'error');
    }
  });

  // Appearance (System / Light / Dark) — instant, persisted in localStorage only.
  const themeButtons = Array.from(outlet.querySelectorAll('[data-theme-choice]'));
  const themeStatusEl = outlet.querySelector('#appearance-status');
  function themeStatusText() {
    const pref = getThemePref();
    const resolved = resolveTheme(pref);
    if (pref === 'auto') return `System appearance — currently ${resolved === 'dark' ? 'Dark' : 'Light'}.`;
    return `${resolved === 'dark' ? 'Dark' : 'Light'} appearance is on.`;
  }
  function syncThemeControls() {
    const pref = getThemePref();
    themeButtons.forEach((b) => {
      const on = b.getAttribute('data-theme-choice') === pref;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-checked', String(on));
    });
    if (themeStatusEl) themeStatusEl.textContent = themeStatusText();
  }
  themeButtons.forEach((b) => {
    b.addEventListener('click', () => {
      setThemePref(b.getAttribute('data-theme-choice'));
      syncThemeControls();
    });
  });
  if (settingsThemeAbort) {
    try {
      settingsThemeAbort.abort();
    } catch {
      /* ignore */
    }
  }
  settingsThemeAbort = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const onThemeChange = () => syncThemeControls();
  if (settingsThemeAbort) {
    window.addEventListener(THEME_CHANGE_EVENT, onThemeChange, { signal: settingsThemeAbort.signal });
  } else {
    window.addEventListener(THEME_CHANGE_EVENT, onThemeChange);
  }
  syncThemeControls();

  renderLangControls();
  syncMinutePresets();
}
