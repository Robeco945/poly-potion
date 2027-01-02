# Poly Potion — UI/UX layout spec

- Last updated: 28/12/2026 (language spaces, Hub, Test my words, recall modes,
  tutor scoping, CSS split)
- Source of truth: the shipped code under `static/` and `backend/`, with
  [`docs/API.md`](API.md) for endpoint contracts. Every selector below exists
  in the shipped modules.
- Stack: vanilla HTML/CSS/ES modules under `static/` (no build step, no
  external CDN, fonts or images). All data comes from `/api/*`; no client-side
  progress state.
- Render targets: phone **390×844** (Android Chrome PWA), small desktop
  **1024×800**, desktop **1440×900**.

## 1. Visual identity and tokens

Warm, friendly, modern "Poly Potion" — cream paper, plum ink, potion-violet
primary with peach/apricot accent and mint success. Rounded cards (18–22px),
pill buttons, soft shadows, subtle hover/active motion (150–200ms). Inline SVG
icons only (24px, 2px round stroke) and an inline potion-bottle logo mark.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#faf6f0` | `#17131c` | warm cream page background (dark radial glows) |
| `--surface` | `#ffffff` | `#221c29` | cards, panels, chat/sheets |
| `--surface-2` | `#f4eee5` | `#2b2433` | insets, chips, tracks |
| `--ink` | `#2b2437` | `#efe9f2` | primary text |
| `--muted` | `#6d647c` | `#b9aec4` | secondary text (contrast ≥ 4.5:1) |
| `--border` | `#e8e0d4` | `#3a3144` | 1px card/control borders |
| `--primary` / strong / soft | `#6544c2` / `#5233a8` / `#efe9fb` | `#a78bfa` / `#c9b8ff` / `#34294f` | primary actions, active nav, links, selected chips |
| `--accent` | `#ee8c4a` | `#f0a46a` | potion liquid, highlights, streak flame |
| `--success` / soft | `#1f8260` / `#e2f4ec` | `#64d3a6` / `#1c3a31` | correct answers, completed, goal met |
| `--warn` / soft | `#8f5c00` / `#fbf0d9` | `#f2c46d` / `#3a2f1c` | accent hints, near misses, notices |
| `--danger` / soft | `#bb3547` / `#fbe7ea` | `#ff8f9f` / `#3b2029` | wrong answers, errors, delete |
| `--focus` | `#6544c2` | `#c4b5fd` | 3px focus-visible ring, 2px offset |
| `--on-primary` | `#ffffff` | `#17131c` | text/icons on primary/danger fills |
| `--radius` | 20px cards, 14px controls, 999px pills | | |
| `--shadow` | `0 1px 2px rgba(43,36,55,.05), 0 8px 24px rgba(43,36,55,.06)` | dark variant | cards |
| `--font` | `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif` | | no webfonts |

Language accents (chip/dot/card tint via `color-mix`), always paired with the
language name (never colour alone):

| Code | Language | Short | Native | Accent (dark) |
|---|---|---|---|---|
| `it` | Italian | `IT` | Italiano | `#d4573b` (`#f08f72`) |
| `fi` | Finnish | `FI` | Suomi | `#2e7cd6` (`#7db7ff`) |
| `ru` | Russian | `RU` | Русский | `#7856d6` (`#b49bff`) |
| `uk` | Ukrainian | `UK` | Українська | `#b8860b` (`#e6bd5c`) |
| `zh` | Chinese (Mandarin) | `ZH` | 中文 | `#c43d63` (`#f07f9f`) |

Type scale: display 28–34px/800 (screen titles, session prompt 22–26px), card
title 18–20px/700, body 15–16px/1.55, small 13px, micro 12px. Letter-spacing
−0.01em on headings. Line length capped ~65ch for prose/grammar.

Dark mode: `html[data-theme="dark"]` tokens in `static/css/dark.css`;
`static/js/shared/theme.js` (`THEME_KEY = 'poly-potion-theme'`, values
`auto|light|dark`), early inline script in `index.html` sets `data-theme`,
`color-scheme` and theme-color meta before paint; header `[data-theme-toggle]`
flips resolved theme; Settings Appearance `[data-theme-choice]` sets the pref.
UI-only preference (never in server settings / `PUT /api/settings`).

## 2. App shells and navigation

### 2.1 Global shell (`#/home`, `#/progress`, `#/settings`)

- `.app-shell-global`; sticky `.topbar` with `.topbar-inner` (`max-width:
  1040px`, flex, gap 16px): left `.brand` (`href="#/home"`, aria-label
  "Poly Potion home"); `.topnav` at ≥768px with exactly 2 links `Home`
  (`#/home`) and `Progress` (`#/progress`), `.is-active` + `aria-current="page"`
  on current; right theme toggle `[data-theme-toggle]` (44×44) and settings
  gear (`href="#/settings"`).
- **No `.bottomnav` anywhere in the global shell** (mobile or desktop). At
  ≤767px `.topnav` is hidden; brand, theme toggle, settings gear, Hub cards
  and Progress links provide navigation.
- `.outlet` `max-width: 1040px` centred; base padding is 16px gutters at
  ≤767px and 24px gutters at ≥768px (`base.css`). The global shell specifically
  overrides bottom padding to 40px (32px ≤767px) via `.app-shell-global .outlet`
  in `shell.css`.

### 2.2 Language-space shell (`#/<lang>` and every `#/<lang>/...` route incl.
`#/<lang>/words`, `#/ru/alphabet` and `#/uk/alphabet`)

- `.app-shell-language` with `.topbar`: brand (`href="#/home"`), `.topnav` at
  ≥768px with exactly 5 links `Today` (`#/<lang>`), `Lessons`
  (`#/<lang>/lessons`), `Core` (`#/<lang>/core`), `Phrasebook`
  (`#/<lang>/phrasebook`), `Tutor` (`#/<lang>/tutor`), theme toggle and
  settings gear. At 768–980px link padding/font compacts so brand + 5 links +
  2 buttons fit without overlap (verified at 800px).
