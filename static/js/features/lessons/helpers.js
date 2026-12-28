// Shared display helpers for the Lessons list and detail views.
import { ctx } from '../../shared/state.js';
import { icon } from '../../shared/icons.js';
import { DAYS, LANGUAGES, lang as langMeta } from '../../shared/lang.js';
import { esc, literalLine } from '../../shared/ui.js';

export function defaultLang() {
  if (ctx.home && ctx.home.main_language) return ctx.home.main_language;
  const sched = ctx.settings && ctx.settings.schedule;
  if (sched) {
    const key = DAYS[(new Date().getDay() + 6) % 7];
    if (sched[key] && LANGUAGES.some((l) => l.code === sched[key])) return sched[key];
  }
  return 'it';
}

export function audioBtn(text, code, label = 'Listen') {
  return `<button type="button" class="btn btn-secondary btn-sm" data-tts="${esc(text)}" data-lang="${esc(code)}">${icon('volume', 16)} ${esc(label)}</button>`;
}

export function exampleRow(ex, code) {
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

export function lineHtml(line, code) {
  return `<div class="dialogue-line">
    <div class="line-head">
      <span class="line-speaker">${esc(line.speaker || 'Speaker')}</span>
      ${audioBtn(line.audio_text || line.target || '', code, 'Listen')}
    </div>
    <div class="line-target" lang="${esc(langMeta(code).tts || '')}">${esc(line.target || '')}</div>
    ${line.romanization ? `<div class="line-roman">${esc(line.romanization)}</div>` : ''}
    <div class="line-translation">${esc(line.translation || '')}</div>
    ${literalLine(line.literal)}
    ${line.notes ? `<div class="line-notes">${esc(line.notes)}</div>` : ''}
  </div>`;
}

export function typeLabel(type) {
  if (type === 'speaking_pack') return 'Speaking pack';
  if (type === 'script') return 'Script basics';
  return 'Lesson';
}
