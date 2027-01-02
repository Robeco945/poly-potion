# Poly Potion

Personal, single-user language-learning PWA hosted on this desktop (`<desktop>`)
at port **5004**. Five languages: Italian (A1 → conversational B1, with a
Squinzano/Salento family pack), Finnish (barely A1 → everyday-life-in-Finland
conversational), and speaking-focused Russian, Ukrainian and Chinese/Mandarin
(A0 phrases + comprehension, script-reading basics, romanization/pinyin).

The app is a Flask + SQLite backend with a vanilla JS PWA frontend (no build
step, no CDN dependencies). All progress lives in one SQLite database on the
server, so phone and desktop stay in sync; there are no accounts and no login.
It is reachable only on the tailnet at the same port number as locally:
`http://127.0.0.1:5004` locally and
`https://<desktop>.<tailnet>.ts.net:5004/` over Tailscale.

- Last updated: 28/12/2026
- Docs: [`docs/API.md`](docs/API.md) · [`docs/UI_SPEC.md`](docs/UI_SPEC.md) · [`docs/CONTENT.md`](docs/CONTENT.md) · [`docs/TTS.md`](docs/TTS.md) · [`docs/OPS.md`](docs/OPS.md)
- Product/decision notes are kept privately outside this repository.

## Screenshots

Curated showcase screenshots against fixture/demo data (the full 1440×900,
1024×800 and 390×844 screenshot runs are generated locally and gitignored;
this subset lives in [`docs/showcase/`](docs/showcase/)).

| Hub (`#/home`) | Daily session dialogue | Tutor with translation |
|---|---|---|
| ![Hub](docs/showcase/home.png) | ![Daily session dialogue](docs/showcase/session-dialogue.png) | ![Tutor with translation](docs/showcase/tutor-translated.png) |
| **Hub** — daily goal, streak and five language cards | **Daily session** — dialogue step in focus mode | **Tutor** — Russian thread with inline English translation |
| **Core 100 (Italian)** | **Cyrillic alphabet (Russian)** | **Dark mode** |
| ![Core 100](docs/showcase/core-words.png) | ![Cyrillic alphabet](docs/showcase/alphabet-letter-detail.png) | ![Dark mode](docs/showcase/dark-home.png) |
| **Core 100** — scoped language space, words, forms and `Add to reviews` | **Cyrillic alphabet** — letter detail with examples | **Dark mode** — Hub |
| **Phone Hub** | | |
| ![Phone Hub](docs/showcase/phone-home.png) | | |

## Organization & navigation

- **Hub (`#/home`)**: global goal ring, streak (`current`/`best`), total cards
  due, schedule-as-hint (`Suggested today: <Language>`), and five language
  cards (Due, Today minutes, Lessons completed/total, own daily-session status,
  `Suggested today`/`Paused` pills, `Open <Language>` link). `#/` (empty hash) and
  `#/languages` normalize to `#/home`.
- **Language spaces (`#/<lang>/...`)**: every language has its own shell with
  a sticky `.lang-space-bar` switcher (`All languages` + 5 chips; native names
  on desktop, short codes `IT/FI/RU/UK/ZH` on mobile) and 5 nav tabs:
  `Today · Lessons · Core · Phrasebook · Tutor`. Global `#/progress` and
  `#/settings` use the global shell (`Home`, `Progress`, theme toggle,
  settings gear; no mobile bottom nav).
- **Language Today (`#/<lang>`)**: daily session card (POST
  `/api/sessions/daily` `{lang}`), review card (POST `/api/sessions/review`
  `{lang}`), **Test my words** card, quick links (Alphabet only for `ru`/`uk`),
  and `Progress in <Language>` (XP, lessons meter, cards in reviews, reviews
  done, per-language recent sessions).
- **Legacy redirects** (via `history.replaceState`, so Back never loops):
  `#/lessons` → `#/<L>/lessons`, `#/lessons/<id>` → `#/<lesson.language>/lessons/<id>`,
  `#/core` → `#/<L>/core`, `#/core/<lc>` → `#/<lc>/core`,
  `#/phrasebook` → `#/<L>/phrasebook`, `#/tutor` → `#/<L>/tutor`,
  `#/tutor/<id>` → `#/<thread.lang>/tutor/<id>`, `#/alphabet` →
  `#/<A>/alphabet` (`A` = `<L>` if `ru`/`uk` else `ru`), `#/alphabet/ru` →
  `#/ru/alphabet`, `#/alphabet/uk` → `#/uk/alphabet`,
  `#/alphabet/<other lang>` → `#/<lang>/lessons`, unknown → `#/home`. `<L>` = valid `poly-potion-last-lang` → today's active scheduled
  language → first active language → `it`.
