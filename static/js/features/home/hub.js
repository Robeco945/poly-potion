// Hub (#/home): global goal/streak/schedule hint and per-language cards.
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { DAY_LABELS, formatDate, lang as langMeta } from '../../shared/lang.js';
import { esc, greeting, showLoadError, showOffline, spinner } from '../../shared/ui.js';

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

function cardStatus(entry) {
  const session = entry.today_session;
  if (session) {
    if (session.status === 'completed') return "Today's session done (Completed)";
    const total = Number(session.items_total) || 0;
    const k = Math.min(total, (Number(session.items_done) || 0) + 1);
    return `Session in progress · item ${k} of ${total}`;
  }
  if (entry.next_lesson && entry.next_lesson.title) {
    return `Not started · Next: ${entry.next_lesson.title}`;
  }
  return 'Not started · All lessons completed';
}

function langCardHtml(entry) {
  const pills = [];
  if (!entry.active) pills.push('<span class="pill pill-muted">Paused</span>');
  if (entry.suggested_today) pills.push('<span class="pill pill-primary">Suggested today</span>');
  const completed = Number(entry.lessons_completed) || 0;
  const total = Number(entry.lessons_total) || 0;
  return `<article class="card hub-lang-card lang-${esc(entry.code)}${entry.active ? '' : ' is-paused'}" data-hub-lang="${esc(entry.code)}">
    <div class="hub-lang-head">
      <div class="hub-lang-title">
        <span class="lang-dot" aria-hidden="true"></span>
        <div>
          <h2 class="hub-lang-name">${esc(entry.name)}</h2>
          <span class="hub-lang-native">${esc(entry.native_name)}</span>
        </div>
      </div>
      ${pills.length ? `<div class="hub-lang-pills">${pills.join('')}</div>` : ''}
    </div>
    <div class="hub-mini-stats">
      <div class="hub-mini-stat"><strong>${esc(entry.due_count)}</strong><span class="small muted">Due</span></div>
      <div class="hub-mini-stat"><strong>${esc(fmtMinutes(entry.minutes_today))} min</strong><span class="small muted">Today</span></div>
      <div class="hub-mini-stat"><strong>${esc(completed)}/${esc(total)}</strong><span class="small muted">Lessons</span></div>
    </div>
    <p class="small muted hub-status-line">${esc(cardStatus(entry))}</p>
    <a class="btn btn-secondary lang-open-btn" href="#/${esc(entry.code)}">Open ${esc(entry.name)}</a>
  </article>`;
}

function draw(outlet, data) {
  const g = data.global || {};
  const minutesToday = Number(g.minutes_today) || 0;
  const goal = Number(g.daily_minutes) || 15;
  const goalMet = minutesToday >= goal;
  const streak = g.streak || { current: 0, best: 0 };
  const due = Number(g.due_count_total) || 0;
  const suggestedCode = data.suggested_language || 'it';
  const languages = Array.isArray(data.languages) ? data.languages : [];
  const suggestedEntry = languages.find((l) => l.code === suggestedCode);
  const suggestedName = (suggestedEntry && suggestedEntry.name) || langMeta(suggestedCode).name;
  const weekday = DAY_LABELS[data.weekday] || data.weekday || '';

  outlet.innerHTML = `
    <section class="screen screen-hub">
      <div class="screen-head hub-head">
        <div>
          <p class="eyebrow">${esc(weekday)} ${esc(formatDate(data.date))}</p>
          <h1 class="screen-title">${esc(greeting())}</h1>
        </div>
      </div>

      <div class="hub-hero">
        <section class="card hub-goal-card" aria-label="Daily goal, streak and schedule">
          <div class="goal-top">
            <div class="ring-wrap">${ringSvg(minutesToday, goal)}</div>
            <div class="goal-stats">
              <div class="stat-line">
                <span class="stat-icon stat-flame">${icon('flame', 22)}</span>
                <div>
                  <div class="stat-value">${esc(streak.current)} <span class="stat-unit">day${Number(streak.current) === 1 ? '' : 's'}</span></div>
                  <div class="small muted">streak · best ${esc(streak.best)}</div>
                </div>
              </div>
              <div class="stat-line">
                <span class="stat-icon">${icon('phrasebook', 22)}</span>
                <div>
                  <div class="stat-value">${esc(due)} <span class="stat-unit">card${due === 1 ? '' : 's'} due</span></div>
                  <div class="small muted">across all languages</div>
                </div>
              </div>
            </div>
          </div>
          <p class="goal-caption">${goalMet ? `${icon('check', 16)} Daily goal met — lovely work!` : `${esc(fmtMinutes(Math.max(0, goal - minutesToday)))} min to hit today\u2019s goal`}</p>
          <div class="hub-suggest">
            <p class="hub-suggest-line"><strong>Suggested today:</strong> ${esc(suggestedName)}</p>
            <p class="small muted">From your weekly schedule — study any language you like.</p>
          </div>
        </section>

        <section class="card hub-how-card">
          <h2 class="card-title">How today works</h2>
          <ul class="hub-how-list">
            <li>Pick any language below — each one has its own space.</li>
            <li>Each language has its own daily session, review and word tests.</li>
            <li>The goal ring and streak count all your study together.</li>
          </ul>
          <a class="btn btn-secondary" href="#/progress">${icon('progress', 18)} View overall progress</a>
        </section>
      </div>

      <section class="hub-langs" aria-labelledby="hub-langs-title">
        <h2 class="section-heading" id="hub-langs-title">${icon('sparkles', 20)} Your languages</h2>
        <div class="hub-lang-grid">${languages.map(langCardHtml).join('')}</div>
      </section>
    </section>`;
}

export async function renderHub({ outlet, token }) {
  outlet.innerHTML = `<section class="screen screen-hub"><div class="loading-page small-page">${spinner('Mixing your hub\u2026')}</div></section>`;
  let data;
  try {
    data = await api('/api/languages/overview');
  } catch (err) {
    if (!ctx.isActive(token)) return;
    if (err && err.network) showOffline();
    else showLoadError(outlet, err, () => renderHub({ outlet, token }), 'Hub didn\u2019t load');
    return;
  }
  if (!ctx.isActive(token)) return;
  ctx.home = { ...data, main_language: data.suggested_language };
  draw(outlet, data);
}
