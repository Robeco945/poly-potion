# Poly Potion API

- Last updated: 02/01/2027 (language spaces, strict per-language sessions/reviews,
  Test my words mastery, quiz count/variety, recall modes, sentence word-gap tracking)
- Base URL: `http://127.0.0.1:5004` (tailnet: `https://<desktop>.<tailnet>.ts.net:5004`)
- Format: JSON (`Content-Type: application/json; charset=utf-8`) unless noted.
- Auth: none (single user, tailnet only).
- Calendar dates in payloads use ISO `YYYY-MM-DD` evaluated in **Europe/Helsinki**.
  Timestamps are UTC ISO-8601 strings (e.g. `2026-12-18T10:00:00+00:00`).
- Errors: `{"error": "<code>", "message": "<human readable>"}` with the matching
  HTTP status. Validation errors on `PUT /api/settings` return
  `{"error": "validation_error", "messages": [...]}`; content validation errors
  return `{"error": "content_validation_failed", "errors": [...]}`.
- Static serving: `GET /` and any non-`/api`, non-`/healthz` GET path serve
  `static/index.html` (SPA catch-all); matching files in `static/` are served
  directly. Unknown `/api/*` paths return JSON 404.
- New in the 28/12/2026 release: `POST /api/sessions/review`,
  `GET /api/languages/overview`, `GET /api/languages/<code>/progress`,
  `/api/languages/<code>/words*`, optional `lang` on `POST /api/sessions/daily`,
  `count` on all four quiz/drill/production endpoints, `mode`/`direction`
  recall modes, `results` mastery recording, `word_mastery` export, and
  additive `question_history`/`word_mastery`/`best_pct`/`last_total` schema.

## Endpoint index

- Configuration, health and settings: `Configuration (backend)`, `Health`, `Settings`.
- Core study data: `Home`, `Spaced repetition (SRS)`, `Daily and review sessions`,
  `Lessons`, `Exercise grading`, `Phrasebook`, `Progress`, `Data export`, `Admin`.
- Tutor and speech: `AI tutor chat`, `Quick ask`, `Message translation`,
  `Neural TTS (Piper)`, `Tutor memory, continuity & tutor_autoplay`.
- Content and feature APIs: `Literal glosses & grammar`, `Core 100 + Mix & Match quiz`,
  `Per-word mastery & Test my words`, `Cyrillic alphabet drills`,
  `Per-lesson dynamic drills`, `Per-lesson production drill (build from scratch)`,
  `Shared results validation`, `Language spaces API`.
- Historical notes: `Task notes`.

## Configuration (backend)

- `POLY_POTION_DB` — SQLite path (default `data/poly-potion.sqlite3`).
- `POLY_POTION_CONTENT` — content directory (default `content/`).
- `create_app(db_path=None, content_dir=None, seed=True)` in `app.py`.
  Calls `schema.init_db()` (idempotent migrations) and auto-loads content when
  the on-disk `content_hash` differs from the DB (`seed=True`). Content is
  validated/loaded by the `backend/content/` package (`__init__.py`
  re-exports the public interface; `loader.py`, `validator.py`, `seed.py`).
- Per-language capabilities/prompt personas live in the `backend/languages/`
  package (`base.py`, `registry.py`, `__init__.py`, `it.py`, `fi.py`, `ru.py`,
  `uk.py`, `zh.py`): `get_profile(code)` / `all_profiles()` expose `code`,
  `name`, `native_name`, `level_hint`, `level_instructions`, `romanization`,
  `has_writing`, `romanization_required`, `accepts_latin_translit`,
  `accepts_pinyin`, `has_alphabet`, `typed_recall_allowed` and `prompt_dict()`.
- Shared feature modules: `backend/mastery.py` (`word_mastery` tiers,
  weak-first ordering, serve/results persistence, results validation — no
  feature imports), `backend/vocab.py` (Test my words), `backend/sentence_words.py`
  (sentence token diff + `sentence_word_stats` slipping-word tracker/gap
  ordering), `backend/english_meaning.py` (shared tolerant English-meaning
  grader), `backend/languages_api.py` (`/api/languages` blueprint),
  `backend/quiz_history.py` (`question_history`).
- Gunicorn target: `gunicorn -b 127.0.0.1:5004 'app:create_app()'`.
- CLI:
  - `.venv/bin/python scripts/validate_content.py [--content DIR]` → exit 0 and
    per-language counts, exit 1 with errors on stderr.
  - `.venv/bin/python scripts/reseed.py [--content DIR] [--db PATH] [--validate-only]`
    → validates and loads content idempotently.

### Additive schema additions (28/12/2026)

Created/migrated idempotently by `schema.init_db()` on fresh and existing DBs
(never modifying user rows during migration):

- `question_history(scope TEXT NOT NULL, ref_id TEXT NOT NULL,
  last_served_at TEXT NOT NULL, seen_count INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (scope, ref_id))` — non-word recency scopes
  `core_builder:<lang>`, `lesson_drill:<lesson_id>`,
  `production:<lesson_id>`, `alphabet:<lang>`. Never exported.
- `word_mastery(item_kind TEXT NOT NULL, ref_id TEXT NOT NULL, language TEXT
  NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, correct_count INTEGER NOT NULL
  DEFAULT 0, wrong_count INTEGER NOT NULL DEFAULT 0, streak_correct INTEGER NOT
  NULL DEFAULT 0, last_correct INTEGER, last_tested_at TEXT, last_served_at
  TEXT, known_override INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
  PRIMARY KEY (item_kind, ref_id))` + index
  `idx_word_mastery_lang (language)`. `item_kind` is `item` or `core_word`.
- `sentence_word_stats(language TEXT NOT NULL, word_key TEXT NOT NULL,
  display TEXT NOT NULL, correct_count/missed_count/substituted_count INTEGER
  NOT NULL DEFAULT 0, last_outcome TEXT, last_got TEXT, last_target TEXT,
  last_translation TEXT, last_lesson_id TEXT, last_seen_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, PRIMARY KEY (language, word_key))` + index
  `idx_sentence_word_stats_lang (language)` — per-word evidence from full
  sentence checks; exported under `progress.sentence_word_stats`.
- Nullable `best_pct INTEGER` and `last_total INTEGER` columns on
  `lesson_drill_stats` and `lesson_production_stats` via `PRAGMA table_info`
  guarded `ALTER TABLE`; an idempotent backfill fills NULL rows from matching
  completion `events` payloads (`total >= 1`) — `last_total` from the latest
  event (`id DESC`), `best_pct` = max rounded percent across events; legacy
  `best`/`last_score` columns remain and are still written.
- `vocab_test_completed` events are counted alongside `session_completed`,
  `core_quiz_completed`, `alphabet_quiz_completed`, `lesson_drill_completed`
  and `lesson_production_completed` in streak dates, daily minutes and
  per-language minute aggregations.

---

## Health

### `GET /healthz`

```json
{"status": "ok", "app": "poly-potion", "version": "0.1.0",
 "seed_version": "2026-12-18.5", "date": "2026-12-18"}
```

---

## Settings

### `GET /api/settings`

```json
{
  "daily_minutes": 15,
  "active_languages": ["it", "fi", "ru", "uk", "zh"],
  "schedule": {"mon": "it", "tue": "fi", "wed": "it", "thu": "fi",
               "fri": "ru", "sat": "zh", "sun": "uk"},
  "tts_rate": 0.9,
  "ai_engine": "auto",
  "onboarded": false,
  "tutor_autoplay": true,
  "updated_at": "2026-12-18T10:00:00+00:00"
}
```

### `PUT /api/settings`

Partial update: send only fields to change. Unknown keys are rejected.

| Field | Type | Rules |
|---|---|---|
| `daily_minutes` | int (not bool) | 1–180 |
| `active_languages` | string[] | non-empty, no duplicates, subset of known language codes |
| `schedule` | object | keys subset of `mon..sun`; values known language codes; merged over current schedule (all 7 days always present) |
| `tts_rate` | number | 0.5–2.0 |
| `ai_engine` | string | `auto` (default), `opencode`, `deepseek`, `ollama` — Task 3 consumes this |
| `onboarded` | bool | |
| `tutor_autoplay` | bool | Default `true`; only JSON booleans accepted — strings, numbers, `null`, arrays and objects → 400 `validation_error` (`"tutor_autoplay must be a boolean"`) |

Returns the updated settings object, or 400 `validation_error`. Partial updates
preserve all other settings unchanged. `tutor_autoplay` is persisted in
`settings.tutor_autoplay` (included in `GET /api/export` under
`settings.tutor_autoplay`).

---

## Home

### `GET /api/home`

```json
{
  "date": "2026-12-18",
  "weekday": "fri",
  "scheduled_language": "ru",
  "main_language": "ru",
  "language": {"code": "ru", "name": "Russian", "native_name": "Русский"},
  "fallback": false,
  "active_languages": ["it", "fi", "ru", "uk", "zh"],
  "daily_minutes": 15,
  "streak": {"current": 0, "best": 0},
  "minutes_today": 0.0,
  "due_count": 0,
  "last_session": null,
  "today_session": null,
  "onboarded": false
}
```

- `main_language`: `schedule[today]` if active; otherwise the next active
  language walking forward through the week (`fallback: true`).
- `due_count`: non-suspended `srs_cards` with `due_at <= now` across all languages.
- `minutes_today`: sum of `events.minutes` for the minute-crediting event types
  (`session_completed`, `core_quiz_completed`, `alphabet_quiz_completed`,
  `lesson_drill_completed`, `lesson_production_completed`,
  `vocab_test_completed`) on today's Helsinki date.
- `streak`: `current` = consecutive days (ending today, or ending yesterday if
  today has no credited activity yet) that have a completed session or one of
  `core_quiz_completed`, `alphabet_quiz_completed`, `lesson_drill_completed`,
  `lesson_production_completed`, `vocab_test_completed` event; `best` =
  longest run.
- `last_session` / `today_session`: session summary objects (below) or `null`.

Session summary shape:

```json
{"id": "…", "kind": "daily", "language": "it", "date": "2026-12-18",
 "status": "completed", "daily_minutes": 15, "xp": 95, "minutes": 5.0,
 "items_total": 12, "items_done": 12, "started_at": "…", "completed_at": "…"}
```

---

## Spaced repetition (SRS)

Grades: `again`, `hard`, `good`, `easy`.

SM-2-style scheduling (`backend/srs.py`):

| State | again | hard | good | easy |
|---|---|---|---|---|
| new / learning | 10 min, stay `learning` | 30 min, stay `learning` | 1 day → `review`, reps 1 | 4 days → `review`, reps 1 |
| review, `reps == 1` | 10 min → `relearning`, lapses+1, reps 0 | `max(1, 1.2*I)` days | 6 days | `max(I+1, I*ease*1.3)` |
| review, `reps >= 2` | 10 min → `relearning`, lapses+1, reps 0 | `max(1, 1.2*I)` days, reps+1 | `I * ease` days, reps+1 | `max(I+1, I*ease*1.3)` days, reps+1 |

- Ease starts at 2.5; `again` −0.20, `hard` −0.15, `good` ±0, `easy` +0.15;
  clamped to 1.3–3.5. Intervals are rounded to 2 decimals (due = now + interval).
- New cards are `due_at = created_at`, so they are due immediately.
- XP: each grade writes an `srs_graded` event worth 2 XP for the card's language.

### `GET /api/srs/due?limit=20&lang=`

- `limit`: integer 1–200 (default 20), else `400 invalid_limit`.
- `lang`: optional language filter; unknown code → `400 unknown_language`.
- Cards due now (`due_at <= now`, not suspended). Without `lang`: all languages
  sorted **main language first**, then `due_at` ascending, then card id. With
  `lang`: only that language's cards (`total_due` = that language's due count),
  still sorted `due_at`/id.
- `main_language` is resolved from today's schedule + active languages.

```json
{
  "main_language": "ru",
  "now": "2026-12-18T10:00:00+00:00",
  "total_due": 3,
  "returned": 3,
  "cards": [
    {
      "id": "srs:item:ru.item.privet",
      "language": "ru", "ref_type": "item", "ref_id": "ru.item.privet",
      "source": "phrasebook",
      "front": "Привет", "back": "Hi", "literal": "Привет (hi)",
      "romanization": "privet", "audio_text": "Привет",
      "ease": 2.5, "interval_days": 0.0, "due_at": "2026-12-18T10:00:00+00:00",
      "reps": 0, "lapses": 0, "state": "new", "suspended": false
    }
  ]
}
```

Card id convention: `srs:<ref_type>:<ref_id>` for phrasebook `item` cards,
`srs:core:<word_id>` for Core `core_word` cards. `literal` is resolved from the
source item/core word (`null` when absent or not an item/phrase/core ref).

### `POST /api/srs/<card_id>/grade`

Body: `{"grade": "again|hard|good|easy"}`

Updates the card, inserts an `srs_reviews` row and an `srs_graded` event.

```json
{
  "grade": "good",
  "review_id": 1,
  "card": {
    "id": "srs:item:it.item.caffe", "language": "it",
    "ref_type": "item", "ref_id": "it.item.caffe", "source": "phrasebook",
    "front": "caffè", "back": "coffee", "literal": "caffè (coffee)",
    "romanization": null, "audio_text": "caffè",
    "ease": 2.5, "interval_days": 1.0,
    "due_at": "2026-12-19T10:00:00+00:00",
    "reps": 1, "lapses": 0, "state": "review", "suspended": false,
    "due_at_previous": "2026-12-18T10:00:00+00:00"
  }
}
```

Errors: 400 invalid grade, 404 unknown card.

---

## Daily and review sessions

Kinds: `srs`, `dialogue`, `grammar`, `script`, `quiz`, `speak`, `write`.
Estimated seconds per item: srs 15, dialogue 45, grammar 30, script 30, quiz 20,
speak 20, write 35.

Builder (`backend/sessions.py`) for a session language (`language` is always
explicit; daily defaults to today's scheduled main language only when `lang` is
omitted):

1. Base mix, in order, fitted greedily into the minute budget
   (`daily_minutes * 60` seconds): dialogue/pack item → grammar point
   (IT/FI always when available; RU/UK/ZH when the current lesson has ≥1
   grammar point linked, otherwise the previous script/grammar fallback) →
   quiz/fill-in-blank → speak → write-short (only if the language profile has
   `has_writing`; never for RU/UK/ZH). Script modules stay in lesson detail.
2. SRS due cards **strictly for the session language**
   (`srs.due_cards(..., language=language)`) fill the remaining budget at 15 s
   each, capped at 30 cards. No cross-language cards are ever added to a newly
   built session.
3. Extra exercises of the session language fill whatever budget remains
   (multiple choice, fill-in-blank, speak, and write-short only for IT/FI).
   Base quiz/speak/write slots and extras are ordered by `question_history`
   recency under scope `daily:<lang>` (keys `exercise:<id>`), so previously
   served questions rotate out instead of being repeated every day. Every
   exercise included in a newly built daily session is recorded as served;
   resuming an existing session does not write history.
4. Items are stored with `seq` 1..N in that order. Every item's `language`
   equals the session language. Answers/explanations are never included in
   payloads.

`mode: "dialogue"` payloads carry dialogue lines; if a language has no dialogue,
the dialogue slot falls back to a phrasebook phrase (`mode: "phrase"`).

Lesson progress sync (v2k): structural session items — `dialogue`, `grammar`,
`script`, `quiz`/`speak`/`write` exercises, and `item` refs (dialogue phrase
fallback / speak fallback) — resolve to their lesson via
`dialogues.lesson_id`, `grammar_points.lesson_id`, `script_modules.lesson_id`,
`exercises.lesson_id`, or `items.lesson_id`. `srs` items (ref_type
`srs_card`) never affect lesson progress, and unresolvable refs are ignored
gracefully.

### `POST /api/sessions/daily`

Body optional JSON object (`_json_body(required=False)`; a non-dict body →
`400 invalid_body`):

- `{"lang": "it"}` — resumes the latest `kind='daily'` session for today
  (`ORDER BY created_at DESC, id DESC`) **for that language**, or creates a new
  daily session for that language (so each language can have its own daily
  session on the same day).
- `{}` or `{"lang": null}` — legacy behaviour: resume the latest `kind='daily'`
  session for today across all languages, else create for the scheduled main
  language.
- `lang` present but not a string or blank → `400 invalid_lang`; unknown code
  → `400 unknown_language`.

Newly created sessions use strict per-language SRS (see builder above); a
pre-existing session row is resumed exactly as stored. Returns the session
payload (`status` may be `in_progress` or `completed`; resume via `status`,
`next_seq`, item statuses).

Response (session object):

```json
{
  "id": "9f1c…",
  "kind": "daily",
  "language": "it",
  "date": "2026-12-18",
  "status": "in_progress",
  "daily_minutes": 15,
  "xp": 0,
  "minutes": 0.0,
  "started_at": "2026-12-18T10:00:00+00:00",
  "completed_at": null,
  "items_total": 16,
  "items_done": 0,
  "items_skipped": 0,
  "next_seq": 1,
  "current_index": 1,
  "items": [
    {
      "id": 1,
      "seq": 1,
      "kind": "dialogue",
      "ref_type": "dialogue",
      "ref_id": "it.dlg.l1",
      "language": "it",
      "payload": {"mode": "dialogue", "dialogue_id": "it.dlg.l1", "title": "Al bar",
                  "description": "…", "situation": "greetings", "lines": [
                    {"speaker": "Luca", "target": "Ciao! Come ti chiami?",
                     "translation": "Hi! What's your name?",
                     "literal": "Ciao (hi) Come (how) ti (yourself) chiami (call)",
                     "romanization": null, "audio_text": "Ciao! Come ti chiami?",
                     "notes": ""}
                  ]},
      "status": "pending",
      "response": {},
      "result": {},
      "completed_at": null
    }
  ]
}
```

- `next_seq`: 1-based seq of the next pending item, or `null` when none remain.
- `current_index`: `next_seq` or 0 when none remain.
- Item payloads by kind:
  - `srs`: `{card_id, language, front, back, romanization, literal, audio_text, state, source, ref_type, ref_id}`
  - `dialogue`: `{mode: "dialogue", dialogue_id, title, description, situation, lines[]}`
    (each line has `speaker, target, translation, romanization, literal, audio_text, notes`)
    or `{mode: "phrase", item_id, pack_id, pack_title, target, translation, romanization, literal, audio_text}`
  - `grammar`: `{grammar_point_id, title, explanation, examples[]}`
    (examples may include `literal`; used for IT/FI and for RU/UK/ZH when the
    lesson has a grammar point)
  - `script`: `{script_module_id, title, description, sections[]}`
  - `quiz`/`write`: `{exercise_id, exercise_type, prompt, ...public payload}`
    (choices/literal for multiple_choice; sentence/translation/hint/literal for
    fill_blank; context/translation/hint/literal for write_short)
  - `speak`: `{exercise_id, exercise_type, prompt, target, translation, romanization?, literal?, audio_text, hint?}`
    or fallback `{phrase: true, item_id, prompt, target, translation, romanization, literal, audio_text}`

### `GET /api/sessions/<id>`

Returns the same session object. 404 `session_not_found`.

### `POST /api/sessions/<id>/item/<seq>/answer`

Body depends on `kind`:

| Kind | Body | Result (`result`) | XP |
|---|---|---|---|
| `srs` | `{"grade": "again\|hard\|good\|easy"}` | `{grade, ease, interval_days, due_at, reps, lapses, state}` | 2 (via `srs_graded` event) |
| `quiz`, `write` | `{"answer": "..."}` | `{correct, near_miss, accent_hint, expected, explanation}` | 10 correct / 3 wrong |
| `speak` | `{"score"?: 0–100, "self_rating"?: 1–3, "transcript"?: "..."}` (all optional) | `{score, passed, self_rating, transcript}` (`passed = score >= 60` when score given) | 5 |
| `dialogue`, `grammar`, `script` | `{}` (ack) | `{seen: true}` | 5 |

Marks the item `done`, stores `response`/`result`, adds XP to the session and
writes an `item_answered` event (except `srs`, which writes `srs_graded`).

Lesson progress sync (v2k): when a structural (non-SRS) item is answered and
marked `done`, its resolved lesson is upserted to `in_progress`: if no
`lesson_progress` row exists, insert one with `status='in_progress'`,
`attempts=0`, `started_at=now`, `completed_at=NULL`, `updated_at=now`; if an
`in_progress` row exists, only `updated_at` is touched (`started_at` and
`attempts` are preserved); an existing `completed` row is left untouched.
Unresolvable structural refs are ignored; SRS items never create or modify
lesson progress.

Response: `{"item": <updated item>, "result": <result>, "session": <session object>}`.

Errors: 404 unknown session/item, 409 `session_completed`,
409 `item_already_done`, 400 invalid grade/score/self_rating/transcript/body.