- **Switcher target mapping**: Today `#/<T>`, Lessons list `#/<T>/lessons`,
  Lesson detail `#/<T>/lessons`, Core `#/<T>/core`, Phrasebook
  `#/<T>/phrasebook`, Words `#/<T>/words`, Tutor list/thread `#/<T>/tutor`,
  Alphabet `ru`↔`uk` → `#/<T>/alphabet` else `#/<T>/lessons`.

## Features

- **Hub-first, strict per-language sessions and SRS:** each language can have
  its own daily session on the same day (`POST /api/sessions/daily` accepts an
  optional `{"lang": "it"}`; omitted/null keeps the legacy resume lookup).
  Every newly built daily session filters SRS cards to its own language only.
  Separate review sessions (`POST /api/sessions/review` `{lang}`, `kind='review'`)
  take up to 20 due cards of that language ordered by earliest `due_at` (tie
  `id`), resume an in-progress review for today, and return `409 no_due_cards`
  when none are due. Completing daily or review sessions credits the global
  streak and daily minutes; SRS review cards and review sessions never touch
  `lesson_progress`. `GET /api/srs/due?lang=` filters cards to one language.
  Goal minutes and streak are global; the weekly schedule only supplies a
  `Suggested today` hint. Session titles are `Daily session · <Language>` /
  `Review · <Language>`; leaving or finishing returns to `#/<session.language>`.
- **Test my words (`#/<lang>/words`):** a learned-word pool built from
  `kind='word'` items in completed lessons plus manually SRS-saved words and
  Core words (optional `Include started lessons` and `Include phrases` toggles;
  `kind='sentence'` never included), deduplicated by normalized target. Browse
  summary shows total, lesson count and four mastery tiers (`struggling`,
  `untested`, `learning`, `solid`), searchable/filterable word rows with
  `Mark known`/`Unmark known`. Setup has **Direction** (`Word → English`
  default, `English → Word`, `Both`), **Format** (`Type freehand` default, no
  MC; `Multiple choice`), count chips `5/10/15/20/All` (`All` tests the whole
  current pool), and pool toggles. Quiz types
  are `type_target`, `type_meaning`, `meaning_mc`, `word_mc`; freehand English
  accepts tolerant variants (`/`/`;`, notes stripped, `to`/articles flexible)
  and offers a client-only **Count as correct** self-override on wrong typed
  answers; RU/UK target typing accepts Latin transliteration and ZH accepts
  pinyin. Per-word recall is tracked in `word_mastery`; weak-first ordering
  (missed → untested → learning → solid filler) is used by Test my words,
  lesson drill vocab and Core word pools. Sentence-level slips feed the
  Build-from-scratch sentence gap tracker (`sentence_word_stats`). Completion writes
  `vocab_test_completed`, credits `3 × correct` XP + minutes + streak, and
  returns refreshed tier counts. `POST /api/languages/<code>/words/known`
  toggles `known_override` (no XP/events). `word_mastery` is exported under
  test in progress survives route changes (Tutor/Back) via sessionStorage key
  `poly-potion-words-quiz:<lang>` and auto-resumes on return, including checked
  answers; leaving via the quiz Back/Leave button or completing clears it.
  `progress.word_mastery` and `progress.sentence_word_stats`; ephemeral
  `question_history` is not exported.
- **Sentence word tracking:** Build from scratch `produce_sentence` checks
  return a `word_diff` token analysis (matched, missing/forgotten, swapped
  `expected → got`, extra) and persist per-word evidence in
  `sentence_word_stats`; non-empty answers update right/missed/swapped counts
  and the last sentence/lesson context. Test my words shows a **Words slipping
  in sentences** card from `GET /api/languages/<code>/sentence-words` (worst
  first, with missed/swapped/right pills and a Practise link to the last
  lesson), and unseeded Build from scratch prioritises sentences containing
  slipping words. Export includes `progress.sentence_word_stats`.