- **`.lang-space-bar`** sticky directly below `.topbar`
  (`top: calc(var(--topbar-h) + env(safe-area-inset-top))`, translucent `--bg`
  + blur, bottom border). Inner row `.lang-space-bar-inner` max-width 1040px,
  flex nowrap, gap 8px, padding 6px 16px (12px ≤599px, 8px ≤380px):
  - `.lang-bar-all` link `href="#/home"` aria-label `All languages`, icon +
    `All languages` text ≥768px; icon + `All` text 381–767px; icon-only
    ≤380px. `flex: none`, nowrap.
  - 5 `.lang-switch-chip` links `data-switch-lang="<code>"` in order
    `it, fi, ru, uk, zh`, each with colour dot + native name ≥768px
    (`Italiano`, `Suomi`, `Русский`, `Українська`, `中文`) and short code
    ≤767px (`IT`, `FI`, `RU`, `UK`, `ZH`). Active chip (matching `route.lang`)
    has `.is-active`, `aria-current="page"`, tinted `--lang-soft` background,
    `--lang` border, bold. All 5 fit one row at 390px with no inner overflow
    and no clipped labels (padding 0 8px ≤599px; 0 6px + 12px font ≤380px;
    no ellipsis).
- **Mobile bottom nav** `.bottomnav.lang-bottomnav` (≤767px only): exactly 5
  items `Today`, `Lessons`, `Core`, `Phrasebook`, `Tutor` with the same hrefs;
  icons from `shared/icons.js` (`Today` = `home`); min-height 60px +
  safe-area inset; labels ~10–10.5px, no clipping at 390px; touch targets
  ≥48×48. Hidden ≥768px; `.topnav` visible ≥768px and hidden ≤767px.
- **Active tab rules:** `Today` on `#/<lang>`; `Lessons` on
  `#/<lang>/lessons`, `#/<lang>/lessons/<id>`, `#/ru/alphabet`,
  `#/uk/alphabet`; `Core`/`Phrasebook`/`Tutor` on their matching screens;
  on `#/<lang>/words` **no tab** is active (no `aria-current="page"`) while
  the language switcher chip for `<lang>` is active.

### 2.3 Switcher target mapping

| Current section | Target chip `T` href |
|---|---|
| Today (`#/<lang>`) | `#/<T>` |
| Lessons list (`#/<lang>/lessons`) | `#/<T>/lessons` |
| Lesson detail (`#/<lang>/lessons/<id>`) | `#/<T>/lessons` |
| Core (`#/<lang>/core`) | `#/<T>/core` |
| Phrasebook (`#/<lang>/phrasebook`) | `#/<T>/phrasebook` |
| Test my words (`#/<lang>/words`) | `#/<T>/words` |
| Tutor list or thread (`#/<lang>/tutor[/<id>]`) | `#/<T>/tutor` |
| Alphabet (`#/ru/alphabet`, `#/uk/alphabet`) | `#/<T>/alphabet` if `T` is `ru`/`uk`, else `#/<T>/lessons` |

Every canonical `#/<lang>...` visit stores `localStorage['poly-potion-last-lang']`.

### 2.4 Routes & legacy redirects

Canonical routes (hash router, `history.replaceState` for redirects so Back
never loops):

| Route | Screen |
|---|---|
| `#/home` (and `#/` / `#/languages`) | Hub (global shell) |
| `#/<lang>` | Language Today |
| `#/<lang>/lessons` | Lessons list for `<lang>` |
| `#/<lang>/lessons/<lessonId>` | Lesson detail (wrong-language id replaceStates to `#/<lesson.language>/lessons/<id>`) |
| `#/<lang>/core` | Core 100 for `<lang>` (hash never rewritten to `#/core/<lang>`) |
| `#/<lang>/phrasebook` | Phrasebook for `<lang>` (default `This language`) |
| `#/<lang>/words` | Test my words for `<lang>` (no 5-tab active) |
| `#/<lang>/tutor`, `#/<lang>/tutor/<threadId>` | Tutor scoped to `<lang>` (thread of another language replaceStates once) |
| `#/ru/alphabet`, `#/uk/alphabet` | Cyrillic alphabet (Lessons tab active) |
| `#/it/alphabet`, `#/fi/alphabet`, `#/zh/alphabet` | Redirect → `#/<lang>/lessons` |
| `#/progress` | Global Progress (global shell, Home link) |
| `#/settings` | Settings (global shell) |
| `#/session` | Focus mode (daily or review session) |
| `#/onboarding` | Focus mode (onboarded user → `#/home`) |

Legacy redirects (`<L>` = valid `poly-potion-last-lang` → today's scheduled
language if active → first `active_languages` → `it`):

| Legacy | Final |
|---|---|
| `#/lessons` | `#/<L>/lessons` |
| `#/lessons/<id>` | `#/<lesson.language>/lessons/<id>` |
| `#/core` | `#/<L>/core` |
| `#/core/<lc>` | `#/<lc>/core` |
| `#/phrasebook` | `#/<L>/phrasebook` |
| `#/tutor` | `#/<L>/tutor` |
| `#/tutor/<id>` | `#/<thread.lang>/tutor/<id>` |
| `#/alphabet` | `#/<A>/alphabet` (`A` = `L` if `ru`/`uk` else `ru`) |
| `#/alphabet/ru`, `#/alphabet/uk` | `#/ru/alphabet`, `#/uk/alphabet` |
| `#/alphabet/<other lang>` | `#/<lang>/lessons` |
| `#/foo`, `#/<lang>/foo`, unknown | `#/home` |

Boot loads `GET /api/settings`; if `onboarded` is false every non-onboarding
route is replaced by `#/onboarding`; onboarded users hitting `#/onboarding` are
replaced to `#/home`.

### 2.5 Focus modes

- **Session/Review (`#/session`)** and **Onboarding (`#/onboarding`)** render
  in `.focus-outlet` with no global/language topbar, switcher or bottomnav.
  Session has `.session-head` + progressbar + `.session-footer`; onboarding
  uses `.onboard-card`.

## 3. Component inventory

- **Buttons:** primary (filled primary, min-height 44px for CTAs), secondary
  (surface + border), ghost/icon (44×44), danger-soft, chip/toggle (pill,
  `aria-pressed`), text link, `.link-btn`. Disabled at 45% opacity.
- **Cards:** surface, 1px border, radius 20px, shadow; `.card-head`/`card-title`.
- **Chips:** `.chip.chip-btn` min-height 40–44px, `.is-active` + `aria-pressed`;
  `.quiz-count-row` has label `Questions` and count chips
  (`data-<scope>-count` on buttons only: `drill`, `production`, `core`,
  `alphabet`, `words`; values `5,10,15,20`; default 10). Test my words adds an
  `All` chip (`data-words-count="all"`) that tests the entire buildable pool.
