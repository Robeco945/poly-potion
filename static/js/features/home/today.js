// Language Today (#/<lang>): daily session, review, word test, quick links,
// and per-language progress (always fetched fresh from the API).
import { api } from '../../shared/api.js';
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { formatDate, lang as langMeta, langClass } from '../../shared/lang.js';
import { esc, setButtonLoading, showLoadError, showOffline, spinner, toast } from '../../shared/ui.js';

function fmtMinutes(m) {
  const n = Number(m) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function sessionState(session) {
  if (!session) return { status: 'Not started yet', label: 'Start daily session', iconName: 'play' };
  if (session.status === 'completed') {
    return {
      status: `Completed today · ${fmtMinutes(session.minutes)} min · ${session.xp} XP`,
      label: "Review today\u2019s session",
      iconName: 'check',
    };
  }
  const total = Number(session.items_total) || 0;
  const k = Math.min(total, (Number(session.items_done) || 0) + 1);
  return {
    status: `In progress · item ${k} of ${total}`,
    label: "Continue today\u2019s session",
    iconName: 'play',
  };
}

function recentSessionsHtml(rows) {
  if (!rows || !rows.length) {
    return '<p class="small muted empty-inline">No completed sessions yet — finish a session and it will appear here.</p>';
  }
  return `<ul class="today-sessions-list">${rows
    .map((s) => {
      const kindLabel = s.kind === 'review' ? 'Review' : 'Daily session';
      return `<li class="today-session-row" data-session-id="${esc(s.id)}">
        <span class="lang-dot lang-dot-${esc(s.language)}" aria-hidden="true"></span>
        <div class="today-session-main">
          <strong>${esc(formatDate(s.date))}</strong>
          <span class="small muted">${esc(kindLabel)} · ${esc(fmtMinutes(s.minutes))} min · ${esc(s.xp)} XP</span>
        </div>
        <span class="pill pill-success">${esc(s.items_done)}/${esc(s.items_total)} items</span>
      </li>`;
    })
    .join('')}</ul>`;
}

function draw(outlet, code, entry, progress, handlers) {
  const lm = langMeta(code);
  const name = entry.name || lm.name;
  const nativeName = entry.native_name || lm.native;
  const session = entry.today_session;
  const st = sessionState(session);
  const due = Number(entry.due_count) || 0;
  const learned = Number(entry.learned_words_total) || 0;
  const pLang = progress.language || {};
  const xp = Number(pLang.xp != null ? pLang.xp : entry.xp_total) || 0;
  const completed = Number(pLang.lessons_completed != null ? pLang.lessons_completed : entry.lessons_completed) || 0;
  const total = Number(pLang.lessons_total != null ? pLang.lessons_total : entry.lessons_total) || 0;
  const pct = total ? Math.round((completed / total) * 100) : 0;
  const cardsTotal = Number(pLang.cards_total) || 0;
  const reviews = Number(pLang.reviews) || 0;
  const recent = Array.isArray(progress.recent_sessions)
    ? progress.recent_sessions.filter((s) => !s.language || s.language === code)
    : [];
  const hasAlphabet = code === 'ru' || code === 'uk';

  outlet.innerHTML = `
    <section class="screen screen-today lang-space-${esc(code)}" data-today-lang="${esc(code)}">
      <div class="screen-head today-head">
        <div>
          <div class="today-head-badges">
            <span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span><span>${esc(name)}</span><span class="lang-native">${esc(nativeName)}</span></span>
            ${entry.suggested_today ? '<span class="pill pill-primary">Suggested today</span>' : ''}
          </div>
          <h1 class="screen-title">${esc(name)}</h1>
          <p class="screen-sub today-native">${esc(nativeName)}</p>
        </div>
      </div>

      <div class="today-hero">
        <section class="card lang-daily-card lang-${esc(code)}">
          <div class="card-head">
            <h2 class="card-title">Daily session</h2>
          </div>
          <p class="today-status-line">${esc(st.status)}</p>
          <button class="btn btn-primary btn-lg today-start-btn" type="button" id="start-session">
            ${icon(st.iconName, 20)} <span>${esc(st.label)}</span>
          </button>
          <p class="small muted today-note">Only ${esc(name)} cards &amp; lessons · counts toward your shared daily goal</p>
        </section>

        <section class="card lang-review-card">
          <div class="card-head">
            <h2 class="card-title">Review</h2>
            <span class="pill pill-muted">${esc(due)} due</span>
          </div>
          <p class="today-review-line"><strong class="today-due-num">${esc(due)}</strong> card${due === 1 ? '' : 's'} due for review in ${esc(name)}</p>
          <button class="btn ${due > 0 ? 'btn-primary' : 'btn-secondary'} btn-lg today-review-btn" type="button" data-lang-review-start ${due > 0 ? '' : 'disabled'}>
            ${icon('phrasebook', 20)} <span>${due > 0 ? 'Start review' : 'No reviews due'}</span>
          </button>
          <p class="small muted today-note">Spaced repetition · ${esc(name)} only</p>
        </section>
      </div>

      <section class="card today-words-card" data-today-words-card>
        <div class="today-words-text">
          <h2 class="card-title">Test my words</h2>
          <p class="today-words-count"><strong>${esc(learned)}</strong> words in your learned pool</p>
        </div>
        <a class="btn btn-primary" href="#/${esc(code)}/words" aria-label="Test my words">Open word test</a>
      </section>

      <div class="today-quick-grid">
        <a class="card quick-card" href="#/${esc(code)}/lessons">
          <span class="quick-icon">${icon('lessons', 22)}</span>
          <span class="quick-text"><strong>Lessons</strong><span>Follow your path</span></span>
          ${icon('chevronRight', 18)}
        </a>
        <a class="card quick-card" href="#/${esc(code)}/core">
          <span class="quick-icon">${icon('core', 22)}</span>
          <span class="quick-text"><strong>Core 100</strong><span>Words that build sentences</span></span>
          ${icon('chevronRight', 18)}
        </a>
        <a class="card quick-card" href="#/${esc(code)}/phrasebook">
          <span class="quick-icon">${icon('phrasebook', 22)}</span>
          <span class="quick-text"><strong>Phrasebook</strong><span>Phrases for real life</span></span>
          ${icon('chevronRight', 18)}
        </a>
        <a class="card quick-card" href="#/${esc(code)}/tutor">
          <span class="quick-icon">${icon('tutor', 22)}</span>
          <span class="quick-text"><strong>Tutor</strong><span>Practise a conversation</span></span>
          ${icon('chevronRight', 18)}
        </a>
        ${
          hasAlphabet
            ? `<a class="card quick-card" href="#/${esc(code)}/alphabet">
                <span class="quick-icon">${icon('alphabet', 22)}</span>
                <span class="quick-text"><strong>Alphabet</strong><span>Cyrillic letters &amp; sounds</span></span>
                ${icon('chevronRight', 18)}
              </a>`
            : ''
        }
      </div>

      <section class="card lang-progress-section">
        <div class="card-head">
          <h2 class="card-title">Progress in ${esc(name)}</h2>
          <a class="link-btn today-overall-progress" href="#/progress">Overall progress ${icon('arrowRight', 15)}</a>
        </div>
        <div class="today-stats-grid">
          <div class="today-stat">
            <span class="today-stat-label">Total XP</span>
            <strong>${esc(xp)}</strong>
          </div>
          <div class="today-stat">
            <span class="today-stat-label">Lessons done</span>
            <strong>${esc(completed)}/${esc(total)}</strong>
            <div class="meter" role="img" aria-label="${esc(completed)} of ${esc(total)} lessons done"><div class="meter-fill" style="width:${pct}%"></div></div>
          </div>
          <div class="today-stat">
            <span class="today-stat-label">Cards in reviews</span>
            <strong>${esc(cardsTotal)}</strong>
          </div>
          <div class="today-stat">
            <span class="today-stat-label">Reviews done</span>
            <strong>${esc(reviews)}</strong>
          </div>
        </div>
        <div class="today-recent">
          <h3 class="today-recent-title">Recent sessions</h3>
          ${recentSessionsHtml(recent)}
        </div>
      </section>
    </section>`;

  const startBtn = outlet.querySelector('#start-session');
  if (startBtn) startBtn.addEventListener('click', () => handlers.onStartDaily(startBtn));
  const reviewBtn = outlet.querySelector('[data-lang-review-start]');
  if (reviewBtn) reviewBtn.addEventListener('click', () => handlers.onStartReview(reviewBtn));
}

export async function renderToday({ outlet, route, token }) {
  const code = route.lang;
  const lm = langMeta(code);
  let busy = false;

  outlet.innerHTML = `<section class="screen screen-today"><div class="loading-page small-page">${spinner(`Opening ${esc(lm.name)}\u2026`)}</div></section>`;

  async function load() {
    const [overview, progress] = await Promise.all([
      api('/api/languages/overview'),
      api(`/api/languages/${encodeURIComponent(code)}/progress`),
    ]);
    return { overview, progress };
  }

  let data;
  try {
    data = await load();
  } catch (err) {
    if (!ctx.isActive(token)) return;
    if (err && err.network) showOffline();
    else showLoadError(outlet, err, () => renderToday({ outlet, route, token }), 'Today didn\u2019t load');
    return;
  }
  if (!ctx.isActive(token)) return;

  function entryFrom(overview) {
    const list = Array.isArray(overview.languages) ? overview.languages : [];
    return list.find((l) => l.code === code) || null;
  }

  function paint() {
    const entry = entryFrom(data.overview);
    if (!entry) {
      outlet.innerHTML = `<section class="screen screen-today"><div class="card empty-state"><div class="empty-icon">${icon('x', 26)}</div><h2>Language not found</h2><p class="muted">This language isn\u2019t available.</p><a class="btn btn-secondary" href="#/home">Back to home</a></div></section>`;
      return;
    }
    draw(outlet, code, entry, data.progress, {
      onStartDaily: async (btn) => {
        if (busy) return;
        busy = true;
        setButtonLoading(btn, true, 'Starting\u2026');
        try {
          const res = await api('/api/sessions/daily', { method: 'POST', body: { lang: code } });
          if (!ctx.isActive(token)) return;
          ctx.pendingSessionId = res && res.id ? res.id : null;
          ctx.navigate('#/session');
        } catch (err) {
          busy = false;
          if (!ctx.isActive(token)) return;
          if (btn.isConnected) setButtonLoading(btn, false);
          if (err && err.network) showOffline();
          else toast((err && err.message) || 'Could not start the session', 'error');
        }
      },
      onStartReview: async (btn) => {
        if (busy || btn.disabled) return;
        busy = true;
        setButtonLoading(btn, true, 'Starting\u2026');
        try {
          const res = await api('/api/sessions/review', { method: 'POST', body: { lang: code } });
          if (!ctx.isActive(token)) return;
          ctx.pendingSessionId = res && res.id ? res.id : null;
          ctx.navigate('#/session');
        } catch (err) {
          busy = false;
          if (!ctx.isActive(token)) return;
          if (btn.isConnected) setButtonLoading(btn, false);
          if (err && err.status === 409 && err.code === 'no_due_cards') {
            toast('No cards due right now', 'info');
            try {
              data = await load();
              if (!ctx.isActive(token)) return;
              paint();
            } catch (loadErr) {
              if (loadErr && loadErr.network) showOffline();
            }
            return;
          }
          if (err && err.network) showOffline();
          else toast((err && err.message) || 'Could not start the review', 'error');
        }
      },
    });
  }

  paint();
}