- **Lessons & per-lesson practice:** `#/<lang>/lessons` shows only that
  language's path, with a Test my words card at top and an alphabet promo for
  RU/UK. Lesson detail has dialogues, scripts, vocabulary, grammar, exercises,
  then **Build from scratch** (production) and **Drill this lesson** cards.
  Both support question-count chips (`5/10/15/20`, default 10, API `count`
  1..20, strict pool cap/backfill) and % best stats
  (`Last X/Y · Best Z% · N runs`; legacy fallback when NULL). Lesson drill has
  mode chips `Mixed` / `Type meaning` / `Type word` (no `Type word` on ZH);
  production is freehand English→target only. RU/UK accept Latin
  transliteration; ZH accepts Hanzi or pinyin. Both credit XP/minutes/streak
  and send per-word `results` to update `word_mastery`.
- **Core 100 + Mix & Match (`#/<lang>/core`):** 500 core words (100 per
  language, 9 groups) with romanization/literal, Listen, Forms (673 form
  groups / 2,799 forms / 1,000 examples; 87 verbs) and **Add to reviews**
  (same SRS save endpoint, label wording `In reviews` when saved). Patterns tab
  has 44 sentence patterns and 120 builders across all five languages (per
  language: 8 patterns for Italian, 9 for Finnish/Russian/Ukrainian/Chinese;
  24 builders each) with **Build this**. Quiz setup has
  5 mode chips (`Mixed`, `Meaning`, `Build`, `Type meaning`, `Type word`) and
  count chips; `Mixed` uses varied per-run type weights rather than fixed
  3/3/2/2; typed modes use freehand inputs with `Count as correct` override.
  Recency (`question_history` for builders; `word_mastery` for words) rotates
  across runs; explicit `?seed=` is deterministic and side-effect free.
- **Per-language daily sessions & translit/pinyin:** daily session items mix
  dialogue/pack, grammar, exercise quiz/speak/write (IT/FI), due SRS cards of
  that language, and extras within the minute budget; RU/UK/ZH include their
  grammar step. Latin transliteration (RU/UK) and pinyin (ZH) are accepted by
  drill/production/Core/words grading with explicit `translit`/`pinyin` flags.
- **Phrasebook (`#/<lang>/phrasebook`):** defaults to `This language` with an
  `All languages` toggle; search, situation/pack filters and favourites;
  per-card Listen/Slow and `Add to reviews`; every card's TTS/quick-ask language
  matches that item's own language.
- **Cyrillic alphabet (`#/ru/alphabet`, `#/uk/alphabet`):** 33-letter browser
  for RU and UK (name, pronunciation, Latin transcription, example words, and
  contextual sound cases with sentence + romanization/translation/literal +
  Listen), linked from Lessons promo and script lessons. Drill quiz has mode
  chips `Mixed` / `Letters` / `Sound cases` and count chips; 4 types
  (letter→transcription, transcription→letter, word→letter, sound-in-sentence);
  credits XP/minutes/streak (`alphabet_quiz_completed`). `it`/`fi`/`zh`
  `/alphabet` redirect to `#/<lang>/lessons`.
- **Scoped Tutor (`#/<lang>/tutor[/<id>]`):** thread list defaults to
  `This language` with `All languages` opt-in; memory panel defaults to notes
  for that language plus untagged general notes (`This language`/`All
  languages`); new chat preselects the space language and loads its scenarios;
  cross-language thread URLs normalize to the thread's language; missing thread
  shows a friendly not-found state with a link back. Threads keep persistent
  opencode sessions, message counts/previews/auto-titles, auto-captured
  `tutor_memory` injected into prompts, spoken tutor/learner bubbles (chunked
  Piper TTS, `tutor_autoplay`), mic + hands-free **Voice chat**, and
  **Translate** on every normal-thread bubble (cached `translation` +
  `translation_engine`, toggle without extra AI calls; Quick ask threads have
  no Translate). Quick-ask FAB defaults to `route.lang` inside a language
  space and `suggested_language` on Hub.
- **Quick-ask tutor:** select text in lessons, daily session, phrasebook, Core
  or Alphabet → "Ask tutor" pill (plus always-ready FAB) → English explanation
  sheet with follow-ups; backed by `POST /api/chat/quick-ask`.
- **Speech recognition and pronunciation:** tap-to-stop toggle, 10 s timeout,
  stop-on-result and retry-safe restarts; tolerant character-level similarity
  scoring. Server Piper TTS is primary with browser `speechSynthesis`
  fallback; Listen/Slow buttons everywhere; settings voice test + rate.
- **Dark mode:** Settings → Appearance System/Light/Dark plus header quick
  toggle; `poly-potion-theme` in `localStorage` (UI-only preference, not server
  settings), no-flash early init, full dark palette.
