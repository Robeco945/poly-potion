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

- Last updated: 23/12/2026
- Docs: [`docs/API.md`](docs/API.md) (Core 100/forms, Cyrillic alphabet, per-lesson drills, tutor memory/voice, quick-ask, TTS, literal/grammar) · [`docs/UI_SPEC.md`](docs/UI_SPEC.md) · [`docs/CONTENT.md`](docs/CONTENT.md) · [`docs/TTS.md`](docs/TTS.md) · [`docs/OPS.md`](docs/OPS.md)
- Product/decision notes are kept privately outside this repository.

## Screenshots

Curated showcase screenshots against fixture/demo data (the full 1440×900,
1024×800 and 390×844 screenshot runs are generated locally and gitignored;
this subset lives in [`docs/showcase/`](docs/showcase/)).

| Home | Daily session dialogue | Tutor with translation |
|---|---|---|
| ![Home](docs/showcase/home.png) | ![Daily session dialogue](docs/showcase/session-dialogue.png) | ![Tutor with translation](docs/showcase/tutor-translated.png) |
| **Home** — today's plan and language rotation | **Daily session** — dialogue step | **Tutor** — reply with inline English translation |
| **Core 100** | **Cyrillic alphabet** | **Dark mode** |
| ![Core 100](docs/showcase/core-words.png) | ![Cyrillic alphabet](docs/showcase/alphabet-letter-detail.png) | ![Dark mode](docs/showcase/dark-home.png) |
| **Core 100** — essential words, forms and examples | **Cyrillic alphabet** — letter detail with examples | **Dark mode** — home |
| **Phone home** | | |
| ![Phone home](docs/showcase/phone-home.png) | | |

## Features

