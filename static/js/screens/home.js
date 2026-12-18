import { api } from '../api.js';
import { ctx } from '../state.js';
import { icon } from '../icons.js';
import { DAY_LABELS, formatDate, lang, langClass } from '../lang.js';
import { esc, greeting, setButtonLoading, showLoadError, showOffline, toast } from '../ui.js';

function fmtMinutes(m) {
  const n = Number(m) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function ringSvg(minutes, goal) {
  const goalN = Number(goal) || 1;
  const pct = Math.min(1, Math.max(0, (Number(minutes) || 0) / goalN));
  const r = 38;
  const c = 2 * Math.PI * r;
  const off = c * (1 - pct);
  const met = pct >= 1;
  return `<svg class="ring" width="116" height="116" viewBox="0 0 116 116" role="img" aria-label="${esc(fmtMinutes(minutes))} of ${esc(goal)} minutes done today">
    <circle cx="58" cy="58" r="${r}" class="ring-track"></circle>
    <circle cx="58" cy="58" r="${r}" class="ring-fill${met ? ' is-met' : ''}" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}"></circle>
    <text x="58" y="55" text-anchor="middle" class="ring-num">${esc(fmtMinutes(minutes))}</text>
    <text x="58" y="71" text-anchor="middle" class="ring-sub">of ${esc(goal)} min</text>
  </svg>`;
}

function sessionStatusLine(s) {
  const bits = [`${esc(fmtMinutes(s.minutes))} min`, `${esc(s.xp)} XP`, `${esc(s.items_done)}/${esc(s.items_total)} items`];
  return bits.join(' · ');
}

function lastSessionHtml(s) {
  if (!s) {
    return `<div class="empty-inline">
      <p class="muted">No sessions yet — your first daily potion is waiting.</p>
      <a class="link-btn" href="#/lessons">Or browse the lessons first</a>
    </div>`;
  }
  const lm = lang(s.language);
  return `<div class="last-session-row">
    <div class="last-session-main">
      <span class="lang-dot lang-dot-${esc(s.language)}" aria-hidden="true"></span>
      <div>
        <div class="last-session-title">${esc(formatDate(s.date))} · ${esc(lm.name)}</div>
        <div class="small muted">${sessionStatusLine(s)}</div>
      </div>
    </div>
    <span class="pill ${s.status === 'completed' ? 'pill-success' : 'pill-warn'}">${s.status === 'completed' ? 'Completed' : 'In progress'}</span>
  </div>`;
}

function draw(outlet, data, token) {
  const lm = lang(data.main_language);
  const serverLang = data.language || {};
  const displayName = serverLang.name || lm.name;
  const nativeName = serverLang.native_name || lm.native;
  const today = data.today_session;
  const todayDone = today && today.status === 'completed';
  const todayActive = today && today.status !== 'completed';
  const goal = Number(data.daily_minutes) || 15;
  const minutesToday = Number(data.minutes_today) || 0;
  const goalMet = minutesToday >= goal;
  const due = Number(data.due_count) || 0;
  const streak = data.streak || { current: 0, best: 0 };
  const weekday = DAY_LABELS[data.weekday] || data.weekday || '';
  const activeChips = (data.active_languages || []).map((code) => {
    const l = lang(code);
    return `<span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span><span>${esc(l.name)}</span><span class="lang-native">${esc(l.native)}</span></span>`;
  }).join('');

  let ctaLabel = 'Start daily session';
  let ctaIcon = 'play';
  let ctaSub = `${goal} min · adapted to your day`;
  let ctaClass = 'btn btn-primary btn-lg btn-start';
  if (todayDone) {
    ctaLabel = 'Review today\u2019s session';
    ctaIcon = 'check';
    ctaClass = 'btn btn-secondary btn-lg btn-start';
    ctaSub = '';
  } else if (todayActive) {
    ctaLabel = 'Continue today\u2019s session';
    ctaIcon = 'play';
    ctaSub = `Item ${Math.min(today.items_total, today.items_done + 1)} of ${today.items_total}`;
  }

  const scheduleNote = data.fallback
    ? 'Your scheduled language is taking a break — here is the next active one.'
    : 'From your weekly schedule.';

  outlet.innerHTML = `
    <section class="screen screen-home">
      <div class="screen-head home-head">
        <div>
          <p class="eyebrow">${esc(weekday)} ${esc(formatDate(data.date))} · Today\u2019s focus: ${esc(displayName)}</p>
          <h1 class="screen-title">${esc(greeting())}</h1>
        </div>
      </div>

      <div class="hero-grid">
        <section class="card hero-main ${langClass(data.main_language)}">
          <div class="hero-main-top">
            <span class="kicker">Today\u2019s main language</span>
            <span class="lang-chip ${langClass(data.main_language)}"><span class="lang-dot" aria-hidden="true"></span>${esc(displayName)}</span>
          </div>
          <div class="hero-lang">
            <h2 class="hero-lang-name">${esc(displayName)}</h2>
            <p class="hero-lang-native">${esc(nativeName)}</p>
            <p class="hero-note">${esc(scheduleNote)}</p>
          </div>
          <div class="hero-cta">
            <button class="${ctaClass}" type="button" id="start-session">
              ${icon(ctaIcon, 20)} <span>${esc(ctaLabel)}</span>
            </button>
            ${ctaSub ? `<span class="hero-cta-sub">${esc(ctaSub)}</span>` : ''}
          </div>
          ${todayDone ? `<div class="today-done">${icon('check', 16)} <span>Today\u2019s session is done — ${sessionStatusLine(today)}</span></div>` : ''}
          ${todayActive ? `<div class="today-progress"><div class="meter"><div class="meter-fill" style="width:${Math.round((today.items_done / Math.max(1, today.items_total)) * 100)}%"></div></div><span class="small muted">${today.items_done} of ${today.items_total} items done</span></div>` : ''}
        </section>

        <section class="card hero-side" aria-label="Daily goal and streak">
          <div class="goal-top">
            <div class="ring-wrap">${ringSvg(minutesToday, goal)}</div>
            <div class="goal-stats">
              <div class="stat-line">
                <span class="stat-icon stat-flame">${icon('flame', 22)}</span>
                <div>
                  <div class="stat-value">${esc(streak.current)} <span class="stat-unit">day${streak.current === 1 ? '' : 's'}</span></div>
                  <div class="small muted">streak · best ${esc(streak.best)}</div>
                </div>
              </div>
              <div class="stat-line">
                <span class="stat-icon">${icon('phrasebook', 22)}</span>
                <div>
                  <div class="stat-value">${esc(due)} <span class="stat-unit">card${due === 1 ? '' : 's'}</span></div>
                  <div class="small muted">due for review</div>
                </div>
              </div>
            </div>
          </div>
          <p class="goal-caption">${goalMet ? `${icon('check', 16)} Daily goal met — lovely work!` : `${esc(fmtMinutes(Math.max(0, goal - minutesToday)))} min to hit today\u2019s goal`}</p>
        </section>
      </div>

      <div class="lang-row">
        <span class="small muted lang-row-label">Your languages</span>
        <div class="chip-row">${activeChips || '<span class="small muted">No active languages yet.</span>'}</div>
      </div>

      <div class="quick-grid">
        <a class="card quick-card" href="#/core">
          <span class="quick-icon">${icon('core', 22)}</span>
          <span class="quick-text"><strong>Core 100</strong><span>The words that build sentences</span></span>
          ${icon('chevronRight', 18)}
        </a>
        <a class="card quick-card" href="#/lessons">
          <span class="quick-icon">${icon('lessons', 22)}</span>
          <span class="quick-text"><strong>Lessons</strong><span>Follow your path step by step</span></span>
          ${icon('chevronRight', 18)}
        </a>
        <a class="card quick-card" href="#/phrasebook">
          <span class="quick-icon">${icon('phrasebook', 22)}</span>
          <span class="quick-text"><strong>Phrasebook</strong><span>Phrases for real life</span></span>
          ${icon('chevronRight', 18)}
        </a>
        <a class="card quick-card" href="#/tutor">
          <span class="quick-icon">${icon('tutor', 22)}</span>
          <span class="quick-text"><strong>Tutor</strong><span>Practise a conversation</span></span>
          ${icon('chevronRight', 18)}
        </a>
      </div>

      <section class="card last-session">
        <div class="card-head">
          <h2 class="card-title">Last session</h2>
          <a class="link-btn" href="#/progress">View progress</a>
        </div>
        ${lastSessionHtml(data.last_session)}
      </section>
    </section>`;

  const btn = outlet.querySelector('#start-session');
  btn.addEventListener('click', async () => {
    setButtonLoading(btn, true, 'Mixing your potion…');
    try {
      await api('/api/sessions/daily', { method: 'POST', body: {} });
      if (ctx.isActive(token)) ctx.navigate('#/session');
    } catch (err) {
      setButtonLoading(btn, false);
      if (err && err.network) {
        showOffline();
      } else {
        toast((err && err.message) || 'Could not start the session', 'error');
      }
    }
  });
}

export async function renderHome({ outlet, token }) {
  ctx.home = null;
  outlet.innerHTML = `<div class="loading-page"><div class="spinner"></div><p class="muted">Warming up your potion…</p></div>`;
  let data;
  try {
    data = await api('/api/home');
  } catch (err) {
    if (!ctx.isActive(token)) return;
    showLoadError(outlet, err, () => renderHome({ outlet, token }), 'Home didn\u2019t load');
    return;
  }
  if (!ctx.isActive(token)) return;
  ctx.home = data;
  draw(outlet, data, token);
}