- **Content depth:** 52 lessons, 570 items with word-by-word `literal` glosses,
  326 dialogue lines, 49 grammar points (all languages; 211 exercises), 31
  phrase packs (319 phrasebook items), 3 script modules, Core 100 (500 words,
  44 sentence patterns / 120 builders across five languages — 8/9 patterns per
  language, 24 builders each — 673 form groups / 2,799 forms / 1,000 examples),
  Cyrillic alphabet (RU 33/99/40, UK 33/99/34). Shipped seed is `2026-12-18.5`;
  all five `content_rules` flags are `true`.

## Backend architecture

```
app.py                       # Flask factory, SPA catch-all, blueprint registration
backend/
  schema.py                  # idempotent DDL + additive migrations (ALTER-guarded)
  db.py clock.py errors.py settings.py schedule.py grading.py english_meaning.py
  routes.py                  # /healthz, settings, home, srs, sessions, lessons, phrasebook, progress, export, admin
  sessions.py                # daily + review session builder/answering/completion/lesson sync
  srs.py                     # SM-2 scheduling, due cards (language filter)
  mastery.py                 # word_mastery tiers, weak-first ordering, record_served/results, results validation
  sentence_words.py          # sentence token diff (missing/extra/swapped) + slipping-word tracker/gap ordering
  vocab.py                   # learned-word pool, Test my words list/quiz/check/complete/known
  languages_api.py           # /api/languages blueprint: overview, <code>/progress, <code>/words*
  quiz_history.py            # question_history recency for non-word pools
  drills.py production.py core.py core_routes.py alphabet.py alphabet_routes.py
  lessons.py phrasebook.py progress.py
  content/                   # package split: __init__ re-exports public API; loader.py, validator.py, seed.py
  languages/                 # per-language profiles: base.py registry.py __init__.py it/fi/ru/uk/zh.py
  chat.py chat_routes.py ai_config.py ai_engines.py ai_prompt.py
  tts.py tts_routes.py
```

Per-language rules (flags such as writing support, transliteration/pinyin
acceptance, alphabet availability, typed recall and prompt personas) live in
`backend/languages/` profiles instead of scattered `if lang` branches. The
`content/` directory holds the hand-written JSON seed files; `backend/content/`
is the validator/loader/seed Python package (its `__init__` re-exports the
legacy `backend.content` interface).

### Key API endpoints

- `GET /healthz`, `GET/PUT /api/settings`, `GET /api/home`, `GET /api/progress`,
  `GET /api/export`, `POST /api/admin/reseed`.
- `GET /api/languages/overview` (global goal/streak/due + 5 language entries
  with `due_count`, `xp_total`, `xp_today`, `minutes_today`,
  `lessons_completed/total`, `next_lesson`, `learned_words_total`,
  `today_session`) and `GET /api/languages/<code>/progress` (language entry +
  `minutes_today`, `xp_today`, last 10 `recent_sessions` with `kind`).
- `GET /api/languages/<code>/words` (pool/tier list), `GET .../words/quiz`
  (`count` 1..20, `style`, `direction`, `include_started`, `include_phrases`,
  `seed`), `POST .../words/quiz/check`, `POST .../words/quiz/complete`,
  `POST .../words/known`.
- `GET/POST /api/sessions/daily`, `POST /api/sessions/review`,
  `GET /api/sessions/<id>`, `POST /api/sessions/<id>/item/<seq>/answer`,
  `POST /api/sessions/<id>/complete`.
- `GET /api/srs/due?limit=&lang=`, `POST /api/srs/<card_id>/grade`.
- `GET /api/lessons?lang=`, `GET /api/lessons/<id>`,
  `POST /api/lessons/<id>/progress`,
  `GET/POST /api/lessons/<id>/drill[/check|/complete]`,
  `GET/POST /api/lessons/<id>/production[/check|/complete]`.
- `GET /api/core?lang=`, `GET /api/core/quiz?lang=&count=&mode=&seed=`,
  `POST /api/core/check`, `POST /api/core/quiz/complete`,
  `POST /api/core/words/<id>/save`.
- `GET /api/alphabet?lang=`, `GET /api/alphabet/quiz`,
  `POST /api/alphabet/check`, `POST /api/alphabet/quiz/complete`.
- `POST /api/exercises/<id>/check`, `GET /api/phrasebook`,
  `POST /api/phrasebook/<id>/save|/favourite`.
- Chat: `GET /api/chat/engines`, `GET /api/chat/scenarios`, threads/messages/
  translate/quick-ask/memory endpoints; `GET/POST /api/tts`.

