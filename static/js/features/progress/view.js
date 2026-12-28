import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { formatDate, lang as langMeta, langClass } from '../../shared/lang.js';
import { esc, showLoadError, spinner } from '../../shared/ui.js';

const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const DOW1 = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];

function parseYmd(ymd) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ymd || ''));
  if (!m) return null;
  return new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
}

function dow(ymd, short = false) {
  const d = parseYmd(ymd);
  if (!d) return '';
  const i = d.getUTCDay();
  return short ? DOW1[i] : DOW[i];
}

function fmtMinutes(m) {
  const n = Number(m) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function goalChartHtml(days) {
  if (!days.length) return `<p class="muted small">No daily-goal history yet.</p>`;
  const max = Math.max(1, ...days.map((d) => Math.max(Number(d.minutes) || 0, Number(d.goal) || 0)));
  const todayDate = days[days.length - 1].date;
  const metCount = days.filter((d) => d.met).length;
  return `<div class="bars bars14" role="group" aria-label="Daily goal minutes for the last ${days.length} days">
      ${days
        .map((d) => {
          const mins = Number(d.minutes) || 0;
          const goal = Number(d.goal) || 1;
          const h = Math.max(3, Math.round((mins / max) * 100));
          const goalPct = Math.min(100, Math.round((goal / max) * 100));
          const isToday = d.date === todayDate;
          const label = `${formatDate(d.date)}: ${fmtMinutes(mins)} of ${goal} min${d.met ? ' — goal met' : ''}`;
          return `<div class="bar-col${isToday ? ' is-today' : ''}" role="img" aria-label="${esc(label)}" title="${esc(label)}">
            <div class="bar-track">
              <div class="bar-fill${d.met ? ' is-met' : ''}" style="height:${h}%"></div>
              <div class="bar-goal" style="bottom:${goalPct}%"></div>
            </div>
            <span class="bar-label">${esc(dow(d.date, true))}</span>
          </div>`;
        })
        .join('')}
    </div>
    <div class="chart-foot">
      <span class="small muted">Today: ${esc(fmtMinutes(days[days.length - 1].minutes))} / ${esc(days[days.length - 1].goal)} min</span>
      <span class="small muted">${metCount} of ${days.length} days met</span>
    </div>`;
}

function forecastHtml(forecast) {
  if (!forecast.length) return `<p class="muted small">Nothing scheduled yet — start a session to add cards.</p>`;
  const max = Math.max(1, ...forecast.map((d) => Number(d.count) || 0));
  const total = forecast.reduce((a, d) => a + (Number(d.count) || 0), 0);
  return `<div class="bars bars7" role="group" aria-label="Review cards due over the next 7 days">
      ${forecast
        .map((d) => {
          const count = Number(d.count) || 0;
          const h = count > 0 ? Math.max(6, Math.round((count / max) * 100)) : 2;
          const isToday = d === forecast[0];
          const label = `${formatDate(d.date)}: ${count} card${count === 1 ? '' : 's'} due`;
          return `<div class="bar-col${isToday ? ' is-today' : ''}" role="img" aria-label="${esc(label)}" title="${esc(label)}">
            <span class="bar-value">${count}</span>
            <div class="bar-track${count === 0 ? ' is-zero' : ''}">
              <div class="bar-fill${count > 0 ? ' is-met' : ''}" style="height:${h}%"></div>
            </div>
            <span class="bar-label">${esc(dow(d.date))}</span>
          </div>`;
        })
        .join('')}
    </div>
    <div class="chart-foot">
      <span class="small muted">${total} card${total === 1 ? '' : 's'} coming up in 7 days</span>
    </div>`;
}

function langCardHtml(l) {
  const mastery = Math.max(0, Math.min(1, Number(l.mastery) || 0));
  const pct = Math.round(mastery * 100);
  return `<div class="card lang-progress-card ${langClass(l.code)}">
    <div class="lp-head">
      <div class="lp-title">
        <span class="lang-dot" aria-hidden="true"></span>
        <div>
          <strong>${esc(l.name)}</strong>
          <span class="lp-native">${esc(l.native_name || '')}</span>
        </div>
      </div>
      <span class="lp-mastery-pct">${pct}%</span>
    </div>
    <div class="lp-mastery" role="img" aria-label="${esc(l.name)} vocabulary mastery ${pct} percent">
      <div class="lp-mastery-fill" style="width:${pct}%"></div>
    </div>
    <div class="small muted lp-mastery-label">${esc(l.words_learned)} of ${esc(l.items_total)} words learned</div>
    <dl class="lp-stats">
      <div><dt>XP</dt><dd>${esc(l.xp)}</dd></div>
      <div><dt>Minutes</dt><dd>${esc(fmtMinutes(l.minutes))}</dd></div>
      <div><dt>Lessons</dt><dd>${esc(l.lessons_completed)}/${esc(l.lessons_total)}</dd></div>
      <div><dt>Sessions</dt><dd>${esc(l.sessions_completed)}</dd></div>
      <div><dt>Cards due</dt><dd>${esc(l.cards_due)}/${esc(l.cards_total)}</dd></div>
      <div><dt>Reviews</dt><dd>${esc(l.reviews)}</dd></div>
    </dl>
  </div>`;
}

export async function renderProgress({ outlet, token }) {
  outlet.innerHTML = `<section class="screen screen-progress"><div class="loading-page small-page">${spinner('Adding up your progress…')}</div></section>`;
  let data;
  try {
    data = await api('/api/progress');
  } catch (err) {
    if (!ctx.isActive(token)) return;
    outlet.innerHTML = `<section class="screen screen-progress"><div id="progress-error"></div></section>`;
    showLoadError(outlet.querySelector('#progress-error'), err, () => renderProgress({ outlet, token }), 'Progress didn\u2019t load');
    return;
  }
  if (!ctx.isActive(token)) return;

  const streak = data.streak || { current: 0, best: 0 };
  const langs = data.languages || [];
  const totalXp = langs.reduce((a, l) => a + (Number(l.xp) || 0), 0);
  const recent = data.recent_sessions || [];

  outlet.innerHTML = `
    <section class="screen screen-progress">
      <div class="screen-head">
        <div>
          <h1 class="screen-title">Progress</h1>
          <p class="screen-sub">Your potion getting stronger, day by day.</p>
        </div>
        <a class="btn btn-secondary btn-sm" href="#/home">${icon('home', 16)} Home</a>
      </div>

      <div class="streak-grid">
        <div class="card streak-card">
          <span class="streak-icon streak-flame">${icon('flame', 26)}</span>
          <div><div class="streak-num">${esc(streak.current)}</div><div class="small muted">day streak</div></div>
        </div>
        <div class="card streak-card">
          <span class="streak-icon">${icon('trophy', 26)}</span>
          <div><div class="streak-num">${esc(streak.best)}</div><div class="small muted">best streak</div></div>
        </div>
        <div class="card streak-card">
          <span class="streak-icon">${icon('sparkles', 26)}</span>
          <div><div class="streak-num">${esc(totalXp)}</div><div class="small muted">total XP</div></div>
        </div>
      </div>

      <div class="progress-charts">
        <section class="card chart-card">
          <div class="card-head">
            <h2 class="card-title">Daily goal</h2>
            <span class="small muted">Last 14 days</span>
          </div>
          ${goalChartHtml(data.daily_goal || [])}
        </section>
        <section class="card chart-card">
          <div class="card-head">
            <h2 class="card-title">Review forecast</h2>
            <span class="small muted">Next 7 days</span>
          </div>
          ${forecastHtml(data.review_forecast || [])}
        </section>
      </div>

      <section class="detail-section">
        <h2 class="section-heading">${icon('sparkles', 20)} Languages</h2>
        <div class="lang-progress-grid">${langs.map(langCardHtml).join('')}</div>
      </section>

      <section class="card recent-card">
        <div class="card-head">
          <h2 class="card-title">Recent sessions</h2>
          ${recent.length ? '<span class="small muted">Newest first</span>' : ''}
        </div>
        ${
          recent.length
            ? `<ul class="sessions-list">
                ${recent
                  .map((s) => {
                    const lm = langMeta(s.language);
                    return `<li class="session-row">
                      <span class="lang-dot lang-dot-${esc(s.language)}" aria-hidden="true"></span>
                      <div class="session-row-main">
                        <strong>${esc(formatDate(s.date))}</strong>
                        <span class="small muted">${esc(lm.name)} · ${esc(s.items_done)}/${esc(s.items_total)} items</span>
                      </div>
                      <div class="session-row-stats">
                        <span class="pill pill-success">${esc(fmtMinutes(s.minutes))} min</span>
                        <span class="pill pill-muted">${esc(s.xp)} XP</span>
                      </div>
                    </li>`;
                  })
                  .join('')}
              </ul>`
            : `<p class="muted small empty-inline">No completed sessions yet — finish a daily session and it will show up here.</p>`
        }
      </section>
    </section>`;
}