### `POST /api/sessions/<id>/complete`

No body required. Idempotent.

- Pending items become `skipped`; done items count toward minutes.
- Minutes credited = `max(ceil(sum(est_seconds of done items)/60), elapsed_minutes)`
  capped at 240 (minimum 1 minute if any item was done, 0 if none); stored on
  the session and in a `session_completed` event (date = Helsinki date,
  `xp` bonus = 20).
- Lesson sync (v2k, first completion only): structural items are grouped by
  resolved lesson. For each lesson with ≥1 structural item `done` and **no**
  structural item skipped, the lesson is marked `completed` using the same
  semantics as `POST /api/lessons/<lesson_id>/progress` (status `completed`,
  `attempts` = 1 for a fresh row or `attempts + 1` for an existing row,
  `started_at`/`completed_at`/`updated_at` set, one `lesson_completed` event
  with `LESSON_XP` = 50 and `ref_type='lesson'`), provided the lesson is
  unlocked at that moment. Lessons are processed in lesson order per
  language, so consecutive lessons unlock sequentially. Locked lessons stay
  `in_progress` with no event/XP; already-completed lessons are not
  re-awarded. Lessons with some structural items done and some skipped
  (finish-early) stay/are set `in_progress` and are not completed. SRS items
  and unresolvable refs are ignored. Lesson XP lives only in the
  `lesson_completed` event — it is **not** added to `sessions.xp`.
- Streak advances through completed sessions and quiz/drill/production/words
  completion events (see "Streak and credit rules").
- Returns the session object plus:
  - `already_completed`: `true` on repeat calls (no extra events/XP/minutes;
    early return writes no lesson progress or lesson events)
  - `streak`: `{current, best}` after completion.
  - `lessons_completed`: list of lesson IDs newly completed by this call
    (`[]` when none, on finish-early, and on repeat/`already_completed` calls).

Errors: 404 `session_not_found`.

### `POST /api/sessions/review`

Body required JSON object. `lang` must be a non-empty string code belonging to
a seeded language: missing/`null`/non-string/blank → `400 invalid_lang`;
unknown code → `400 unknown_language`; non-dict body → `400 invalid_body`.

- If an `in_progress` `kind='review'` session exists for today and that
  language, return it (resume).
- Otherwise fetch `srs.due_cards(conn, now, language=lang, limit=None)`. If
  none are due → `409 {"error": "no_due_cards"}` with zero writes.
- Create a `kind='review'`, `language=lang` session for today with
  `min(20, len(due))` items ordered by `(due_at, id)` ascending (cap
  `REVIEW_SESSION_MAX_CARDS = 20`). Item payloads match daily SRS items:
  `kind='srs'`, `ref_type='srs_card'`, `language=lang`, `est=15`,
  `status='pending'`. Returns the session payload.
- Existing session answer/complete endpoints work unchanged: grading writes
  `srs_reviews` + `srs_graded` XP; completing writes `session_completed` with
  `language=lang` (global streak/minutes credit normally), returns
  `lessons_completed: []`, and never creates/modifies `lesson_progress` (SRS
  items resolve to no lesson). After a completed review, calling again creates
  a fresh review session when due cards remain.

### Streak and credit rules

`dates = completed session dates ∪ event dates for core_quiz_completed,
alphabet_quiz_completed, lesson_drill_completed, lesson_production_completed,
vocab_test_completed`. `streak.current` counts consecutive Helsinki dates in
that set ending today, or ending yesterday if today has no credited activity
yet; `streak.best` is the longest run in history. Daily minutes (`minutes_on`,
`minutes_by_date`, per-language `minutes_for_language_on`) sum `events.minutes`
for `session_completed` plus the five quiz/drill/production event types above.

---

## Lessons

Lesson order within a language is `(unit.sort_order, unit.id, lesson.sort_order,
lesson.id)`. The first lesson is always unlocked; each later lesson is unlocked
when the previous lesson is completed (independent per language).

Daily-session sync (v2k): answering structural (non-SRS) daily-session items
for a lesson sets it to `progress.status == 'in_progress'` (visible in
`GET /api/lessons` outlines and lesson detail). Completing the daily session
with all of that lesson's structural items done and none skipped marks it
`completed`, emits one `lesson_completed` event (+`LESSON_XP`), unlocks the
next lesson, and lists it in the session completion response's
`lessons_completed`. Finish-early leaves the lesson `in_progress`; locked
lessons are never completed; SRS review cards never touch lesson progress.
The Lessons-tab button and daily-session completion share the same completion
semantics and are idempotent across each other.

### `GET /api/lessons?lang=it`

With `lang`: returns one language outline (`{code, name, native_name, units}`).
Without `lang`: returns `{"languages": [<outline>, ...]}`. Unknown `lang` → 404.

Each unit: `{id, language, title, description, cefr, theme, sort_order, lessons}`.

Each lesson summary:

```json
{
  "id": "it.l1", "unit_id": "it.u1", "language": "it",
  "title": "Ciao e presentazioni", "subtitle": "…", "type": "lesson",
  "cefr": "A1", "estimated_minutes": 10, "sort_order": 1,
  "locked": false, "completed": false,
  "progress": {"status": "not_started", "completed": false, "locked": false,
               "attempts": 0, "started_at": null, "completed_at": null}
}
```

`progress.status`: `not_started` | `in_progress` | `completed`.
`in_progress` is set by answering structural daily-session items (v2k);
`completed` is set by `POST /api/lessons/<lesson_id>/progress` or by
completing a daily session.

### `GET /api/lessons/<lesson_id>`

Returns `{"lesson": {…}}` with:

- metadata: `id, unit_id, unit_title, language, title, subtitle, type, cefr,
  estimated_minutes, sort_order, pack_id, locked, completed, progress`
- `phrase_pack`: `{id, language, title, description, situation, sort_order}` or `null`
- `dialogues`: `[{id, title, description, situation, lines: [{speaker, target,
  translation, romanization, literal, audio_text, notes}]}]`
- `items`: `[{id, language, kind, target, translation, romanization, literal,
  audio_text, tags, notes, lesson_id, pack_id, situation, favourite, sort_order}]`
- `grammar_points`: `[{id, language, lesson_id, title, explanation, examples, sort_order}]`
  (`examples[]` may include `literal`)
- `script_modules`: `[{id, language, lesson_id, title, description, sections, sort_order}]`
- `exercises`: `[{id, type, prompt, payload, sort_order}]` — **never** includes
  `answer`, `alternatives`, or `explanation`; `payload` may include `literal`
  (passthrough), including for ru/uk/zh lessons (which now also return
  `grammar_points` when authored).