Schema additions in this release are additive and idempotent:
`question_history`, `word_mastery` (+ language index), nullable `best_pct` and
`last_total` columns on `lesson_drill_stats`/`lesson_production_stats` with an
idempotent event-based backfill, plus `vocab_test_completed` events counted in
streak/minutes aggregations.

## Frontend architecture

- `static/index.html` links 16 focused stylesheets in cascade order:
  `base.css`, `home.css`, `session.css`, `lessons.css`, `phrasebook.css`,
  `tutor.css`, `progress.css`, `settings.css`, `pwa.css`, `tutor-2.css`,
  `core.css`, `dark.css`, `alphabet.css`, `words.css`, `drills.css`,
  `shell.css` (all ≤1500 lines; `app.css` removed).
- `static/js/main.js` (138 lines) boots theme, service worker, quick-ask,
  TTS delegation and `shell/shell.js`.
  - `shell/router.js` (canonical routes, legacy redirects, `last-lang`),
    `shell/shell.js` (global vs language-space shells, `.lang-space-bar`,
    5-tab nav, focus modes, onboarding guard).
  - `shared/`: `api`, `ui`, `icons`, `lang`, `state`, `theme`, `quizprefs`,
    `tts`, `speech` (exempt from size cap), `tutorvoice`, `voicecapture`,
    `speak`, `feedback`, `quickask` (exempt from size cap).
  - `features/`: `home/{hub,today}`, `lessons/{view,detail,helpers,exercises,drill,drill-html,production}`,
    `core/{view,quiz,helpers}`, `phrasebook/view`, `words/{view,quiz}`,
    `alphabet/{view,quiz,helpers}`, `tutor/{view,threads,messages,memory,chat,voice}`,
    `session/{view,items}`, `progress/view`, `settings/view`, `onboarding/view`.
    Every JS module is ≤650 lines (except the two exempt shared modules);
    `static/js/screens/` and old root modules no longer exist.
- Device-local prefs: `poly-potion-quiz-prefs` (per-scope count/mode/
  direction/format/pool flags, deep-merged per sub-key, corrupt JSON falls back
  to defaults), `poly-potion-theme` (`auto|light|dark`),
  `poly-potion-last-lang`; per-tab `sessionStorage`
  `poly-potion-words-quiz:<lang>` for resuming an in-progress Test my words
  quiz after route changes.
- `static/sw.js`: root-scoped service worker, cache
  **`poly-potion-shell-v24`**, `SHELL` contains `/`, `/static/index.html`,
  manifest, icons/favicon, all 16 CSS files and all 46 JS modules;
  `/api/*`, `/healthz` and `/sw.js` are network-only; navigations
  network-first with cached `/` fallback; activation deletes older caches.

## Quick start (development)

The repo already has a virtualenv at `.venv/`. To recreate it:

```bash
cd ~/IT/poly-potion
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Run a local dev server (use a high port and a temp DB so you do not touch the
production service or database):

```bash
PORT=5099 POLY_POTION_DB=/tmp/opencode/polypotion-dev.sqlite3 \
  .venv/bin/python app.py
```

Without env vars, `.venv/bin/python app.py` binds `127.0.0.1:5004` and uses
`data/poly-potion.sqlite3` — the same paths as production, so stop the systemd
unit first if you do that.

Common tasks (run from `~/IT/poly-potion`):

```bash
# Test suite (545 tests; uses temp DBs under tmp_path)
.venv/bin/python -m pytest -q

# Validate content seeds and print per-language counts (exit 0 = valid)
.venv/bin/python scripts/validate_content.py

# Idempotently load content into a DB (upsert; user state untouched)
.venv/bin/python scripts/reseed.py --content content --db /tmp/poly-potion-test.sqlite3
# Production DB default: data/poly-potion.sqlite3; add --validate-only to dry-run
.venv/bin/python scripts/reseed.py

# Playwright screenshots (needs a temp server on 127.0.0.1:5099 with a fresh temp DB)
PORT=5099 POLY_POTION_DB=/tmp/opencode/polypotion-ui.sqlite3 \
  .venv/bin/python app.py &
PP_BASE_URL=http://127.0.0.1:5099 PP_DB=/tmp/opencode/polypotion-ui.sqlite3 \
  PP_OUT=/tmp/opencode/pp-shots node scripts/screenshot.mjs
