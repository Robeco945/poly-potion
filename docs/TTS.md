# Neural TTS (Piper)

- Last updated: 18/12/2026
- Scope: Task 9b / AC23 — server-side neural text-to-speech for Poly Potion

Poly Potion renders spoken audio on the server with
[Piper](https://github.com/OHF-Voice/piper1-gpl) (`piper-tts 1.9.2`). It replaces
the robotic espeak/browser output as the primary voice source for all five
languages; browser `speechSynthesis` remains a last-resort client fallback.
Synthesis is lazy and cached on disk, so the first request for a phrase takes
about 0.4 s and repeats are instant.

## Voices

Five medium-quality voices cover the app languages. Each voice needs both the
`.onnx` model and its `.onnx.json` config file in `VOICES_DIR`.

| Language | Voice model | Upstream files (under `rhasspy/piper-voices`) |
|---|---|---|
| Italian (`it`) | `it_IT-paola-medium` | `it/it_IT/paola/medium/it_IT-paola-medium.onnx` + `.onnx.json` |
| Finnish (`fi`) | `fi_FI-harri-medium` | `fi/fi_FI/harri/medium/fi_FI-harri-medium.onnx` + `.onnx.json` |
| Russian (`ru`) | `ru_RU-irina-medium` | `ru/ru_RU/irina/medium/ru_RU-irina-medium.onnx` + `.onnx.json` |
| Ukrainian (`uk`) | `uk_UA-ukrainian_tts-medium` | `uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium.onnx` + `.onnx.json` |
| Chinese (`zh`, Mandarin) | `zh_CN-huayan-medium` | `zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx` + `.onnx.json` |

Base URL: `https://huggingface.co/rhasspy/piper-voices/resolve/main/`.

Default install directory: `~/.local/share/poly-potion/voices/`. Example
(fetch both files for every voice row above):

```bash
mkdir -p ~/.local/share/poly-potion/voices
base=https://huggingface.co/rhasspy/piper-voices/resolve/main
for path in \
  it/it_IT/paola/medium/it_IT-paola-medium \
  fi/fi_FI/harri/medium/fi_FI-harri-medium \
  ru/ru_RU/irina/medium/ru_RU-irina-medium \
  uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium \
  zh/zh_CN/huayan/medium/zh_CN-huayan-medium; do
  name=$(basename "$path")
  curl -fL -o "$HOME/.local/share/poly-potion/voices/$name.onnx" "$base/$path.onnx"
  curl -fL -o "$HOME/.local/share/poly-potion/voices/$name.onnx.json" "$base/$path.onnx.json"
done
```

The voice mapping lives in `LANGUAGE_VOICES` in `backend/tts.py`. Voice names
in API responses are model names only; filesystem paths are never returned.

## Runtime dependencies

- `piper-tts==1.9.2` in the app virtualenv (listed in `requirements.txt`). The
  CLI is expected at `.venv/bin/piper` (next to the Python interpreter); if not
  there, `piper` on `PATH` is used. Pi is run directly as an argv list with text
  written to stdin as UTF-8 — no shell is involved.
- `ffmpeg` with the `libopus` encoder (Arch: `ffmpeg` package; check with
  `ffmpeg -hide_banner -encoders 2>/dev/null | grep -i opus`). Piper emits
  22050 Hz mono 16-bit WAV; `ffmpeg` transcodes it to Ogg/Opus (`libopus`,
  40 kbps, `-application audio`) to keep payloads small. If `ffmpeg` is missing
  or fails, the WAV is cached and served instead with `audio/wav`; synthesis
  still works.

## Configuration

All settings are environment variables read at call time:

| Variable | Default | Purpose |
|---|---|---|
| `POLY_POTION_VOICES_DIR` | `~/.local/share/poly-potion/voices` | Directory containing `<voice>.onnx` and `<voice>.onnx.json` |
| `POLY_POTION_PIPER_BIN` | `<python dir>/piper`, else `piper` on `PATH` | Piper executable (absolute path, name on `PATH`, or repo-relative path) |
| `POLY_POTION_FFMPEG_BIN` | `ffmpeg` on `PATH`, else `/usr/bin/ffmpeg` | ffmpeg executable for Opus transcoding |
| `POLY_POTION_TTS_CACHE` | `data/tts-cache` under the repo root | Cache root; a relative value is resolved against the repo root |

Fixed limits: text length 1–400 characters after trimming; synthesis timeout
30 s; normal `--length-scale 1.0`; slow (`slow=1`) `--length-scale 1.25`.

## Synthesis and cache

1. `GET /api/tts` validates `lang`, `text` (trimmed, 1–400 chars) and `slow`.
2. Cache key = SHA-256 hex of `"<lang>|<0|1>|<text>"` (UTF-8). The cache file is
   `data/tts-cache/<lang>/<key>.ogg` (Opus) or `<key>.wav` (fallback). Only the
   fixed language directory plus a hex digest ever appear in a cache path —
   user text never becomes a path component.
3. Cache hit: the existing non-empty file is returned immediately with no
   Piper or ffmpeg call. Both `.ogg` and `.wav` are checked, so a WAV produced
   while ffmpeg was unavailable stays valid.
4. Cache miss: a per-key in-process lock serialises duplicate requests for the
   same key; a hidden temp directory (`.tmp-*`) is created inside the target
   language directory; Piper runs with `-m <model> -f <wav> --length-scale <n>`
   and the text on stdin; ffmpeg writes the Ogg/Opus file in the same temp
   directory; the final file is published with `os.replace` (atomic on the same
   filesystem) and the temp directory is always removed, including on failure.
   Failures (nonzero exit, timeout ≥30 s, missing binary/model, empty output)
   raise `TtsUnavailable`; no partial/poisoned cache file is left behind.
5. Responses set `Cache-Control: private, max-age=3600` and a correct
   `Content-Length`; `HEAD` returns the same headers without a body. Browsers
   cache repeat playback client-side in addition to the server disk cache.

### Cache cleanup

`data/tts-cache/` is disposable. Delete it at any time (stopped or live) to
reclaim space or force fresh voices:

```bash
rm -rf ~/IT/poly-potion/data/tts-cache
# stale temp dirs from killed processes, if any:
find ~/IT/poly-potion/data/tts-cache -maxdepth 2 -name '.tmp-*' -type d -exec rm -rf {} +
```

Requests simply re-synthesize on the next miss; in-flight requests use their
own temp directory and atomic rename, so cleanup does not corrupt completed
entries. `data/` is gitignored.

### Concurrency and multi-process safety

Per-key locks are in-process; atomic temp-file + `os.replace` publication keeps
the cache consistent across gunicorn workers. At worst two workers synthesize
the same key concurrently and both atomically publish equivalent files.

## Prewarming content audio

`scripts/tts_prewarm.py` renders all seeded content texts (item `audio_text`,
dialogue line `audio_text`, and speak exercise payload `audio_text`/`target`)
into the cache per language. It validates/loads the content seeds into `--db`
like `scripts/reseed.py`, deduplicates texts per language, skips already cached
keys, and uses the same atomic cache writes as the live server, so it is
resumable and safe to run while the service is live.

```bash
# Dry run: counts only
.venv/bin/python scripts/tts_prewarm.py --dry-run

# Smoke test against a temp DB: synthesize up to 3 Italian texts
.venv/bin/python scripts/tts_prewarm.py --content content \
  --db /tmp/opencode/tts-prewarm.sqlite3 --lang it --limit 3

# Full prewarm for all languages (uses the configured DB, default data/poly-potion.sqlite3)
.venv/bin/python scripts/tts_prewarm.py

# Selected languages / slow variants too
.venv/bin/python scripts/tts_prewarm.py --lang it --lang fi --slow
```

Arguments: `--content DIR` (default `content/`), `--db PATH` (default
`POLY_POTION_DB` or `data/poly-potion.sqlite3`), `--lang` (repeatable, choices
`it fi ru uk zh`, default all), `--slow` (pre-render slow variants), `--dry-run`
(no synthesis), `--limit N` (maximum new syntheses per language; cached entries
are skipped first). It prints per-language counts and a JSON summary with
`elapsed_s`, and exits 1 if any text failed or an engine was unavailable.

## API summary

Full request/response contract is in `docs/API.md` under **Neural TTS (Piper)**:

- `GET /api/tts?lang=it&text=...&slow=0|1` → audio bytes (`audio/ogg` Opus,
  or `audio/wav` fallback), `Cache-Control: private, max-age=3600`; 400
  `invalid_lang` / `invalid_text` / `invalid_slow`; 503 `tts_unavailable`.
- `GET /api/tts/status` → 200 JSON with `available`, `piper`, `ffmpeg`, and
  per-language `engines.<lang>.{available, voice, slow_available}`; always 200
  even when TTS is unavailable.

## Troubleshooting `503 tts_unavailable`

The API returns a generic friendly message; the concrete reason is logged
server-side only (`journalctl --user -u poly-potion -n 100 --no-pager`), never
paths or secrets in the response.

1. Check status:
   `curl -s http://127.0.0.1:5004/api/tts/status | python3 -m json.tool`
   - `piper: false` → `POLY_POTION_PIPER_BIN` wrong or `.venv/bin/piper`
     missing. Verify `ls -l .venv/bin/piper` and
     `.venv/bin/pip show piper-tts` (should be 1.9.2); reinstall with
     `.venv/bin/pip install -r requirements.txt` if needed.
   - `engines.<lang>.available: false` → missing or unreadable
     `VOICES_DIR/<voice>.onnx` or `.onnx.json`; check
     `POLY_POTION_VOICES_DIR` (default `~/.local/share/poly-potion/voices/`)
     against the voice table above.
   - `ffmpeg: false` → only Opus transcoding is disabled; audio still works as
     WAV (`audio/wav`). Install ffmpeg with libopus to restore smaller Ogg/Opus.
2. Check the service user's environment: a systemd user unit does not inherit
   shell exports. Put overrides in the unit's `Environment=` lines (or the
   user manager environment), then `systemctl --user daemon-reload` and restart.
3. Check cache permissions: the service must be able to create
   `data/tts-cache/<lang>/`; fix ownership or point `POLY_POTION_TTS_CACHE` at
   a writable directory.
4. Check the logs for the reason: `piper exited N` (bad model/config or OOM),
   `piper timed out` (raise `SYNTH_TIMEOUT` or check CPU load), or
   `cache dir not writable`.
5. Delete `data/tts-cache/<lang>/` and retry if a voice was updated; prewarm
   again with `scripts/tts_prewarm.py` if desired.

## Tests

```bash
.venv/bin/python -m pytest -q tests/test_tts.py   # unit + route + prewarm tests, no real piper/ffmpeg
.venv/bin/python -m pytest -q                     # full backend suite
```
