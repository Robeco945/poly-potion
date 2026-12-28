import { api } from '../shared/api.js';
import { ctx } from '../shared/state.js';
import { icon } from '../shared/icons.js';
import { formatDate, lang as langMeta, langClass, situationLabel } from '../shared/lang.js';
import { bindAiFeedback, feedbackHtml } from '../shared/feedback.js';
import { speakPracticeHtml, wireSpeakPractice } from '../shared/speak.js';
import {
  confirmDialog,
  esc,
  formatInterval,
  literalLine,
  setButtonLoading,
  showLoadError,
  showOffline,
  toast,
} from '../shared/ui.js';

const EX_LABEL = {
  multiple_choice: 'Multiple choice',
  fill_blank: 'Fill in the blank',
  write_short: 'Write a short answer',
  speak: 'Speak aloud',
};

const GRADE_LABEL = { again: 'Again', hard: 'Hard', good: 'Good', easy: 'Easy' };

function fmtMinutes(m) {
  const n = Number(m) || 0;
  return Number.isInteger(n) ? String(n) : (Math.round(n * 10) / 10).toFixed(1);
}

function langChip(code) {
  const lm = langMeta(code);
  return `<span class="lang-chip ${langClass(code)}"><span class="lang-dot" aria-hidden="true"></span>${esc(lm.name)}</span>`;
}

function audioBtn(text, code, label = 'Listen', { slow = false, small = true } = {}) {
  return `<button type="button" class="btn btn-secondary${small ? ' btn-sm' : ''}" data-tts="${esc(text)}" data-lang="${esc(code)}"${slow ? ' data-slow="1"' : ''}>${icon('volume', 16)} ${esc(label)}</button>`;
}

function kindLabel(item) {
  const p = item.payload || {};
  switch (item.kind) {
    case 'srs':
      return 'Review';
    case 'dialogue':
      return p.mode === 'phrase' ? 'Phrase' : 'Dialogue';
    case 'grammar':
      return 'Grammar';
    case 'script':
      return 'Script tip';
    case 'quiz':
    case 'write':
      return EX_LABEL[p.exercise_type] || 'Quiz';
    case 'speak':
      return 'Speak aloud';
    default:
      return 'Practice';
  }
}

function kindChip(item) {
  const icons = {
    srs: 'phrasebook',
    dialogue: 'phrasebook',
    grammar: 'edit',
    script: 'sparkles',
    quiz: 'edit',
    write: 'edit',
    speak: 'mic',
  };
  return `<span class="kind-chip">${icon(icons[item.kind] || 'sparkles', 16)} ${esc(kindLabel(item))}</span>`;
}

function exampleRow(ex, code) {
  return `<div class="example-row">
    <div class="example-text">
      <div class="example-target">${esc(ex.target || '')}</div>
      ${ex.romanization ? `<div class="line-roman">${esc(ex.romanization)}</div>` : ''}
      <div class="example-translation">${esc(ex.translation || '')}</div>
      ${literalLine(ex.literal)}
    </div>
    ${ex.target ? audioBtn(ex.audio_text || ex.target, code, 'Listen') : ''}
  </div>`;
}

function doneButton(label = 'Done') {
  return `<div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-item-done>${icon('check', 18)} ${esc(label)}</button></div>`;
}

function doneBanner(text) {
  return `<div class="done-banner">${icon('check', 18)} <span>${esc(text)}</span></div>`;
}

function srsHtml(item, state) {
  const p = item.payload || {};
  const code = p.language || item.language;
  const done = item.status === 'done';
  const res = item.result || {};
  const audio = p.audio_text || p.front || '';
  const backBlock = `
    <div class="srs-back">
      <div class="srs-divider" aria-hidden="true"></div>
      <div class="srs-answer">${esc(p.back || '')}</div>
      ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
      ${literalLine(p.literal)}
    </div>`;
  let body = '';
  if (done) {
    const interval = res.interval_days != null ? `Next review in ${formatInterval(res.interval_days)}` : 'Review saved';
    const due = res.due_at ? ` · ${formatDate(res.due_at)}` : '';
    body = `${backBlock}
      <div class="srs-result">
        <span class="pill pill-success">${icon('check', 14)} Rated ${esc(GRADE_LABEL[res.grade] || res.grade || 'done')}</span>
        <span class="small muted">${esc(interval + due)}</span>
      </div>`;
  } else if (state.revealed) {
    body = `${backBlock}
      <p class="small muted grade-hint">How well did you remember it?</p>
      <div class="grade-grid">
        ${[
          ['again', 'Again', 'Soon'],
          ['hard', 'Hard', 'Bit sooner'],
          ['good', 'Good', 'On track'],
          ['easy', 'Easy', 'Longest'],
        ]
          .map(
            ([g, label, sub]) =>
              `<button type="button" class="btn grade-btn grade-${g}" data-grade="${g}"><span class="grade-title">${label}</span><span class="grade-sub">${sub}</span></button>`
          )
          .join('')}
      </div>`;
  } else {
    body = `<div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-reveal>Show answer</button></div>`;
  }
  return `<article class="card session-card item-srs ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <p class="prompt-line">${done ? 'Reviewed card' : 'Do you remember what this means?'}</p>
    <div class="srs-front" lang="${esc(langMeta(code).tts || '')}">${esc(p.front || '')}</div>
    <div class="audio-row">${audioBtn(audio, code, 'Listen')}</div>
    ${body}
  </article>`;
}

function dialogueHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  if (p.mode === 'phrase') {
    return `<article class="card session-card item-dialogue ${langClass(code)}">
      <div class="item-head">${kindChip(item)}${langChip(code)}</div>
      <p class="prompt-line">${p.pack_title ? esc(p.pack_title) : 'Useful phrase'}</p>
      <div class="srs-front" lang="${esc(langMeta(code).tts || '')}">${esc(p.target || '')}</div>
      ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
      <p class="translation-big">${esc(p.translation || '')}</p>
      ${literalLine(p.literal)}
      <div class="audio-row">${audioBtn(p.audio_text || p.target || '', code, 'Listen')}</div>
      ${done ? doneBanner('Phrase seen') : doneButton('Mark as done')}
    </article>`;
  }
  const lines = (p.lines || [])
    .map(
      (line) => `<div class="dialogue-line">
        <div class="line-head">
          <span class="line-speaker">${esc(line.speaker || 'Speaker')}</span>
          ${audioBtn(line.audio_text || line.target || '', code, 'Listen')}
        </div>
        <div class="line-target" lang="${esc(langMeta(code).tts || '')}">${esc(line.target || '')}</div>
        ${line.romanization ? `<div class="line-roman">${esc(line.romanization)}</div>` : ''}
        <div class="line-translation">${esc(line.translation || '')}</div>
        ${literalLine(line.literal)}
        ${line.notes ? `<div class="line-notes">${esc(line.notes)}</div>` : ''}
      </div>`
    )
    .join('');
  return `<article class="card session-card item-dialogue ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <div class="dialogue-head">
      <div>
        <h2 class="item-title">${esc(p.title || 'Dialogue')}</h2>
        ${p.description ? `<p class="muted small">${esc(p.description)}</p>` : ''}
      </div>
      <button type="button" class="btn btn-secondary btn-sm" data-toggle-translations aria-pressed="true">Hide translations</button>
    </div>
    ${p.situation ? `<span class="pill pill-muted">${esc(situationLabel(p.situation))}</span>` : ''}
    <div class="dialogue-lines" data-dialogue-lines>${lines}</div>
    ${done ? doneBanner('Dialogue read') : doneButton('I\u2019ve read it')}
  </article>`;
}

function grammarHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  const examples = (p.examples || []).map((ex) => exampleRow(ex, code)).join('');
  return `<article class="card session-card item-grammar ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-title">${esc(p.title || 'Grammar point')}</h2>
    <p class="prose explanation">${esc(p.explanation || '')}</p>
    ${examples ? `<div class="examples"><h3 class="subhead">Examples</h3>${examples}</div>` : ''}
    ${done ? doneBanner('Grammar point seen') : doneButton('Got it')}
  </article>`;
}

function scriptHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  const sections = (p.sections || [])
    .map(
      (sec) => `<section class="script-section">
        <h3 class="subhead">${esc(sec.title || '')}</h3>
        <p class="prose">${esc(sec.body || '')}</p>
        ${(sec.examples || []).map((ex) => exampleRow(ex, code)).join('')}
      </section>`
    )
    .join('');
  return `<article class="card session-card item-script ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-title">${esc(p.title || 'Script tip')}</h2>
    ${p.description ? `<p class="muted">${esc(p.description)}</p>` : ''}
    <div class="script-sections">${sections}</div>
    ${done ? doneBanner('Script tip seen') : doneButton('Got it')}
  </article>`;
}

function exercisePendingHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const type = p.exercise_type;
  let body = '';
  if (type === 'multiple_choice') {
    body = `<div class="choice-list" role="group" aria-label="Answer choices">
      ${(p.choices || [])
        .map(
          (c) => `<button type="button" class="choice-btn" data-choice="${esc(c.key)}" aria-pressed="false">
            <span class="choice-key">${esc(c.key)}</span><span class="choice-text">${esc(c.text)}</span>
          </button>`
        )
        .join('')}
    </div>
    <div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-check disabled>${icon('check', 18)} Check answer</button></div>`;
  } else if (type === 'fill_blank') {
    const sentence = esc(p.sentence || '').replace(/___/g, '<span class="blank-slot">___</span>');
    body = `<p class="sentence">${sentence}</p>
      ${p.translation ? `<p class="muted small">${esc(p.translation)}</p>` : ''}
      ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}
      <div class="answer-row">
        <input class="input" type="text" data-answer-input placeholder="Type the missing word…" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Your answer" />
        <button type="button" class="btn btn-primary" data-check>${icon('check', 18)} Check</button>
      </div>`;
  } else if (type === 'write_short') {
    body = `${p.context ? `<p class="write-context">${esc(p.context)}</p>` : ''}
      ${p.translation ? `<p class="write-meaning"><span class="muted small">Meaning:</span> <strong>${esc(p.translation)}</strong></p>` : ''}
      ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}
      <textarea class="input textarea" rows="2" data-answer-input placeholder="Write your answer in ${esc(langMeta(code).name)}…" autocomplete="off" autocapitalize="sentences" spellcheck="false" aria-label="Your answer"></textarea>
      <div class="item-actions"><button type="button" class="btn btn-primary btn-lg" data-check>${icon('check', 18)} Check answer</button></div>`;
  } else {
    body = `<p class="muted">This exercise type isn\u2019t supported in the session view yet.</p>`;
  }
  return `<article class="card session-card item-${esc(item.kind)} ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-prompt">${esc(p.prompt || '')}</h2>
    ${body}
  </article>`;
}

function exerciseDoneHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const type = p.exercise_type;
  const ans = item.response && item.response.answer != null ? String(item.response.answer) : '';
  let given = esc(ans || '—');
  if (type === 'multiple_choice') {
    const c = (p.choices || []).find((ch) => ch.key === ans);
    if (c) given = `${esc(c.text)} <span class="muted small">(${esc(ans)})</span>`;
  }
  let extra = '';
  if (type === 'fill_blank' && p.sentence) {
    extra = `<p class="sentence">${esc(p.sentence).replace(/___/g, `<span class="blank-slot">${esc(ans || '___')}</span>`)}</p>`;
  } else if (type === 'write_short') {
    extra = `${p.context ? `<p class="write-context">${esc(p.context)}</p>` : ''}
      ${p.translation ? `<p class="write-meaning"><span class="muted small">Meaning:</span> <strong>${esc(p.translation)}</strong></p>` : ''}`;
  }
  return `<article class="card session-card item-${esc(item.kind)} ${langClass(code)}">
    <div class="item-head">${kindChip(item)}${langChip(code)}</div>
    <h2 class="item-prompt">${esc(p.prompt || '')}</h2>
    ${extra}
    <p class="given-answer"><span class="fb-label">Your answer</span> <strong>${given}</strong></p>
    ${feedbackHtml(item.result || {}, { exerciseId: p.exercise_id, answer: ans, choices: p.choices })}
  </article>`;
}

function speakHtml(item) {
  const p = item.payload || {};
  const code = item.language;
  const done = item.status === 'done';
  const res = item.result || {};
  const target = p.target || '';
  const audioText = p.audio_text || target;
  const head = `<div class="item-head">${kindChip(item)}${langChip(code)}</div>`;
  const targetBlock = `<p class="prompt-line">${esc(p.prompt || 'Say it aloud')}</p>
    <div class="speak-target" lang="${esc(langMeta(code).tts || '')}">${esc(target)}</div>
    ${p.romanization ? `<div class="roman-line roman-big">${esc(p.romanization)}</div>` : ''}
    <p class="translation-big">${esc(p.translation || '')}</p>
    ${literalLine(p.literal)}
    ${p.hint ? `<p class="hint-line">${icon('sparkles', 15)} <span><strong>Hint:</strong> ${esc(p.hint)}</span></p>` : ''}`;
  if (done) {
    let resultBlock = '';
    if (res.score !== null && res.score !== undefined) {
      resultBlock = `<div class="speak-done">
        <span class="pill ${res.passed ? 'pill-success' : 'pill-warn'}">${icon(res.passed ? 'check' : 'mic', 14)} Score ${esc(res.score)}/100</span>
        ${res.transcript ? `<span class="small muted">I heard: “${esc(res.transcript)}”</span>` : ''}
      </div>`;
    } else if (res.self_rating) {
      const labels = { 1: 'Again — need practice', 2: 'Good', 3: 'Easy — got it!' };
      resultBlock = `<div class="speak-done"><span class="pill pill-success">${icon('check', 14)} Self-rated: ${esc(labels[res.self_rating] || res.self_rating)}</span></div>`;
    }
    return `<article class="card session-card item-speak ${langClass(code)}">
      ${head}${targetBlock}
      <div class="audio-row">${audioBtn(audioText, code, 'Play', { small: false })}${audioBtn(audioText, code, 'Slow', { slow: true, small: false })}</div>
      ${resultBlock}
    </article>`;
  }
  return `<article class="card session-card item-speak ${langClass(code)}">
    ${head}${targetBlock}
    ${speakPracticeHtml({ langCode: code, audioText })}
  </article>`;
}

function itemHtml(item, state) {
  switch (item.kind) {
    case 'srs':
      return srsHtml(item, state);
    case 'dialogue':
      return dialogueHtml(item);
    case 'grammar':
      return grammarHtml(item);
    case 'script':
      return scriptHtml(item);
    case 'quiz':
    case 'write':
      return item.status === 'done' ? exerciseDoneHtml(item) : exercisePendingHtml(item);
    case 'speak':
      return speakHtml(item);
    default:
      return `<article class="card session-card"><p>Unsupported item.</p></article>`;
  }
}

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
