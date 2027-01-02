# Poly Potion — operations runbook

- Last updated: 28/12/2026
- Host: desktop `<desktop>` (user `<user>`), systemd **user** unit
- Port: **5004**, local = tailnet (`http://127.0.0.1:5004` and
  `https://<desktop>.<tailnet>.ts.net:5004/`)
- DB: `~/IT/poly-potion/data/poly-potion.sqlite3` (gitignored)
- Logs: `journalctl --user -u poly-potion`
- Content seed: `2026-12-18.5` (unchanged; `content/` byte-identical to the
  pre-release baseline)

See `README.md` for setup, architecture and feature overview. This file is the
short operator checklist.

## Unit

`~/.config/systemd/user/poly-potion.service`:

- `WorkingDirectory=/home/<user>/IT/poly-potion`
- `ExecStart=/home/<user>/IT/poly-potion/.venv/bin/gunicorn --workers 1
  --threads 4 --bind 127.0.0.1:5004 --timeout 180 --graceful-timeout 30
  'app:create_app()'`
- `Environment=PYTHONUNBUFFERED=1`
- `Restart=always`, `RestartSec=5`, `TimeoutStopSec=35`
- `WantedBy=default.target`

The 180 s timeout exceeds the 60 s per-engine AI timeout, covering an
opencode → Ollama fallback chain under `--threads 4`.

```bash
systemctl --user daemon-reload
systemctl --user enable --now poly-potion.service
systemctl --user status poly-potion.service --no-pager
systemctl --user restart poly-potion.service
journalctl --user -u poly-potion -n 100 --no-pager
```

## Tailscale serve

```bash
tailscale serve --bg --https=5004 http://127.0.0.1:5004
tailscale serve status
```

Expected entry: `https://<desktop>.<tailnet>.ts.net:5004` →
`proxy http://127.0.0.1:5004`, alongside existing 5000 and 5001 mappings.
Never reset serve config to change one entry; existing ports 5000/5001 are
untouched.

## Server dashboard card

Appended entry in `~/IT/server-dashboard/services.yaml`:

- `id: poly-potion`, `name: Poly Potion`, `host: desktop`, `type: systemd`,
  `unit: poly-potion.service`, `user_unit: true`, `local_url: ""`,
  `tailnet_url: https://<desktop>.<tailnet>.ts.net:5004/`,
  `health: http://127.0.0.1:5004/healthz`, `port: 5004`, `toggle: true`.

The dashboard loads `services.yaml` once at process start; after editing it:

```bash
systemctl --user restart server-dashboard
curl -s http://127.0.0.1:5001/healthz
curl -s http://127.0.0.1:5001/api/status
```

Check Poly Potion is listed as active/healthy and all pre-existing entries
are unchanged.

## Health verification

```bash
systemctl --user status poly-potion.service --no-pager
ss -tlnp | grep 5004                       # 127.0.0.1:5004 only
curl -s http://127.0.0.1:5004/healthz
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5004/
curl -s https://<desktop>.<tailnet>.ts.net:5004/healthz
curl -s -o /dev/null -w '%{http_code}\n' https://<desktop>.<tailnet>.ts.net:5004/
curl -s http://127.0.0.1:5004/api/chat/engines
curl -s http://127.0.0.1:5004/api/chat/memory
curl -s http://127.0.0.1:5004/api/settings      # includes tutor_autoplay
curl -s http://127.0.0.1:5004/api/tts/status
curl -s http://127.0.0.1:5004/api/languages/overview
curl -s http://127.0.0.1:5004/api/languages/ru/progress
curl -s 'http://127.0.0.1:5004/api/core?lang=it'
curl -s 'http://127.0.0.1:5004/api/alphabet?lang=ru'
curl -s http://127.0.0.1:5004/sw.js | grep -o "poly-potion-shell-v[0-9]*" | head -1
curl -sI http://127.0.0.1:5004/sw.js
curl -s http://127.0.0.1:5004/manifest.webmanifest | head -c 200; echo
tailscale serve status
```

Expected: active unit, loopback-only listener, `/healthz` JSON with
`"status": "ok"` and `"seed_version": "2026-12-18.5"`, HTTP 200 on `/` both
locally and over Tailscale, valid HTTPS certificate, PWA assets reachable;
`/api/chat/memory` returns `items`/`count`, `/api/settings` includes boolean
`tutor_autoplay`, `/api/tts/status` returns 200 availability JSON,
`/api/languages/overview` returns `global` + 5 `languages` and
`/api/languages/ru/progress` returns `language` + `recent_sessions`,
`/api/core?lang=it` returns the Italian Core 100 (`total: 100`),
`/api/alphabet?lang=ru` returns `available: true` with 33 letters, and `/sw.js`
reports cache **`poly-potion-shell-v22`**.