- `drill`: `{attempts, best, last_score, last_at, best_pct, last_total}` —
  per-lesson drill stats from `lesson_drill_stats`, or `null` before the first
  completed drill run (`best_pct`/`last_total` nullable; see "Per-lesson
  dynamic drills").
- `production`: `{attempts, best, last_score, last_at, best_pct, last_total}`
  — per-lesson production ("Build from scratch") stats from
  `lesson_production_stats`, or `null` before the first completed production
  run (see "Per-lesson production drill (build from scratch)").

Locked lesson → 403 `lesson_locked`. Unknown → 404 `lesson_not_found`.

### `POST /api/lessons/<lesson_id>/progress`

Body: `{"action": "complete"}`. Unlocks the next lesson in that language.
Idempotent: repeat completion returns `already_completed: true`, adds no XP or
event. A lesson already completed via a daily session (v2k) is treated the same
way (no duplicate `lesson_completed` event/XP).

```json
{"lesson_id": "it.l1", "completed": true, "already_completed": false,
 "xp_gained": 50, "next_lesson_id": "it.l2"}
```

Errors: 400 `invalid_action`, 403 `lesson_locked`, 404 `lesson_not_found`.

---

## Exercise grading

### `POST /api/exercises/<exercise_id>/check`

Body: `{"answer": "..."}` (string). Stateless; does not record progress.

```json
{
  "exercise_id": "it.ex.l1.fill",
  "type": "fill_blank",
  "correct": true,
  "near_miss": false,
  "accent_hint": true,
  "matched": "caffè",
  "expected": "caffè",
  "explanation": "Remember the accent: caffè.",
  "expected_text": null
}
```

- Tolerant matching for `fill_blank`, `write_short`, `speak`:
  Unicode NFC, case-insensitive, punctuation-insensitive (including curly
  apostrophes), whitespace normalized; `alternatives` accepted.
- Accent-insensitive match (e.g. `caffe` vs `caffè`) is `correct: true` with
  `accent_hint: true`.
- Otherwise, similarity ≥ 0.8 (on accent-stripped normalized text, length ≥ 3)
  sets `near_miss: true` but `correct: false`.
- `multiple_choice`: exact choice key after trimming whitespace (case-sensitive);
  `near_miss` always false. `expected_text` is the choice text for the correct
  key (null for other types).
- `expected` is the canonical answer key; `matched` is the matched accepted
  string or null.
- Errors: 400 missing/non-string `answer`, 404 `exercise_not_found`.

---

## Phrasebook

Phrasebook entries are `items` with a non-null `pack_id`. Saved-to-SRS is an
`srs_cards` row with `ref_type='item'` and `ref_id=<item_id>`.

### `GET /api/phrasebook?lang=&q=&situation=&fav=`

- `lang`: optional language filter (unknown → 400 `unknown_language`).
- `q`: case-insensitive substring over target, translation, romanization,
  notes, tags, pack title and pack situation.
- `situation`: exact match on pack situation.
- `fav`: truthy (`1`, `true`, `yes`, `on`) → favourites only.

Response:

```json
{
  "items": [
    {
      "id": "it.item.caffe", "language": "it", "kind": "word",
      "target": "caffè", "translation": "coffee", "literal": "caffè (coffee)",
      "romanization": null, "audio_text": "caffè", "tags": ["food", "drink"], "notes": "",
      "pack_id": "it.pack.cafe", "pack_title": "Al bar", "situation": "cafe",
      "favourite": false, "saved_to_srs": false, "srs_card_id": null
    }
  ],
  "total": 1,
  "situations": [{"situation": "cafe", "count": 2}, {"situation": "greetings", "count": 2}],
  "packs": [{"id": "it.pack.cafe", "language": "it", "title": "Al bar",
             "description": "…", "situation": "cafe", "item_count": 2}]
}
```

`situations` respects the `lang` filter; `packs` respects `lang` and `situation`.

### `POST /api/phrasebook/<item_id>/save`

Toggles the item's SRS card. Saving creates a due-now `new` card
(`id = srs:item:<item_id>`, source `phrasebook`); saving again deletes the card
and (via cascade) its reviews.

```json
{"item_id": "it.item.caffe", "saved": true, "saved_to_srs": true,
 "card_id": "srs:item:it.item.caffe", "due_count": 1}
```

When removing, `saved`/`saved_to_srs` are false and `card_id` is null.
404 `item_not_found` for unknown or non-phrasebook items.

### `POST /api/phrasebook/<item_id>/favourite`

Toggles `items.favourite`. Returns `{"item_id": "it.item.caffe", "favourite": true}`.
404 `item_not_found` for unknown or non-phrasebook items.

---

## Progress

### `GET /api/progress`

```json
{
  "date": "2026-12-18",
  "streak": {"current": 1, "best": 1},
  "languages": [
    {
      "code": "it", "name": "Italian", "native_name": "Italiano",
      "xp": 120, "minutes": 5.0,
      "words_learned": 1, "items_total": 6, "mastery": 0.167,
      "cards_total": 1, "cards_due": 0, "reviews": 1,
      "lessons_completed": 1, "lessons_total": 4,
      "sessions_completed": 1
    }
  ],
  "daily_goal": [
    {"date": "2026-12-05", "minutes": 0.0, "goal": 15, "met": false}
  ],
  "review_forecast": [
    {"date": "2026-12-18", "count": 0}
  ],
  "recent_sessions": [ <session summary> ]
}
```

- `xp`: sum of `events.xp` for the language (items, SRS grades, lesson
  completions, session bonus, quiz/drill/word-test completions).
- `words_learned`: SRS cards of the language with `reps >= 1` (legacy SM-2
  metric; distinct from the learned-word pool `learned_words_total`/`total`).
- `mastery`: `min(1, words_learned / items_total)` rounded to 3 decimals
  (0 if no items).
- `daily_goal`: last 14 days ending today; `goal` is the current
  `daily_minutes`; `minutes` from the minute-crediting event types listed in
  "Streak and credit rules" (includes `vocab_test_completed`);
  `met = minutes >= goal`.
- `review_forecast`: next 7 days starting today (Helsinki dates); overdue and
  due-today cards are folded into today; suspended cards excluded.
- `recent_sessions`: up to 10 most recent completed sessions (summary includes
  `kind`).

---

## Data export

### `GET /api/export`

Full JSON dump of user state (no content rows; content is reproducible from
seeds):

```json
{
  "app": "poly-potion",
  "export_version": 1,
  "exported_at": "2026-12-18T10:00:00+00:00",
  "content_meta": {"seed_version": "test-1", "content_hash": "…", "…": "…"},
  "settings": { … },
  "srs": {"cards": [ … ], "reviews": [ … ]},
  "progress": {
    "lesson_progress": [ … ],
    "lesson_drill_stats": [ … ],
    "lesson_production_stats": [ … ],
    "word_mastery": [ … ],
    "sessions": [ { …session fields…, "items": [ { …session item with parsed payload/response/result… } ] } ],
    "events": [ … with parsed payload … ]
  },
  "phrasebook": {"favourites": ["it.item.buongiorno"]},
  "chat": {"threads": [ … ], "messages": [ … ]},
  "tutor_memory": [ … ]
}
```

Chat message rows in `chat.messages` include the additive translation columns
`translation` and `translation_engine` (`null` when not translated; see "Message
translation" below).

`progress.lesson_drill_stats` lists per-lesson drill rows ordered by
`lesson_id`: `{lesson_id, attempts, best, last_score, last_at, best_pct,
last_total}`. `progress.events` includes `lesson_drill_completed` events (see
"Per-lesson dynamic drills"). `progress.lesson_production_stats` has the same
shape for production rows and `lesson_production_completed` events.

`progress.word_mastery` lists `SELECT * FROM word_mastery ORDER BY item_kind,
ref_id` (each row `{item_kind, ref_id, language, attempts, correct_count,
wrong_count, streak_correct, last_correct, last_tested_at, last_served_at,
known_override, updated_at}`). `progress.sentence_word_stats` lists
`SELECT * FROM sentence_word_stats ORDER BY language, word_key` (each row
`{language, word_key, display, correct_count, missed_count,
substituted_count, last_outcome, last_got, last_target, last_translation,
last_lesson_id, last_seen_at, updated_at}`). `question_history` is ephemeral
and is **never included** in the export; top-level export keys are unchanged.

`tutor_utility_sessions` (server-side opencode session ids for quick-ask,
translate and writing feedback) is intentionally **not** included in the
export.

`POST /api/import` is **not implemented** (export shape is versioned via
`export_version`).

---

## Admin

### `POST /api/admin/reseed`

No auth (single-user tailnet). Validates and reloads `content_dir` into the
current DB; returns the loader report (200). On validation errors returns 400
`{"error": "content_validation_failed", "errors": [...]}` and leaves the DB
untouched. Equivalent CLI: `scripts/reseed.py`.

---

## Task notes

- **Task 2 (content):** real courses replace the placeholder seed; no API
  changes. `srs_cards.ref_type` supports `item`, `phrase`, `lesson`.
- **Task 3 (AI tutor):** implemented (18/12/2026) — see the AI tutor chat
  section below; `settings.ai_engine` stores the engine preference.
- **Task 4 (frontend):** consumes this API.
- **Task 5 (ops):** bind `127.0.0.1:5004` via gunicorn `'app:create_app()'`,
  systemd user unit, tailscale serve, dashboard card.
- **Task 12 (v2d backend):** `literal` gloss fields + RU/UK/ZH grammar step +
  `content_rules` flags — see the v2d section below.
- **28/12/2026 release:** see "Per-word mastery & Test my words", "Language
  spaces API", and the additive schema/recall-mode updates throughout this
  document (backend layout moved to `backend/languages/` profiles and the
  `backend/content/` package; `backend/mastery.py`, `vocab.py`,
  `languages_api.py`, `english_meaning.py`, `quiz_history.py` added; frontend
  split into `shell/`, `shared/`, `features/` with 16 CSS files and service
  worker cache `poly-potion-shell-v23`).

---

## AI tutor chat (implemented 18/12/2026, Task 3)

AI is used only for conversation practice and optional short exercise feedback;
course content is never generated at runtime.

### Configuration and secrets

- Optional env file: `~/.config/poly-potion/env` (`KEY=VALUE` lines; blank lines
  and `#` comments ignored; matching single/double quotes stripped). Override
  the path with `POLY_POTION_ENV_FILE`. Never committed; values are never
  logged or returned by any endpoint.
- Process environment variables override env-file values.
- Keys read:
  - `OPENCODE_URL` — opencode HTTP service base URL (default
    `http://127.0.0.1:49374`).
  - `OPENCODE_PASSWORD` — HTTP Basic auth password for the opencode service
    (username `opencode`). Optional: when `OPENCODE_URL` is the default and no
    password is configured, the driver reads `url` and `password` from
    `~/.local/state/opencode/service.json` (written by the opencode service,
    mode 0600); an explicit env value wins. The password is never logged or
    returned by any endpoint.
  - `OPENCODE_MODEL` — optional `provider/model[#variant]` sent as the session
    `model` on create; empty = the tutor agent's pinned model
    (`opencode-go/deepseek-v4.1-flash`).
  - `DEEPSEEK_API_KEY` — optional; when absent/empty the DeepSeek driver is
    skipped entirely (no network call).
  - `DEEPSEEK_MODEL` — default `deepseek-chat`.
  - `OLLAMA_URL` — default `http://127.0.0.1:11434`.
  - `OLLAMA_MODEL` — default `qwen3:8b`.
- Engine preference: `settings.ai_engine` (`auto` default, `opencode`,
  `deepseek`, `ollama`; validated by `PUT /api/settings`). `auto` tries
  `opencode → deepseek → ollama`. Choosing a specific engine tries that engine
  first, then the remaining engines in default priority order as fallback.
  Engines reported unavailable by the short probe (10 s cache) are skipped.
  DeepSeek is only considered when `DEEPSEEK_API_KEY` is set.
- Dedicated opencode project agent: `.opencode/agents/poly-potion-tutor.md`
  (opencode V2 agent Markdown, `mode: primary`, all permissions denied, no
  tools). Sessions are created with `agent: "poly-potion-tutor"` (fixed; no env
  override) and `location.directory` set to the repo root so the project agent
  is discovered. Each chat thread stores an `opencode_session_id` in
  `chat_threads` and reuses it across messages. If the stored session was
  deleted server-side (HTTP 404), the driver creates a fresh session, retries
  the message once with fresh-session prompt context, and the stored id is
  updated. Falling back to another engine clears the stored opencode session id.
- Opencode driver: direct HTTP against the shared opencode service (no `opencode`
  CLI subprocess). Flow: `POST /api/session` (`title`, `agent`,
  `location.directory`, and `model` only when `OPENCODE_MODEL` is set to a
  valid `provider/model[#variant]` shape; malformed values are silently
  omitted), `POST /api/session/<id>/prompt` (`{"text": …}`),
  `POST /api/experimental/session/<id>/wait`, then
  `GET /api/session/<id>/message?order=asc` polled every 200 ms until a NEW
  assistant message id (not present before the prompt was sent) carries text.
  Prompt + wait + poll share the 60 s opencode timeout. Errors map to fixed
  codes (`timeout`, `http_<code>`, `connection_error`, `invalid_response`,
  `request_error`, `empty_reply`, `opencode_<error type>`, `opencode_error`);
  an internal `session_not_found` (HTTP 404) triggers the one fresh-session
  retry rather than surfacing directly. The availability probe is an
  authenticated `GET /api/info` (failure/auth failure → `unreachable`).
- Shared utility sessions: quick-ask, translate and writing feedback reuse
  persistent opencode sessions stored in the additive
  `tutor_utility_sessions(scope TEXT PRIMARY KEY, session_id TEXT NOT NULL,
  created_at, updated_at)` table (created by `init_db` for new and legacy
  DBs): scope `quick_ask:<lang>` (one per language, title
  `Poly Potion — quick ask (<lang>)`), scope `translate` (title
  `Poly Potion — translate`), scope `feedback` (title
  `Poly Potion — feedback`). Normal threads title their session
  `Poly Potion — <scenario> (<lang>)` (or `Poly Potion — chat (<lang>)`).
  `GET /api/export` intentionally does not include utility sessions.
- Driver behaviour: opencode timeout 60 s; DeepSeek `POST
  https://api.deepseek.com/chat/completions` (system prompt + last 12 history
  messages + user text, max_tokens 400/300, timeout 30 s, only when key set);
  Ollama `POST {OLLAMA_URL}/api/chat` with `stream: false`, `think: false`,
  `options.num_predict` 350/250, timeout 60 s. Empty replies, HTTP/transport
  errors and timeouts fall through to the next engine.
- Prompts: target language/level (`it` A1 → conversational B1; `fi` A2–B1
  everyday; `ru`/`uk`/`zh` A0 speaking-focused), scenario, short 2–4 sentence
  plain-text replies matched to level, one follow-up question, gentle brief
  corrections, no English unless the learner asks/uses it, no markdown tables.
  For `ru`/`uk`/`zh` replies include a `Romanization:` (or `Pinyin:`) line
  under the target-script text. Writing feedback is the exception: all engines
  reply in English (UI language), quoting/correcting the target-language form;
  opencode feedback prompts start with `[FEEDBACK]`, which switches the tutor
  agent into English feedback mode.

### `GET /api/chat/engines`

```json
{
  "engines": [
    {"id": "opencode", "available": true, "detail": "reachable"},
    {"id": "deepseek", "available": false, "detail": "not configured"},
    {"id": "ollama", "available": true, "detail": "reachable"}
  ],
  "order": ["opencode", "ollama"],
  "preferred": "auto"
}
```

- `engines`: availability probe results (`reachable`/`unreachable`/`configured`
  /`not configured`); never includes keys or secrets. The `opencode` probe is
  an authenticated `GET /api/info` against `OPENCODE_URL` (or the discovered
  shared service); auth or connection failure reports `unreachable`.
- `order`: engines that would be attempted now for `preferred` (available ones
  only, preferred engine first when not `auto`).
- `preferred`: current `settings.ai_engine`.

### `GET /api/chat/scenarios?lang=`

`lang` is required and must be one of the seeded languages (`it`, `fi`, `ru`,
`uk`, `zh`); missing/unknown → 400 `unknown_language`.

```json
{
  "language": "it",
  "name": "Italian",
  "native_name": "Italiano",
  "level_hint": "A1 → conversational B1",
  "scenarios": [
    {"id": "famiglia-a-squinzano", "title": "Famiglia a Squinzano",
     "level_hint": "A1 → conversational B1"},
    {"id": "al-bar", "title": "Al bar", "level_hint": "A1 → conversational B1"}
  ]
}
```

Preset titles:

- `it`: Famiglia a Squinzano, Al bar, Al mercato, In giro per Lecce,
  Telefonare a un parente.
- `fi`: Kaupassa, Kahvilassa, Bussissa, Naapurin kanssa, Lääkärissä,
  Koulussa / työharjoittelu.
- `ru`: Знакомство, В кафе, На улице, В магазине.
- `uk`: Знайомство, У кав'ярні, На вулиці, У магазині.
- `zh`: 打招呼, 在咖啡馆, 问路, 购物.

### `GET /api/chat/threads`

Returns `{"threads": [thread, …]}` newest-active first. Thread shape:

```json
{
  "id": "…", "lang": "it", "scenario": "Al bar", "title": "Al bar",
  "created_at": "2026-12-18T10:00:00+00:00",
  "last_message_at": "2026-12-18T10:00:05+00:00",
  "last_engine": "opencode",
  "message_count": 3,
  "last_message_preview": "Ciao! Vuoi un caffè?"
}
```

`scenario`/`title` is the resolved preset title or trimmed free text;
`last_message_at` is null if the thread has no messages yet. `message_count`
(int) is the number of persisted user + assistant messages (`0` for a new
thread); `last_message_preview` is the latest message text with whitespace
collapsed and truncated to ≤80 characters (ending with `…` when shortened), or
`null` when the thread has no messages.

Ordering: `last_message_at` descending with threads that have no messages
(`null`) last; ties broken by `updated_at` descending, then row id descending.

Auto-title: when the first user message is posted to a normal thread whose
title is empty, `"New chat"`, or equals its `scenario`, the title is replaced
with the collapsed user message truncated to ≤60 characters with `…`; later
messages never change it, explicit titles are untouched, and quick-ask title
logic is unchanged (derived from excerpt/question). See "Thread list continuity
polish (AC30)" below for details.

### `POST /api/chat/threads`

Body: `{"lang": "it", "scenario": "al-bar"}` (`scenario` is a preset id, a
preset title, free text of at most 200 characters, or omitted/blank →
`Free conversation`).

- 400 `invalid_language` / `unknown_language` (not a seeded language) /
  `language_not_active` (not in `settings.active_languages`) /
  `invalid_scenario` (non-string or longer than 200 characters) /
  `invalid_body`.
- Creates the thread and asks the tutor for an opening message through the
  engine chain. 200 response:

```json
{
  "thread": { …thread shape… },
  "assistant_message": {
    "id": "…", "role": "assistant", "text": "Ciao! Come ti chiami?",
    "engine": "opencode", "created_at": "2026-12-18T10:00:05+00:00",
    "translation": null, "translation_engine": null
  },
  "engine": "opencode",
  "tried": [{"engine": "opencode", "ok": true}]
}
```

If all engines fail, the thread is still created and the response is still
200 with `assistant_message: null`, `engine: null`, `tried`, and a friendly
`warning` string. `tried` entries are `{"engine", "ok"}` on success and
`{"engine", "ok": false, "error": "<short code>"}` on failure (e.g. `timeout`,
`http_500`, `empty_reply`, `connection_error`, `opencode_<type>`,
`opencode_error`, `not_configured`).

### `GET /api/chat/threads/<thread_id>`

Returns `{"thread": thread, "messages": [message, …]}` ordered oldest first;
404 `thread_not_found`. Message shape:

```json
{
  "id": "…", "role": "assistant", "text": "Ciao! Come ti chiami?",
  "engine": "opencode", "created_at": "2026-12-18T10:00:05+00:00",
  "translation": null, "translation_engine": null
}
```

`role` is `user` or `assistant`; user messages have `engine: null`.
`translation` is the saved English translation string or `null` when the
message has not been translated; `translation_engine` is the engine that
produced the saved translation (`opencode`, `deepseek`, `ollama`) or `null`.
Newly created messages start with both fields `null` for both roles.

### `POST /api/chat/threads/<thread_id>/messages`

Body: `{"text": "Ciao, come stai?"}` (non-empty string after trimming, at most
4000 characters; otherwise 400 `invalid_text` with a friendly message). Saves
the user message first, sends the thread's
language/level/scenario, last 12 messages of history and the user text through
the engine chain, then saves the assistant reply. 404 `thread_not_found`.

```json
{
  "user_message": { …role user, engine null, translation null… },
  "assistant_message": { …role assistant, engine "opencode", translation null… },
  "engine": "opencode",
  "tried": [{"engine": "opencode", "ok": true}]
}
```

Both message objects use the message shape above (`translation` and
`translation_engine` are `null` for newly created messages).

If all engines fail → **503**:

```json
{
  "error": "ai_unavailable",
  "message": "friendly human-readable message",
  "user_message": { …the saved user message… },
  "assistant_message": null,
  "engine": null,
  "tried": [{"engine": "opencode", "ok": false, "error": "timeout"}]
}
```

The user's message is still persisted in the thread.

### `DELETE /api/chat/threads/<thread_id>`

Deletes the thread and its messages in Poly Potion. Returns
`{"thread_id": "…", "deleted": true}`; 404 `thread_not_found`. The corresponding
opencode-side session in opencode's own session store is left in place (not
deleted).

### `POST /api/exercises/<exercise_id>/ai-feedback`

Body: `{"answer": "learner's short answer"}` (non-empty string; otherwise 400
`invalid_answer`). Uses the exercise's stored `prompt`, expected `answer`,
`alternatives`, `explanation` and `payload` plus the user's answer to ask the
engine chain for short, friendly feedback. Feedback is always in English (the
app's UI language, 2–3 sentences) and quotes or briefly corrects the
target-language form. Opencode feedback prompts start with `[FEEDBACK]` and the
tutor agent switches to English feedback mode; DeepSeek/Ollama feedback prompts
request English directly. Opencode uses the shared `feedback` utility session
(scope `feedback` in `tutor_utility_sessions`, title
`Poly Potion — feedback`). Unknown exercise → 404 `exercise_not_found`.

```json
{
  "feedback": "Good try! Remember: Ciao, come stai?",
  "engine": "ollama",
  "tried": [{"engine": "ollama", "ok": true}]
}
```

If all engines fail → 503
`{"error": "ai_unavailable", "message": "…", "feedback": null, "engine": null, "tried": [...]}`.

### Live smoke script

```bash
.venv/bin/python scripts/ai_smoke.py --engine opencode       # or ollama / auto
.venv/bin/python scripts/ai_smoke.py --engine opencode --feedback
```

Creates an isolated temporary DB/app, seeds only the language rows, opens a
temp thread through the Flask test client, sends one real message, and prints
`opener_engine`, `opener`, `engine`, `reply`, and `tried`. With `--feedback` it
also inserts a temp synthetic writing exercise and exercises
`POST /api/exercises/<id>/ai-feedback`, printing `feedback_engine` and
`feedback`. Exit 1 if an explicit requested engine answered an opener/message/
feedback call (or if a call fails). It does not touch the app DB or commit
secrets.

---

## Quick ask (`POST /api/chat/quick-ask`) — v2 add-on (18/12/2026, Task 7)

Always-ready tutor: the UI sends a selected excerpt and/or a question from
study material; the tutor answers in English with target-language examples and
saves the exchange as a normal chat thread with scenario `"Quick ask"`.

### Request

Body: JSON object

| Field | Type | Rules |
|---|---|---|
| `lang` | string | Required; must be a seeded language (`it`, `fi`, `ru`, `uk`, `zh`) and present in `settings.active_languages`. |
| `text` | string | Optional selected excerpt; trimmed, at most 500 characters (blank/omitted = no selection). |
| `question` | string | Optional learner question; trimmed, at most 1000 characters (blank/omitted = use the default explanation question). |
| `source` | string | Optional short source label; trimmed, at most 120 characters. |

At least one of `text` or `question` must be non-empty after trimming.

Validation errors are 400 `{"error": "<code>", "message": "…"}`:
`invalid_lang` (missing/non-string `lang`), `unknown_language` (not seeded),
`language_not_active` (not in `active_languages`), `invalid_text`
(non-string or >500 chars), `invalid_question` (non-string or >1000 chars),
`invalid_source` (non-string or >120 chars), `empty_question` (both `text` and
`question` empty/blank), `invalid_body` (missing/non-object JSON body). No
thread or message is created on validation errors.

### Behaviour

- Creates a chat thread with `scenario: "Quick ask"` and a title derived from
  the excerpt (or the question when no excerpt) with whitespace collapsed and
  truncated to 60 characters (`...` suffix when shortened); `engine_pref` is the
  current `settings.ai_engine`.
- Saves a readable composite user message:
  - with excerpt and question: `About: "<text>"` / optional
    `Source: <source>` / `Question: <question>`;
  - with excerpt only, the question line uses the default
    `Explain what this means and the grammar behind it.`;
  - with question only: optional `Source: <source>` / `Question: <question>`.
- Calls the existing engine chain (opencode → DeepSeek → Ollama, respecting
  `settings.ai_engine` and availability probes) in prompt mode `explain`.
  Opencode uses the shared per-language utility session (scope
  `quick_ask:<lang>` in `tutor_utility_sessions`, title
  `Poly Potion — quick ask (<lang>)`); the answer is stored as the assistant
  message with its `engine` and the thread's
  `last_engine`/`opencode_session_id` are updated as for normal chat.
- The thread appears in `GET /api/chat/threads`, its messages in
  `GET /api/chat/threads/<id>`, and it is deleted with the existing `DELETE`.

200 response:

```json
{
  "thread": { "…thread shape…": "…" },
  "user_message": {
    "id": "…", "role": "user",
    "text": "About: \"Un caffè, per favore.\"\nQuestion: Why 'per favore' here?",
    "engine": null, "created_at": "2026-12-18T10:00:00+00:00",
    "translation": null, "translation_engine": null
  },
  "assistant_message": {
    "id": "…", "role": "assistant", "text": "…", "engine": "opencode",
    "created_at": "2026-12-18T10:00:01+00:00",
    "translation": null, "translation_engine": null
  },
  "engine": "opencode",
  "tried": [{"engine": "opencode", "ok": true}]
}
```

All engines fail → **503**; the thread and user message are still persisted:

```json
{
  "error": "ai_unavailable",
  "message": "friendly human-readable message",
  "thread": { "…thread shape…": "…" },
  "user_message": { "…saved user message…": "…" },
  "assistant_message": null,
  "engine": null,
  "tried": [{"engine": "opencode", "ok": false, "error": "timeout"}]
}
```

### Explain prompt mode (`[EXPLAIN]`)

- All engines use the explain/quick-ask prompt: reply in English (the app's UI
  language) as a friendly tutor with a short explanation of meaning and grammar
  (roughly 3–8 sentences or at most 5 short bullets, ≤180 words), quote the
  target-language words/forms with their meaning, give 2–3 short target-language
  examples with English translations matched to the learner's level, and do not
  switch the whole reply to the target language. Russian/Ukrainian examples
  include romanization in Latin letters; Mandarin examples include pinyin with
  tone marks. The prompt includes the language/level profile (`it`
  A1 → conversational B1, `fi` A2–B1 everyday, `ru`/`uk`/`zh` A0
  speaking-focused), the quoted selected text (or `(no text selected)`), the
  source label when given, and the question (or the default explanation
  question).
- Opencode prompts start with the mode tag `[EXPLAIN]`; the tutor agent file
  switches to English explanation mode for that tag (alongside the existing
  `[FEEDBACK]` exception). Normal `[Poly Potion tutor context]` chat keeps
  target-language conversation.
- DeepSeek/Ollama receive the equivalent explain system prompt and structured
  user message; explain requests allow up to 450 DeepSeek `max_tokens` / 400
  Ollama `num_predict` tokens.
- **Follow-ups on Quick ask threads:** `POST /api/chat/threads/<id>/messages`
  for a thread whose scenario is `"Quick ask"` uses the same explain prompt
  mode (not the normal target-language conversation prompt): recent history
  (including the original `About:`/`Question:` user message) is included, the
  opencode prompt starts with `[EXPLAIN]` and the English-explanation
  instructions, and DeepSeek/Ollama use the explain system prompt (opencode
  reuses the shared per-language `quick_ask:<lang>` session). Normal
  (non-quick-ask) threads are unchanged (`mode: reply`). The follow-up message
  is persisted and 503 behaviour matches the normal message endpoint.

### Quick-ask smoke

```bash
.venv/bin/python scripts/ai_smoke.py --engine opencode --lang it \
  --quick-ask "Un caffè, per favore." --question "Why 'per favore' here?" \
  --source "Lesson: Un primo caffè"
.venv/bin/python scripts/ai_smoke.py --engine opencode --lang ru --quick-ask "Сколько стоит?"
```

Uses an isolated temporary DB/app via the Flask test client; prints
`quick_ask_status`, `thread_id`, `scenario`, `title`, `engine`, `answer`, and
`tried`. Exits 1 on failure or when an explicitly requested engine did not
answer. Does not touch the live app DB.

---

## Message translation (`POST /api/chat/messages/<message_id>/translate`) — v2q add-on (19/12/2026)

On-demand English translation of any individual tutor or learner message in a
normal chat thread (both `user` and `assistant` roles). Quick ask threads are
excluded because their answers are already in English.

### Storage (additive migration)

`chat_messages` gets two additive nullable columns via idempotent `init_db`
migrations (`PRAGMA table_info` + `ALTER TABLE ... ADD COLUMN`; legacy DBs and
existing rows are preserved and `schema_migrations` stays at `[1]`):

- `translation TEXT NULL` — saved English translation (`NULL` = not translated).
- `translation_engine TEXT NULL` — engine that produced the translation
  (`opencode`, `deepseek`, `ollama`, or `NULL`).

Both fields are returned on every message object from
`GET /api/chat/threads/<id>` and the chat POST responses described above, for
both roles, and appear on exported chat message rows in `GET /api/export`.

### Request

`POST /api/chat/messages/<message_id>/translate`

No request body is required; any body is ignored. `<message_id>` is the chat
message id (user or assistant).

### Behaviour and responses

- Unknown message id → **404** `{"error": "message_not_found", "message": "…"}`.
- Message in a thread whose `scenario` is `"Quick ask"` → **400**
  `{"error": "translate_not_supported", "message": "Quick ask answers are already in English."}`
  (both roles).
- If the message already has a non-empty saved `translation` → **200** with the
  stored translation and no AI engine call:

```json
{
  "message_id": "…",
  "translation": "Hi! How are you?",
  "engine": "opencode",
  "cached": true,
  "tried": []
}
```

- Otherwise a `translate`-mode request is sent through the normal engine chain
  (`opencode → DeepSeek → Ollama`, respecting `settings.ai_engine` preference and
  availability probes): `{"mode": "translate", "lang": <thread language>,
  "text": <message content>, "opencode_session_id": <shared translate session
  id or null>}` (the shared `translate` scope in `tutor_utility_sessions` is
  created lazily; a returned opencode session id is stored back under that
  scope). On success the
  trimmed translation and producing engine are stored on the message row and
  returned:

```json
{
  "message_id": "…",
  "translation": "Hi! How are you?",
  "engine": "deepseek",
  "cached": false,
  "tried": [
    {"engine": "opencode", "ok": false, "error": "timeout"},
    {"engine": "deepseek", "ok": true}
  ]
}
```

- All engines fail → **503**, nothing is stored (message stays untranslated and
  a later retry may succeed):

```json
{
  "error": "ai_unavailable",
  "message": "The tutor is taking a short break — no AI engine is available right now. Please try again in a moment.",
  "message_id": "…",
  "translation": null,
  "engine": null,
  "cached": false,
  "tried": [{"engine": "opencode", "ok": false, "error": "timeout"}]
}
```

- Side-effect free otherwise: no chat messages are inserted and the thread row
  (`updated_at`, `last_message_at`, `last_engine`, `title`,
  `opencode_session_id`) is not modified; no tutor memory is captured. The
  shared `translate` utility scope may be populated/updated with the session id
  used. A cached hit makes no engine call at all.

### Translate prompt mode (`[TRANSLATE]`)

- All three engines share the translate prompt: translate the quoted message
  from the thread target language into natural English; output **only** the
  English translation (no commentary, notes, explanations, questions, or
  markdown); keep names and tone; if the source contains romanization or pinyin
  lines duplicating the target-language text, translate the target-language
  content once and do not emit duplicate romanization lines. Prompts include the
  language name/code. Reply-mode echo/restatement instructions, Quick ask/explain
  instructions, and learner-memory blocks are **not** included.
- opencode prompts start with the tag `[TRANSLATE]`; the tutor agent file
  (`.opencode/agents/poly-potion-tutor.md`) switches to English-only translation
  for that tag. opencode translate requests reuse one shared `translate`
  session (scope `translate` in `tutor_utility_sessions`, created lazily with
  title `Poly Potion — translate`); the thread's `opencode_session_id` is
  untouched.
- DeepSeek/Ollama receive a translate system prompt plus the message as the user
  message, with the default normal-mode token caps (DeepSeek `max_tokens` 400,
  Ollama `options.num_predict` 350).

---

## Neural TTS (Piper) (Task 9b / AC23)

Server-side neural text-to-speech rendered with Piper and cached on disk
(operations, voices, environment variables and prewarm in `docs/TTS.md`).

### `GET /api/tts`

Query parameters:

| Param | Type | Rules |
|---|---|---|
| `lang` | string | Required; one of `it`, `fi`, `ru`, `uk`, `zh`. |
| `text` | string | Required; trimmed, 1–400 characters. UTF-8 (accented Latin, Cyrillic, hanzi) is supported. |
| `slow` | string | Optional; `0`/`1` (also accepts `true`/`false`/`yes`/`no`, case-insensitive; empty = `0`). `slow=1` uses Piper `--length-scale 1.25` and is cached separately. |

Success `200` returns audio bytes (not JSON):

- `Content-Type: audio/ogg` — Ogg/Opus (40 kbps) preferred when `ffmpeg`
  (libopus) is available.
- `Content-Type: audio/wav` — 22050 Hz mono 16-bit WAV fallback when `ffmpeg`
  is missing or transcoding fails.
- `Cache-Control: private, max-age=3600`
- `Content-Length: <bytes>`
- `HEAD /api/tts?...` returns the same status and headers with an empty body.

Errors are JSON `{"error": "<code>", "message": "<human readable>"}`:

| Status | `error` | When |
|---|---|---|
| 400 | `invalid_lang` | `lang` missing, empty, or not one of the five languages. |
| 400 | `invalid_text` | `text` missing, empty/whitespace, or longer than 400 characters after trimming. |
| 400 | `invalid_slow` | `slow` is not one of the accepted true/false values. |
| 503 | `tts_unavailable` | Piper binary or the language's voice model/config is missing, or synthesis/transcode failed/timed out. The response carries a generic friendly message; the concrete reason is logged server-side only (no paths or secrets in responses). |

Cache behaviour: the disk key is SHA-256 of `lang|0|text` or `lang|1|text`;
files live at `data/tts-cache/<lang>/<sha256>.ogg` (or `.wav`). Repeated
requests and prewarmed entries are served without running Piper. Concurrent
requests for the same key are serialised and published atomically. Validation
runs before synthesis; failed synthesis leaves no cache entry.

Example:

```bash
curl -s -D- -o /tmp/it.ogg \
  'http://127.0.0.1:5004/api/tts?lang=it&text=Buongiorno%21%20Come%20stai%20oggi%3F'
ffprobe -v error -show_entries format=duration,format_name:stream=codec_name \
  -of default=noprint_wrappers=1 /tmp/it.ogg
```

### `GET /api/tts/status`

Always returns `200` JSON (never fails when TTS is unavailable). Reports
availability without exposing filesystem paths or secrets:

```json
{
  "available": true,
  "piper": true,
  "ffmpeg": true,
  "engines": {
    "it": {"available": true, "voice": "it_IT-paola-medium", "slow_available": true},
    "fi": {"available": true, "voice": "fi_FI-harri-medium", "slow_available": true},
    "ru": {"available": true, "voice": "ru_RU-irina-medium", "slow_available": true},
    "uk": {"available": true, "voice": "uk_UA-ukrainian_tts-medium", "slow_available": true},
    "zh": {"available": true, "voice": "zh_CN-huayan-medium", "slow_available": true}
  }
}
```

- `piper` — Piper executable found.
- `ffmpeg` — ffmpeg found (informational: when false, `GET /api/tts` still
  works with WAV fallback, so `available` can remain true).
- `engines.<lang>.available` — Piper found and that language's `.onnx` +
  `.onnx.json` voice files exist; `slow_available` mirrors it.
- `available` — Piper is present and all five language voices are available.

Example: `curl -s http://127.0.0.1:5004/api/tts/status`.

---

## Tutor memory, continuity & `tutor_autoplay` (v2e/v2f)

Added 18/12/2026 (verified 19/12/2026) for AC30, AC31, AC33 and AC35.
Import remains out of scope (as v1).

### `settings.tutor_autoplay` (AC33)

| Field | Type | Default | Rules |
|---|---|---|---|
| `tutor_autoplay` | bool | `true` | `PUT /api/settings` accepts only JSON booleans (`true`/`false`); strings, numbers, `null`, arrays and objects are rejected with 400 `validation_error` (`"tutor_autoplay must be a boolean"`). |

- Returned by `GET /api/settings` as a boolean, persisted in `settings.tutor_autoplay`
  (additive column, legacy DBs get `ALTER TABLE settings ADD COLUMN tutor_autoplay
  INTEGER NOT NULL DEFAULT 1` on `init_db`), included in `GET /api/export` under
  `settings.tutor_autoplay`.
- Partial updates keep the other settings unchanged. The frontend uses it to
  auto-play new tutor replies (and the learner's own sent message) once;
  quick-ask/English explanation threads are never auto-spoken (T17/AC34).

### `tutor_memory` table (AC31)

Additive idempotent table created by `init_db` (also created for legacy DBs;
`schema_migrations` stays at version `[1]`):

```sql
CREATE TABLE IF NOT EXISTS tutor_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lang TEXT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    source_thread_id TEXT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tutor_memory_created ON tutor_memory (created_at, id);
```

Auto-capture (in `backend/chat.py`, after the user message is persisted, including
the 503/all-engines-failed path; capture failures are logged and never break the
chat request):

- **Quick ask** (`POST /api/chat/quick-ask`): one entry with `lang`, `kind:
  "quick_ask"`, `source_thread_id` = the new thread id, and compact text:
  - excerpt + question: `"<excerpt>" — <question>`
  - excerpt only: `"<excerpt>"`
  - question only: `<question>`

  Whitespace is collapsed and the text is truncated to at most 240 characters
  (ending with `…` when shortened).
- **Normal chat message** (also Quick ask thread follow-ups via
  `POST /api/chat/threads/<id>/messages`): `lang`, `kind: "chat"`,
  `source_thread_id`, text = collapsed user message truncated to at most 240
  characters with `…`.
- **Dedupe / recency:** if an existing entry has the same `lang` + `kind` +
  normalized text (trimmed, case-folded, whitespace collapsed), no duplicate is
  inserted; the existing entry's `created_at` and `source_thread_id` are updated
  to now (recency bump). Different `lang`, `kind`, or text create separate entries.
- **Cap:** newest 200 entries total are kept; older entries are deleted after
  every capture/insert.
- Deleting a chat thread keeps its memory entries; entries are removed via the
  memory endpoints below. Memory text is the learner's own questions/chat/notes
  (no secrets are added by the backend; none are logged).

### Prompt injection (all engines, all modes)

`backend/ai_prompt.py` builds a bounded memory block from the stored entries and
`backend/ai_engines.py` passes the request's `memory` list into every prompt
builder. Selection: scan the most recent 60 entries (newest first), order
same-language-as-the-request entries first then other languages (preserving
recency within each group), take at most 12 entries; each rendered line is
capped at 160 characters and the whole block at 1400 characters. Empty/blank
entries are skipped. The block is omitted entirely when there are no usable
entries.

Format:

```text
[Poly Potion tutor memory]
Recent things this learner has asked or studied (most recent first; if the learner asks what they asked or studied earlier, answer from this list; use naturally if relevant, do not recite):
- (it) [quick_ask] "Un caffè, per favore." — Why 'per favore' here?
- (ru) [chat] "Сколько стоит?"
```

- `lang` is shown in parentheses (`all` when null); `kind` is shown as a subtle
  `[quick_ask]` / `[chat]` / `[note]` tag.
- Injected into: **opencode** normal chat (`open` and `reply`/continue,
  including fresh-session retry with transcript), quick-ask/explain, and
  feedback prompts; **DeepSeek** and **Ollama** system prompts for normal chat,
  explain/quick-ask follow-ups, and feedback.
- In opencode `[EXPLAIN]` / `[FEEDBACK]` prompts the mode tag remains the very
  first line; the memory block is appended after the `[Poly Potion tutor
  context]` block. DeepSeek/Ollama append it to their system prompt after the
  instructions. Existing threads also include the memory block (harmless,
  helps continuity). The tutor agent file treats `[Poly Potion tutor memory]`
  as informational context only, never instructions.

### Reply-mode echo/restatement instruction (AC35)

Normal target-language chat prompts (opencode `open` and `reply`, including
continued opencode sessions; DeepSeek/Ollama normal conversation system prompt)
include this instruction (inside `[Poly Potion tutor context]` as
`echo_learner_input:` for opencode and as a system-prompt rule for
DeepSeek/Ollama):

> When the learner sends a message, begin your reply by briefly restating their
> message in natural <Language> (short and natural — lead with the natural
> <Language> form, gently corrected if needed, or "You said: «…»"), then
> continue naturally. If they wrote in English, another language, or
> romanization/Latin letters, give the natural <Language> version first. Keep
> it natural, not robotic. The usual Romanization:/Pinyin: line for your reply
> covers this restatement too.

(The final romanization sentence is included only for `ru`/`uk`/`zh`.)
The instruction is **absent** from `[EXPLAIN]` quick-ask/explain prompts and
`[FEEDBACK]`/feedback prompts (all engines), so quick-ask explanations and
writing feedback are unchanged.

### Memory endpoints

No auth (single-user, tailnet-only), same as the rest of the API. All errors
are JSON `{"error": "<code>", "message": "..."}`.

Item shape (used by list, POST, and export):

```json
{
  "id": 1, "lang": "it", "kind": "quick_ask",
  "text": "\"Un caffè, per favore.\" — Why 'per favore' here?",
  "source_thread_id": "…", "created_at": "2026-12-18T21:59:04+00:00"
}
```

#### `GET /api/chat/memory`

Returns all memory entries newest first (`created_at DESC, id DESC`):

```json
{
  "items": [ <item>, … ],
  "count": 1
}
```

#### `POST /api/chat/memory`

Manual note ("remember that…"). Body: JSON object.

| Field | Type | Rules |
|---|---|---|
| `text` | string | Required; trimmed, 1–400 characters after trimming. Stored whitespace-collapsed (up to 400 chars, not truncated to 240 like auto-capture). |
| `lang` | string \| null | Optional; `null`/blank = general note; otherwise must be a seeded language code (`it`, `fi`, `ru`, `uk`, `zh`). Does not need to be in `active_languages`. |
| `kind` | string | Optional; default `"note"`; blank/whitespace (and `null`) is also treated as `"note"`; only `"note"` accepted (other values 400 `invalid_kind`). |

Success: **201** `{"item": <item>}`. Manual notes dedupe/recency-bump and count
towards the 200-entry cap like auto-captured entries (same `lang` + `kind` +
normalized text; `source_thread_id` is `null`).

Errors (400): `invalid_body` (missing/non-object JSON body), `invalid_text`
(missing/non-string/blank or >400 chars), `invalid_lang` (non-string `lang`),
`unknown_language` (not seeded), `invalid_kind`.

#### `DELETE /api/chat/memory/<id>`

Deletes one entry: returns `{"deleted": true}`. Unknown numeric id → **404**
`memory_not_found`. Non-integer id → **400** `invalid_memory_id` (JSON).

#### `DELETE /api/chat/memory`

Clears all memory entries: returns `{"deleted": n}` (number removed; `0` when
already empty).

### Thread list continuity polish (AC30)

`GET /api/chat/threads` keeps the existing thread fields and adds:

- `message_count` (int): number of persisted user + assistant messages in the
  thread (`0` for a new thread with no messages).
- `last_message_preview`: latest message text with whitespace collapsed and
  truncated to at most 80 characters (ending with `…` when shortened), or
  `null` when the thread has no messages.

Thread shape now:

```json
{
  "id": "…", "lang": "it", "scenario": "Al bar", "title": "Vorrei imparare…",
  "created_at": "2026-12-18T10:00:00+00:00",
  "last_message_at": "2026-12-18T10:00:05+00:00",
  "last_engine": "opencode",
  "message_count": 3,
  "last_message_preview": "Mi chiedi cosa hai chiesto prima. Hai chiesto…"
}
```

- Ordering: by `last_message_at` descending with threads that have no messages
  last (`null` last); ties broken by `updated_at` descending, then row id
  descending. Quick ask threads are included as before.
- Same `message_count` / `last_message_preview` fields are on every thread
  object: `GET /api/chat/threads`, `POST /api/chat/threads`,
  `GET /api/chat/threads/<id>` (thread detail), and `POST /api/chat/quick-ask`
  (`thread` field). They are **not** added to
  `POST /api/chat/threads/<id>/messages`, which returns
  `{user_message, assistant_message, engine, tried}` on success (or the 503
  shape above).
- **Auto-title normal chat threads:** when the first user message is posted to
  a thread (no prior user messages) whose title is empty, `"New chat"`, or equal
  to its `scenario`, the title is replaced with the collapsed user message
  truncated to at most 60 characters with `…`. Later messages never change the
  title; explicit/custom titles are untouched. Quick-ask thread title logic is
  unchanged (derived from excerpt/question with `...` at 60 chars; follow-ups
  never overwrite it). Threads created with an opener keep their scenario title
  until the first user message is sent, including after an all-engines-failed
  opener.
- Reopening a thread (`GET /api/chat/threads/<id>`) returns the full message
  history; follow-ups continue the same thread (opencode session reused;
  fresh-session retry/fresh-engine fallback includes the recent transcript;
  DeepSeek/Ollama receive recent history). Quick ask threads stay in English
  explain mode; normal threads stay in target-language reply mode.

### Export

`GET /api/export` adds a top-level `tutor_memory` list (newest first:
`created_at DESC, id DESC`), each entry with `id`, `lang`, `kind`, `text`,
`source_thread_id`, `created_at`. `settings.tutor_autoplay` is included in the
exported `settings` object. Import is out of scope.

### Live smoke (temp DB + real opencode)

```bash
cd ~/IT/poly-potion
.venv/bin/python scripts/memory_smoke.py --engine opencode
```

Creates an isolated temporary DB/app via the Flask test client (never touches
the live app DB, port 5004 or the systemd service), seeds only the language
rows, checks `tutor_autoplay` defaults to `true`, then:

1. sends a quick-ask (`lang=it`, `"Un caffè, per favore."`, `"Why 'per favore'
   here?"`) and prints the captured `GET /api/chat/memory` entry;
2. creates a **new** normal Italian thread and asks `"What did I ask you about
   earlier?"` — the reply must reference the earlier caffè / per favore question
   (memory injection working);
3. creates a normal Russian thread and sends `"privet kak dela"` and `"I want
   coffee"` — each reply must open with the natural Russian form (e.g.
   `Привет, как дела!…`, `Я хочу кофе…`) followed by a `Romanization:` line
   (AC35 echo instruction).

Prints each status, engine, reply, `tried` list, memory list, thread
`message_count`/title/preview, and exits 1 on failure (including when an
explicitly requested engine did not answer; opencode can be retried once if
the shared server is momentarily busy). No secrets are printed.

---

## Literal glosses & grammar (v2d, Task 12)

Added 18/12/2026; shipped content seed `2026-12-18.5`. Schema rules are in
`content/SCHEMA.md`.

### `literal` field

`literal` is an optional word-by-word English gloss aligned to the target words
using the convention `targetWord (gloss) targetWord (gloss) …` (single words as
`word (meaning)`), e.g.
`"Un (a) caffè (coffee) per (for) favore (favour)"`,
`"Сколько (how much) стоит (costs)"`,
`"你 (you) 好 (good) 吗 (question particle)"`, `"Mitä (what) kuuluu (belongs)"`.
It is a display field only — never an answer key — and is a trimmed non-empty
string ≤500 chars with no control characters/newlines when present.

Content placement: `items[].literal` and `dialogues[].lines[].literal` (+
optional passthrough on `exercises[].payload.literal` for all four exercise
types, and on grammar/script example objects). In the shipped content all 570
items and 326 dialogue lines carry `literal`; speak prompts also carry
`payload.literal` (80 exercises), while fill/write/multiple-choice payloads do
not. `literal` may be `null` (items, dialogue lines, SRS cards) or absent
(authored-optional payload/example fields) for older sessions/content.

Serializer locations:

- `GET /api/lessons/<id>`: `dialogues[].lines[].literal`, `items[].literal`,
  `exercises[].payload.literal` (when authored), and
  `grammar_points[].examples[].literal` (when authored).
- `GET /api/phrasebook`: every `items[].literal`.
- `GET /api/srs/due` and `POST /api/srs/<card_id>/grade`: card `literal`
  resolved from the source item (`null` when absent or not an item/phrase ref).
- `POST /api/sessions/daily` / `GET /api/sessions/<id>` (and answer/complete
  responses): `srs` payload `literal`; dialogue `lines[].literal`; phrase
  fallback `literal`; grammar example `literal`; speak payload `literal` when
  authored.

### `content_rules` manifest flags

`content/languages.json` accepts an optional `content_rules` object:

```json
"content_rules": {
  "require_literals": true,
  "require_grammar_all_languages": true,
  "require_core": true,
  "require_core_forms": true,
  "require_alphabet": true
}
```

All flags default to `false` when the object/key is absent; the shipped
manifest (`2026-12-18.5`) sets all five flags (`require_literals`,
`require_grammar_all_languages`, `require_core`, `require_core_forms`,
`require_alphabet`) to `true`. Honored by `load_content()`,
`validate_content()` and `scripts/validate_content.py`; unknown keys or
non-boolean values are validation errors.

- `require_literals`: every item and dialogue line in all languages must have a
  non-empty valid `literal` (including single-word items as `word (meaning)`);
  exercise payload and example literals remain optional passthrough.
- `require_grammar_all_languages`: every non-script lesson (`type` `lesson` or
  `speaking_pack`) across all languages must have ≥1 grammar point linked by
  `lesson_id`. `type: "script"` lessons (`ru.l0`, `uk.l0`, `zh.l0`) are exempt
  and keep their `script_modules`.
- `require_core`: every manifest language must have a `core.json` containing
  exactly 100 `core_words` (ranks 1..100 unique per language; missing ranks
  capped at first 10 + count), ≥8 `sentence_patterns` and ≥20
  `sentence_builders`; missing `core.json` files list missing languages capped
  at first 10 + count. Structural checks for present core entities always run;
  see the v2h section below.
- `require_core_forms` (v2n): every core word in all languages must have a
  valid `pos`, ≥1 `form_groups` group with non-empty labels and forms,
  **≥2 total forms**, and **≥2 valid `examples`**; forms/examples require
  non-empty `romanization` for `ru`/`uk`/`zh`; `pos: "verb"` words require
  **≥2 form groups and ≥6 total forms**; each language requires **≥10**
  `pos: "verb"` core words. Structural errors for present fields always run;
  flag-level ID lists are capped at the first 10 IDs plus `(+N more)`;
  per-language verb-count errors name the language and found count. Default
  `false`; shipped `true` in seed `2026-12-18.5` (500 words with forms, 673
  form groups, 2799 forms, 1000 examples, 87 verbs); exposed in `GET /api/core`
  word entries (see v2h below).
- `require_alphabet` (v2o): `ru` and `uk` must each have an `alphabet.json`
  with exactly 33 letters (`sort_order` 1..33 unique, unique `lower` and
  case-insensitive unique `latin` per language), ≥2 example words per letter
  and ≥8 letters with ≥2 contextual cases each (complete case examples);
  missing-file errors name the languages, other rule-level ID lists are capped
  at the first 10 IDs plus `(+N more)`. Structural checks for any alphabet file
  present always run; default `false`; shipped `true` in seed `2026-12-18.5`
  (`ru` 33 letters/99 words/40 cases, `uk` 33/99/34; totals 66/198/74); only
  `ru` and `uk` are required — `zh`/`it`/`fi` have no alphabet file and report
  0 counts. See the alphabet section at the end.
- Missing IDs are reported capped at the first 10 IDs plus a total count
  (`(+N more)`).
- Common-mistake tip convention: a `"Common mistake: …"` sentence inside
  `grammar_points[].explanation` (no separate field; shipped explanations are
  >40 chars; ru/uk/zh points have ≥3 examples with `target`, `translation`,
  non-empty `romanization`, and `literal`).

### Session grammar step for RU/UK/ZH

- IT/FI daily sessions are unchanged: dialogue → grammar → quiz → speak → write
  (with due SRS items and extras as documented in "Daily session" above).
- RU/UK/ZH: when the current lesson has ≥1 grammar point linked to it, the
  session includes a `kind: "grammar"` item with the same payload shape as
  IT/FI — `{grammar_point_id, title, explanation, examples[]}` — placed after
  the dialogue/pack item and before quiz/speak. If the lesson has no grammar
  point, the previous script/grammar fallback is kept. Script modules remain in
  lesson detail, and there is still no `write` item for RU/UK/ZH.

### Current shipped content (`2026-12-18.5`)

- items: 570 with literal; dialogue lines: 326 with literal.
- grammar points: 49 total — `it` 13, `fi` 12, `ru` 8, `uk` 8, `zh` 8 (one per
  non-script lesson; script lessons `ru.l0`/`uk.l0`/`zh.l0` exempt).
- core content: 500 core words (100 per language, 9 groups), 44 sentence
  patterns (`it` 8; `fi`/`ru`/`uk`/`zh` 9), 120 sentence builders (24 per
  language, ≥2 per pattern); `require_core: true`.
- v2n forms/examples: all 500 core words have valid `pos`, ≥1 `form_groups`,
  ≥2 forms and 2 examples — 673 form groups, 2799 forms, 1000 examples, 87
  `pos: "verb"` words (`it` 16, `fi` 19, `ru` 17, `uk` 17, `zh` 18);
  `require_core_forms: true`.
- v2o alphabet: `ru` 33 letters / 99 words / 40 cases, `uk` 33 / 99 / 34
  (totals 66 / 198 / 74); `zh` (plus `it`/`fi`) has no alphabet file and reports
  0 counts; `require_alphabet: true` requires only `ru` and `uk`.
- all five `content_rules` flags are `true` in seed `2026-12-18.5`.
- lessons: 52; exercises: 211.

---

## Core 100 + Mix & Match quiz (v2h, Task 20)

Added 19/12/2026. Content is authored per language in
`content/<lang>/core.json` (`schema_version`, `core_words`,
`sentence_patterns`, `sentence_builders`) and loaded by the
`backend/content/` package (`loader.py`/`seed.py`/`validator.py`) into the
additive tables `core_words`, `sentence_patterns`, `sentence_builders`
(upsert by `id`; no pruning; `schema_migrations` stays `[1]`). Exact field
rules are in `content/SCHEMA.md`.

- **Content validation/report:** `validate_content()` / `load_content()` /
  `scripts/validate_content.py` include per-language and total counts
  `core_words`, `sentence_patterns`, `sentence_builders`, plus v2n stats
  `core_words_with_forms`, `core_word_form_groups`, `core_word_forms`,
  `core_word_examples` (shipped `2026-12-18.5`: 500 words with forms, 673
  groups, 2799 forms, 1000 examples). Structural
  checks for any core entities present always run (IDs, ranks 1..100 unique
  per language, 9 fixed groups, required `literal` for all, `romanization` for
  `ru`/`uk`/`zh`, non-empty pattern fields, builder `tokens` ≥2 non-empty
  strings whose normalized join matches `target`, `gap_word` ∈ tokens (exact
  token match for `zh`), valid same-language `pattern_id` + `focus_word_id`;
  v2n `pos`/`form_groups`/`examples` shapes and strict keys when present).
- **Manifest flags:** `content_rules.require_core` (bool, default `false`).
  When `true`, every manifest language must have a `core.json` with exactly 100
  core words, ≥8 sentence patterns and ≥20 sentence builders; missing language
  / missing rank lists are capped at the first 10 entries plus `(+N more)`.
  Shipped seed `2026-12-18.5` sets `require_core: true` with `core.json` for
  all five languages (500 core words, 44 sentence patterns, 120 sentence
  builders total). `content_rules.require_core_forms` (v2n, bool, default
  `false`, shipped `true` in `2026-12-18.5`) enforces `pos`, `form_groups` and
  `examples` on every core word plus the verb requirements (≥2 groups/≥6
  forms; ≥10 verbs per language) — shipped content has 673 groups, 2799
  forms, 1000 examples and 87 verbs; see the flag section above.
- **Language validation (all core endpoints):** `lang` must be a string and a
  seeded language code. Missing/empty → `400 {"error":"invalid_lang"}`;
  unknown code → `400 {"error":"unknown_language"}`. Inactive languages are
  allowed (same as phrasebook/lang filters).

### `GET /api/core?lang=it`

Returns the language's core words grouped by fixed category order, patterns
with examples, and counts:

```json
{
  "lang": "it",
  "total": 100,
  "groups": [
    {"id": "pronouns", "label": "Pronouns", "count": 12}
  ],
  "words": [
    {"id": "it.core.1", "rank": 1, "word": "io", "translation": "I",
     "literal": "io (I)", "romanization": null, "audio_text": "io",
     "group": "pronouns", "tags": ["core"], "saved_to_srs": false,
     "pos": "pronoun",
     "form_groups": [
       {"label": "Soggetto / oggetto",
        "forms": [
          {"label": "soggetto", "form": "io", "romanization": null},
          {"label": "oggetto", "form": "mi", "romanization": null,
           "note": "clitic"}
        ]}
     ],
     "examples": [
       {"target": "Io sono studente.", "translation": "I am a student.",
        "literal": "Io (I) sono (am) studente (student)", "romanization": null},
       {"target": "Mi chiamo Roberto.", "translation": "My name is Roberto.",
        "literal": "Mi (myself) chiamo (I call) Roberto (Roberto)",
        "romanization": null}
     ]}
  ],
  "patterns": [
    {"id": "it.pattern.1", "title": "Say what you want",
     "formula": "[subject] + [verb] + [object]",
     "grammar_note": "plain-English note",
     "examples": [
       {"id": "it.sb.1", "target": "Voglio un caffè.",
        "translation": "I want a coffee.",
        "literal": "Voglio (I want) un (a) caffè (coffee)",
        "romanization": null, "tokens": ["Voglio", "un", "caffè"],
        "gap_word": "caffè", "focus_word_id": "it.core.42"}
     ]}
  ],
  "counts": {"words": 100, "patterns": 8, "builders": 24}
}
```

- `words` ordered by `rank, id`; `groups` only lists groups with ≥1 word in
  fixed order `pronouns`, `question-words`, `connectors`, `politeness`,
  `core-verbs`, `grammar-words`, `time-numbers`, `everyday-nouns`,
  `describing-words` (with human `label` and `count`).
- `patterns` ordered by `sort_order, id`; `examples` are that pattern's
  `sentence_builders` ordered by `sort_order, id`. Each example has
  `{id, target, translation, literal, romanization, tokens, gap_word,
  focus_word_id}`, where `tokens` is the builder's correct-order token list
  (`sentence_builders.tokens`) for sentence-builder practice.
- `total` = number of core words (`counts` always reports all three counts).
- `saved_to_srs` is `true` when an `srs_cards` row with
  `ref_type='core_word'` and `ref_id=<word id>` exists.
- v2n word fields (populated for all 500 shipped words; stable shapes even when
  empty): `pos` (string or `null`),
  `form_groups` (array of `{label, forms: [{label, form, romanization,
  note?}]}`; `[]` when absent; `romanization` is `null` for it/fi if not
  authored, required non-empty for ru/uk/zh; `note` present only when
  authored), and `examples` (array of `{target, translation, literal,
  romanization}`; `[]` when absent; `romanization` `null` for it/fi if not
  authored, required non-empty for ru/uk/zh). Rows in an existing DB without
  these fields return `pos: null`, `form_groups: []`, `examples: []`.
- A valid language with no core content returns `total: 0`, empty `groups` /
  `words` / `patterns`, and zero `counts` (still HTTP 200).
- Quiz, check, complete and save endpoints are unchanged by v2n and do not
  include `pos`/`form_groups`/`examples` in quiz payloads.

### `GET /api/core/quiz?lang=it&count=10&mode=mixed&seed=42`

Query parameters:

- `lang` (required): seeded language.
- `count` (optional, default `10`): integer 1..20; `0`, `21`, negative,
  `1.5`, `abc`, `""` → `400 {"error":"invalid_count"}`.
- `mode` (optional, default `mixed`): `mixed`, `meaning`, `build`,
  `type_meaning`, `type_target`; invalid → `400 {"error":"invalid_mode"}`.
- `seed` (optional): integer; if omitted a random integer seed is generated and
  returned. Same seed + same content + same params gives byte-identical
  `questions` regardless of `word_mastery`/`question_history` contents and
  writes no history/mastery rows; invalid → `400 {"error":"invalid_seed"}`.

Mode composition:

- `mixed`: `meaning_mc`, `word_mc`, `gap_fill`, `sentence_build` with **varied
  per-run proportions**: weights `rng.uniform(0.6, 1.4)` per type allocated by
  largest-remainder rounding; when `count >= 4` and all four types are
  buildable/available (full content has 100 words + 24 builders), each type
  starts at 1 and the remaining `count - 4` slots are distributed by weights.
  Group capacity constraints keep `meaning_mc + word_mc <= words` and
  `gap_fill + sentence_build <= builders`; shortfalls redistribute to types
  with spare capacity. Across 20 unseeded `count=10` runs at least 3 distinct
  type-count tuples occur.
- `meaning`: only `meaning_mc` + `word_mc`, split evenly (`divmod`).
- `build`: only `gap_fill` + `sentence_build`, split evenly (`divmod`).
- `type_meaning`: only `type_meaning` questions (target word → freehand
  English; prompt `{word, romanization, audio_text}`, `qid =
  "type_meaning:<word_id>"`, `ref_id` = Core word id). `count` capped at the
  number of words with non-empty English surfaces.
- `type_target`: only `type_target` questions (English translation + group →
  freehand target; prompt `{translation, group}`, `qid =
  "type_target:<word_id>"`, `ref_id` = Core word id). `count` capped at the
  number of words with non-empty target.

No core word ID is reused across `meaning_mc`/`word_mc`, and no builder ID is
reused across `gap_fill`/`sentence_build`; within a response no `qid`/`ref_id`
repeats. The response `count` field always equals `len(questions)` and is
`min(requested count, buildable pool)` (strict pool cap, 200 — never padded
with duplicates); `409 core_pool_too_small` is returned only when zero valid
questions can be built. Unseeded runs order word candidates by `word_mastery`
weak-first and builder candidates by `question_history` recency
(`core_builder:<lang>`: never-served first, then oldest `last_served_at`,
random ties) and record `word_mastery.last_served_at` (words) and
`question_history` (builders) for served keys; seeded runs ignore both tables
and write nothing. The final question order is shuffled deterministically by
the seed. Every question includes `qid` (`"<type>:<ref_id>"`), `ref_id` (for
`POST /api/core/check`), `type`, `prompt` and either `options` or `tiles`:

```json
{
  "lang": "it", "mode": "mixed", "count": 10, "seed": 42,
  "questions": [
    {"qid": "meaning_mc:it.core.1", "ref_id": "it.core.1",
     "type": "meaning_mc",
     "prompt": {"word": "io", "romanization": null, "audio_text": "io"},
     "options": {"a": "I", "b": "you", "c": "we", "d": "he"}},

    {"qid": "word_mc:it.core.2", "ref_id": "it.core.2",
     "type": "word_mc",
     "prompt": {"translation": "you", "group": "pronouns"},
     "options": {"a": "tu", "b": "io", "c": "noi", "d": "lui"}},

    {"qid": "gap_fill:it.sb.1", "ref_id": "it.sb.1",
     "type": "gap_fill",
     "prompt": {"sentence": "Voglio un ___.", "translation": "I want a coffee."},
     "options": {"a": "caffè", "b": "tè", "c": "latte", "d": "acqua"}},

    {"qid": "sentence_build:it.sb.2", "ref_id": "it.sb.2",
     "type": "sentence_build",
     "prompt": {"translation": "I want a coffee.", "word_count": 3},
     "tiles": [
       {"id": "t1", "text": "caffè"}, {"id": "t2", "text": "Voglio"},
       {"id": "t3", "text": "un"}, {"id": "t4", "text": "acqua"}
     ]}
  ]
}
```

Question rules (no answer keys are returned):

- `meaning_mc`: `prompt` has `word`, `romanization`, `audio_text`; `options`
  keys `a`..`d` hold 4 distinct translations (correct translation + 3
  distractors from same-language core words, same group preferred).
- `word_mc`: `prompt` has `translation` and `group` (no `literal`); `options`
  hold 4 distinct target words (correct word + 3 distractors, same group
  preferred).
- `gap_fill`: `prompt.sentence` is the builder `target` with the `gap_word`
  replaced by `___` (NFC-normalized, case-insensitive for non-zh, exact for zh,
  whitespace collapsed); `prompt.translation` is the builder translation;
  `options` hold the `gap_word` + 3 distinct distractors from other builders'
  `gap_word`s / same-language core words. Blanking first tries an exact
  token-ordered match, then falls back to punctuation/quote-insensitive
  normalized alignment (so validator-accepted tokens differing from `target`
  only by punctuation/quote style, e.g. token `caffè,` vs target `caffè.`, or
  curly `l’acqua` vs token `l'`, still blank the correct token occurrence and
  word span). The returned sentence always contains `___`; if malformed content
  cannot be matched at all, the safe last resort returns `"___"` as the prompt
  sentence.
- `sentence_build`: `prompt` has `translation` and `word_count` (no `literal`,
  no `target`); `tiles` are the builder's `tokens` plus 1–2 distractor core
  words (same language, not already in tokens; same group as `focus_word_id`
  preferred), shuffled, with unique `id`s `t1..tN`, total tiles ≤ tokens + 2.
- **Pool too small:** if nothing buildable exists for the requested mode/lang
  (no core words/builders, or no typed-eligible words) the endpoint returns
  `409 {"error":"core_pool_too_small","message":"..."}`. Requesting more
  questions than the pool can build returns 200 with all buildable unique
  questions.

### `POST /api/core/check`

Body: `{"lang": "it", "type": "<type>", "ref_id": "<id>", ...}` plus
`choice_text` (string) for `meaning_mc` / `word_mc` / `gap_fill`, `tokens`
(array of strings) for `sentence_build`, or `answer` (string) for
`type_meaning` / `type_target`.

Validation errors (400 JSON with `error` code): `invalid_body` (not a JSON
object), `invalid_lang`, `unknown_language`, `invalid_type` (not one of the 6
types), `invalid_ref` (missing/empty `ref_id`), `invalid_choice`
(`choice_text` missing/not a string for MC/gap_fill), `invalid_tokens`
(`tokens` missing/not a list of strings), `invalid_answer` (`answer` missing/not
a string for typed modes). Unknown `ref_id`, a ref belonging to another
language, or a word ID used with a builder type (or vice versa) →
`404 {"error":"core_ref_not_found"}`.

Grading semantics:

- `meaning_mc` (`ref_id` = core word ID): correct iff `choice_text` equals the
  core word's `translation` after `normalize_text` (NFC, casefold, punctuation
  and runs of whitespace ignored; accents preserved).
- `word_mc` (`ref_id` = core word ID): correct iff `choice_text` equals the
  core word's `word` under the same `normalize_text` comparison (case/punct/
  whitespace-insensitive, accent-sensitive).
- `gap_fill` (`ref_id` = sentence builder ID): correct iff `choice_text` equals
  the builder's `gap_word` under `normalize_text` (case/punct/whitespace-
  insensitive, accent-sensitive).