- **Language chip/dot:** colour dot + name/native/short; always paired with
  text; `.lang-<code>` classes.
- **Progress ring:** inline SVG r=38, track `--surface-2`, fill primary
  (success when met), centre minutes / `of N min`.
- **Charts:** CSS bars for Progress (14-day goal, 7-day review forecast).
- **Feedback panels:** success/danger/warn tint, headline (`Correct!`,
  `Not quite`, `So close!`), expected/full gloss, target + Listen, notes for
  accepted `translit`/`pinyin`, optional **Count as correct** button
  (`[data-count-correct]`) → badge `[data-count-correct-done]`
  (`Counted as correct`).
- **Toasts:** fixed stack bottom-centre on mobile / bottom-right desktop,
  `aria-live="polite"`, auto-dismiss ~4s, success/error/info.
- **Dialogs:** native `<dialog>` confirmations
  (`confirmDialog` — delete thread, leave quiz/session) and quick-ask sheet
  (`.quickask-overlay` + backdrop, `role="dialog" aria-modal="true"`).
- **Tutor message controls:** Play/Stop TTS per bubble (target-language
  speakable user messages + all assistant bubbles in normal threads),
  **Translate** per bubble in normal threads (`data-tutor-translate`), engine
  badge (`.engine-badge`), typing indicator.
- **Listen/Slow buttons:** every `[data-tts]` button handled by one delegated
  handler in `main.js`; shows `aria-busy` + `.is-loading` while fetching;
  Slow uses `data-slow="1"`; one hidden `<audio data-tts-audio>`.