## Deploy / milestone hygiene

Live restarts happen only at reviewed milestones where backend and UI routes
match. Docs-only / showcase-only changes (no `.py`, `static/` or `backend/`
diff) need **no restart** — verify `/healthz` and `/` still return 200.

Before any restart:

```bash
cd ~/IT/poly-potion
# 1. Confirm no unintended backend changes for docs-only updates
git diff --name-only <last_deploy_commit>..HEAD -- '*.py' static/ backend/

# 2. Backup DB online and verify integrity
install -d ~/backups/poly-potion
BACKUP="$HOME/backups/poly-potion/poly-potion-pre-$(date +%Y%m%d-%H%M).sqlite3"
sqlite3 data/poly-potion.sqlite3 ".backup '$BACKUP'"
.venv/bin/python -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('PRAGMA integrity_check').fetchone()[0])" "$BACKUP"
# must print: ok

# 3. Record row counts read-only before the smoke
.venv/bin/python - <<'PY'
import sqlite3
conn = sqlite3.connect('file:data/poly-potion.sqlite3?mode=ro', uri=True)
for t in ('sessions','events','srs_cards','srs_reviews','lesson_progress','question_history','word_mastery'):
    print(t, conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0])
PY
```

Restart and verify:

```bash
systemctl --user restart poly-potion.service
systemctl --user is-active poly-potion.service     # active
curl -s http://127.0.0.1:5004/healthz              # "status":"ok"
```

**Read-only smoke only — ZERO POSTs on live.** All quiz/drill/production/Test
my words GETs must carry an explicit `?seed=` (seeded GETs write no
`question_history`/`word_mastery` rows); never call unseeded quiz GETs on live:

```bash
curl -s "http://127.0.0.1:5004/api/core/quiz?lang=ru&count=5&mode=mixed&seed=1"
# pick an unlocked lesson id from the read-only DB, verify GET /api/lessons/<id> 200, then:
curl -s "http://127.0.0.1:5004/api/lessons/<unlocked_id>/drill?count=5&mode=mixed&seed=1"
curl -s "http://127.0.0.1:5004/api/lessons/<unlocked_id>/production?count=5&seed=1"
curl -s "http://127.0.0.1:5004/api/languages/overview"
curl -s "http://127.0.0.1:5004/api/languages/ru/progress"
curl -s "http://127.0.0.1:5004/api/languages/ru/words?include_started=0&include_phrases=0"
curl -s "http://127.0.0.1:5004/api/languages/ru/words/quiz?count=5&seed=1&style=mixed&direction=both"
# 409 vocab_pool_empty is fine for a language with an empty learned pool; skip without POSTing
curl -s "http://127.0.0.1:5004/api/alphabet/quiz?lang=ru&count=5&seed=1"
# Fetch index.html, extract every <script type="module" src> and <link rel="stylesheet" href>,
# curl -o /dev/null -w "%{http_code}" each -> all 200.
journalctl --user -u poly-potion -n 50 --no-pager   # no tracebacks/errors
```

Re-run the read-only row-count query after the smoke; all counts for
`sessions`, `events`, `srs_cards`, `srs_reviews`, `lesson_progress`,
`question_history`, `word_mastery` must be identical (proves zero writes).

Content auto-seed: on startup `create_app(seed=True)` compares the on-disk
`content_hash` with `content_meta.content_hash`; a mismatch validates and
loads `content/` idempotently. The shipped `content/` is unchanged and
`seed_version` stays `2026-12-18.5`, so a normal restart does not reseed and
never rewrites user state.

## Database, additive migrations and seed

- `schema.init_db()` runs automatically at startup on fresh and existing DBs;
  all migrations are additive and idempotent.
- This release adds:
  - `question_history` (non-word recency; never exported);
  - `word_mastery` + `idx_word_mastery_lang` (per-word recall mastery; exported
    under `progress.word_mastery`);
  - nullable `best_pct`/`last_total` on `lesson_drill_stats` and
    `lesson_production_stats` via `PRAGMA table_info`-guarded `ALTER TABLE`,
    with an idempotent backfill from `lesson_drill_completed`/
    `lesson_production_completed` event payloads (`total >= 1`);
  - `vocab_test_completed` events included in streak/minutes aggregations.
- Existing user tables (`srs_cards`, `srs_reviews`, `lesson_progress`,
  `sessions`, `session_items`, `chat_threads`, `chat_messages`, `tutor_memory`)
  are never rewritten by migrations.
- Manual reseed (idempotent, preserves user state): `.venv/bin/python
  scripts/reseed.py` or `POST /api/admin/reseed`.