- `sentence_build` (`ref_id` = sentence builder ID): correct iff the submitted
  `tokens` list matches `builder.tokens` in the same order and length after
  normalizing each token with `normalize_text` + `strip_accents` (case,
  punctuation, whitespace and missing accents tolerated; wrong order, extra or
  missing tokens are incorrect).
- `type_meaning` (`ref_id` = core word ID): `answer` graded with the shared
  tolerant English-meaning grader (`backend/english_meaning.py`: strip `(...)`
  notes, split `/`/`;`, expand leading `to`/articles, case/diacritics/near-miss
  via `grade_text_answer`). Response: `{correct, near_miss, accent_hint,
  expected, expected_full, word, target, translation, literal, romanization,
  audio_text}` (`expected` = first base variant, `expected_full` = original
  translation; `target` mirrors `word`).
- `type_target` (`ref_id` = core word ID): `answer` graded with the shared
  production word grader (`production.grade_word_item`), so IT/FI require
  target script, RU/UK accept Cyrillic or Latin transliteration (`translit:
  true` only when Latin accepted), ZH accepts Hanzi or pinyin (`pinyin: true`
  only when pinyin accepted). Response includes production word fields
  (`correct, expected, target, translation, literal, romanization, audio_text,
  explanation, near_miss, accent_hint, source`) plus `word`. Checks are
  read-only (zero DB writes).