```

`scripts/screenshot.mjs` writes canonical-route screenshots for `1440x900`,
`1024x800` and `390x844` (208 PNGs: 145 light + 63 dark) using Playwright from
`~/IT/AGSwebsite/frontend/node_modules/playwright` and Chromium at
`~/.cache/ms-playwright/chromium-1148/chrome-linux/chrome` (override with
`PP_PLAYWRIGHT`, `PP_CHROME`, `PP_BASE_URL`, `PP_OUT`, `PP_VIEWPORTS`,
`PP_DB`, `PP_PYTHON`). **Never point `PP_DB` at the production database** — the
script mutates it for fixtures and expects a fresh temp DB per run.

## Production setup (this machine)

The service is a systemd **user** unit:

- Unit: `~/.config/systemd/user/poly-potion.service`
- `WorkingDirectory=/home/<user>/IT/poly-potion`
- `ExecStart` runs `.venv/bin/gunicorn --workers 1 --threads 4 --bind
  127.0.0.1:5004 --timeout 180 --graceful-timeout 30 'app:create_app()'`
  with `PYTHONUNBUFFERED=1`, `Restart=always`, `RestartSec=5`,
  `TimeoutStopSec=35`, `WantedBy=default.target`.
- The 180 s gunicorn timeout is comfortably above the 60 s per-engine AI
  timeout so tutor fallback chains are not cut off by the worker.
- The app binds loopback only (`127.0.0.1:5004`), never `0.0.0.0`.

Install / enable / inspect:

```bash
systemctl --user daemon-reload
systemctl --user enable --now poly-potion.service
systemctl --user status poly-potion.service --no-pager
```

Expose it on the tailnet at the same port number (5004 local = 5004 tailnet):

```bash
tailscale serve --bg --https=5004 http://127.0.0.1:5004
tailscale serve status
```

`--bg` makes the mapping persistent. It should show
`https://<desktop>.<tailnet>.ts.net:5004 → proxy http://127.0.0.1:5004`
alongside existing 5000/5001 entries; do not reset the other entries. No
Funnel/public exposure — tailnet only.

The server-dashboard (port 5001) lists Poly Potion via an appended entry in
`~/IT/server-dashboard/services.yaml` (`host: desktop`, `type: systemd`,
`unit: poly-potion.service`, `user_unit: true`, tailnet link, health
`http://127.0.0.1:5004/healthz`, port 5004, toggle enabled). The dashboard
reads `services.yaml` once at start, so after editing it run
`systemctl --user restart server-dashboard`.

## Configuration and secrets

- Optional env file: `~/.config/poly-potion/env` (create it yourself; e.g.
  `chmod 600`). Format is `KEY=VALUE` lines; blank lines and `#` comments are
  ignored, matching single/double quotes are stripped. It is never committed;
  no secrets belong in the systemd unit, repo, README or logs. Override the
  path with `POLY_POTION_ENV_FILE`.
- Process environment variables override env-file values. Values are never
  logged or returned by any endpoint; the opencode driver reads
  `OPENCODE_URL`/`OPENCODE_PASSWORD` from the merged env and otherwise
  discovers the shared service from `~/.local/state/opencode/service.json`
  (never logs the password; no CLI subprocess is spawned).
- Keys read by the AI layer (`backend/ai_config.py`, documented in
  `docs/API.md`):
  - `OPENCODE_URL` — opencode HTTP service base URL; default
    `http://127.0.0.1:49374`.
  - `OPENCODE_PASSWORD` — HTTP Basic auth password for the opencode service
    (username `opencode`). Optional: when the URL is the default and no
    password is set, the driver reads `url`/`password` from
    `~/.local/state/opencode/service.json` (mode 0600).
  - `OPENCODE_MODEL` — optional `provider/model[#variant]`; empty uses the
    tutor agent's pinned model. The agent is fixed to `poly-potion-tutor`.
  - `DEEPSEEK_API_KEY` — optional; when absent/empty the DeepSeek driver is
    skipped entirely. **Not configured for now.**
  - `DEEPSEEK_MODEL` — default `deepseek-chat`.
  - `OLLAMA_URL` — default `http://127.0.0.1:11434`.
  - `OLLAMA_MODEL` — default `qwen3:8b`.
- Backend paths: `POLY_POTION_DB` (default `data/poly-potion.sqlite3`),
  `POLY_POTION_CONTENT` (default `content/`). `PORT` is read only by `app.py`'s
  built-in dev server.
- App settings live in SQLite and are edited via `/api/settings` (Settings
  screen): `ai_engine`, `daily_minutes`, schedule, active languages, TTS rate,
  and `tutor_autoplay` (boolean, default `true`).