- **Literal glosses and grammar for all five languages:** every phrase and
  dialogue line has a word-by-word English gloss ("Literally: Un (a) caffè
  (coffee) …" — 570 items, 326 dialogue lines), and every non-script lesson has
  a plain-English grammar explanation (IT 13, FI 12, RU/UK/ZH 8 = 49 grammar
  points; 211 exercises). RU/UK/ZH daily sessions include a grammar step.
  `content/languages.json` sets all five `content_rules` flags to `true`
  (`require_literals`, `require_grammar_all_languages`, `require_core`,
  `require_core_forms`, `require_alphabet`); shipped seed is `2026-12-18.5`.
- **Core 100 + Mix & Match (`#/core`, nav item):** 500 core words (100 per
  language, 9 groups) with romanization/literal, Listen and SRS save; a
  **Forms** button per word shows verb conjugations/variants plus 2 examples
  with literal + Listen (673 form groups / 2,799 forms / 1,000 examples; 87
  verbs, ≥10 per language). Patterns tab has 44 sentence patterns and 120
  sentence builders with **Build this**; the 10-question Mix & Match quiz has
  meaning MC, word MC, gap-fill and sentence-builder tile types, check
  feedback and a summary crediting XP/minutes/streak (`core_quiz_completed`).
- **Cyrillic alphabet drills (`#/alphabet`):** 33-letter browser for RU and UK
  (name, pronunciation, Latin transcription, example words, and contextual
  sound cases each with sentence + romanization/translation/literal + Listen),
  linked from the Lessons RU/UK promo card and script lessons. Drill quiz has
  4 types (letter→transcription, transcription→letter, word→letter,
  sound-in-sentence) and credits XP/minutes/streak (`alphabet_quiz_completed`);
  APIs `GET /api/alphabet`, `/api/alphabet/quiz`, `/api/alphabet/check`,
  `/api/alphabet/quiz/complete`. Shipped: RU 33 letters / 99 words / 40 cases,
  UK 33 / 99 / 34 (totals 66 / 198 / 74).
- **Per-lesson dynamic drills (lesson detail):** every unlocked lesson with
  drillable content has a **Drill this lesson** card between Practice and the
  Complete bar; each run generates up to 10 fresh questions from that lesson
  only — vocab MC both directions, typed recall (tolerant grading; `ru`/`uk`
  also accept Latin transliteration of the stored romanization, excluded for
  `zh`), up to 2 grammar-example MCs and up to 3 sampled hand-written
  exercises (`speak` excluded) — reshuffled and re-distractored per seed, with
  shorter lessons serving every available question. Server-graded Check
  feedback, progress dots and a summary; every completed run credits XP
  (3/correct), minutes and streak via a `lesson_drill_completed` event (like
  the Core quiz) and upserts per-lesson attempts/last/best stats shown on the
  lesson card and in `GET /api/export`. APIs `GET /api/lessons/<id>/drill`,
  `POST /api/lessons/<id>/drill/check`, `POST /api/lessons/<id>/drill/complete`.
- **Per-lesson Build-from-scratch production drill (lesson detail):** every
  unlocked lesson with producible content has a **Build from scratch** card
  directly above the drill card (below Practice); each 10-question run mixes
  words/phrases and sentences (grammar examples + dialogue lines, up to 5
  sentences, script lessons words-only) from the lesson and shows only the
  English meaning — no choices, tiles or pre-check hints. Typed answers are
  graded tolerantly toward the target script (`zh` accepts Hanzi **or** pinyin;
  `ru`/`uk` accept Cyrillic **or** Latin transliteration of the stored
  romanization), with feedback revealing the target answer, Listen,
  romanization, literal gloss, translation and grammar explanation, plus a
  summary crediting
  XP/minutes/streak (`lesson_production_completed`) and per-lesson
  attempts/best/last stats (card stats line, `GET /api/export`). APIs
  `GET /api/lessons/<id>/production`, `POST /api/lessons/<id>/production/check`,
  `POST /api/lessons/<id>/production/complete`.
- **Lesson sync:** answering structural daily-session items sets the lesson
  `in_progress`; completing the session with no skipped structural items marks
  the covered lesson `completed` (one `lesson_completed` XP event, unlocks the
  next lesson, response `lessons_completed`); SRS items are excluded.
- **Quick-ask tutor:** select text in lessons, the daily session or the
  phrasebook → "Ask tutor" pill (plus an always-ready Tutor button) → English
  explanation popup with follow-ups; backed by `POST /api/chat/quick-ask`.
- **Tutor continuity and memory:** threads persist with previews, message
  counts and auto-titles (`GET /api/chat/threads`); cross-thread `tutor_memory`
  auto-captures learner questions and is injected into prompts across all
  engines and modes; the "Tutor remembers" panel manages it via
  `GET/POST/DELETE /api/chat/memory[/<id>]`; `GET /api/export` includes
  `tutor_memory`.
- **Spoken tutor, voice input and voice chat:** `tutor_autoplay` (default
  `true`, in Settings and the Tutor header) auto-plays new tutor replies and
  speakable user messages; Play/Stop buttons appear on tutor and user bubbles,
  long replies are chunked, Romanization/Pinyin lines are skipped, and
  quick-ask English stays silent. A user message is spoken on send when it
  contains target script; English/romanized input gets the tutor reply
  restated in natural target language (echo) and spoken. On recognition
  browsers normal threads also have a mic and hands-free **Voice chat** mode
  (`Start voice chat`, scenario "Free conversation"): utterance accumulation
  across pauses and chained recognizer sessions, manual tap-mic finish & send
  (no silence auto-send), 60 s per-turn safety cap, overlap de-duplication,
  spoken user + tutor messages (replies always spoken in voice mode).
- **Translate button (tutor + my messages):** every user and assistant bubble
  in normal tutor threads (not Quick ask) has a **Translate** button; the first
  tap translates once through the engine chain via
  `POST /api/chat/messages/<id>/translate` and saves the English translation
  with the message (`translation`, `translation_engine`), shown inline with an
  engine badge; later taps toggle show/hide with no extra AI call, and saved
  translations appear instantly after reopening a thread. Failures show a
  friendly inline "Translation unavailable — try again." with retry.
- **Speech recognition and pronunciation:** tap-to-stop toggle, 10 s timeout,
  stop-on-result and retry-safe restarts (old recognizer aborted before new
  start, 250 ms settle; `RECOGNITION_START_DELAY_MS` /
  `__POLY_RECOGNITION_MAX_MS` test knobs). Scoring uses tolerant character-level
  `scoreSpeech` similarity over compact strings (diacritics, punctuation and
  spaces ignored; word splits/merges accepted).
- **Dark mode:** Settings → Appearance System/Light/Dark plus a header quick
  toggle; `poly-potion-theme` in `localStorage` (UI-only preference, not server
  settings), no-flash early init, full dark palette and `theme.js`.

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
# Test suite (384 tests; uses temp DBs)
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
PP_DB=/tmp/opencode/polypotion-ui.sqlite3 node scripts/screenshot.mjs
```

`scripts/screenshot.mjs` writes to `docs/screenshots/<viewport>/` for
`1440x900`, `1024x800` and `390x844`, using Playwright from
`~/IT/AGSwebsite/frontend/node_modules/playwright` and Chromium at
`~/.cache/ms-playwright/chromium-1148/chrome-linux/chrome` (override with
`PP_PLAYWRIGHT`, `PP_CHROME`, `PP_BASE_URL`, `PP_OUT`, `PP_VIEWPORTS`).
**Never point `PP_DB` at the production database** — the script mutates it for
fixtures and expects a fresh temp DB per run.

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
alongside the existing 5000/5001 entries; do not reset the other entries.
No Funnel/public exposure — tailnet only.

The server-dashboard (port 5001) lists Poly Potion via an appended entry in
`~/IT/server-dashboard/services.yaml` (`host: desktop`, `type: systemd`,
`unit: poly-potion.service`, `user_unit: true`, tailnet link, health
`http://127.0.0.1:5004/healthz`, port 5004, toggle enabled). The dashboard
reads `services.yaml` once at start, so after editing it run
`systemctl --user restart server-dashboard` and verify the card and
pre-existing entries.

Note: port `5004` is the fixed convention (one number per service, same local
and tailnet); do not change it without updating the unit, tailscale serve and
the dashboard card. Other services on 5000/5001/5002/5003 are unrelated.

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
    `~/.local/state/opencode/service.json` (written by the opencode service,
    mode 0600). Set it in the env file for a non-default authenticated URL.
  - `OPENCODE_MODEL` — optional `provider/model[#variant]` sent when creating
    opencode sessions; empty uses the tutor agent's pinned model. The agent is
    fixed to `poly-potion-tutor` (no env override).
  - `DEEPSEEK_API_KEY` — optional; when absent/empty the DeepSeek driver is
    skipped entirely (no network call). **Not configured for now** — the
    adapter is built and inert until the user adds a key.
  - `DEEPSEEK_MODEL` — default `deepseek-chat`.
  - `OLLAMA_URL` — default `http://127.0.0.1:11434`.
  - `OLLAMA_MODEL` — default `qwen3:8b`.
- Backend paths: `POLY_POTION_DB` (default `data/poly-potion.sqlite3`),
  `POLY_POTION_CONTENT` (default `content/`). `PORT` is read only by
  `app.py`'s built-in dev server.
- App settings live in SQLite and are edited via `/api/settings` (Settings
  screen): `ai_engine`, `daily_minutes`, schedule, active languages, TTS rate,
  and `tutor_autoplay` (boolean, default `true`; controls auto-speaking tutor
  replies and speakable user messages; only JSON booleans accepted on `PUT`).
  `tutor_autoplay` is persisted in `settings.tutor_autoplay` and included in
  `GET /api/export`.
- Neural TTS env overrides (`POLY_POTION_VOICES_DIR`, `POLY_POTION_PIPER_BIN`,
  `POLY_POTION_FFMPEG_BIN`, `POLY_POTION_TTS_CACHE`) are documented in
  `docs/TTS.md`.

## AI engines (Tutor chat)

Course content is hand-written and stored in the repo; AI is used only for
conversation practice and optional short writing feedback. In `auto` mode
(the default) the backend tries engines in this order:

1. **opencode** (primary) — direct HTTP driver against the shared local
   opencode service (`OPENCODE_URL`, default `http://127.0.0.1:49374`; Basic
   auth user `opencode`, password from `OPENCODE_PASSWORD` or, for the default
   URL without one, `~/.local/state/opencode/service.json`) with the dedicated
   project tutor agent `.opencode/agents/poly-potion-tutor.md` (frontmatter
   pins `model: opencode-go/deepseek-v4.1-flash` so the opencode default does
   not drift — `OPENCODE_MODEL` env still overrides). No CLI subprocess is
   spawned: session create → prompt → wait → poll for the new assistant reply,
   timeout 60 s. Normal chat threads keep one persistent session each
   (`chat_threads.opencode_session_id`; a session deleted server-side is
   recreated and the stored id updated); quick-ask keeps one shared session
   per language (scope `quick_ask:<lang>`), and translate / writing feedback
   each keep one shared session (scopes `translate`, `feedback`), stored in
   `tutor_utility_sessions` with titles such as `Poly Potion — quick ask
   (ru)`, `Poly Potion — translate`, `Poly Potion — feedback`.
2. **DeepSeek** — only when `DEEPSEEK_API_KEY` is set; skipped otherwise.
   Timeout 30 s.
3. **Ollama** — local `qwen3:8b` at `OLLAMA_URL`; timeout 60 s.

Settings can pin a preferred engine (`settings.ai_engine`: `auto`, `opencode`,
`deepseek`, `ollama`); choosing one tries it first and still falls back to the
others in default priority order. Unavailable engines are skipped using a
short probe cached for 10 s. If all engines fail, the app shows a friendly
error, keeps the user's message, and returns HTTP 503. DeepSeek only ever
participates when its key is configured.

Tutor threads persist with message counts, last-message previews and
auto-titles (`GET /api/chat/threads`, `GET /api/chat/threads/<id>`).
Learner questions are auto-captured in `tutor_memory` (manual notes via the
"Tutor remembers" panel) and injected into prompts across engines and modes;
`GET/POST/DELETE /api/chat/memory[/<id>]` manage it and `GET /api/export`
includes it. Quick ask (`POST /api/chat/quick-ask`) and writing feedback use
English explanation prompts; normal target-language threads use the reply-mode
restatement (echo) instruction so English/romanized input is restated
naturally in the target language before the reply. With `tutor_autoplay` on,
new tutor replies (chunked, skipping Romanization/Pinyin lines) and speakable
user messages auto-play via Piper TTS; quick-ask English stays silent.

- Live engine status: `curl -s http://127.0.0.1:5004/api/chat/engines`
- Live smoke test (uses a temp DB, never production):
  ```bash
  .venv/bin/python scripts/ai_smoke.py --engine opencode   # or ollama / auto
  .venv/bin/python scripts/ai_smoke.py --engine opencode --feedback
  ```

## Data and backup

- Database: `~/IT/poly-potion/data/poly-potion.sqlite3` (gitignored). Schema
  migrations run automatically and additively on app startup (earlier
  `items.literal`, `dialogue_lines.literal`, `tutor_memory`,
  `settings.tutor_autoplay`; now also Core tables `core_words`/
  `sentence_patterns`/`sentence_builders` with `core_words.pos`/`form_groups`/
  `examples`, plus `alphabet_letters`/`alphabet_meta`,
  `lesson_drill_stats` for per-lesson drill attempts/best/last scores, and
  `tutor_utility_sessions` for shared opencode session ids used by
  quick-ask/translate/feedback). Content is auto-seeded
  on startup when the on-disk `content_hash` differs from the DB (e.g. new
  `seed_version`, currently `2026-12-18.5`). The DB holds all state, including
  chat threads, `tutor_memory`, Core/alphabet progress/events and settings
  such as `tutor_autoplay`.
- Backup by file copy. Either stop the service briefly, or use SQLite's online
  backup while it runs:

  ```bash
  systemctl --user stop poly-potion.service
  install -d ~/backups/poly-potion
  cp data/poly-potion.sqlite3 ~/backups/poly-potion/poly-potion-18-12-2026.sqlite3
  systemctl --user start poly-potion.service

  # online alternative (no stop):
  install -d ~/backups/poly-potion
  sqlite3 data/poly-potion.sqlite3 \
    ".backup '$HOME/backups/poly-potion/poly-potion-18-12-2026.sqlite3'"
  ```

- Restore: stop the service, replace `data/poly-potion.sqlite3` with the
  backup (remove any stray `-wal`/`-shm` files next to it), start the service,
  then check `GET /healthz` and `GET /api/home`.
- JSON export of user state: `GET /api/export` (`export_version: 1`; includes
  `content_meta`, user progress/SRS/settings (including `tutor_autoplay`),
  chat and `tutor_memory`; the server-side opencode utility session ids in
  `tutor_utility_sessions` are intentionally not included). `POST /api/import`
  is not implemented yet; use the SQLite file backup to restore.

## Content workflow

Content is hand-written JSON under `content/<lang>/` (schema in
`content/SCHEMA.md`, authoring guide and current counts in
`docs/CONTENT.md`). Seed files are validated globally and upserted by ID;
seeding never touches user state (SRS, favourites, progress, sessions, chat).
Shipped seed is `2026-12-18.5` (`content/<lang>/*.json`, plus `core.json` for
all languages and `alphabet.json` for `ru`/`uk`): 52 lessons, 570 items (with
word-by-word `literal` glosses), 326 dialogue lines, 49 grammar points
(IT 13, FI 12, RU/UK/ZH 8), 211 exercises, 31 phrase packs (319 phrasebook
items) and 3 script modules; Core 100 has 500 core words, 44 sentence patterns
and 120 sentence builders; core forms have 673 form groups / 2,799 forms /
1,000 examples (87 verbs, ≥10 per language); Cyrillic alphabet data has RU 33
letters / 99 words / 40 cases and UK 33 / 99 / 34 (66 / 198 / 74).
`content/languages.json` sets all five `content_rules` flags to `true`
(`require_literals`, `require_grammar_all_languages`, `require_core`,
`require_core_forms`, `require_alphabet`).

1. Edit/add files under `content/<lang>/`; bump `seed_version` in
   `content/languages.json` when releasing changed content.
2. Validate: `.venv/bin/python scripts/validate_content.py` (exit 0, prints
   per-language counts; exit 1 with errors on stderr).
3. Run tests: `.venv/bin/python -m pytest -q`.
4. Apply to a DB: `scripts/reseed.py` (defaults to the production DB; pass
   `--db PATH` to target another), or restart the service to auto-reseed on
   hash/`seed_version` change. At runtime `POST /api/admin/reseed` forces a
   reload and returns the loader report (400 on validation errors) without
   touching user state.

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
- **Missing TTS voices:** server-side Piper is the primary voice source; check
  `curl -s http://127.0.0.1:5004/api/tts/status` (per-language availability,
  voices under `~/.local/share/poly-potion/voices/`). Missing Piper voices fall
  back to browser `speechSynthesis`; if the browser has no target-language
  voice either, the app shows a notice (e.g. `No Italian voice on this device —
  read the text instead.`) and speaking exercises still complete via
  self-rating. Install voices per `docs/TTS.md` (or enable the language's TTS
  voice in device/OS speech settings for browser fallback, e.g. Android Chrome
  system Text-to-speech) and reload; the Settings screen has a voice test.
- **Offline screen / can't reach server:** the root-scoped service worker
  (`/sw.js`, cache `poly-potion-shell-v13`) caches the app shell and its JS
  modules (incl. `theme.js`, `tts.js`, `tutorvoice.js`, `voicecapture.js`,
  `quickask.js`, `drill.js`, `screens/core.js`, `screens/alphabet.js`), and network/API
  failures show an offline overlay ("Can't reach Poly
  Potion — is the desktop on?") with a **Try again** button instead of a broken
  page. Check the device is connected to the tailnet (`tailscale status`), the
  desktop service is active, `tailscale serve status` still lists 5004, and
  try `curl -s https://<desktop>.<tailnet>.ts.net:5004/healthz` from the
  desktop. Tap Try again / reload once reachable; data syncs from the server.
- **Tutor engine down:** check `curl -s http://127.0.0.1:5004/api/chat/engines`
  (`opencode`/`ollama` should say `reachable`; `deepseek` says
  `not configured` when no key is set). If the opencode server (at
  `OPENCODE_URL`, or discovered via `service.json` for the default URL) is
  down, `auto` falls back to DeepSeek (if configured) then Ollama; verify with
  `scripts/ai_smoke.py --engine auto`. With the default URL, the driver
  discovers the service via `~/.local/state/opencode/service.json`; check the
  file exists and is readable by the service user (`OPENCODE_PASSWORD`
  overrides it). If all engines are down the chat shows a friendly error and
  the user's message is preserved. Check
  `journalctl --user -u poly-potion` for driver errors (never keys).
- **Dashboard card missing or unhealthy:** confirm
  `~/IT/server-dashboard/services.yaml` has the `poly-potion` entry and valid
  YAML, restart `server-dashboard` (`systemctl --user restart
  server-dashboard`), then check `curl -s http://127.0.0.1:5001/api/status`
  shows Poly Potion active with healthy `/healthz`.
- **Seed problems:** run `.venv/bin/python scripts/validate_content.py`; the
  running app logs `content seed skipped due to validation errors` if a bad
  edit prevents auto-seed. `POST /api/admin/reseed` returns the detailed
  errors.

## Repo / git

Public repo: <https://github.com/Robeco945/poly-potion> (branch `main`,
`origin` = `https://github.com/Robeco945/poly-potion.git`), developed at
`~/IT/poly-potion` for a local tailnet-only deployment. `.gitignore` excludes
the virtualenv, `data/`, caches, `.env`, the private product/decision notes
(kept outside this repository) and the full local screenshot runs under
`docs/screenshots/`; curated showcase copies live in `docs/showcase/`. Never
commit keys or the `~/.config/poly-potion/env` file.

## Neural TTS (Piper)

Spoken audio is rendered server-side with Piper (`piper-tts==1.9.2`, in
`requirements.txt`) and served by `GET /api/tts` as Ogg/Opus (transcoded with
`ffmpeg`; WAV fallback if ffmpeg is unavailable), cached under
`data/tts-cache/`. Voices live in `~/.local/share/poly-potion/voices/`
(`it_IT-paola-medium`, `fi_FI-harri-medium`, `ru_RU-irina-medium`,
`uk_UA-ukrainian_tts-medium`, `zh_CN-huayan-medium`), and
`GET /api/tts/status` reports availability per language. Pre-render content
audio with `scripts/tts_prewarm.py` (resumable, safe while the service is
live). Browser `speechSynthesis` remains a last-resort fallback. See
`docs/TTS.md` for voice model URLs, environment variables, cache cleanup,
prewarm usage and troubleshooting, and `docs/API.md` for the endpoint contract.

## License

MIT — see [`LICENSE`](LICENSE). Copyright (c) 2026 Roberto Caretto.