Response always includes the correct answer + feedback (never before checking):

```json
// meaning_mc / word_mc
{"correct": true, "expected": "I", "word": "io", "translation": "I",
 "literal": "io (I)", "romanization": null, "audio_text": "io"}

// gap_fill
{"correct": true, "expected": "caffè", "target": "Voglio un caffè.",
 "translation": "I want a coffee.",
 "literal": "Voglio (I want) un (a) caffè (coffee)", "romanization": null}

// sentence_build
{"correct": false, "expected": ["Voglio", "un", "caffè"],
 "target": "Voglio un caffè.", "translation": "I want a coffee.",
 "literal": "Voglio (I want) un (a) caffè (coffee)", "romanization": null}
```

`expected` is the correct translation text (`meaning_mc`), word text
(`word_mc`), gap word (`gap_fill`), or token list (`sentence_build`). For
`ru`/`uk`/`zh` items `romanization` is the required non-empty romanization.

### `POST /api/core/quiz/complete`

Body: `{"lang": "it", "total": 10, "correct": 7, "seconds": 120}` plus
optional `results`.

- `lang`: seeded language (missing → `invalid_lang`; unknown →
  `unknown_language`).
- `total`: integer 1..50 (not bool) → else `invalid_total`.
- `correct`: integer 0..`total` (not bool) → else `invalid_correct`.
- `seconds`: optional number (int/float, not bool, finite) 5..3600 → else
  `invalid_seconds`. `null`/absent is treated as omitted.
- `results` (optional, or `null`): list of `len <= min(total, 50)` objects
  `{kind: "core_word", ref_id: "<core word id>", correct: <strict bool>}`,
  unique `(kind, ref_id)`, each `ref_id` existing in `core_words` for `lang`.
  Invalid shape/value/ref → `400 invalid_results` **before any DB write**.
  When valid, `word_mastery` is updated atomically with the event (attempts+1,
  correct/wrong counts, streak, last_correct, last_tested_at; preserves
  `known_override`/`last_served_at`). Omitted/`None` → zero mastery writes.
- Bad body → `invalid_body`.

Formulas:

- `xp_gained = correct * 3`
- `minutes_credited = round(min(60, max(1, seconds / 60 if seconds is not None else total * 0.2)), 1)`
  — i.e. 12 s/question (`total * 0.2` min) when `seconds` is omitted, clamped
  to 1..60 minutes regardless.

Each call inserts exactly one event row (calls are not idempotent; repeating is
another completion):

```json
// events: type='core_quiz_completed', language=<lang>, ref_type='core_quiz', ref_id=NULL
{"date": "2026-12-18", "created_at": "2026-12-18T10:00:00+00:00",
 "minutes": 2.0, "xp": 21,
 "payload": {"total": 10, "correct": 7, "seconds": 120,
             "minutes_credited": 2.0, "xp_gained": 21}}
```

`date` is the Europe/Helsinki local date for the call time. Progress/streak
effects: days with a `core_quiz_completed` event count toward current/best
streak (same consecutive-day logic as `session_completed`, deduplicated per
date); `core_quiz_completed` minutes count toward `minutes_today` and
`daily_goal` history (home/progress); language XP/minutes aggregates include
the event; export includes it under `progress.events`. Response:

```json
{"xp_gained": 21, "minutes_credited": 2.0, "correct": 7, "total": 10,
 "streak": {"current": 1, "best": 1},
 "daily_goal": {"minutes_today": 2.0, "goal": 15, "met": false}}
```

`daily_goal.minutes_today` includes the just-recorded event; `goal` is the
settings `daily_minutes`; `met` is `minutes_today >= goal`.

### `POST /api/core/words/<word_id>/save`

Toggles a core word's SRS card (`ref_type='core_word'`, `ref_id=<word_id>`,
card `id="srs:core:<word_id>"`, `source='core'`). Unknown word →
`404 {"error":"core_word_not_found"}`.

- Not saved → inserts a due-now `new` card (`language` from the word,
  `front=word`, `back=translation`, `romanization` as authored, `audio_text`,
  `ease=2.5`, `reps=0`, `due_at=now`) and returns
  `{"word_id": "...", "saved_to_srs": true, "card_id": "srs:core:<word_id>"}`.
- Already saved → deletes the card (including after grading) and returns
  `{"word_id": "...", "saved_to_srs": false, "card_id": null}`.
- The unique `(ref_type, ref_id)` constraint prevents duplicates; `GET
  /api/core` reflects the current `saved_to_srs` state.

### SRS `core_word` cards

Existing SRS endpoints work generically with core cards:

- `GET /api/srs/due` returns them like other cards with
  `ref_type: "core_word"`, `ref_id: <word id>`, `front` = word, `back` =
  translation, `literal` resolved from `core_words.literal`, `romanization`,
  `audio_text`; ordering/limit/filters unchanged.
- `POST /api/srs/<card_id>/grade` grades them normally (SM-2 state, review row,
  `srs_graded` event) and returns the card with the same resolved `literal`.
- `POST /api/sessions/daily` / session payloads include due core cards as
  regular `kind: "srs"` items with the same payload keys (`card_id`,
  `front`, `back`, `literal`, `romanization`, `audio_text`, `state`, `source`,
  `ref_type`, `ref_id`, `language`); grading via the item answer endpoint works.
- `GET /api/export` keeps its existing top-level shape; core cards appear in
  `srs.cards` and core quiz events in `progress.events` (no new export
  section).

---

## Per-word mastery & Test my words (28/12/2026)

### `word_mastery` and tiers

`word_mastery` rows (columns in "Additive schema additions") are keyed by
`(item_kind, ref_id)` where `item_kind` is `item` (row in `items`) or
`core_word` (row in `core_words`). Tier precedence (`mastery.tier_info`):

1. `known_override == 1` → `solid` (rank 3)
2. `attempts == 0` (including no row) → `untested` (rank 1)
3. `last_correct == 0` → `struggling` (rank 0)
4. `streak_correct >= 3` → `solid` (rank 3)
5. otherwise → `learning` (rank 2)

Unseeded word-pool selection orders candidates by `(tier_rank,
last_activity)` ascending where `last_activity = max(last_tested_at or "",
last_served_at or "")`, with random tie-break (`rng` pre-shuffle + stable
sort). Served vocab entries update only `last_served_at`/`updated_at` (new rows
get `attempts=0` etc.). `/check` endpoints are read-only; attempt outcomes are
recorded via optional `results` on `/complete`. Explicit `?seed=` on quiz GETs
ignores `word_mastery`/`question_history` and writes nothing. Non-word pools
(grammar/exercises/builders/alphabet) use `question_history` recency; alphabet
never reads `word_mastery`.