- Neural TTS env overrides (`POLY_POTION_VOICES_DIR`, `POLY_POTION_PIPER_BIN`,
  `POLY_POTION_FFMPEG_BIN`, `POLY_POTION_TTS_CACHE`) are documented in
  `docs/TTS.md`.

## AI engines (Tutor chat)

Course content is hand-written and stored in the repo; AI is used only for
conversation practice and optional short writing feedback. In `auto` mode (the
default) the backend tries engines in order:

1. **opencode** (primary) — direct HTTP driver against the shared local
   opencode service with the dedicated project tutor agent
   `.opencode/agents/poly-potion-tutor.md` (frontmatter pins
   `model: opencode-go/deepseek-v4.1-flash`). Persistent per-thread sessions;
   shared utility sessions for quick-ask (one per language), translate and
   feedback in `tutor_utility_sessions`. No CLI subprocess; 60 s timeout.
2. **DeepSeek** — only when `DEEPSEEK_API_KEY` is set; 30 s timeout.
3. **Ollama** — local `qwen3:8b` at `OLLAMA_URL`; 60 s timeout.

Settings can pin a preferred engine (`auto`, `opencode`, `deepseek`,
`ollama`); choosing one tries it first and falls back in default order.
Unavailable engines are skipped using a probe cached for 10 s. If all engines
fail the app returns HTTP 503 and keeps the user's message.

Tutor threads persist with message counts, previews and auto-titles; learner
questions are auto-captured in `tutor_memory` and injected into prompts.
Quick ask and writing feedback use English prompts; normal threads use the
echo/restatement instruction so English/romanized input is restated in the
target language. With `tutor_autoplay` on, new tutor replies (chunked) and
speakable user messages auto-play via Piper TTS.

- Live engine status: `curl -s http://127.0.0.1:5004/api/chat/engines`
- Live smoke test (temp DB, never production):
  ```bash
  .venv/bin/python scripts/ai_smoke.py --engine opencode   # or ollama / auto
  .venv/bin/python scripts/ai_smoke.py --engine opencode --feedback
  ```

## Data and backup

- Database: `~/IT/poly-potion/data/poly-potion.sqlite3` (gitignored). Schema
  migrations run automatically and additively on app startup (`CREATE TABLE IF
  NOT EXISTS` for `question_history`, `word_mastery`, `core_words`,
  `alphabet_letters`/`alphabet_meta`, `lesson_drill_stats`,
  `lesson_production_stats`, `tutor_utility_sessions`; `PRAGMA table_info`
  guarded `ALTER TABLE` for additive columns such as `best_pct`/`last_total`,
  `pos`/`form_groups`/`examples`, `tutor_autoplay`, `translation`/
  `translation_engine`). Content auto-seeds on startup when the on-disk
  `content_hash` differs from the DB (current `seed_version`: `2026-12-18.5`).
- Backup by file copy or SQLite online backup:

  ```bash
  install -d ~/backups/poly-potion
  sqlite3 data/poly-potion.sqlite3 \
    ".backup '$HOME/backups/poly-potion/poly-potion-pre-deploy-$(date +%Y%m%d-%H%M).sqlite3'"
  .venv/bin/python -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('PRAGMA integrity_check').fetchone()[0])" \
    "$BACKUP"
  ```

- Restore: stop the service, replace `data/poly-potion.sqlite3` with the
  backup (remove any stray `-wal`/`-shm` files first), start the service, check
  `GET /healthz` and `GET /api/home`.
- JSON export: `GET /api/export` (`export_version: 1`; includes
  `content_meta`, `settings`, `srs`, progress `lesson_progress`/
  `lesson_drill_stats`/`lesson_production_stats`/`word_mastery`/`sessions`/
  `events`, `phrasebook.favourites`, `chat`, `tutor_memory`; excludes
  ephemeral `question_history` and server-side `tutor_utility_sessions`).
  `POST /api/import` is not implemented; restore from SQLite backup.

## Content workflow

Content is hand-written JSON under `content/<lang>/` (schema in
`content/SCHEMA.md`, authoring guide and shipped counts in
`docs/CONTENT.md`). `backend/content/` is the Python validator/loader/seed
package (`__init__.py`, `loader.py`, `validator.py`, `seed.py`); it validates
globally and upserts by ID, never touching user state. Shipped seed
`2026-12-18.5`: 52 lessons, 570 items (with `literal` glosses), 326 dialogue
lines, 49 grammar points (IT 13, FI 12, RU/UK/ZH 8), 211 exercises, 31 phrase
packs (319 items), 3 script modules; Core 100 = 500 core words, 44 sentence
patterns / 120 builders across the five languages (8/9 patterns per language;
24 builders each), 673 form groups / 2,799 forms / 1,000 examples (87 verbs);
Cyrillic alphabet RU 33/99/40, UK 33/99/34. All five `content_rules` flags are
`true` in `content/languages.json`. **Do not edit `content/` without bumping
`seed_version` and revalidating; the 28/12/2026 release kept `content/`
byte-identical.**