- **Empty/loading/error states:** friendly copy, spinner pill, error card with
  Retry, global offline overlay ("Can't reach Poly Potion — is the desktop
  on?") with Try again.
- **Quick-ask:** selection pill `#quickask-pill` (fixed, shows on ≥2-char
  selection inside askable regions), always-ready FAB `#quickask-fab` (hidden
  on Tutor/Settings/Onboarding, quiz/summary views, when sheet open or pill
  visible; mobile above bottomnav; session above footer), sheet with
  explanation + engine badge + "Saved in Tutor"/Open in Tutor + follow-up
  composer. Default language priority: selected text's `data-ask-lang` →
  single visible `data-ask-lang` on screen → `route.lang` in a language space
  → Hub `suggested_language` → fallback. Askable regions carry `data-askable
  data-ask-lang data-ask-source` (lesson body, session inner, phrasebook cards
  and detail, Core groups/patterns, alphabet detail, drill/production views).

## 4. Screens

### 4.1 Hub (`#/home`) — global shell

- `.screen-head`: eyebrow `<weekday> <dd/mm/yyyy>`, `<h1>` time-of-day greeting
  only (no duplicate year/planning labels).
- `.hub-hero` grid: 1 col ≤767px, **`1.35fr 1fr` ≥768px**:
  - Left `.card.hub-goal-card`: `.goal-top` with `.ring-wrap` (goal ring
    minutes today / daily goal) and two stat lines (streak current with
    `best N`, cards due across all languages); caption (`Daily goal met —
    lovely work!` or `N min to hit today's goal`); `.hub-suggest` block
    `Suggested today: <Language>` + muted `From your weekly schedule — study
    any language you like.`
  - Right `.card.hub-how-card`: `How today works` with 3 bullets (pick any
    language below; each language has its own daily session/review/word tests;
    goal ring and streak count all study together) and secondary button
    `View overall progress` (`href="#/progress"`).
- `Your languages` section with `.hub-lang-grid`: **1 col ≤767px, 2 cols
  768–1023px, 3 cols ≥1024px** (gap 16px). Each
  `article.card.hub-lang-card.lang-<code>` flex column:
  - head: dot + `<h2>` English name + native name; right pills `Suggested
    today` (on suggested card only) and `Paused` (when `active === false`;
    card still enterable, dimmed).
  - 3 mini-stat cells (`repeat(3, minmax(0,1fr))`): `Due` (`due_count`),
    `Today` (`minutes_today` min), `Lessons` (`completed/total`).
  - status line: completed session → `Today's session done (Completed)`;
    in progress → `Session in progress · item k of n`; else `Not started ·
    Next: <lesson title>` or `Not started · All lessons completed`.
  - link button `.lang-open-btn` `Open <Language>` (`href="#/<code>"`,
    min-height 44px). Opening a card fires no POST.
- Hub does **not** show daily session Start CTA; entering a language opens its
  Today.

### 4.2 Language Today (`#/<lang>`) — language shell, Today tab active

- `.screen-head`: `.today-head-badges` with language chip (dot + English +
  native) and optional `Suggested today` pill; `<h1>` English name; native
  subtitle.
- `.today-hero` 2 cols ≥768px, 1 col ≤767px:
  - `.card.lang-daily-card.lang-<code>`: `Daily session`; status line
    (`Not started yet` / `In progress · item k of n` / `Completed today · X
    min · Y XP`); primary `#start-session` button `Start daily session` /
    `Continue today's session` / `Review today's session` → POST
    `/api/sessions/daily` `{lang}` → `#/session`; muted note `Only <Language>
    cards & lessons · counts toward your shared daily goal`.
  - `.card.lang-review-card`: `Review` + due pill `<due_count> due`; line
    `<N> cards due for review in <Language>`; button `[data-lang-review-start]`
    `Start review` when `due_count > 0` → POST `/api/sessions/review` `{lang}`
    → `#/session` (on 409 `no_due_cards` toast `No cards due right now` and
    refresh); when 0 due disabled `No reviews due` (click fires no POST); note
    `Spaced repetition · <Language> only`.
- `.card.today-words-card[data-today-words-card]`: `Test my words`, `<strong>
  N</strong> words in your learned pool` (from overview
  `learned_words_total`), primary link `Open word test` (`href="#/<lang>/words"`,
  aria-label `Test my words`).
- `.today-quick-grid` (`repeat(auto-fit, minmax(180px, 1fr))`): Lessons, Core
  100, Phrasebook, Tutor and **Alphabet** only for `ru`/`uk` (absent for
  `it`/`fi`/`zh`).
- `.card.lang-progress-section`: heading `Progress in <Language>` + link
  `Overall progress →` (`href="#/progress"`); `.today-stats-grid` with `Total
  XP`, `Lessons done X/Y` + meter, `Cards in reviews`, `Reviews done`; `Recent
  sessions` list rendered from `GET /api/languages/<code>/progress`
  `recent_sessions` only (rows `data-session-id`, kind label `Daily session` /
  `Review`, date, minutes, XP, `items_done/items_total`).

### 4.3 Lessons (`#/<lang>/lessons`) — Lessons tab active

- `.screen-head`: `Lessons` + subtitle.
- No `.lang-tabs` row. Top card `.card.words-entry-card[data-open-words]`
  (`Test my words`, `href="#/<lang>/words"`).
- For `ru`/`uk`, `.card.alphabet-promo` (`Cyrillic alphabet drill`, CTA
  `Open alphabet` → `#/<lang>/alphabet`, `data-alphabet-entry="lessons"`).
- Unit sections (`.unit`) with title/description/CEFR pill and `.lesson-grid`
  of `.lesson-card` links to `#/<lang>/lessons/<id>`; cards show title,
  subtitle, CEFR/type/minutes pills and status pill (`Completed` / `In
  progress` / `Start` / `Locked` with helper "Finish the previous lesson to
  unlock"; locked cards are non-link `div`s).

### 4.4 Lesson detail (`#/<lang>/lessons/<id>`) — Lessons tab active

- `.detail-head` card: language chip, unit, type/CEFR pills, status pill,
  title, subtitle, `About N min`; back link to `#/<lesson.language>/lessons`.
- `.detail-body` (askable `Lesson: <title>`, language = lesson language)
  sections in order (only when non-empty):
  1. **Dialogue(s)** — `.dialogue-card`, title/description/situation chip,
     `Hide translations`/`Show translations` toggle, lines
     (`.dialogue-lines`): speaker, target, translation, literal, Listen.
  2. **Script basics** (`script_modules`) — heading with `Drill the alphabet`
     link for RU/UK (`href="#/<lang>/alphabet"`,
     `data-alphabet-entry="script-lesson"`), sections and example rows with
     Listen.
  3. **Vocabulary** — 2-col grid of `.vocab-card` (target, romanization,
     translation, literal, notes, Listen; phrasebook items additionally get
     favourite star and `Add to reviews`/`In reviews`).
  4. **Grammar** — explanation + examples with target/romanization/translation/
     literal/Listen.
  5. **Practice** — exercises stepper (`Exercise k of n`), multiple choice,
     fill blank, write short, speak (mic + self-rating); Check via
     `POST /api/exercises/<id>/check`, feedback panel + optional tutor
     feedback; local state only.
  6. **Build from scratch** (`#production-section`, `.card.production-card`)
     — icon + `Build from scratch` + explanatory line + stats line
     (`Last X/Y · Best Z% · N runs`; legacy fallback `Last X · Best Y · N
     runs` when NULL) + controls column: count chips
     (`data-production-count`) above primary `Start from scratch`
     (`data-production-start`). Run view `.production-view`: back button,
     progress (`Question k of n`), English prompt + typed input
     (`data-production-input`), Check (`data-production-check`), feedback
     including sentence `word_diff` panel `[data-sentence-diff]` (chips
     `is-correct/is-missing/is-substituted` + notes `Forgot`, `Swapped
     expected → got`, `Extra` when wrong), summary (`data-production-again`,
     `data-production-back`, retry on complete error).
  7. **Drill this lesson** (`#drill-section`, `.card.drill-card`) — icon +
     `Drill this lesson` + `<count> fresh questions from this lesson — retake
     any time.` (count updates with selection) + stats line (`Last X/Y · Best
     Z% · N runs`) + controls column: mode chips (`data-drill-mode`: `Mixed`,
     `Type meaning`, `Type word`; `Type word` omitted on ZH), count chips
     (`data-drill-count`), `Start drill` (`data-drill-start`). Run view
     `.drill-view` reuses practice markup: progress dots + counter, question
     kinds `Meaning` / `Which word?` / `Type it` / `Type meaning` / `Grammar`
     / exercise label, option buttons `data-drill-option`, typed inputs
     `data-drill-input data-drill-answer`, feedback, `Count as correct` on
     wrong typed answers, summary with `Take again`/`Back to lesson`.
  8. Complete bar `#complete-bar`: primary `Complete lesson`
     (`data-complete-lesson`), completed/XP state, `Next lesson →` link.

Stats cards render `Best {best_pct}%` and `Last {last_score}/{last_total}`
whenever `best_pct`/`last_total` are non-null, never `Best {best}/{total}` or
`/null`.

### 4.5 Core 100 (`#/<lang>/core`) — Core tab active

- `.screen-head`: eyebrow `Core 100 · mix & match`, `<h1>Core 100</h1>`,
  subtitle.
- No `.core-lang-row` language row; language comes from the route. Hash stays
  `#/<lang>/core` through tabs, Forms, quiz and back.
- `.card.core-quiz-setup` under the header: mode chip row
  (`.core-mode-row`, `data-core-mode` on buttons, exactly 5 chips: `Mixed`,
  `Meaning`, `Build`, `Type meaning`, `Type word`, default `Mixed`); count
  chips (`data-core-count`); actions with primary `Mix & Match quiz`
  (`data-core-quiz-start`) and summary `<count> questions · <Mode label>`.
- Tabs `.core-tabs`: `Words <count>` (`data-core-tab="words"`) and `Patterns
  <count>` (`data-core-tab="patterns"`) with counts line (`N words · G groups
  · P patterns`).
- Words tab: group sections `.core-group` (askable `Core: <group label>`) with
  `article.card.core-word-card[data-core-word]`: rank/word/target (tts lang),
  romanization, translation, literal, group tag; actions Listen, Forms toggle
  (`data-core-forms-toggle`, expands `.core-forms-panel` with POS chip, form
  groups with per-form Listen, and examples with literal + Listen), save
  button (`data-core-save`, `aria-pressed`, `aria-label` `Add to reviews:
  <word>` / `Remove from reviews: <word>`, visible label `Add to reviews` /
  `In reviews`).
- Patterns tab: `article.card.core-pattern-card[data-core-pattern]` (askable
  `Core: <pattern title>`) with title, formula, grammar note, builder examples
  (target, romanization, translation, literal, Listen) and `Build this`
  (`data-core-build`) inline tile builder (tile bank/answer,
  Check/Retry/Clear).
- Quiz view `.core-quiz-view`: top bar back button, language chip + mode
  eyebrow, `Question k of n` title, progressbar, question card by type
  (`meaning_mc`, `word_mc`, `gap_fill`, `sentence_build`, `type_meaning`,
  `type_target`), option buttons `data-core-option`, typed input
  `data-core-answer` (focus preserved on input), Check `data-core-check`,
  feedback `.core-feedback`, `Count as correct` on wrong typed answers, Next
  `data-core-next`; summary card with score, XP, minutes, streak, daily goal,
  `Play again` (`data-core-play-again`) and `Back to Core` (`data-core-back`);
  409 `core_pool_too_small` shows friendly non-retryable error with back.

### 4.6 Phrasebook (`#/<lang>/phrasebook`) — Phrasebook tab active

- `.screen-head`: `Phrasebook` + subtitle.
- `.card.pb-controls`: search `#pb-search`; scope chip row
  (`data-pb-scope="this"` `This language` default `aria-pressed="true"`,
  `data-pb-scope="all"` `All languages`); filters: situation select
  `#pb-situation`, pack select `#pb-pack`, favourites chip `#pb-fav`,
  `Clear filters` link. No `#pb-langs` 5-language chip row.
- `.pb-layout` 2 cols `minmax(0,1fr) 340px` ≥1024px (list + sticky detail
  panel); below 1024px single column with inline expansion.
- `.pb-card` per item (`data-card-id`, askable with **item's own**
  `data-ask-lang` / source): target, romanization, translation, literal,
  Listen (`data-tts` + item `data-lang`), favourite button, save button
  (`data-pb-save`, `Add to reviews`/`In reviews`). Detail panel `#pb-aside`
  shows full item + Listen/Slow/favourite/save. In `All languages`, cards from
  all languages keep per-item TTS/ask language; `This language` restores
  route-language items.

### 4.7 Test my words (`#/<lang>/words`) — language shell, **no active tab**

- `.screen-head`: eyebrow `<English name> · Vocabulary`, `<h1>Test my
  words</h1>`, subline about the learned pool. Does not auto-start quiz.
- Summary `.card.words-summary-card[data-words-summary-card]`: `N words in this
  pool`, `From X lessons in scope`, 4 tier tiles
  `[data-words-count-tier="struggling|untested|learning|solid"]` with labels
  `Missed last time`, `Untested`, `Learning`, `Solid`.
- Sentence slip tracker `.card.words-slip-card[data-words-slip-card]`:
  heading `Words slipping in sentences`, count line `<slipping> slipping ·
  <total> tracked` (`data-words-slip-count`), body `data-words-slip-body`
  fed by `GET /api/languages/<code>/sentence-words?only_mistakes=1&limit=12`.
  Rows `article.slip-row[data-slip-word][data-slip-outcome]` show the word,
  `missed`/`swapped`/`right` pills, latest reason (`Forgot <word>` or
  `Swapped <expected> → <got>`) + `in “<last_target>”`, and a `Practise`
  link (`data-slip-practice`) to `#/<lang>/lessons/<last_lesson_id>`.
  Empty copy explains sentence misses will appear after Build from scratch;
  loading uses spinner, errors show inline retry `data-words-slip-retry`.
- Setup `.card.words-setup-card` stack:
  - Direction row (`.words-direction-row`, role group `Direction`,
    `data-words-direction` on buttons): `Word → English` (`to_meaning`,
    default), `English → Word` (`to_target`), `Both` (`both`).
  - Format row (`.words-format-row`, role group `Answer format`,
    `data-words-format` on buttons): `Type freehand` (`type`, default),
    `Multiple choice` (`mc`).
  - Count chips (`data-words-count`: 5/10/15/20/All, default 10; `All` sends
    `count=all` and includes every buildable word in the current pool).
  - Pool toggle chips (`data-words-toggle="started"` `Include started
    lessons`, `data-words-toggle="phrases"` `Include phrases`; default off;
    clicking refetches `GET .../words` with query flags and no POST).
  - Primary `Test my words` (`data-words-start`, disabled when total 0) +
    inline empty copy (`No learned words in this pool yet — complete a lesson
    or save words to reviews first.`).
- List `.card.words-list-card`: `Your words` + filtered count; search
  `input[data-words-search]` (filters target/translation/romanization
  case-insensitively); filter chips `[data-words-filter]` (`All`, plus the 4
  tier labels); rows `article.word-row[data-word-ref="<kind>:<ref_id>"]
  [data-tier]` (target + romanization + translation + tier pill + `Mark
  known`/`Unmark known` `data-words-known`). `.word-row` is a flex column
  below 768px (`.word-row-main` stacked, `.word-row-side` space-between with
  wrap); at ≥768px it becomes a flex row with `.word-row-main` flex 1 and
  `.word-row-side` flex none right-aligned. Targets/translations use
  `overflow-wrap:anywhere`; no horizontal overflow.
- Quiz view (mounted in the same outlet with shell chrome; `.words-screen
  .words-quiz-view`): top bar with Leave (`data-words-leave`, confirm dialog
  when in-progress), language chip + direction/format label, title `Test my
  words` or `Question k of n`, progressbar; questions by type:
  - `type_meaning`: target + romanization + Listen + English input
    `data-words-answer`.
  - `type_target`: English prompt + target-script input with language
    placeholder (ZH `Type in Chinese (Hanzi or pinyin)…`; RU/UK
    `Type in Russian — Cyrillic or Latin…` + `.drill-translit-hint` helper;
    IT/FI `Type in <Language>…`).
  - `meaning_mc` / `word_mc`: 4 option buttons `data-words-option` A–D.
  - Check `data-words-check`, feedback panel (headline, expected +
    `expected_full` gloss when different, target/romanization/Listen, translit
    or pinyin note), `Count as correct` on wrong typed answers (client-only;
    click fires no request; updates effective correct + results; replaced by
    `Counted as correct` badge), Next/See results `data-words-next`.
  - Summary `Words complete`: score `correct/total` + %, XP, minutes, streak,
    refreshed tier counts, `Take again` (`data-words-again`, unseeded) and
    `Back to words` (`data-words-back`, refetches list and sentence slips).
  - In-progress state (`runPrefs`, questions, current idx, selection/typed
    answer, `checkedMap`, `startedAt`) is saved on each draw/input/selection in
    `sessionStorage` key `poly-potion-words-quiz:<lang>`. Returning to
    `#/<lang>/words` after navigating to Tutor/another route auto-resumes the
    exact question/feedback view (no browse flash loss). Explicit Back/Leave
    confirmation, fatal start, new start/Take again, and successful completion
    clear the saved snapshot; a failed completion keeps the active snapshot for
    recovery/retry.

### 4.8 Cyrillic alphabet (`#/ru/alphabet`, `#/uk/alphabet`) — Lessons tab active

- Only `ru`/`uk` have alphabet routes; `#/<other>/alphabet` redirects to
  Lessons. Entry from Lessons RU/UK promo and script lesson detail.
- Header: back link `All lessons` (`#/<lang>/lessons`), eyebrow `Cyrillic ·
  reading & listening`, `<h1>` alphabet title, API note; `.alphabet-head-
  actions` column: mode chips (`.alphabet-mode-row`, `data-alphabet-mode`:
  `Mixed`, `Letters`, `Sound cases`), count chips (`data-alphabet-count`),
  primary `Drill the alphabet` (`data-alphabet-quiz-start`). Counts line
  (`33 letters · 99 example words · 40 sound cases`).
- Optional `.alphabet-notes-card`: `How to read Cyrillic` toggle
  (`data-alphabet-notes-toggle`, `aria-expanded`, panel hidden by default).
- `.alphabet-layout`: single column below 1024px; ≥1024px two columns
  `minmax(0,380px) minmax(0,1fr)` with sticky grid column (`top: 84px`).
  Grid card shows `33 letters` + helper + `.alphabet-grid`
  (`repeat(auto-fill, minmax(52px,1fr))`): letter buttons
  `data-alphabet-letter="<id>"` (≥44px wide/64px tall, `upper+lower` + latin,
  `aria-pressed`, selected primary-soft/primary border ring); first letter
  selected by default. Letter detail `#alphabet-detail` (askable `Alphabet:
  <upperlower>`): big glyph, name, latin chip, pronunciation, optional note,
  Listen (letter name), example words cards, contextual `cases` cards
  (context, sound chip, rule, example sentence + Listen); cases omitted when
  empty.
- Quiz view mirrors Core quiz classes/types:
  `letter_latin` (`Letter → transcription`; sign letters ask "What is this
  sign called?"), `latin_letter` (`Transcription → letter`), `word_letter`
  (`Which word has this letter?`), `case_sound` (`Sound in this sentence`);
  option buttons `data-alphabet-option`, Check `data-alphabet-check`, feedback
  with letter/word/case blocks, Next `data-alphabet-next`; complete-once
  summary with XP/minutes/streak/goal, `Play again` and Back to Alphabet;
  409 `alphabet_pool_too_small` friendly non-retryable error.

### 4.9 Tutor (`#/<lang>/tutor`, `#/<lang>/tutor/<threadId>`) — Tutor tab active

- `.tutor-layout`: 2 columns `300px minmax(0,1fr)` ≥1024px (sidebar +
  chat/new-chat); below 1024px single-pane switch (list → chat with back
  button `href="#/<lang>/tutor"`).
- Sidebar `.card.tutor-side`: heading `Tutor` + `New` link (`#/<lang>/tutor`);
  `.engines-strip` (engine availability pills + `Tutor order: ...`);
  thread scope chips `This language` (default `aria-pressed="true"`) / `All
  languages` (`data-tutor-thread-scope`); thread list `#thread-list` filtered
  client-side (`.thread-item` with dot, title, preview, language/date/count
  meta, engine badge; link `#/<thread.lang>/tutor/<id>`); memory toggle
  `Tutor remembers` (`data-memory-toggle="side"`, count badge) with expandable
  body (scope chips `This language`/`All languages`, caption, add-note form
  `data-memory-form`/`data-memory-input` default `lang = <route.lang>`,
  entries `data-memory-id` with kind/lang/date and delete button
  `data-memory-delete`, `Clear all`).
- New chat (`#/<lang>/tutor`): `.card.new-chat-card` heading `Chat with your
  tutor`; language chips `data-new-lang` with `<route.lang>` preselected and
  pressing; scenario chips `data-scenario` loaded for that language; optional
  custom scenario input; `Start chatting` (`#new-start`) and `Start voice chat`
  (`#new-voice-start`) on recognition browsers; creates thread and navigates
  to `#/<X>/tutor/<id>`.
- Thread view: `.card.chat-panel`; header with back button, `<h1>` thread
  title, language chip, `Practice conversation`/`Quick ask`, Auto-speak switch
  (`#tutor-autoplay-toggle`, PUT `/api/settings {tutor_autoplay}`), `Memory`
  toggle (`data-memory-toggle="chat"`, opens `#chat-memory-panel`), delete
  button `#thread-delete`; voice bar (`#tutor-voice-toggle`,
  `data-voice-chat-toggle`, status line) on recognition browsers in normal
  threads; messages log `#chat-messages` with user bubbles right (Play if
  speakable, Translate), assistant bubbles left (engine badge, parsed
  Romanization/Pinyin line, Play reply, Translate), translation block
  `.msg-translation` (English label + engine badge + text; loaded translations
  start hidden and toggle with zero network; quick-ask threads omit Translate
  and Play); composer textarea `#chat-input` (auto-rows, Enter sends,
  Shift+Enter newline), mic `#tutor-mic` (`data-tutor-mic`), Send
  `#chat-send`, voice status / unsupported hint, Enter/Shift+Enter hint.
- Not-found thread id renders `.card.empty-state` `Conversation not found`
  with link `Back to tutor` (`#/<route.lang>/tutor`, no redirect loop).
- Quick-ask threads have scenario `Quick ask`, no mic/voice controls and no
  composer voice bar; follow-up composer still available.

### 4.10 Session / Review (`#/session`) — focus mode

- `.session-shell` focus layout with sticky `.session-head`: leave icon button
  (`data-exit`, aria-label `Leave session (progress is saved)`), title
  `<h1 class="session-title">Daily session · <Language></h1>` or `Review ·
  <Language>`, `Item k of n`, `Finish early` (`data-finish-early`) when
  pending items remain, progressbar; scrollable `.session-body >
  .session-inner` (askable, source `Daily session · <kind>` / `Review ·
  <kind>`); sticky `.session-footer`: `Previous` (`data-prev`), hint `Finish
  this item to continue`, primary `Next` / `Finish session` (`data-next`,
  disabled until item done).
- Item kinds: `srs` (front, Show answer `data-reveal`, back/romanization/
  literal/Listen, grade buttons `data-grade` again/hard/good/easy with
  interval result), `dialogue` (speaker/target/romanization/translation/literal
  + Listen, `Hide translations` toggle, Done `data-item-done`), phrase
  fallback, `grammar` (explanation + examples + Listen, `Got it`), `script`,
  `quiz`/`write` exercises (choice buttons `data-choice`, text input
  `data-answer-input`, Check `data-check`, feedback + optional tutor
  feedback), `speak` (Play/Slow, mic + self-rating/score).
- Summary: `Session complete!` (or `Today's session is complete` when
  already completed); stats streak/minutes/XP/items done; per-item list;
  links `Back to <Language>` (`data-session-done`, `href="#/<session.language>"`)
  and `View progress`; leave also navigates to `#/<session.language>`.
- Review sessions behave identically with title `Review · <Language>` and
  complete to `#/<session.language>`; returning to Today refreshes due counts
  from server.

### 4.11 Onboarding (`#/onboarding`) — focus mode

- Brand mark + 2-step progress dots in `.onboard-card`.
- Step 1: `Let's mix your daily potion.`; minute presets 5/10/15/20/30
  (`data-preset`, default 15) + custom input (1–180); `Next`.
- Step 2: `Which languages are we brewing?`; five language toggle cards
  `data-lang` (all on by default, at least one required); `Back` +
  `Start learning` (`data-finish`) → PUT `/api/settings` `{daily_minutes,
  active_languages, onboarded: true}` → navigates to `#/home`. Onboarded users
  visiting `#/onboarding` are replaced to `#/home` without loop.

### 4.12 Progress (`#/progress`) — global shell, Progress tab active

- Header `<h1>Progress</h1>` + secondary `Home` link (`href="#/home"`).
- Three summary cards in `.streak-grid`: current day streak (flame), best
  streak (trophy), and total XP (sparkles) — `day streak`, `best streak`,
  `total XP`.
- `Daily goal` 14-day bar strip with goal marker, met/today highlight, `Today:
  x / goal min` and `N of 14 days met`.
- `Languages` grid (all 5 from payload): card per language with dot, name +
  native, mastery %, mastery bar, `words learned of items_total words learned`
  (SM-2 metric), stats XP, minutes, lessons completed/total, sessions, cards
  due/total, reviews.
- `Review forecast` 7-day bars (overdue/due-today folded into today).
- `Recent sessions` list (cross-language, up to 10): date, language dot/chip,
  kind/status, minutes, XP, items done/total.

### 4.13 Settings (`#/settings`) — global shell, settings gear active

- Header `Settings` + single save bar `#save-bar` (`Save changes` enabled when
  dirty, `Saved ✓` toast).
- Cards (2-col ≥900px; weekly schedule day grid is 2-col ≥700px and 4-col
  ≥1000px): **Daily goal** (5/10/15/20/30 presets + custom 1–180);
  **Active languages** (5 toggles `data-active-lang`, at least 1 enforced,
  note that due reviews from all languages still appear daily); **Weekly
  schedule** (full width; copy `Suggests a language for each day on Home — any
  language can still be studied.`; 7 day selects `data-sched-day` listing only
  active languages; saves `schedule` via PUT `/api/settings`, `test_settings.py`
  green); **Appearance** (`data-theme-choice` auto/light/dark radio buttons +
  status line `#appearance-status`); **Speech** (rate slider 0.5–2.0 + value
  `0.90×`, test voice language select + `Play test` + `#tts-notice`,
  `tutor_autoplay` switch `#tutor-autoplay`); **AI tutor engine** (auto /
  opencode / deepseek / ollama radios with availability from
  `/api/chat/engines`); **Your data** (`Download JSON export`); **About**
  (version + seed version).
- No SRS jargon in normal labels (`Add to reviews`, `In reviews`); no reset or
  onboarding controls.

## 5. Responsive & accessibility

- Breakpoints: `≤380px` extra-tight switcher; `≤599px` compact switcher
  padding/word count grid; `≤767px` mobile bottomnav, hidden topnav, 16px
  gutters, single-column Hub/Today heroes, stacked word rows; `≥768px` topnav
  visible, bottomnav hidden, 24px gutters, Hub 2 columns, hero grids 2 columns,
  flex word rows; `≥900px` settings 2 columns; `≥1000px` schedule day grid 4
  columns; `≥1024px` Hub 3 columns, phrasebook 2 columns, tutor 2 columns,
  alphabet 2 columns; `≥1200px` max-width 1040px content.
- Verification viewports: **390×844**, **1024×800**, **1440×900** (plus 800px
  topnav fit probe). No horizontal page scroll
  (`scrollWidth <= innerWidth + 1`); `.lang-space-bar-inner` no overflow and
  no truncated chip labels at 390px; bottomnav 5 labels unclipped/non-
  overlapping at 390px; chips ≥40px min-height, primary CTAs ≥44px; global
  shell has no bottomnav at any width.
- Accessibility: semantic landmarks, one `h1` per screen, labelled inputs,
  `aria-current="page"` on active nav/switcher, `aria-pressed` on chips/toggles,
  `aria-expanded`/`aria-controls` on disclosures, `role=progressbar` on quiz
  progress, `role=status`/`alert` on feedback/errors, focus-visible rings,
  native `<dialog>` modals, touch targets ≥44px, colour never the only signal,
  `prefers-reduced-motion` respected.
- Design rules: one context line per screen (no duplicate date/schedule
  labels), one control per datum, no dead buttons, action buttons attached to
  their table/section, no overlapping floating panels, tables/cards use
  available width without clipped text, no explanatory note blocks duplicating
  UI labels.

## 6. CSS and JS layout

### 6.1 Stylesheet files and cascade order (16 files, all ≤1500 lines)

`static/index.html` links in this exact order (cascade-preserving split of the
former `app.css`):

1. `base.css` (1084) — tokens, reset, typography, buttons, cards, forms, base
   topbar/bottomnav/focus outlet, toasts, dialogs, feedback, offline overlay
2. `home.css` (469) — legacy home/onboarding/last-session/quick grids
3. `session.css` (892) — focus session header/body/footer, items, SRS,
   dialogue, grammar, quiz, speak, summary
4. `lessons.css` (552) — lesson list cards, detail sections, vocab, grammar,
   practice, drill/production cards
5. `phrasebook.css` (211) — phrasebook controls, layout, cards, detail
6. `tutor.css` (382) — tutor layout, sidebar, engines, chat base
7. `progress.css` (309) — streak, charts, language cards, recent sessions
8. `settings.css` (212) — settings grid, schedule, save bar
9. `pwa.css` (536) — quick-ask pill/FAB/sheet, offline/install surfaces
10. `tutor-2.css` (701) — tutor messages, translation, voice, memory
11. `core.css` (987) — Core 100 words/forms/patterns/quiz/summary
12. `dark.css` (259) — dark palette tokens and dark-only overrides
13. `alphabet.css` (699) — alphabet grid/detail/cases/notes/quiz
14. `words.css` (310) — Test my words summary/setup/rows/quiz
15. `drills.css` (54) — typed recall/translit helpers shared by drills
16. `shell.css` (447) — language-space shell, `.lang-space-bar`, Hub,
    Language Today, global/Language dimensions

`static/css/app.css` does not exist and is not linked or precached. All CSS is
served from `/static/css/...` with HTTP 200.

### 6.2 JavaScript modules (`static/js/`)

```
main.js (138)                  # boot: theme, SW, quick-ask, TTS delegation, shell
shell/router.js (161)          # canonical routes, legacy redirects, last-lang
shell/shell.js (270)           # shells, nav, switcher bar, focus/global/space rendering
shared/api.js ui.js icons.js lang.js state.js theme.js quizprefs.js
       tts.js tutorvoice.js voicecapture.js speak.js feedback.js
       speech.js (1020, size-exempt)  quickask.js (1046, size-exempt)
features/home/{hub.js, today.js}
features/lessons/{view.js, detail.js, helpers.js, exercises.js, drill.js,
                  drill-html.js, production.js}
features/core/{view.js, quiz.js, helpers.js}
features/phrasebook/view.js
features/words/{view.js, quiz.js}
features/alphabet/{view.js, quiz.js, helpers.js}
features/tutor/{view.js, threads.js, messages.js, memory.js, chat.js, voice.js}
features/session/{view.js, items.js}
features/progress/view.js
features/settings/view.js
features/onboarding/view.js
```

- No files directly under `static/js/` other than `main.js`; no `screens/`
  directory; no root `drill.js`/`production.js`/`quizprefs.js`.
- Size limits enforced by `tests/test_final_module_layout.py`: every `.js`
  ≤650 lines except `shared/speech.js` and `shared/quickask.js`; `main.js`
  ≤200; every CSS file ≤1500.

### 6.3 Service worker

- `static/sw.js` served at `/sw.js`, registered from `main.js` with
  `scope: '/'`; legacy `/static/`-scoped registration unregistered.
- `CACHE = 'poly-potion-shell-v24'`; `SHELL` (71 entries) lists `/`,
  `/static/index.html`, `/manifest.webmanifest`, favicon/icons, all 16 CSS
  links and all 46 JS modules. Every `SHELL` path exists on disk and returns
  200 from Flask (`tests/test_static_assets.py`).
- `/api/*`, `/healthz` and `/sw.js` are network-only; navigations are
  network-first falling back to cached `/` then `/static/index.html`; other
  same-origin GETs network-first with cache fallback and cache update on
  success; activation deletes older caches; `updatefound` sends `SKIP_WAITING`
  in the background without forcing a reload.

## 7. Screenshot protocol and showcase

- `scripts/screenshot.mjs` drives Playwright Chromium
  (`PP_PLAYWRIGHT` default `~/IT/AGSwebsite/frontend/node_modules/playwright/index.mjs`,
  executable `PP_CHROME` → `~/.cache/ms-playwright/chromium-1148/chrome-linux/chrome`)
  against a temp server on `127.0.0.1:5099` with a fresh temp DB
  (`PP_DB=/tmp/opencode/...sqlite3`, `PP_OUT` output dir, default gitignored
  `docs/screenshots/`). It derives today's weekday from `/healthz` and writes
  viewports `1440x900`, `1024x800`, `390x844`: **208 PNGs total** (145 light
  across the full screen matrix + 63 dark = 21 dark subjects per viewport). Canonical routes used include `#/home`, `#/it/core`, `#/it/lessons`,
  `#/it/lessons/it.l1`, `#/ru/lessons/ru.l1`, `#/it/phrasebook`,
  `#/ru/phrasebook`, `#/it/tutor/<id>`, `#/ru/tutor/<id>`, `#/it/tutor`,
  `#/ru/alphabet`, `#/session`, `#/progress`, `#/settings`, onboarding,
  quick-ask and daily-session walkthroughs. Fixtures are created via API + SQL
  on the temp DB only: schedule today, completed lessons, SRS phrase cards,
  favourites, RU/IT chat threads with romanization/preview fixtures,
  tutor-memory notes, mocked quick-ask/translate/voice/TTS/quiz routes where
  needed for deterministic captures. **Never point `PP_DB` at production.**
- **Curated showcase (`docs/showcase/`, committed):** 7 PNGs regenerated from
  a fresh temp DB with fixture content (never user prod DB/chat data), exact
  dimensions:
  - `home.png` — 1440×900 light Hub (`#/home`) with global shell.
  - `dark-home.png` — 1440×900 dark Hub (`#/home`; `colorScheme: dark` +
    `poly-potion-theme=dark` before load).
  - `phone-home.png` — 390×844 light Hub (`#/home`, mobile viewport, no
    bottomnav in global shell).
  - `core-words.png` — 1440×900 light `#/it/core` Core words list in
    language-space chrome with `Add to reviews` buttons.
  - `alphabet-letter-detail.png` — 1440×900 light `#/ru/alphabet` with letter
    `Гг` selected showing detail panel.
  - `session-dialogue.png` — 1440×900 light daily session mid-flow on a
    dialogue item (`Daily session · Italian`).
  - `tutor-translated.png` — 1440×900 light `#/ru/tutor/<fixtureThreadId>`
    language-space chrome, fixture RU thread, assistant translation expanded.
- All screenshot captures use `deviceScaleFactor: 1` so PNG dimensions match
  the viewport exactly. The temp fixture server is started on
  `127.0.0.1:5099`; stop it after capture.