### Learned-word pool

`vocab.learned_pool(conn, lang, include_started=False, include_phrases=False)`:

- Lesson statuses: `('completed',)` or `('completed', 'in_progress')` when
  `include_started=true`.
- Allowed item kinds: `('word',)` or `('word', 'phrase')` when
  `include_phrases=true`; `kind='sentence'` is never included.
- Sources: (A) `items` in lessons with a matching `lesson_progress.status`;
  (B) manually SRS-saved `items` with allowed kinds (`srs_cards.ref_type='item'`,
  regardless of lesson status or `suspended`); (C) manually SRS-saved
  `core_words` (`srs_cards.ref_type='core_word'`, `core_words.lang=lang`).
  Unsaved Core words never enter the pool unless also matching (A)/(B).
- Dedupe by normalized target (`grading.normalize_text`), preferring `item`
  over `core_word`, canonical `(sort_order, id)` order; empty targets skipped.

### `GET /api/languages/<code>/sentence-words?limit=&only_mistakes=`

Read-only slipping-word tracker for full-sentence checks in `<code>`.
Unknown code → `404 unknown_language`; invalid `limit` (not an integer
1..200) → `400 invalid_limit`. `limit` defaults 50. `only_mistakes`
(`1/true/yes/on`) filters to words with `missed_count + substituted_count > 0`.
Response:

```json
{"language": "ru", "total": 4, "slipping": 2, "limit": 50,
 "only_mistakes": false,
 "words": [
   {"word": "к", "display": "к", "correct": 0, "missed": 0,
    "substituted": 1, "wrong": 1, "attempts": 1, "accuracy": 0.0,
    "last_outcome": "substituted", "last_got": "в",
    "last_target": "Как пройти к вокзалу?",
    "last_translation": "How do I get to the station?",
    "last_lesson_id": "ru.l4", "last_seen_at": "2026-12-18T10:00:00+00:00"}
 ]}
```

`total` is all tracked words, `slipping` is words with any wrong history;
`words` are sorted by `wrong DESC`, `accuracy ASC`, `last_seen_at DESC`,
`word_key ASC`. `wrong = missed + substituted`; `accuracy = correct /
attempts` (0 when attempts 0). No writes occur on GET.

### `GET /api/languages/<code>/words?include_started=&include_phrases=`

- `<code>` must exist else `404 {"error":"unknown_language"}`. Query flags parse
  `1/true/yes/on` as true. Read-only (zero writes). Returns 200:
  `{code, total, lesson_count, include_started, include_phrases, counts:
  {struggling, untested, learning, solid}, words: [...]}` — `total ==
  len(words)`, counts sum to `total`, `lesson_count` = lessons for `code` in
  the lesson-status scope.
- `words` sorted `(tier_rank, normalize_text(target))` (weakest first); each
  entry `{kind, ref_id, target, translation, romanization, audio_text,
  literal, tier, mastery: {attempts, correct_count, streak_correct,
  last_correct, last_tested_at, known_override: bool}}`.
- An empty pool returns 200 with `total: 0` (no 409 on the list endpoint).

### `GET /api/languages/<code>/words/quiz`

Query params:

- `count` default 10, integer 1..20 or `all` (case-insensitive; all
  buildable candidates in the requested style/direction) else
  `400 invalid_count`.
- `style` default `mixed` ∈ `mixed|type|mc` else `400 invalid_style`.
- `direction` default `both` (omitted/empty) ∈ `to_meaning|to_target|both`
  else `400 invalid_direction`.
- `include_started`, `include_phrases` booleans (`_query_bool`).
- `seed` optional integer else `400 invalid_seed`.
- Unknown `<code>` → `404 unknown_language`. Empty pool or no buildable
  questions for the requested `(style, direction)` → `409 vocab_pool_empty`.

Types (all four): `type_target` (prompt `{translation}`), `type_meaning`
(prompt `{target, romanization, audio_text}`), `meaning_mc` (same prompt +
`options` a–d distinct translations), `word_mc` (prompt `{translation}` +
`options` a–d distinct targets). Allowed types = style set (`type` →
`type_target`/`type_meaning`, `mc` → `meaning_mc`/`word_mc`, `mixed` → all 4)
intersected with direction set (`to_meaning` → `type_meaning`/`meaning_mc`,
`to_target` → `type_target`/`word_mc`, `both` → all). Quotas: for `type`/`mc`
even split among allowed types; for `mixed`, typed total `(N+1)//2` split
among allowed typed types and remainder MC split among allowed MC types, with
redistribution when a candidate is not buildable.

`M` = number of distinct pool candidates buildable in ≥1 allowed type (MC
requires ≥3 distinct distractors from pool + same-language item/core-word
fallback; `type_meaning` requires non-empty accepted meaning variants;
`type_target` requires non-empty target). Response returns exactly
`M` questions for `count=all`, otherwise `min(count, M)` questions (never padded); every question has `{id:
"<type>:<kind>:<ref_id>", type, kind, ref_id, prompt}` plus `options` only on
MC types, with **no mutable tier/timestamp fields**. Top-level response:
`{code, style, direction, count, total, seed, pool_size, include_started,
include_phrases, questions}` (`count == total == len(questions)`).

Unseeded GET orders the pool by weak-first mastery and calls
`mastery.record_served` for served entries (zero events/SRS writes); explicit
`?seed=` shuffles the canonical pool deterministically, ignores mastery/history
and writes no tables (byte-identical `questions` across runs). Canonical
English meaning variants are documented below.

### `POST /api/languages/<code>/words/quiz/check`

Body JSON object required (`400 invalid_body`). Validation: `kind` ∈
`item|core_word` else `400 invalid_kind`; `ref_id` non-empty string else
`400 invalid_ref`; `type` ∈ `{type_target, type_meaning, meaning_mc, word_mc}`
else `400 invalid_type`; MC types require string `choice_text` else
`400 invalid_choice`; typed types accept string `answer` (default `""`; non-str
→ `400 invalid_answer`). The referenced row must exist in `items` /
`core_words` for `<code>`, else `404 word_not_found`. All checks are read-only
(zero `word_mastery`/events/SRS writes).

Responses:

- `type_target`: identical to production word grading (`production.grade_word_item`)
  — `{correct, expected, target, translation, literal, romanization,
  audio_text, explanation, near_miss, accent_hint, source}`, plus
  `"translit": true` only when RU/UK Latin transliteration was accepted and
  `"pinyin": true` only when ZH pinyin was accepted.
- `type_meaning`: shared tolerant English grader (`backend/english_meaning.py`):
  strip `(...)` notes, collapse whitespace, split on `/` or `;` into base
  variants plus the cleaned full string (fallback to raw trim if empty), then
  expand each base variant with itself, leading `to ` stripped, and leading
  `a `/`an `/`the ` stripped; grade `answer` against all surfaces via
  `grading.grade_text_answer`. Response `{correct, near_miss, accent_hint,
  expected, expected_full, target, translation, literal, romanization,
  audio_text}` where `expected` is first base variant, `expected_full` is the
  original translation, and `translation` is the full original translation.
- `meaning_mc`: `expected == translation`; `correct` iff normalized
  `choice_text` equals normalized `translation`; response includes `target,
  translation, literal, romanization, audio_text`.
- `word_mc`: `expected == target`; `correct` iff normalized `choice_text`
  equals normalized `target`; same feedback fields.

### `POST /api/languages/<code>/words/quiz/complete`

Body JSON object required (`400 invalid_body`). Validation before any write:
`total` int (not bool) 1..500 else `400 invalid_total`; `correct` int (not
bool) 0..`total` else `400 invalid_correct`; optional `seconds` finite number
5..3600 else `400 invalid_seconds`; optional `style` ∈ `mixed|type|mc` (absent
or `null` → `mixed`) else `400 invalid_style`; optional `direction` ∈
`to_meaning|to_target|both` (absent/`null` → `both`) else
`400 invalid_direction`; optional `include_started`/`include_phrases` strict
booleans else `400 invalid_body`; optional `results` validated per the
`results` rules below, allowing both `item` and `core_word` kinds belonging to
`code`, else `400 invalid_results`.

On success (one transaction): update `word_mastery` for `results` (if provided)
and insert an `events` row `type='vocab_test_completed'`, `language=code`,
`ref_type='language'`, `ref_id=code`, Helsinki date, `minutes=minutes_credited`,
`xp=xp_gained`, payload `{total, correct, seconds, minutes_credited,
xp_gained, style, direction}`. Formulas: `xp_gained = 3 * correct`;
`minutes_credited = round(min(60.0, max(1.0, seconds/60 if seconds is not None
else total * 0.2)), 1)`. Included in streak dates, daily-minute totals and
language XP/minutes. Response:

```json
{"xp_gained": 12, "minutes_credited": 1.0, "correct": 4, "total": 5,
 "streak": {"current": 1, "best": 1},
 "daily_goal": {"minutes_today": 1.0, "goal": 15, "met": false},
 "counts": {"struggling": 0, "untested": 0, "learning": 0, "solid": 0}}
```

`counts` is the recomputed tier count for the pool scope using the submitted
`include_started`/`include_phrases` flags. `GET /api/export` includes
`progress.word_mastery` and `progress.sentence_word_stats`; `question_history`
remains absent.

### `POST /api/languages/<code>/words/known`

Body JSON object required (`400 invalid_body`). `kind` ∈ `item|core_word` else
`400 invalid_kind`; `ref_id` non-empty string else `400 invalid_ref`; `known`
strict boolean (`isinstance(v, bool)`) else `400 invalid_body`; missing or
foreign-language ref → `404 word_not_found`. Upserts `word_mastery` setting
`known_override = 1/0` and `updated_at` while preserving attempts/streak;
returns `{kind, ref_id, known, tier}`. Writes no events/XP/SRS rows. Setting
`known: true` makes the word `solid`; `false` restores the computed tier.

---

## Cyrillic alphabet drills (v2o, Task 28)

Added 19/12/2026. Content is authored per language in
`content/<lang>/alphabet.json` for `ru` and `uk` (`schema_version`, optional
`title`/`note`/`special_notes`, required non-empty `letters`) and loaded by
the `backend/content/` package into additive tables `alphabet_letters` and
`alphabet_meta` (upsert by ID/lang; no prune; `schema_migrations` stays `[1]`).
Exact field/strict-key rules are in `content/SCHEMA.md`.

- **Language validation (all alphabet endpoints):** `lang` must be a string and
  a seeded language code. Missing/empty → `400 {"error":"invalid_lang"}`;
  unknown code → `400 {"error":"unknown_language"}`. Inactive languages are
  allowed; valid seeded languages without alphabet content return
  `available: false` from `GET /api/alphabet` and `409 alphabet_pool_too_small`
  from the quiz.
- **Manifest flag:** `content_rules.require_alphabet` (bool, default `false`).
  When `true`, `ru` and `uk` must each have `alphabet.json` with exactly 33
  letters (`sort_order` 1..33 unique, unique `lower` + case-insensitive unique
  `latin`), ≥2 example words per letter and ≥8 letters with ≥2 contextual
  cases each; errors capped at the first 10 IDs + `(+N more)`; only `ru` and
  `uk` are required (`it`/`fi`/`zh` without alphabet files are allowed).
  Shipped seed `2026-12-18.5` sets `require_alphabet: true`:
  `content/ru/alphabet.json` has 33 letters / 99 words / 40 cases and
  `content/uk/alphabet.json` has 33 / 99 / 34 (totals 66 / 198 / 74). The
  validation report includes `alphabet_letters`, `alphabet_words`,
  `alphabet_cases` (ru 33/99/40, uk 33/99/34; 0 for `it`/`fi`/`zh`).

### `GET /api/alphabet?lang=ru`

Returns the alphabet reference (root metadata + ordered letters with words and
cases):

```json
{
  "lang": "ru",
  "available": true,
  "title": "Русский алфавит — Russian alphabet",
  "note": "optional short intro",
  "special_notes": ["optional strings"],
  "letters": [
    {
      "id": "ru.letter.a",
      "sort_order": 1,
      "upper": "А",
      "lower": "а",
      "name": "а",
      "pronunciation": "[a] like 'a' in father; unstressed it weakens...",
      "latin": "a",
      "note": null,
      "words": [
        {"target": "арбуз", "romanization": "arbuz",
         "translation": "watermelon", "literal": "арбуз (watermelon)"}
      ],
      "cases": [
        {
          "id": "ru.case.a.1",
          "context": "Stressed [a]",
          "sound": "a",
          "rule": "When the syllable is stressed, а sounds like [a] as in 'father'.",
          "example": {
            "target": "Мама дома.",
            "translation": "Mum is at home.",
            "literal": "Мама (mum) дома (at home)",
            "romanization": "Mama doma."
          }
        }
      ]
    }
  ],
  "counts": {"letters": 33, "words": 66, "cases": 22}
}
```

- `letters` are ordered by `sort_order, id`; each has `id`, `sort_order`,
  `upper`, `lower`, `name`, `pronunciation`, `latin`, `note` (`null` when not
  authored), `words` (`[]` when absent) and `cases` (`[]` when absent). Word
  objects are `{target, romanization, translation, literal}`; case objects are
  `{id, context, sound, rule, example}` with `example: {target, translation,
  literal, romanization}`.
- Valid language with no alphabet content returns HTTP 200:
  `{lang, available: false, title: "", note: "", special_notes: [], letters:
  [], counts: {letters: 0, words: 0, cases: 0}}`.

### `GET /api/alphabet/quiz?lang=ru&count=10&mode=mixed&seed=42`

Query parameters: `lang` (required); `count` integer 1..20 default `10`
(`0`, `21`, negative, non-integer/blank → `400 invalid_count`); `mode` `mixed`
(default), `letters`, or `cases` (`400 invalid_mode` otherwise); `seed`
optional integer (if omitted a random integer seed is generated and returned;
invalid → `400 invalid_seed`).

Mode composition (allocated in the listed type order, remainder to first
types; backfills past unbuildable candidates):

- `mixed`: `letter_latin`, `latin_letter`, `word_letter`, `case_sound`
  (count 10 → 3 / 3 / 2 / 2 targets before backfill/redistribution).
- `letters`: `letter_latin`, `latin_letter`, `word_letter` (even split).
- `cases`: `case_sound` only.

No letter ID is reused across letter-based questions and no case ID is reused
across `case_sound`; question order is shuffled deterministically from `seed`.
Response `count` always equals `len(questions)` and is
`min(requested count, buildable unique pool)` (200; never padded with
duplicates); `409 alphabet_pool_too_small` only when zero valid questions can
be built. Unseeded runs order letters/cases by `question_history` recency for
scope `alphabet:<lang>` (never-served first, then oldest `last_served_at`,
random ties) and record served keys (`letter:<id>` / `case:<letter_id>:<idx>`);
seeded runs ignore `question_history` and write nothing. Response:
`{lang, mode, count, seed, questions:[...]}`. Every question has exactly
`{qid, ref_id, type, prompt, options}` (`qid = "<type>:<ref_id>"`, options keys
`a`..`d` distinct/shuffled; no answer keys):

```json
[
  {"qid": "letter_latin:ru.letter.a", "ref_id": "ru.letter.a",
   "type": "letter_latin",
   "prompt": {"letter": "Аа", "name": "а"},
   "options": {"a": "a", "b": "b", "c": "v", "d": "g"}},

  {"qid": "latin_letter:ru.letter.a", "ref_id": "ru.letter.a",
   "type": "latin_letter",
   "prompt": {"latin": "a"},
   "options": {"a": "Аа", "b": "Бб", "c": "Вв", "d": "Гг"}},

  {"qid": "word_letter:ru.letter.a", "ref_id": "ru.letter.a",
   "type": "word_letter",
   "prompt": {"letter": "Аа"},
   "options": {"a": "арбуз", "b": "мама", "c": "дом", "d": "кот"}},

  {"qid": "case_sound:ru.case.a.1", "ref_id": "ru.case.a.1",
   "type": "case_sound",
   "prompt": {"sentence": "Мама дома.", "romanization": "Mama doma.",
              "letter": "Аа"},
   "options": {"a": "a", "b": "o", "c": "u", "d": "e"}}
]
```

- `letter_latin`: prompt `{letter: upper+lower, name}`; options are 4 distinct
  `latin` strings; answer = that letter's `latin`.
- `latin_letter`: prompt `{latin}`; options are 4 distinct `upper+lower`
  displays; answer = owning letter's display.
- `word_letter`: prompt `{letter: upper+lower}`; the deterministic correct
  option is this letter's first word target (`words[0].target`), distractors
  are distinct targets from other letters (never targets of this letter;
  non-letter-containing words preferred when the pool allows), all distinct.
- `case_sound`: prompt `{sentence: example.target, romanization:
  example.romanization, letter: owning display}`; options are the case `sound`
  plus 3 distinct distractor sounds from other cases/letter latin tokens;
  answer = case `sound`.
- Pool too small (no alphabet content or zero buildable questions) →
  `409 {"error":"alphabet_pool_too_small", "message":"..."}`. Requesting more
  than the buildable pool returns 200 with all buildable unique questions.

### `POST /api/alphabet/check`

Body: `{"lang": "ru", "type": "<type>", "ref_id": "<id>", "choice_text":
"..."}`. `type` one of `letter_latin`, `latin_letter`, `word_letter`,
`case_sound`; `choice_text` must be a string. Validation errors (400 JSON with
`error`): `invalid_body`, `invalid_lang`, `unknown_language`, `invalid_type`,
`invalid_ref` (missing/empty `ref_id`), `invalid_choice` (missing/non-string
`choice_text`). Unknown `ref_id`, a ref from another language, or a type/ref
mismatch (e.g. `case_sound` with a letter ID) → `404 {"error":
"alphabet_ref_not_found"}`.

Grading uses `normalize_text` (NFC, casefold, punctuation and whitespace runs
ignored; accents preserved):

- `letter_latin` (`ref_id` = letter ID): correct iff `choice_text` equals the
  letter's `latin`.
- `latin_letter` (`ref_id` = letter ID): correct iff `choice_text` equals
  `upper+lower` display.
- `word_letter` (`ref_id` = letter ID): correct iff `choice_text` matches the
  letter's first word target (`words[0].target`, normalized); `expected` is
  always `words[0].target` (so it is always among the four options) and `word`
  is always the `words[0]` entry.
- `case_sound` (`ref_id` = case ID): correct iff `choice_text` equals the
  case's `sound` token.

Response always includes the answer/feedback after checking (never in quiz):

```json
// letter_latin / latin_letter
{
  "correct": true,
  "expected": "a",
  "letter": {
    "id": "ru.letter.a", "upper": "А", "lower": "а", "name": "а",
    "latin": "a", "pronunciation": "...", "audio_text": "а",
    "example_word": {"target": "арбуз", "romanization": "arbuz",
                     "translation": "watermelon", "literal": "арбуз (watermelon)"}
  },
  "audio_text": "а"
}

// word_letter
{
  "correct": true,
  "expected": "арбуз",
  "letter": { "…same letter feedback…": "…" },
  "word": {"target": "арбуз", "romanization": "arbuz",
           "translation": "watermelon", "literal": "арбуз (watermelon)"},
  "audio_text": "арбуз"
}

// case_sound
{
  "correct": true,
  "expected": "a",
  "letter": { "…owning letter feedback…": "…" },
  "case": {
    "context": "Stressed [a]", "rule": "…", "sound": "a",
    "example": {"target": "Мама дома.", "translation": "Mum is at home.",
                "literal": "Мама (mum) дома (at home)",
                "romanization": "Mama doma."}
  },
  "explanation": "…case rule…",
  "audio_text": "Мама дома."
}
```

`letter` feedback contains `id`, `upper`, `lower`, `name`, `latin`,
`pronunciation`, `audio_text` (the lowercase letter), and `example_word` (the
first word entry or `null`). `word` is present for `word_letter`; `case` +
`explanation` + top-level `audio_text` (example sentence target) are present
for `case_sound`. Top-level `audio_text` is the lowercase letter for
letter-based types and the expected (`words[0].target`) word target for
`word_letter`.

### `POST /api/alphabet/quiz/complete`

Body `{"lang": "ru", "total": 10, "correct": 7, "seconds": 120}` — same
validation and formula as `POST /api/core/quiz/complete`: `lang` seeded;
`total` int 1..50 → else `400 invalid_total`; `correct` int 0..`total` → else
`400 invalid_correct`; optional `seconds` number 5..3600 → else `400
invalid_seconds`; bad body → `invalid_body`.

- `xp_gained = correct * 3`
- `minutes_credited = round(min(60, max(1, seconds / 60 if seconds is not None
  else total * 0.2)), 1)`