```bash
.venv/bin/python scripts/validate_content.py
.venv/bin/python scripts/reseed.py --content content --db /tmp/poly-potion-test.sqlite3
.venv/bin/python -m pytest -q
```

At runtime `POST /api/admin/reseed` forces a reload and returns the loader
report (400 on validation errors) without touching user state.

## Troubleshooting

- **Logs:** `journalctl --user -u poly-potion -n 100 --no-pager` (add `-f` to
  follow). Clean startup shows gunicorn booting and listening on
  `127.0.0.1:5004`; no tracebacks.
- **Service/port checks:**
  ```bash
  systemctl --user status poly-potion.service --no-pager
  ss -tlnp | grep 5004                 # should be 127.0.0.1:5004 only
  curl -s http://127.0.0.1:5004/healthz
  curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5004/
  curl -s https://<desktop>.<tailnet>.ts.net:5004/healthz
  tailscale serve status
  ```
  `/healthz` returns `status: ok`, app `poly-potion`, version, `seed_version`
  and today's date (Europe/Helsinki). Restart with
  `systemctl --user restart poly-potion.service`.
- **Missing TTS voices:** server-side Piper is primary; check
  `curl -s http://127.0.0.1:5004/api/tts/status`. Missing Piper voices fall
  back to browser `speechSynthesis`; if neither exists the app shows a notice
  and speaking exercises still complete via self-rating. See `docs/TTS.md`.
- **Offline screen / can't reach server:** the root-scoped service worker
  (`/sw.js`, cache `poly-potion-shell-v24`) precaches the app shell, all 16 CSS
  files and all 46 JS modules; `/api/*` is network-only. Network failures show
  an offline overlay with **Try again**. Check the tailnet, service active and
  `tailscale serve status`.
- **Tutor engine down:** check `curl -s http://127.0.0.1:5004/api/chat/engines`
  (`opencode`/`ollama` should be reachable; `deepseek` says `not configured`
  without a key). Verify with `scripts/ai_smoke.py --engine auto`. All engines
  down shows a friendly error and preserves the user's message.
- **Seed problems:** `scripts/validate_content.py`; the running app logs
  `content seed skipped due to validation errors` if a bad edit prevents
  auto-seed; `POST /api/admin/reseed` returns detailed errors.
- **Stale client after deploy:** hard-reload once; service worker activates
  updated caches in the background and never forces a reload.

## Repo / git

Public repo: <https://github.com/Robeco945/poly-potion> (branch `main`,
`origin` = `https://github.com/Robeco945/poly-potion.git`), developed at
`~/IT/poly-potion` for a local tailnet-only deployment. `.gitignore` excludes
the virtualenv, `data/`, caches, `.env`, `.opencode/intents/`, and the full
local screenshot runs under `docs/screenshots/`; curated showcase copies live
in `docs/showcase/`. Never commit keys, DB files, user chat data or the
`~/.config/poly-potion/env` file. Docs and showcase images use placeholders
only (`<desktop>`, `<user>`, `<desktop>.<tailnet>.ts.net`, `/home/<user>/...`).

## Neural TTS (Piper)

Spoken audio is rendered server-side with Piper (`piper-tts==1.9.2`, in
`requirements.txt`) and served by `GET /api/tts` as Ogg/Opus (transcoded with
`ffmpeg`; WAV fallback if ffmpeg is unavailable), cached under
`data/tts-cache/`. Voices live in `~/.local/share/poly-potion/voices/`
(`it_IT-paola-medium`, `fi_FI-harri-medium`, `ru_RU-irina-medium`,
`uk_UA-ukrainian_tts-medium`, `zh_CN-huayan-medium`), and
`GET /api/tts/status` reports availability per language. Pre-render content
audio with `scripts/tts_prewarm.py`. Browser `speechSynthesis` remains a
last-resort fallback. See `docs/TTS.md` and `docs/API.md`.

## License

MIT — see [`LICENSE`](LICENSE). Copyright (c) 2026 Roberto Caretto.