- Validate content: `.venv/bin/python scripts/validate_content.py` (expect
  exit 0, `"ok": true`, seed `2026-12-18.5`, 52 lessons / 570 items / 500 core
  words / 673 form groups / 2799 forms / 1000 examples / 66 alphabet letters).
- Backup by copy (stop the unit) or online SQLite `.backup` (above). Restore:
  stop unit, replace `data/poly-potion.sqlite3` (remove stray `-wal`/`-shm`),
  start unit, check `/healthz` + `/api/home`, then verify `PRAGMA
  integrity_check` = `ok`.
- Export user state as JSON: `GET /api/export` (`export_version: 1`; includes
  `settings`, `srs`, `progress.lesson_progress`/`lesson_drill_stats`/
  `lesson_production_stats`/`word_mastery`/`sessions`/`events`, phrasebook
  favourites, chat, `tutor_memory`; excludes `question_history` and
  `tutor_utility_sessions`). Import is not implemented; restore from SQLite
  backup.

## Scripts

- `scripts/validate_content.py` — validate `content/` and print per-language
  counts (exit 0/1).
- `scripts/reseed.py` — validate and upsert content into a DB (`--db`,
  `--content`, `--validate-only`).
- `scripts/tts_prewarm.py` — pre-render TTS cache entries (safe while live;
  see `docs/TTS.md`).
- `scripts/ai_smoke.py` — isolated temp-DB smoke for tutor/quick-ask/feedback.
- `scripts/memory_smoke.py` — isolated temp-DB smoke for tutor memory/echo.
- `scripts/screenshot.mjs` — Playwright screenshot driver (temp server on
  `127.0.0.1:5099`, fresh temp DB; see `docs/UI_SPEC.md`).
- Never run tests, Playwright or `scripts/screenshot.mjs` against the live DB
  or live port 5004. UI verification uses a temp DB under `/tmp/opencode/` on
  port 5099; stop the temp server afterwards.

## Secrets and config

- Optional `~/.config/poly-potion/env` (`KEY=VALUE`, `chmod 600`, user-managed,
  never committed or placed in the unit/yaml/logs). Keys:
  - AI: `OPENCODE_URL`, `OPENCODE_PASSWORD` (optional; for the default URL the
    driver discovers url/password from `~/.local/state/opencode/service.json`;
    never logged), `OPENCODE_MODEL`, `DEEPSEEK_API_KEY` (optional, skipped for
    now), `DEEPSEEK_MODEL`, `OLLAMA_URL`, `OLLAMA_MODEL`.
  - App paths: `POLY_POTION_DB`, `POLY_POTION_CONTENT`, `POLY_POTION_ENV_FILE`
    (override defaults).
  - Neural TTS: `POLY_POTION_VOICES_DIR`, `POLY_POTION_PIPER_BIN`,
    `POLY_POTION_FFMPEG_BIN`, `POLY_POTION_TTS_CACHE` (see `docs/TTS.md`).
- Process environment variables override env-file values. Values are never
  logged or returned by any endpoint.

## Troubleshooting

- **Stale browser shell after deploy:** `static/sw.js` cache version is
  `poly-potion-shell-v22`; activation deletes older caches. Hard-reload once if
  needed.
- **Service not starting:** check `journalctl --user -u poly-potion -n 100
  --no-pager`; run `.venv/bin/python scripts/validate_content.py`; confirm
  `data/` writable and no stray `-wal`/`-shm` after a restore.
- **Seed skipped:** the app logs `content seed skipped due to validation
  errors`; run `validate_content.py`, fix content, then restart or call
  `POST /api/admin/reseed`.
- **TTS:** `curl -s http://127.0.0.1:5004/api/tts/status`; see `docs/TTS.md`.
- **Tutor:** `curl -s http://127.0.0.1:5004/api/chat/engines`; run
  `.venv/bin/python scripts/ai_smoke.py --engine auto`; DeepSeek stays
  `not configured` until a key is added.
- **Live row counts changed unexpectedly:** only seeded GETs (`?seed=`) are
  side-effect free; unseeded quiz GETs update `question_history`/
  `word_mastery.last_served_at` by design.

## Repo

Public git repo at <https://github.com/Robeco945/poly-potion> (branch `main`,
`origin` = `https://github.com/Robeco945/poly-potion.git`), developed at
`~/IT/poly-potion`. `.gitignore` covers the virtualenv, `data/`, caches,
`.env`, `.opencode/intents/`, and the full local `docs/screenshots/` runs;
curated showcase images live in `docs/showcase/` (fixture/temp-DB data only).
Never commit DB files, user chat data, secrets, or `docs/screenshots/`. After
each reviewed task: one conventional commit + push to `origin main`; live
deploy only at milestones (docs/showcase-only pushes need no restart).