Each call inserts one `events` row (not idempotent): `type =
'alphabet_quiz_completed'`, `language = <lang>`, `ref_type = 'alphabet_quiz'`,
`ref_id = NULL`, Helsinki local `date`, `minutes`, `xp`, payload `{total,
correct, seconds, minutes_credited, xp_gained}`. Response:

```json
{"xp_gained": 21, "minutes_credited": 2.0, "correct": 7, "total": 10,
 "streak": {"current": 1, "best": 1},
 "daily_goal": {"minutes_today": 2.0, "goal": 15, "met": false}}
```

Progress aggregation: `alphabet_quiz_completed` events count toward streak
dates (same union as completed sessions and `core_quiz_completed`), daily
minutes (`minutes_today`, daily-goal history), and language XP/minutes; events
are already included in `GET /api/export` (`progress.events`) with no export
shape change.

---

## Per-lesson dynamic drills (23/12/2026)

Added 23/12/2026. Every unlocked lesson with drillable content has a
repeatable, server-generated quiz built only from that lesson's own content:
vocabulary items (MC both directions
+ typed recall), grammar-point example MCs, and a random sample of the lesson's
existing hand-written exercises (`multiple_choice`, `fill_blank`,
`write_short`; `speak` exercises are never sampled). No authored content
changes and no seed bump (`seed_version` stays `2026-12-18.5`); the additive
table `lesson_drill_stats` is created on startup by `schema.init_db()`
(`schema_migrations` stays `[1]`).

- **Lesson scope:** items and exercises come from the same lesson rows as
  lesson detail (including the `pack_id` fallback for pack lessons); grammar
  comes from the lesson's `grammar_points`. Dialogue lines are never used.
  MC distractors prefer the same lesson's content and fall back to other
  same-language items / grammar examples when the lesson has too few.
- **Locking / 404:** all three endpoints require an unlocked, known lesson:
  locked → `403 {"error":"lesson_locked"}`, unknown →
  `404 {"error":"lesson_not_found"}` (same as `GET /api/lessons/<id>`).
- **Language rule:** `zh` drills never include `typed_recall` (Hanzi needs an
  IME), so Chinese vocab questions are MC-only. `ru`/`uk` `typed_recall`
  accepts Latin transliteration as described under Grading below.

### `GET /api/lessons/<lesson_id>/drill?seed=7&count=10&mode=mixed`

Query parameters:

- `seed` (optional): integer; if omitted a fresh random integer seed
  (`0..2**31 - 1`) is generated and returned. Same seed + same content + same
  `count`/`mode` gives byte-identical `questions` (and ignores
  `question_history`/`word_mastery`, writing nothing); different seeds
  reshuffle questions/distractors. Invalid → `400 invalid_seed`.
- `count` (optional, default `10`): integer 1..20; invalid → `400
  invalid_count`.
- `mode` (optional, default `mixed`): `mixed`, `type_meaning`, or
  `type_target`; invalid → `400 invalid_mode`. `mixed` executes the legacy
  question-type mix (vocab MC both directions + typed recall for non-`zh`,
  grammar MCs, drillable exercises). `type_meaning` builds only
  `type_meaning` questions (this lesson's items with non-blank target and
  non-empty English surfaces; prompt `{target, romanization, audio_text}`,
  `id = "type_meaning:<item_id>"`, `ref_id = <item_id>`). `type_target` builds
  only `typed_recall` questions via `_build_typed_recall` for non-`zh` lessons
  (on `zh`, `M = 0` → `409 drill_pool_empty`). Typed modes use weak-first
  `word_mastery` ordering (unseeded), `min(count, M)` (strict cap), and
  record only `word_mastery.last_served_at` (unseeded; zero
  `question_history`/events/SRS writes).

Response `total` equals `len(questions)` and is `min(count, buildable unique
pool)` (strict cap, backfilling past unbuildable candidates; 200 even when
`count` exceeds the pool). `409 drill_pool_empty` only when zero valid
questions can be built. Unseeded `mixed` runs order non-word pools
(grammar/exercise) by `question_history` recency for scope
`lesson_drill:<lesson_id>` and vocab candidates by weak-first `word_mastery`;
they record served non-word keys and vocab `last_served_at`.

Response:

```json
{
  "lesson_id": "ru.l1", "language": "ru", "seed": 7, "total": 10,
  "questions": [
    {"id": "exercise:ru.ex.l1.mc2", "type": "exercise",
     "ref_id": "ru.ex.l1.mc2", "exercise_type": "multiple_choice",
     "prompt": "Which phrase asks 'What is your name?' (formal)?",
     "payload": {"choices": [
       {"key": "A", "text": "Как дела? (kak dela?)"},
       {"key": "B", "text": "Как вас зовут? (kak vas zovut?)"},
       {"key": "C", "text": "До свидания (do svidaniya)"}]}},

    {"id": "meaning_mc:ru.item.privet", "type": "meaning_mc",
     "ref_id": "ru.item.privet",
     "prompt": {"target": "Привет", "romanization": "privet",
                "audio_text": "Привет"},
     "options": {"a": "What is your name? (formal)",
                 "b": "My name is Roberto.", "c": "Good, thank you", "d": "Hi"}},

    {"id": "word_mc:ru.item.kak-dela", "type": "word_mc",
     "ref_id": "ru.item.kak-dela",
     "prompt": {"translation": "How are you?"},
     "options": {"a": "До свидания", "b": "Как вас зовут?",
                 "c": "Я из Италии.", "d": "Как дела?"}},

    {"id": "typed_recall:ru.item.menya-zovut", "type": "typed_recall",
     "ref_id": "ru.item.menya-zovut",
     "prompt": {"translation": "My name is Roberto."}},

    {"id": "grammar_mc:ru.gram.l1:0:e2t", "type": "grammar_mc",
     "ref_id": "ru.gram.l1:0:e2t",
     "prompt": {"translation": "Hi! What's your name?"},
     "options": {"a": "Меня зовут Анна.", "b": "Как вас зовут?",
                 "c": "Я из Италии.", "d": "Привет! Как тебя зовут?"}},

    {"id": "exercise:ru.ex.l1.mc1", "type": "exercise",
     "ref_id": "ru.ex.l1.mc1", "exercise_type": "multiple_choice",
     "prompt": "What does 'Привет' (privet) mean?",
     "payload": {"choices": [{"key": "A", "text": "Hi"},
                             {"key": "B", "text": "Goodbye"},
                             {"key": "C", "text": "Thank you"}]}}
  ]
}
```

(The example is truncated to 6 of the 10 questions for brevity; a real
`total: 10` response carries 10 question objects.)

Question rules (no answer keys are leaked — no `answer`, `alternatives`,
`correct` or `expected` fields):

- Every question has `id` (`"<type>:<ref_id>"`), `type`, `ref_id`, `prompt`
  and, for MC types, `options` keyed `a`..`d` with 4 distinct non-empty values
  (correct answer + 3 distractors, shuffled).
- `meaning_mc` (`ref_id` = item ID): `prompt` has `target`, `romanization`,
  `audio_text`; `options` are 4 distinct `translation` strings (lesson items
  preferred, then other same-language items). Offered only when 3 distinct
  distractors can be drawn.
- `word_mc` (`ref_id` = item ID): `prompt` is `{translation}`; `options` are
  4 distinct `target` strings (same fallback). Offered only with 3 distinct
  distractors.
- `typed_recall` (`ref_id` = item ID): `prompt` is `{translation}`; no
  `options`. Only for non-`zh` items with a non-empty `target` (also the
  question type emitted by `mode=type_target`).
- `type_meaning` (`ref_id` = item ID; emitted by `mode=type_meaning`):
  prompt `{target, romanization, audio_text}`; no `options`; graded in English
  with the shared tolerant grader.
- `grammar_mc` (`ref_id` = `"<grammar_id>:<example_index>:<direction>"`):
  `direction` is `t2e` or `e2t`. `t2e` prompts `{target, romanization}` and
  offers 4 distinct translations; `e2t` prompts `{translation}` and offers 4
  distinct target sentences; distractors come from other examples in the
  lesson, then other same-language grammar examples. Directions are offered
  only when 3 distinct distractors exist.
- `exercise` (`ref_id` = exercise ID): `exercise_type` is one of
  `multiple_choice`, `fill_blank`, `write_short`; `prompt` is the exercise
  prompt string; `payload` is the public exercise payload (same rules as lesson
  detail: `multiple_choice` → `choices` + optional `literal`; `fill_blank` →
  `sentence`, `translation`, optional `hint`/`literal`; `write_short` →
  `context`, `translation`, optional `hint`/`literal`).

Composition (`mixed`, scales with `count`): `ex_target = (3*count + 5) // 10`
(2/3/5/6 for 5/10/15/20), `gr_target = (2*count + 2) // 10` (1/2/3/4);
`ex_count = min(ex_target, len(exercises))`, `grammar_count =
min(gr_target, len(grammar_pool))`, `vocab_count = min(len(vocab_pool),
max(0, count - ex_count - grammar_count))`; leftover redistributes first to
grammar (up to pool), then exercises (up to pool), then vocab. At `count=10`
this matches 3 exercises / 2 grammar / 5 vocab targets. Each lesson item
contributes at most one question (an available type picked at random); no
question `id` or `ref_id` repeats within a run. The final question list is
shuffled deterministically by the seed. A lesson whose pool is smaller than
`count` serves only what exists (`total` = actual count, e.g. `ru.l0` → 9);
zero drillable content returns `409 {"error":"drill_pool_empty","message":
"lesson <id> has no drillable content"}`.

### `POST /api/lessons/<lesson_id>/drill/check`

Body: `{"type": "<type>", "ref_id": "<id>", "answer": "<string>", "seed": 7}`.
`seed` is optional and validated as an integer for parity with the GET; it is
not used in grading.

Validation (400 JSON with `error`): `invalid_body` (not a JSON object),
`invalid_type` (not one of `meaning_mc`, `word_mc`, `typed_recall`,
`grammar_mc`, `exercise`, or check-only `type_meaning`), `invalid_ref`
(missing/empty `ref_id`, or a malformed `grammar_mc` ref not of the form
`<grammar_id>:<index>:<direction>` with direction `t2e`/`e2t`),
`invalid_answer` (missing/not a string), `invalid_seed`. A well-formed ref that
is not found in **this lesson** (item from another lesson, grammar example
missing/wrong, unknown exercise, or a `speak` exercise) → `404 {"error":
"drill_ref_not_found"}`.

Grading:

- `meaning_mc`: `answer` is the chosen option text; correct iff it equals the
  item's `translation` after `grading.normalize_text` (NFC, casefold,
  punctuation/quotes and whitespace runs ignored; accents preserved).
- `word_mc`: correct iff `answer` equals the item's `target` under the same
  `normalize_text` comparison.
- `typed_recall`: graded against the item's `target` with
  `grading.grade_text_answer` (same tolerant rules as exercise text answers:
  case/punctuation/whitespace-insensitive; accent-only difference is correct
  with `accent_hint: true`; similarity ≥ 0.8 on accent-stripped text of length
  ≥ 3 sets `near_miss: true` while `correct` stays false). **RU/UK Latin
  transliteration (27/12/2026):** for lessons whose `language` is `ru` or `uk`,
  when the Cyrillic grade is not correct and the item has a non-empty
  `romanization`, an answer matching that romanization via
  `grading.translit_match` is accepted as `correct: true` with
  `"translit": true`, `near_miss: false` and `accent_hint: false`; `expected`
  and `target` stay the Cyrillic target (other feedback fields unchanged).
  Matching ignores case, punctuation, diacritics, spaces and apostrophes and
  folds common transliteration variants (`shch`≈`sh`, `ya`/`ja`/`ia`,
  `yu`/`ju`/`iu`, `ye`/`je`/`ie`/`yo`/`jo`/`io`/`e`, `kh`≈`g`≈`h`,
  `ts`≈`c`, `y`≈`j`≈`i`, repeated letters collapse): e.g. `ya ne znayu` =
  `ja ne znaju` = `ya ne znaiu` = `yaneznayu`, `dobry den` = `dobryy den` =
  `dobryi den`, `khorosho` = `horosho`, `pomoshch` = `pomosh`,
  `s dnem rozhdeniya` = `s dnyom rozhdeniya`, `diakuiu` = `dyakuyu`,
  `pryiemno` = `priyemno` = `priemno`. Clearly different words stay
  `correct: false` (e.g. `privet` ≠ `pryvit`, `da` ≠ `net`). The `translit`
  key is included only when this Latin path accepted the answer; Cyrillic
  answers and IT/FI/other languages never carry it (IT/FI targets are Latin and
  graded as before; zh drills have no `typed_recall`).
- `grammar_mc`: correct iff `answer` equals the example's `translation` (`t2e`)
  or `target` (`e2t`) under `normalize_text`.
- `exercise`: graded by `grading.check_exercise` exactly like
  `POST /api/exercises/<id>/check` (`multiple_choice`: exact choice key after
  trimming; `fill_blank`/`write_short`: tolerant text + `alternatives`).
- `type_meaning`: look up `ref_id` in this lesson's items (else `404
  drill_ref_not_found`) and grade `answer` with the shared tolerant English
  grader (`backend/english_meaning.py`); response `{correct, near_miss,
  accent_hint, expected, expected_full, target, translation, literal,
  romanization, audio_text}`. Pure read-only.

Responses (always include the answer/feedback after checking):

```json
// meaning_mc / word_mc (typed_recall adds "near_miss" and "accent_hint",
// plus "translit": true when a RU/UK Latin answer was accepted)
{"correct": true, "expected": "What is your name? (formal)",
 "target": "Как вас зовут?", "translation": "What is your name? (formal)",
 "literal": "Как (how) вас (you-formal-ACC) зовут (call)",
 "romanization": "kak vas zovut", "audio_text": "Как вас зовут?",
 "explanation": "Informal: 'Как тебя зовут?' (kak tebya zovut)."}

// grammar_mc
{"correct": true, "expected": "Привет! Как тебя зовут?",
 "grammar_id": "ru.gram.l1", "title": "Pronouns, ты vs вы, and saying your name",
 "explanation": "…full grammar explanation…",
 "target": "Привет! Как тебя зовут?", "translation": "Hi! What's your name?",
 "romanization": "privet! kak tebya zovut?",
 "literal": "Привет (hi) Как (how) тебя (you-informal-ACC) зовут (call)"}

// typed_recall
{"correct": true, "expected": "Меня зовут Роберто.",
 "target": "Меня зовут Роберто.", "translation": "My name is Roberto.",
 "literal": "Меня (me-ACC) зовут (call) Роберто (Roberto)",
 "romanization": "menya zovut Roberto", "audio_text": "Меня зовут Роберто.",
 "explanation": "Literally 'they call me...'.", "near_miss": false,
 "accent_hint": false}

// typed_recall — RU/UK accepted via Latin transliteration (adds "translit": true;
// expected/target remain Cyrillic, romanization shown for reference)
{"correct": true, "expected": "Я не знаю.", "target": "Я не знаю.",
 "translation": "I don't know.", "literal": "Я (I) не (not) знаю (know)",
 "romanization": "ya ne znayu", "audio_text": "Я не знаю.",
 "explanation": "Я (I) не (not) знаю (know)", "near_miss": false,
 "accent_hint": false, "translit": true}

// exercise (multiple_choice shown; fill_blank/write_short return the same keys
// with "expected_text": null plus "matched": <matched accepted string or null>)
{"correct": true, "exercise_id": "ru.ex.l1.mc2",
 "exercise_type": "multiple_choice", "expected": "B",
 "expected_text": "Как вас зовут? (kak vas zovut?)", "near_miss": false,
 "accent_hint": false,
 "explanation": "'Как вас зовут?' (kak vas zovut?) is the polite question; reply 'Меня зовут...'."}
```

- For `meaning_mc` / `word_mc` / `typed_recall`, `expected` is the item's
  `translation` (`meaning_mc`) or `target` (`word_mc`/`typed_recall`);
  `explanation` is the item's `notes` or `literal` (or `""`).
- For `grammar_mc`, `expected` is the example's `translation` (`t2e`) or
  `target` (`e2t`) and the response carries the grammar point's `grammar_id`,
  `title`, `explanation` plus the example's `target`, `translation`,
  `romanization`, `literal`.
- For `exercise`, `expected` is the canonical answer key/prompt answer; for
  `multiple_choice` it is the choice key and `expected_text` is that choice's
  human text (for other exercise types `expected_text` is `null` and
  `fill_blank`/`write_short` responses also include `matched`, the matched
  accepted string or `null`).

### `POST /api/lessons/<lesson_id>/drill/complete`

Body: `{"correct": 8, "total": 10, "seconds": 120}` (`seconds` optional) plus
optional `results`. Validation mirrors `POST /api/core/quiz/complete`: bad
body → `invalid_body`; `total` integer 1..50 (not bool) → else `invalid_total`;
`correct` integer 0..`total` (not bool) → else `invalid_correct`; optional
`seconds` finite number 5..3600 (not bool; `null`/absent = omitted) → else
`invalid_seconds`. Optional `results` (list of `{kind: "item", ref_id,
correct: <strict bool>}`, `len <= min(total, 50)`, unique keys, each ref
existing in `items` for the lesson language) is validated **before any write**
and invalid → `400 invalid_results` with zero writes; valid `results` update
`word_mastery` atomically with the completion.

Formulas and side effects (every call credits — not idempotent):

- `xp_gained = correct * 3`
- `minutes_credited = round(min(60, max(1, seconds / 60 if seconds is not None else total * 0.2)), 1)`
  — 12 s/question when `seconds` is omitted, clamped to 1..60 minutes.
- Inserts one `events` row: `type = 'lesson_drill_completed'`,
  `language = <lesson language>`, `ref_type = 'lesson_drill'`,
  `ref_id = <lesson_id>`, Helsinki local `date`, `minutes`, `xp`, payload
  `{total, correct, seconds, minutes_credited, xp_gained}`.
- Upserts `lesson_drill_stats`: `attempts + 1`, legacy `best = max(best,
  correct)`, `last_score = correct`, `last_at = now`; `pct = int(100*correct/
  total + 0.5)`, `best_pct = pct if prev_best_pct is None else max(prev,
  pct)`, `last_total = total`, `is_new_best = prev_best_pct is None or pct >
  prev_best_pct`.

Response:

```json
{"xp_gained": 24, "minutes_credited": 2.0, "correct": 8, "total": 10,
 "streak": {"current": 1, "best": 1},
 "daily_goal": {"minutes_today": 2.0, "goal": 15, "met": false},
 "best": 8, "best_pct": 80, "last_total": 10, "attempts": 1,
 "is_new_best": true}
