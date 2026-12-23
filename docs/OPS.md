# Poly Potion — operations runbook

- Last updated: 23/12/2026
- Host: desktop `<desktop>` (user `<user>`), systemd **user** unit
- Port: **5004**, local = tailnet (`http://127.0.0.1:5004` and
  `https://<desktop>.<tailnet>.ts.net:5004/`)
- DB: `~/IT/poly-potion/data/poly-potion.sqlite3` (gitignored)
- Logs: `journalctl --user -u poly-potion`

See `README.md` for full setup, configuration, AI engines, content workflow
and troubleshooting. This file is the short operator checklist.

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
(6 services before Poly Potion was added) are unchanged.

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
curl -s 'http://127.0.0.1:5004/api/core?lang=it'
curl -s 'http://127.0.0.1:5004/api/alphabet?lang=ru'
curl -sI http://127.0.0.1:5004/sw.js
curl -s http://127.0.0.1:5004/manifest.webmanifest | head -c 200; echo
tailscale serve status
```

Expected: active unit, loopback-only listener, `/healthz` JSON with
`"status": "ok"` and `"seed_version": "2026-12-18.5"`, HTTP 200 on `/` both
locally and over Tailscale, valid HTTPS certificate, PWA assets reachable;
`/api/chat/memory` returns `items`/`count`, `/api/settings` includes boolean
`tutor_autoplay`, `/api/tts/status` returns 200 availability JSON (never fails
when TTS is unavailable), `/api/core?lang=it` returns the Italian Core 100
(`total: 100`), and `/api/alphabet?lang=ru` returns `available: true` with 33
letters.

## Database, seed and backup

- Auto-init/migrate (`schema.init_db`) and auto-seed run at startup: additive
  migrations apply automatically on service restart (earlier
  `items.literal`, `dialogue_lines.literal`, `tutor_memory`,
  `settings.tutor_autoplay`; now also `core_words` with
  `pos`/`form_groups`/`examples`, `sentence_patterns`, `sentence_builders`,
  `alphabet_letters`, `alphabet_meta`, `tutor_utility_sessions`), and content
  auto-reseeds when its hash/`seed_version` changes (current `2026-12-18.5`).
- Manual reseed (idempotent, preserves user state): `.venv/bin/python
  scripts/reseed.py` or `POST /api/admin/reseed`.
- Validate content: `.venv/bin/python scripts/validate_content.py`.
- Backup by copy (stop the unit) or online:

  ```bash
  install -d ~/backups/poly-potion
  sqlite3 data/poly-potion.sqlite3 \
    ".backup '$HOME/backups/poly-potion/poly-potion-18-12-2026.sqlite3'"
  ```

- Restore: stop unit, replace `data/poly-potion.sqlite3` (remove stray
  `-wal`/`-shm`), start unit, check `/healthz` + `/api/home`. Backup/restore
  procedure is unchanged: the SQLite file already includes chat, tutor memory
  and settings (e.g. `tutor_autoplay`).
- Export user state as JSON: `GET /api/export` (includes `tutor_memory` and
  `settings.tutor_autoplay`; import not implemented; server-side opencode
  utility session ids in `tutor_utility_sessions` are excluded).

## Secrets and config

- Optional `~/.config/poly-potion/env` (`KEY=VALUE`, `chmod 600`, user-managed,
  never committed or placed in the unit/yaml/logs). Keys: `OPENCODE_URL`,
  `OPENCODE_PASSWORD` (optional; for the default URL the opencode driver
  discovers url/password from `~/.local/state/opencode/service.json`, written
  by the shared opencode service; the password is never logged), `OPENCODE_MODEL`,
  `DEEPSEEK_API_KEY` (optional, skipped for now), `DEEPSEEK_MODEL`, `OLLAMA_URL`,
  `OLLAMA_MODEL`.
- `POLY_POTION_DB`, `POLY_POTION_CONTENT`, `POLY_POTION_ENV_FILE` override
  defaults path/DB/content/env-file.
- Neural TTS path/bin/cache overrides (`POLY_POTION_VOICES_DIR`,
  `POLY_POTION_PIPER_BIN`, `POLY_POTION_FFMPEG_BIN`, `POLY_POTION_TTS_CACHE`)
  are documented in `docs/TTS.md`.

## Repo

Public git repo at <https://github.com/Robeco945/poly-potion> (branch `main`,
`origin` = `https://github.com/Robeco945/poly-potion.git`), developed at
`~/IT/poly-potion`. `.gitignore` covers the virtualenv, `data/`, caches,
`.env`, the private product/decision notes (kept outside this repository) and
the full `docs/screenshots/` runs; curated showcase images live in
`docs/showcase/`. After each reviewed task: one commit + push to `origin main`.