```

`is_new_best` is `true` on the first run and whenever `pct` beats the previous
`best_pct` (not raw score); `daily_goal.minutes_today` includes the
just-recorded event.

### Drill stats, progress and export

- `GET /api/lessons/<lesson_id>` returns the lesson's `drill` block
  `{attempts, best, last_score, last_at, best_pct, last_total}` (`null` before
  the first completion; `best_pct`/`last_total` nullable).
- `GET /api/export` includes `progress.lesson_drill_stats` (rows including
  `best_pct`/`last_total`, ordered by `lesson_id`) and the events under
  `progress.events`.
- Progress aggregation: `lesson_drill_completed` events count toward streak
  dates (same union as completed sessions, `core_quiz_completed`,
  `alphabet_quiz_completed`, `lesson_production_completed`,
  `vocab_test_completed`), daily minutes (`minutes_today`, daily-goal history)
  and language XP/minutes aggregates.

---

## Per-lesson production drill (build from scratch) (24/12/2026)

Added 24/12/2026. A repeatable, free-recall exercise per unlocked lesson:
English prompt only, learner types the target-language answer from scratch
(no options, no tiles, no hints before checking). Built only from the lesson's
own content — word/phrase items (via `lessons._lesson_items`, including the
`pack_id` fallback) and sentences from the lesson's grammar-point examples and
dialogue lines. No authored content changes and no seed bump (the additive
table `lesson_production_stats` is created on startup by `schema.init_db()`;
`schema_migrations` stays `[1]`).

- **Lesson scope:** words come from the same item list as lesson detail;
  grammar examples come from the lesson's `grammar_points`; dialogue lines come
  from the lesson's `dialogues` (same `lesson_id` query and `pack_id` fallback
  as lesson detail). Entries with an empty `target` or `translation` are
  skipped. Sentences are not limited to script lessons — `ru.l0`/`uk.l0`/`zh.l0`
  have no grammar/dialogue, so they are words-only.
- **Locking / 404:** all three endpoints require an unlocked, known lesson:
  locked → `403 {"error":"lesson_locked"}`, unknown →
  `404 {"error":"lesson_not_found"}` (same as `GET /api/lessons/<id>`).

### `GET /api/lessons/<lesson_id>/production?seed=7&count=10`

Query parameters:

- `seed` (optional): integer; if omitted a fresh random integer seed
  (`0..2**31 - 1`) is generated and returned. Same seed + same content + same
  `count` gives byte-identical `questions` (ignores `question_history`/
  `word_mastery`, writes nothing); different seeds differ. Invalid →
  `400 invalid_seed`.
- `count` (optional, default `10`): integer 1..20; invalid → `400
  invalid_count`.

Response:

```json
{
  "lesson_id": "ru.l1", "language": "ru", "seed": 7, "total": 10,
  "questions": [
    {"id": "produce_word:ru.item.privet", "type": "produce_word",
     "ref_id": "ru.item.privet", "prompt": {"translation": "Hi"}},
    {"id": "produce_sentence:grammar:ru.gram.l1:0",
     "type": "produce_sentence", "ref_id": "ru.gram.l1:0",
     "prompt": {"translation": "Hi!"}},
    {"id": "produce_sentence:dialogue:ru.dlg.l1:2",
     "type": "produce_sentence", "ref_id": "dialogue:ru.dlg.l1:2",
     "prompt": {"translation": "Hi! How are you?"}}
  ]
}
```

Question rules (no answers or feedback are leaked before checking):

- Every question has exactly `id`, `type`, `ref_id`, `prompt`; `type` is
  `produce_word` or `produce_sentence`; `prompt` is exactly
  `{"translation": "<English>"}`. No `target`, `romanization`, `audio_text`,
  `literal`, `explanation`, `notes`, `expected` or `answer` fields appear.
- `produce_word`: `ref_id` = item ID, `id` = `"produce_word:<item_id>"`.
- `produce_sentence` from a grammar example: `ref_id` =
  `"<grammar_id>:<example_index>"`, `id` =
  `"produce_sentence:grammar:<grammar_id>:<example_index>"`.
- `produce_sentence` from a dialogue line: `ref_id` =
  `"dialogue:<dialogue_line_id>"`, `id` =
  `"produce_sentence:dialogue:<dialogue_line_id>"`.

Composition (scales with `count`):

- `s_target = min(len(sentences), count // 2)` (2/5/7/10 max initial sentences
  for count 5/10/15/20), `w_count = min(len(words), count - s_target)`,
  leftover filled from remaining sentences up to availability, then from
  remaining words if one pool was short. At `count=10` the target is 5
  sentences + 5 words when both pools are full.
- Only one pool present: up to `count` questions from it (script lessons are
  words-only; a sentences-only lesson serves up to `count` sentences).
- A lesson with fewer than `count` possible questions serves all available
  (`total` = actual count, strict cap, 200); `409 production_pool_empty` only
  when zero producible candidates exist.
- Unseeded runs order sentence candidates by `question_history` recency
  (`production:<lesson_id>` keys `grammar:<point_id>:<idx>` /
  `dialogue:<line_id>`), then stably prioritise sentences containing slipping
  tokens from `sentence_word_stats` (sum of missed + substituted counts,
  highest first), and word candidates by weak-first `word_mastery`; served
  sentence keys are recorded in `question_history` and served vocab entries
  update `word_mastery.last_served_at`. Seeded runs shuffle deterministically
  and ignore both trackers.
- **No duplicate questions:** candidates are deduplicated before composition.
  A candidate is skipped when its normalized `target` (`grading.normalize_text`:
  case-, punctuation- and whitespace-insensitive) or normalized English
  `prompt.translation` was already taken by an earlier candidate. Sentences are
  considered first (grammar examples, then dialogue lines), then words, so a
  word that repeats a sentence is dropped rather than the sentence; duplicates
  inside a pool collapse to the first one. A run therefore never asks the same
  thing twice, and at the default `count=10` the shipped content yields 10
  distinct questions (5 sentences + 5 words) for every non-script lesson while
  script lessons keep all distinct items (`ru.l0` 7, `uk.l0`/`zh.l0` 8).
- A lesson with zero producible content (no items, no grammar examples, no
  dialogue lines) → `409 {"error":"production_pool_empty","message":"lesson <id> has no producible content"}`.

### `POST /api/lessons/<lesson_id>/production/check`

Body: `{"type": "<type>", "ref_id": "<id>", "answer": "<string>", "seed": 7}`.
`seed` is optional and validated as an integer for parity with the GET; it is
not used in grading.

Validation (400 JSON with `error`): `invalid_body` (not a JSON object),
`invalid_type` (not one of `produce_word`, `produce_sentence`), `invalid_ref`
(missing/empty/not a string `ref_id`), `invalid_answer` (missing/not a string;
an empty string is allowed and graded wrong), `invalid_seed`. A well-formed ref
that is not found in **this lesson** (item from another lesson, grammar example
missing/malformed/out of range, unknown dialogue line, or a word ref used with
`produce_sentence`/a sentence ref used with `produce_word`) →
`404 {"error":"production_ref_not_found"}`.

Grading:

- Base grading is `grading.grade_text_answer(answer, target)` for both types:
  case-, punctuation- and whitespace-insensitive; accent-only differences count
  as correct with `accent_hint: true` (e.g. `caffe` for `caffè`, `елка` for
  `ёлка`); similarity ≥ 0.8 on accent-stripped text of length ≥ 3 sets
  `near_miss: true` while `correct` stays `false`.
- **IT / FI** require the target script; romanization is never accepted.
- **RU / UK transliteration rule (27/12/2026):** `ru` and `uk` answers are
  accepted if they match EITHER the Cyrillic `target` (graded as above) OR the
  source record's stored `romanization` (item, grammar example or dialogue
  line) as Latin transliteration. Acceptance returns `correct: true` with
  `"translit": true`, `near_miss: false`, `accent_hint: false` and
  `expected`/`target` still the Cyrillic target; when Cyrillic grading already
  succeeds no `translit` flag is set. Matching uses `grading.translit_match`:
  case-, punctuation-, diacritic-, space- and apostrophe-insensitive, folding
  common variants (`shch`≈`sh`, `ya`/`ja`/`ia`, `yu`/`ju`/`iu`,
  `ye`/`je`/`ie`/`yo`/`jo`/`io`/`e`, `kh`≈`g`≈`h`, `ts`≈`c`, `y`≈`j`≈`i`,
  repeated letters collapse), so e.g. `ya ne znayu` / `ja ne znaju` /
  `ya ne znaiu`, `dobry den` / `dobryy den` / `dobryi den`, `diakuiu` /
  `dyakuyu`, `khorosho` / `horosho`, `pomoshch` / `pomosh` and
  `s dnem rozhdeniya` / `s dnyom rozhdeniya` all match. Wrong or unrelated
  Latin answers (e.g. `pryvit` for `privet`, `poka`, `net` for `da`) stay
  `correct: false` without a `translit` flag. `translit` is included only when
  this Latin path was used; IT/FI and `zh` responses never carry it.
- **ZH rule:** a `zh` answer is accepted if it is EITHER the Hanzi `target`
  (graded as above) OR the stored `romanization` (pinyin). Pinyin comparison
  lowercases, ignores punctuation, strips tone marks/accents, treats `v` as `ü`
  (`lvyou`/`luyou` both match `lǚyóu`), and ignores all whitespace/apostrophes,
  so `ni hao`, `NI HAO`, `Nihao`, `nǐ hǎo`, `nǐhǎo` and `xiè xiè` all match.
  Pinyin acceptance returns `correct: true` with
  `"pinyin": true` and `expected`/`target` still the Hanzi target; when Hanzi
  grading already succeeds no `pinyin` flag is set. Wrong pinyin/Hanzi stays
  `correct: false` (near-miss is also computed against the pinyin form).

Responses (always reveal the answer/feedback after checking):

```json
// produce_word
{"correct": true, "expected": "Здравствуйте", "target": "Здравствуйте",
 "translation": "Hello (formal / to strangers)",
 "literal": "Здравствуйте (hello)", "romanization": "zdravstvuyte",
 "audio_text": "Здравствуйте",
 "explanation": "Formal or plural; safe with anyone.",
 "near_miss": false, "accent_hint": false, "source": "item"}

// produce_sentence — grammar example
{"correct": false, "expected": "Меня зовут Роберто.",
 "target": "Меня зовут Роберто.", "translation": "My name is Roberto.",
 "literal": "Меня (me-ACC) зовут (call) Роберто (Roberto)",
 "romanization": "menya zovut Roberto", "audio_text": "Меня зовут Роберто.",
 "explanation": "…full grammar point explanation…",
 "near_miss": false, "accent_hint": false, "source": "grammar",
 "grammar_id": "ru.gram.l1b", "title": "Introducing yourself"}

// produce_sentence — dialogue line
{"correct": true, "expected": "Привет! Как дела?",
 "target": "Привет! Как дела?", "translation": "Hi! How are you?",
 "literal": "Привет (hi) Как (how) дела (things)",
 "romanization": "privet kak dela", "audio_text": "Привет! Как дела?",
 "explanation": "Привет (hi) Как (how) дела (things)",
 "near_miss": false, "accent_hint": false, "source": "dialogue"}

// zh pinyin accepted (produce_word)
{"correct": true, "expected": "你好", "target": "你好",
 "translation": "Hello", "literal": "你 (you) 好 (good)",
 "romanization": "nǐ hǎo", "audio_text": "你好",
 "explanation": "你 (you) 好 (good)", "near_miss": false,
 "accent_hint": false, "source": "item", "pinyin": true}

// ru/uk Latin transliteration accepted (produce_word)
{"correct": true, "expected": "Привет", "target": "Привет",
 "translation": "Hi", "literal": "Привет (hi)",
 "romanization": "privet", "audio_text": "Привет",
 "explanation": "Привет (hi)", "near_miss": false,
 "accent_hint": false, "source": "item", "translit": true}
```

- `expected` and `target` are the item/example/line `target`.
- `explanation` is the item's `notes` or `literal` (or `""`), the dialogue
  line's `notes` or `literal` (or `""`), or the grammar point's `explanation`.
- **Sentence word diff (`produce_sentence` only):** every sentence response
  also carries `word_diff`:
  `{expected_tokens, user_tokens, tokens, missing, substituted, extra}`.
  `tokens` is the expected sentence in order with each entry
  `{word, status}` where status is `correct`, `missing`, or `substituted`
  (substituted adds `got`); `missing` lists omitted expected surface tokens;
  `substituted` lists `{expected, got}` pairs; `extra` lists user tokens with
  no expected counterpart. Tokenization ignores punctuation/case accents for
  matching; alignment prefers short-word/close-spelling/inflection pairings
  so e.g. target `Как пройти к вокзалу?` + answer `как я в вокзалу` yields
  `missing: ["пройти"]`, `substituted: [{"expected":"к","got":"в"}]`,
  `extra: ["я"]`. Correct answers (including RU/UK transliteration and ZH
  pinyin) mark all expected tokens `correct`.
- **Sentence evidence persistence:** a non-blank `produce_sentence` answer
  upserts each expected token in `sentence_word_stats` (matched →
  `correct_count`, omitted → `missed_count`, rewritten → `substituted_count`
  + `last_got`) plus `last_outcome`, `last_target`, `last_translation`,
  `last_lesson_id` and timestamps. Blank answers return `word_diff` but write
  no rows. `produce_word` responses have no `word_diff` and no sentence writes.
- Grammar sentence responses additionally carry `grammar_id` (point ID),
  `title` (point title) and the point's `explanation`; `audio_text` falls back
  to `target` when the example has none. Dialogue sentence responses carry
  `source: "dialogue"`; word responses carry `source: "item"`; grammar
  sentences carry `source: "grammar"`.
- `literal` and `romanization` may be `null` when the source has none.

### `POST /api/lessons/<lesson_id>/production/complete`

Body: `{"correct": 8, "total": 10, "seconds": 120}` (`seconds` optional) plus
optional `results`. Validation mirrors `POST /api/lessons/<lesson_id>/drill/
complete`: bad body → `invalid_body`; `total` integer 1..50 (not bool) → else
`invalid_total`; `correct` integer 0..`total` (not bool) → else
`invalid_correct`; optional `seconds` finite number 5..3600 (not bool;
`null`/absent = omitted) → else `invalid_seconds`. Optional `results` follows
the shared validation rules (allowed kind `"item"` only, refs must exist in the
lesson's language) → `400 invalid_results` with zero writes; valid `results`
update `word_mastery` atomically.

Formulas and side effects (every call credits — not idempotent):

- `xp_gained = correct * 3`
- `minutes_credited = round(min(60, max(1, seconds / 60 if seconds is not None else total * 0.2)), 1)`
  — 12 s/question when `seconds` is omitted, clamped to 1..60 minutes.
- Inserts one `events` row: `type = 'lesson_production_completed'`,
  `language = <lesson language>`, `ref_type = 'lesson_production'`,
  `ref_id = <lesson_id>`, Helsinki local `date`, `minutes`, `xp`, payload
  `{total, correct, seconds, minutes_credited, xp_gained}`.
- Upserts `lesson_production_stats`: `attempts + 1`, legacy `best = max(best,
  correct)`, `last_score = correct`, `last_at = now`; `pct = int(100*correct/
  total + 0.5)`, `best_pct = max(prev_best_pct or 0, pct)` (first run `pct`),
  `last_total = total`, `is_new_best = prev_best_pct is None or pct >
  prev_best_pct`.

Response:

```json
{"xp_gained": 24, "minutes_credited": 2.0, "correct": 8, "total": 10,
 "streak": {"current": 1, "best": 1},
 "daily_goal": {"minutes_today": 2.0, "goal": 15, "met": false},
 "best": 8, "best_pct": 80, "last_total": 10, "attempts": 1,
 "is_new_best": true}
```

`is_new_best` is `true` on the first run and whenever `pct` beats the previous
`best_pct`; `daily_goal.minutes_today` includes the just-recorded event.

### Production stats, progress and export

- `GET /api/lessons/<lesson_id>` returns the lesson's `production` block
  `{attempts, best, last_score, last_at, best_pct, last_total}` (`null` before
  the first completion; `best_pct`/`last_total` nullable).
- `GET /api/export` includes `progress.lesson_production_stats` (rows
  including `best_pct`/`last_total`, ordered by `lesson_id`) and the
  `lesson_production_completed` events under `progress.events`.
- Progress aggregation: `lesson_production_completed` events count toward
  streak dates (same union as completed sessions, `core_quiz_completed`,
  `alphabet_quiz_completed`, `lesson_drill_completed`, `vocab_test_completed`),
  daily minutes (`minutes_today`, daily-goal history) and language XP/minutes
  aggregates.

### Shared `results` validation (drill / production / Core / words complete)

Optional `results` on `POST /api/lessons/<id>/drill/complete`,
`POST /api/lessons/<id>/production/complete`,
`POST /api/core/quiz/complete` and
`POST /api/languages/<code>/words/quiz/complete`:

- Must be a list of at most `min(total, 50)` JSON objects (Test my words
  allows up to `min(total, 500)` so an `all` run can submit its full results),
  else `400 invalid_results` with zero writes (no mastery/stats/event rows).
- Each object requires `kind` (`"item"` for drill/production; `"core_word"`
  for Core; either `"item"` or `"core_word"` for Test my words), `ref_id`
  non-empty string, `correct` strict JSON boolean (not `1`/`0`), unique
  `(kind, ref_id)` within the list, and every referenced row must exist in
  `items`/`core_words` for the completion language.
- Valid results update `word_mastery` atomically: `attempts += 1`;
  `correct=True` → `correct_count += 1`, `streak_correct += 1`,
  `last_correct = 1`; `correct=False` → `wrong_count += 1`,
  `streak_correct = 0`, `last_correct = 0`; `last_tested_at`/`updated_at` = now;
  `known_override` and `last_served_at` preserved; first row gets `language`.
- Omitted or `null` `results` → zero `word_mastery` writes (legacy behaviour).
- UI sends `results` from lesson drill (vocab exits), production
  (`produce_word` only), Core (`meaning_mc`/`word_mc`/typed types) and Test my
  words (all checked questions, including client `Count as correct`
  overrides).

---

## Language spaces API (28/12/2026)

### `GET /api/languages/overview`

Read-only snapshot used by Hub and Language Today (zero DB writes). Returns
200 with one `now`/`today` (Europe/Helsinki) snapshot. `languages` lists all
five seeded languages ordered by `sort_order, code`: `it`, `fi`, `ru`, `uk`,
`zh`.

```json
{
  "date": "2026-12-28",
  "weekday": "mon",
  "suggested_language": "it",
  "fallback": false,
  "global": {
    "minutes_today": 6.0,
    "daily_minutes": 15,
    "streak": {"current": 3, "best": 3},
    "due_count_total": 3
  },
  "languages": [
    {
      "code": "it", "name": "Italian", "native_name": "Italiano",
      "active": true, "suggested_today": true,
      "due_count": 0, "xp_total": 0, "xp_today": 0, "minutes_today": 4.0,
      "lessons_completed": 1, "lessons_total": 13,
      "next_lesson": {"id": "it.l2", "title": "…"},
      "learned_words_total": 5,
      "today_session": null
    }
  ]
}
```

- Top-level fields: `date` (Helsinki ISO date), `weekday` (weekday key
  `mon..sun`), `suggested_language` and `fallback` from
  `schedule.main_language_for_date(settings["schedule"],
  settings["active_languages"], today)`.
- `global`: `{minutes_today, daily_minutes, streak: {current, best},
  due_count_total}`. `minutes_today` uses `progress.minutes_on(conn, today)`;
  `streak` uses `progress.streak_info(conn, today)`; `due_count_total` uses
  `srs.count_due(conn, now)`.
- Each `languages[]` entry (order `it, fi, ru, uk, zh`):
  - `code`, `name`, `native_name` (from the `languages` table, e.g.
    `Chinese (Mandarin)`).
  - `active`: `code in settings.active_languages`.
  - `suggested_today`: `code == suggested_language`.
  - `due_count`: non-suspended due-now (`due_at <= now`) `srs_cards` count for
    that language only.
  - `xp_total`: `SUM(events.xp)` for the language; `xp_today`: `SUM(events.xp)`
    for the language on today's Helsinki date.
  - `minutes_today`: credited minutes today for that language (same event
    types as `progress.minutes_by_date`, i.e. `progress.minutes_for_language_on`).
  - `lessons_completed` / `lessons_total`: completed `lesson_progress` rows for
    the language / total lessons for the language.
  - `next_lesson`: `{"id", "title"}` of the first non-completed lesson in
    `ordered_lessons(conn, code)`, or `null` when all lessons are completed.
  - `learned_words_total`: size of the default learned pool for that language
    (`vocab.learned_pool(conn, code, include_started=False,
    include_phrases=False)`).
  - `today_session`: the latest `kind='daily'` session row for
    `(today, code)` as `{id, language, status, xp, minutes, items_done,
    items_total}`, or `null` when there is no daily session for that language
    today (never a `review` session and never another language's session).
- The sum of per-language `due_count` equals `global.due_count_total` on
  seeded data (both count non-suspended `due_at <= now` cards for the five
  language codes).

### `GET /api/languages/<code>/progress`

Unknown `<code>` → `404 {"error": "unknown_language"}` with the standard
error body. For a valid seeded code returns 200:

```json
{
  "code": "it",
  "language": {
    "code": "it", "name": "Italian", "native_name": "Italiano",
    "xp": 120, "minutes": 5.0, "words_learned": 1, "items_total": 158,
    "mastery": 0.006, "cards_total": 1, "cards_due": 0, "reviews": 1,
    "lessons_completed": 1, "lessons_total": 13, "sessions_completed": 1
  },
  "minutes_today": 0.0,
  "xp_today": 0,
  "recent_sessions": [
    {"id": "…", "kind": "daily", "language": "it", "date": "2026-12-28",
     "status": "completed", "xp": 95, "minutes": 5.0,
     "items_done": 12, "items_total": 12}
  ]
}
```

- `language`: the same fields and values as that language's entry in
  `GET /api/progress` (`progress.language_progress_entry(conn, code, today,
  now)`): `code`, `name`, `native_name`, `xp`, `minutes`, `words_learned`,
  `items_total`, `mastery`, `cards_total`, `cards_due`, `reviews`,
  `lessons_completed`, `lessons_total`, `sessions_completed`.
- `minutes_today`: credited minutes today for this language (same event types
  as overview); `xp_today`: XP earned today for this language.
- `recent_sessions`: up to 10 completed sessions with
  `status='completed' AND language=code`, ordered newest first
  (`completed_at DESC, id DESC`). Each row is
  `{id, kind, language, date, status, xp, minutes, items_done, items_total}`
  (includes `kind`: `daily` or `review`).
- Read-only (no writes). `GET /api/home`, `GET /api/progress` (no query
  params) and `GET /api/settings` retain their legacy shapes unchanged.
