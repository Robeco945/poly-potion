# Poly Potion content seed schema (v1 + v2h + v2n + v2o)

Content lives under `content/` in the repo and is loaded into SQLite by
`backend/content.py` (`load_content`). Seeding is idempotent and never touches
user state (SRS cards, favourites, progress, sessions, chat).

- Schema version: `1`
- Last updated: 19/12/2026 (v2o: `content/<lang>/alphabet.json` + `require_alphabet` flag)

## Files and layout

```
content/
  languages.json          # manifest: schema_version, seed_version, content_rules, languages[]
  it/*.json               # one or more seed files per language (loaded in name order)
  fi/*.json
  ru/*.json
  uk/*.json
  zh/*.json
```

Every language in `languages.json` must have a directory with at least one
`*.json` seed file. Any other subdirectory is a validation error. Each seed
file may contain any subset of the entity lists (`units`, `lessons`, `items`,
`dialogues`, `grammar_points`, `phrase_packs`, `script_modules`, `exercises`,
`core_words`, `sentence_patterns`, `sentence_builders`).
Authors can split a language across as many files as they like (e.g. `a1.json`,
`a2.json`, `salento.json`); entities are merged and cross-checked globally.

Core-100 content is authored in `content/<lang>/core.json` with top-level keys
`schema_version`, `core_words`, `sentence_patterns` and `sentence_builders`.
The loader accepts the three core lists in any seed file, but the file **must be
named `core.json`** for the `require_core` manifest rule to count it as present.

Cyrillic alphabet content is authored in `content/<lang>/alphabet.json` (ru/uk;
optional for other languages) with root keys `schema_version`, `title`, `note`,
`special_notes`, `letters`. The loader treats `alphabet.json` separately from
the generic entity seed files; the file **must be named `alphabet.json`** for
the `require_alphabet` rule to count it as present.

`content/<lang>/` files are strict: unknown top-level keys are rejected so
typos surface immediately.

## ID rules

- IDs are stable, lowercase ASCII strings matching `^[a-z0-9][a-z0-9_.:-]*$`.
- Every entity ID must start with the language code and a dot: `it.l1`,
  `fi.pack.cafe`, `zh.script.pinyin`.
- IDs are globally unique within each entity table across all files.
- Dialogue line IDs are derived (`<dialogue_id>:<seq>`, 1-based) and do not
  appear in seed files.

## Manifest — `languages.json`

| Field | Type | Required | Notes |
|---|---|---|---|
| `schema_version` | int | yes | must be `1` |
| `seed_version` | string | yes | bumped on every content release; stored in `content_meta` (shipped: `2026-12-18.5`) |
| `languages` | array | yes | language entries, in display order |
| `content_rules` | object | no | validation switches; see below (shipped manifest sets all five flags — `require_literals`, `require_grammar_all_languages`, `require_core`, `require_core_forms`, `require_alphabet`; all flags default `false` when omitted) |

Language entry:

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `code` | string | yes | — | two lowercase letters (`it`, `fi`, `ru`, `uk`, `zh`) |
| `name` | string | yes | — | English name (`Italian`) |
| `native_name` | string | yes | — | endonym (`Italiano`, `Русский`) |
| `tts_lang` | string | no | `<code>-<CODE>` | BCP-47 tag for browser TTS (`ru-RU`, `zh-CN`) |
| `has_writing` | bool | no | `true` | if `false`, `write_short` exercises are rejected and sessions have no write item |
| `romanization_required` | bool | no | `false` | if `true`, items/dialogue lines/examples/speak payloads must carry `romanization`; required for ru/uk/zh; script modules allowed only for these languages |
| `sort_order` | int | no | array index + 1 | display order |

Bundled languages: `it` (writing, no romanization), `fi` (writing, no
romanization), `ru`, `uk`, `zh` (no writing, romanization required).

### `content_rules` (optional manifest object)

```json
"content_rules": {
  "require_literals": true,
  "require_grammar_all_languages": true,
  "require_core": true,
  "require_core_forms": true,
  "require_alphabet": true
}
```

All flags default to `false` when the object or key is omitted from a minimal
seed, and are honored by `load_content()`, `validate_content()` and
`scripts/validate_content.py`. Unknown keys or non-boolean values are
validation errors. **The shipped `content/languages.json` (seed version
`2026-12-18.5`) sets all five flags (`require_literals`,
`require_grammar_all_languages`, `require_core`, `require_core_forms`,
`require_alphabet`) to `true`, and the shipped content satisfies them.**

| Key | Type | Default | When `true` |
|---|---|---|---|
| `require_literals` | bool | `false` | Every `items` entry and every dialogue line in all languages must have a non-empty valid `literal` — **including single-word items**, formatted as `word (meaning)` (e.g. `"Ciao (hello)"`, `"caffè (coffee)"`). Exercise payloads and grammar/script examples remain optional passthrough. Missing IDs are listed in the error, capped at the first 10 IDs plus a `(+N more)` count. |
| `require_grammar_all_languages` | bool | `false` | Every **non-script** lesson (`type` `lesson` or `speaking_pack`) across all languages must have at least one `grammar_points` entry linked by `lesson_id`. `type: "script"` lessons (`ru.l0`, `uk.l0`, `zh.l0`) are **exempt** from the grammar requirement (they host `script_modules`; they may still carry a grammar point). Missing lesson IDs are listed capped at the first 10 plus a count. |
| `require_core` | bool | `false` | Every language in the manifest must have a `core.json` file containing **exactly 100** `core_words` (ranks 1..100 unique per language), **at least 8** `sentence_patterns` and **at least 20** `sentence_builders`. Structural checks for any core entities that are present always run (even when the flag is `false`); this flag only adds the per-language file/count minimums. Missing-language lists and missing-rank lists are capped at the first 10 entries plus a `(+N more)` count. |
| `require_core_forms` | bool | `false` | Every core word in all languages must have a valid `pos`, at least 1 `form_groups` group with a non-empty `label` and ≥1 form, **≥2 total forms**, and **≥2 valid `examples`**; forms have non-empty `label` + `form` and required non-empty `romanization` for `ru`/`uk`/`zh`; a `pos: "verb"` word must have **≥2 form groups and ≥6 total forms**; and each language must have **≥10** `core_words` with `pos: "verb"`. Missing/invalid structural fields always fail when present; this flag adds presence/minimum checks and aggregates ID lists capped at the first 10 IDs plus a `(+N more)` count. Per-language verb-count errors name the language and found count. |
| `require_alphabet` | bool | `false` | `ru` and `uk` must each have an `alphabet.json` file with **exactly 33** letters (unique `lower` and case-insensitive unique `latin` per language), `sort_order` values **1..33 unique**, **≥2 `words`** per letter, and **≥8 letters** with **≥2 contextual `cases`** each (every case has a complete example). Missing files list missing languages; sort-order/word issues list letter IDs; both capped at the first 10 IDs plus `(+N more)`. Structural checks for any alphabet file present always run; default `false`. |

Shipped content (seed `2026-12-18.5`; v2d + v2h + v2n + v2o) with all five
flags `true`: `it` 13 grammar points, `fi` 12, `ru` 8, `uk` 8, `zh` 8 (49
total, one per non-script lesson); all 570 items and 326 dialogue lines carry
`literal` (speak prompts additionally carry optional `payload.literal`;
non-speak exercise payloads do not). The common-mistake tip is a convention,
not a separate schema field: put a `"Common mistake: …"` sentence inside
`grammar_points[].explanation` (shipped explanations are >40 chars and include
it). Core-100 content ships as `content/<lang>/core.json` for all five
languages: 500 core words (100 per language, 9 groups), 44 sentence patterns
(`it` 8; others 9) and 120 sentence builders (24 per language, ≥2 per
pattern); `require_core: true` enforces exactly 100 words, ≥8 patterns and ≥20
builders plus a `core.json` file per language. All 500 core words also carry
valid `pos`, ≥1 `form_groups` and ≥2 `examples` (totals: 500 words with forms,
673 groups, 2799 forms, 1000 examples, 87 `pos: "verb"` words — `it` 16,
`fi` 19, `ru` 17, `uk` 17, `zh` 18; verbs have ≥2 groups/≥6 forms);
`require_core_forms: true` enforces these. Cyrillic alphabet data ships as
`content/ru/alphabet.json` (33 letters, 99 words, 40 contextual cases) and
`content/uk/alphabet.json` (33/99/34; totals 66/198/74) with 18/15 letters
having ≥2 cases; `require_alphabet: true` requires only `ru` and `uk`, while
`it`, `fi` and `zh` have no `alphabet.json` and report alphabet counts `0`.

## Entities

Common conventions:

- All strings are plain UTF-8 JSON.
- Optional fields default to `""`, `[]`, `{}`, `0` or `null` as shown.
- `audio_text` is the string sent to browser TTS; for `items` it is required
  and non-empty, for dialogue lines it defaults to `target`.
- `romanization` is required and non-empty whenever the language declares
  `romanization_required: true`; otherwise it is optional/nullable.
- `literal` is an optional word-by-word English gloss aligned to the target
  words using the convention `targetWord (gloss) targetWord (gloss) …`:
  - `it`: `"Un caffè, per favore."` → `"Un (a) caffè (coffee) per (for) favore (favour)"`
  - `fi`: `"Mitä kuuluu?"` → `"Mitä (what) kuuluu (belongs)"`
  - `ru`: `"Сколько стоит?"` → `"Сколько (how much) стоит (costs)"`
  - `uk`: `"Скільки коштує?"` → `"Скільки (how much) коштує (costs)"`
  - `zh`: `"你好吗？"` → `"你 (you) 好 (good) 吗 (question particle)"`

  Single-word entries use `word (meaning)`, e.g. `"Ciao (hello)"`,
  `"caffè (coffee)"`. When present, `literal` must be a string, trimmed
  non-empty, at most 500 characters, and contain no control characters or
  newlines (leading/trailing whitespace is trimmed on load). When absent it is
  stored as `NULL` and serialized as `null`. Where allowed: `items`, dialogue
  lines, exercise `payload.literal` (all four exercise types, passthrough
  only), grammar examples and script-module examples. `require_literals: true`
  (set in the shipped manifest) enforces it on **every item and every dialogue
  line, including single-word items** (`word (meaning)`); exercise payloads
  and examples remain optional.
- `sort_order` defaults to `0`; ties break by ID.

### `units`

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | `<lang>.u*` |
| `title` | string | yes | |
| `description` | string | no | |
| `cefr` | string | no | default `"A1"` (`A0` for ru/uk/zh packs) |
| `theme` | string | no | e.g. `standard`, `salento`, `everyday-finland`, `speaking-pack` |
| `sort_order` | int | no | |

### `phrase_packs`

Situation-based groups; every item with `pack_id` becomes a phrasebook entry.

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `title` | string | yes | |
| `description` | string | no | |
| `situation` | string | yes | slug used for phrasebook filtering (`greetings`, `cafe`, ...) |
| `sort_order` | int | no | |

### `lessons`

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `unit_id` | string | yes | must exist in the same language |
| `title` | string | yes | |
| `subtitle` | string | no | |
| `type` | string | no | `lesson` (default), `speaking_pack`, or `script` |
| `cefr` | string | no | default `"A1"` |
| `pack_id` | string | no | phrase pack for `speaking_pack` lessons |
| `estimated_minutes` | int | no | default `10`, must be > 0 |
| `sort_order` | int | no | lesson order within the language is `(unit.sort_order, unit.id, lesson.sort_order, lesson.id)` and drives sequential unlock |

### `items`

Vocabulary/phrases. Items with a `pack_id` are phrasebook entries; lesson
vocabulary usually links `lesson_id` without `pack_id`.

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `kind` | string | no | `word` (default), `phrase`, `sentence` |
| `target` | string | yes | target-language text |
| `translation` | string | yes | |
| `romanization` | string | conditional | required for ru/uk/zh |
| `literal` | string | required* | word-by-word gloss; required when `content_rules.require_literals` is `true` (shipped manifest: `true`) |
| `audio_text` | string | yes | never empty |
| `tags` | string[] | no | |
| `notes` | string | no | grammar/usage hint |
| `lesson_id` | string | no | same language |
| `pack_id` | string | no | same language; makes the item a phrasebook entry |
| `situation` | string | no | defaults to the pack's `situation` when `pack_id` is set |
| `sort_order` | int | no | |

### `dialogues`

Dialogue lines are embedded in the dialogue object.

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `lesson_id` | string | no | same language |
| `pack_id` | string | no | same language |
| `title` | string | yes | |
| `description` | string | no | |
| `situation` | string | no | |
| `lines` | array | yes | non-empty |
| `sort_order` | int | no | |

Line object:

| Field | Type | Required | Notes |
|---|---|---|---|
| `speaker` | string | no | |
| `target` | string | yes | |
| `translation` | string | yes | |
| `romanization` | string | conditional | required for ru/uk/zh |
| `literal` | string | required* | word-by-word gloss; required when `content_rules.require_literals` is `true` (shipped manifest: `true`) |
| `audio_text` | string | no | defaults to `target` |
| `notes` | string | no | |

*`required*` on `literal` = required when `content_rules.require_literals` is
`true`; the shipped manifest sets it `true`, so every shipped item and
dialogue line (including single-word items as `word (meaning)`) has a
`literal`.

### `grammar_points`

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `lesson_id` | string | no | same language |
| `title` | string | yes | |
| `explanation` | string | yes | plain-language explanation; include a `"Common mistake: …"` sentence (convention, not a separate field) |
| `examples` | array | no | `{target, translation, romanization?, literal?}`; romanization required for ru/uk/zh; literal passthrough |
| `sort_order` | int | no | |

Grammar-point conventions / rules:

- Every **non-script** lesson across all five languages has ≥1 grammar point
  linked by `lesson_id` (shipped: `it` 13, `fi` 12, `ru` 8, `uk` 8, `zh` 8 =
  49; titles unique per language).
- `type: "script"` lessons (`ru.l0`, `uk.l0`, `zh.l0`) are **exempt** from the
  grammar requirement and keep their `script_modules` (lessons may still carry
  a grammar point if desired).
- Common-mistake tip: there is **no separate field**; include a
  `"Common mistake: …"` sentence inside `explanation`. Shipped explanations are
  >40 characters, and ru/uk/zh points have ≥3 examples each with `target`,
  `translation`, `romanization` (non-empty) and `literal` (enforced by
  `tests/test_content_v1.py`).

### `script_modules`

Script-reading basics for ru/uk/zh (`romanization_required: true`); rejected
for other languages.

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `lesson_id` | string | no | same language |
| `title` | string | yes | |
| `description` | string | no | |
| `sections` | array | yes | non-empty list of `{title, body, examples?}`; examples follow the grammar example shape |
| `sort_order` | int | no | |

### `exercises`

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `lesson_id` | string | no | same language |
| `item_id` | string | no | same language |
| `type` | string | yes | `multiple_choice`, `fill_blank`, `write_short`, `speak` |
| `prompt` | string | yes | |
| `payload` | object | yes* | shape depends on type (below) |
| `answer` | string | yes* | answer key; for `speak` optional if `payload.target` is set (defaults to target) |
| `alternatives` | string[] | no | accepted alternative answers (text types only) |
| `explanation` | string | no | shown only in grading responses, never in lesson/session payloads |
| `sort_order` | int | no | |

Type rules:

- `multiple_choice`: `payload.choices` is a list of at least two
  `{key, text}` objects with unique non-empty keys; `answer` must equal one of
  the keys; `alternatives` must be absent/empty.
- `fill_blank`: `payload.sentence` must contain the blank marker `___`;
  `answer` non-empty string; `alternatives` accepted. Optional
  `payload.translation`, `payload.hint`.
- `write_short`: only allowed when the language has `has_writing: true`
  (rejected for ru/uk/zh); `answer` non-empty string; optional
  `payload.context`, `payload.translation`, `payload.hint`.
- `speak`: `payload.target`, `payload.translation` and `payload.audio_text`
  are required non-empty strings; `payload.romanization` required for ru/uk/zh;
  optional `payload.hint`; `answer` defaults to `payload.target`.

All four exercise types accept an optional `payload.literal` (same validation
as other `literal` fields). It is a passthrough display field only — no strict
requirement at exercise level, even when `require_literals` is `true`.

Exercise `answer` / `alternatives` / `explanation` are never returned by
lesson or session endpoints; they are only exposed through
`POST /api/exercises/<id>/check` (or as `expected` after answering a session
item) so the frontend cannot leak them.

### `core_words` (v2h, in `core.json`)

High-frequency "Core 100" word list per language. Groups are fixed and rendered
in this order: `pronouns`, `question-words`, `connectors`, `politeness`,
`core-verbs`, `grammar-words`, `time-numbers`, `everyday-nouns`,
`describing-words`.

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | globally unique; must start `<lang>.` (convention `<lang>.core.<n>`) |
| `lang` | string | no | optional; if present must equal the language code implied by the file/language directory |
| `rank` | int | yes | 1..100 inclusive; must be unique within the language |
| `word` | string | yes | non-empty target-language word/chunk |
| `translation` | string | yes | non-empty English meaning |
| `literal` | string | yes | required non-empty word-by-word gloss; same rules as item `literal` (trimmed, ≤500 chars, no control chars/newlines) |
| `romanization` | string | conditional | required non-empty for `ru`/`uk`/`zh`; optional/nullable for `it`/`fi` |
| `audio_text` | string | yes | non-empty; sent to TTS |
| `group` | string | yes | one of the 9 groups above |
| `tags` | string[] | no | default `[]`; e.g. `["core"]` |
| `sort_order` | int | no | default `0` |
| `pos` | string | no* | part of speech; allowed: `verb`, `noun`, `adjective`, `adverb`, `pronoun`, `preposition`, `particle`, `connector`, `phrase`, `number`, `determiner`, `interjection`. Required when `require_core_forms` is `true`; absent/null → `null` in API. |
| `form_groups` | object[] | no* | shape below; required (≥1 group, ≥2 forms total; verbs ≥2 groups and ≥6 forms) when `require_core_forms` is `true`; absent/null → `[]` in API. |
| `examples` | object[] | no* | shape below; required (≥2) when `require_core_forms` is `true`; absent/null → `[]` in API. |

`*` v2n fields are validated structurally whenever present (even with the flag
`false`) and enforced for all core words when `require_core_forms: true`.

**`form_groups` shape (strict keys):**

```json
[
  {
    "label": "Presente indicativo",
    "forms": [
      {"label": "io", "form": "sono", "romanization": null, "note": "optional usage note"},
      {"label": "tu", "form": "sei", "romanization": null},
      {"label": "lui/lei", "form": "è", "romanization": null}
    ]
  }
]
```

- Group object keys: only `label` (required non-empty string) and `forms`
  (required non-empty array). Unknown keys are validation errors.
- Form entry keys: only `label` (required non-empty string), `form` (required
  non-empty string), `romanization` (required non-empty for `ru`/`uk`/`zh`;
  optional/nullable for `it`/`fi`), and optional `note` (string; empty/omitted
  is not serialized). Unknown keys are validation errors.
- The API returns forms as `{label, form, romanization, note?}` (`note` only
  when authored; `romanization` may be `null` for `it`/`fi`).

**`examples` shape (strict keys):**

```json
[
  {
    "target": "Sono studente.",
    "translation": "I am a student.",
    "literal": "Sono (I am) studente (student)",
    "romanization": null
  },
  {
    "target": "Sei stanco?",
    "translation": "Are you tired?",
    "literal": "Sei (you are) stanco (tired)",
    "romanization": null
  }
]
```

- Example keys: only `target`, `translation`, `literal`, `romanization`
  (unknown keys are validation errors). `target`/`translation` non-empty
  strings; `literal` required non-empty with the same trim/≤500/no-control/
  no-newline rules as item `literal`; `romanization` required non-empty for
  `ru`/`uk`/`zh`, optional/nullable for `it`/`fi`.
- API returns `{target, translation, literal, romanization}` with
  `romanization: null` for `it`/`fi` when absent.

**v2n authoring examples (representative, not complete seed entries):**

- **Italian (`it`)** — verb `essere` (`pos: "verb"`): `form_groups` e.g.
  `Presente indicativo` (`io sono`, `tu sei`, `lui/lei è`, `noi siamo`,
  `voi siete`, `loro sono`) and `Passato prossimo` (`io sono stato/a`,
  `tu sei stato/a`, …); `examples` like `Sono studente.` / `Sei stanco?`.
  Non-verb: `caffè` (`pos: "noun"`) with `form_groups` `[{"label":
  "Singolare / plurale","forms":[{"label":"singolare","form":"il caffè",
  "romanization":null},{"label":"plurale","form":"i caffè","romanization":null}]}]`.
- **Finnish (`fi`)** — verb `olla` (`pos: "verb"`): `Preesens` (`minä olen`,
  `sinä olet`, `hän on`, `me olemme`, `te olette`, `he ovat`), `Imperfekti`
  (`minä olin`, …), `Negatiivi` (`en ole`, `et ole`, …); chunk `minulla on`
  (`pos: "phrase"`) with `form_groups` variants `minulla on`, `sinulla on`,
  `hänellä on`, `meillä on`, `teillä on`, `heillä on` (and `minulla ei ole`).
- **Russian (`ru`)** — verb `быть` (`pos: "verb"`), romanization on every form:
  `Будущее` (`я буду` / `ya budu`, `ты будешь` / `ty budesh'`, …), `Прошедшее`
  (`я был` / `ya byl`, `я была` / `ya byla`, `оно было`, `они были`),
  `Императив` (`будь` / `bud'`, `будьте` / `bud'te`); chunk `у меня есть`
  (`pos: "phrase"`, romanization `u menya est'`) with variants `у тебя есть` /
  `u tebya est'`, `у него есть` / `u nego est'`, `у меня нет` / `u menya net`.
- **Ukrainian (`uk`)** — verb `бути` (`pos: "verb"`), romanization on every
  form: `Майбутній` (`я буду` / `ya budu`, `ти будеш` / `ty budesh`,
  `він буде` / `vin bude`, …), `Минулий` (`я був` / `ya buv`, `я була` /
  `ya bula`, `воно було`, `вони були`), `Наказовий` (`будь` / `bud`,
  `будьте` / `budte`); chunk `у мене є` (`pos: "phrase"`, romanization
  `u mene ye`) with variants `у тебе є` / `u tebe ye`, `у нього є` /
  `u n'oho ye`, `у мене немає` / `u mene nemaye`.
- **Chinese (`zh`)** — verbs do not inflect; use aspect/particle variants,
  each form with non-empty pinyin romanization, e.g. `吃` (`pos: "verb"`):
  `form_groups` `[{"label":"Aspect / particles","forms":[{"label":"plain",
  "form":"吃","romanization":"chī"},{"label":"completed","form":"吃了",
  "romanization":"chīle"},{"label":"experienced","form":"吃过",
  "romanization":"chīguo"},{"label":"ongoing","form":"吃着","romanization":
  "chīzhe"}]}]`, plus a second compound/complement group to reach ≥2 groups /
  ≥6 forms (e.g. `吃饭` / `chīfàn`, `吃完` / `chīwán`, …); chunk `一下`
  (`pos: "phrase"`) variants `一下` / `yíxià`, `一下子` / `yíxiàzi`.

### `sentence_patterns` (v2h, in `core.json`)

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | globally unique; must start `<lang>.` (convention `<lang>.pattern.<n>`) |
| `lang` | string | no | optional; if present must match the language code |
| `title` | string | yes | non-empty short title |
| `formula` | string | yes | non-empty pattern formula, e.g. `[subject] + [verb] + [object]` |
| `grammar_note` | string | yes | non-empty plain-English explanation (1–4 sentences) |
| `sort_order` | int | no | default `0` |

### `sentence_builders` (v2h, in `core.json`)

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | globally unique; must start `<lang>.` (convention `<lang>.sb.<n>`) |
| `lang` | string | no | optional; if present must match the language code |
| `pattern_id` | string | yes | must reference an existing `sentence_patterns` entry of the same language |
| `target` | string | yes | non-empty target sentence |
| `translation` | string | yes | non-empty English translation |
| `literal` | string | yes | required non-empty word-by-word gloss; same rules as item `literal` |
| `romanization` | string | conditional | required non-empty for `ru`/`uk`/`zh`; optional/nullable for `it`/`fi` |
| `tokens` | string[] | yes | at least 2 non-empty strings, trimmed on load, in correct sentence order |
| `gap_word` | string | yes | non-empty; must be one of the `tokens` (case-insensitive for `it`/`fi`/`ru`/`uk`; exact token match for `zh`) |
| `focus_word_id` | string | yes | must reference an existing `core_words` entry of the same language (semantic link; no surface match required) |
| `sort_order` | int | no | default `0` |

Token/target rule: joining `tokens` with spaces, after casefold + Unicode NFC
and removing punctuation and all whitespace, must equal `target` normalized the
same way (so `["Voglio","un","caffè"]` matches `"Voglio un caffè."`, and zh
`["我","要","咖啡"]` matches `"我要咖啡。"`). `gap_word` must match one of the
tokens; the quiz blanks that word in `target` with `___`.

### Alphabet — `alphabet.json` (v2o, ru/uk)

Cyrillic letter reference + contextual pronunciation cases, loaded from
`content/<lang>/alphabet.json` when present. Root and nested objects are
strict: unknown keys are validation errors.

Root object allowed keys:

| Field | Type | Required | Notes |
|---|---|---|---|
| `schema_version` | int | no | if present must be `1` |
| `title` | string | no | default `""`; non-string is an error |
| `note` | string | no | default `""`; non-string is an error |
| `special_notes` | string[] | no | default `[]`; if present must be a list of non-empty strings |
| `letters` | object[] | yes | non-empty list of letter entries |

Letter object allowed keys (`id, lang, sort_order, upper, lower, name, pronunciation, latin, note, words, cases`):

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | globally unique, must match ID rules and start `<lang>.` (e.g. `ru.letter.a`) |
| `lang` | string | no | optional; if present must equal the language directory code |
| `sort_order` | int | no | default `0`; required `1..33` unique when `require_alphabet: true` |
| `upper` | string | yes | single non-empty character (e.g. `А`, `Ь`, `Ъ`) |
| `lower` | string | yes | single non-empty character; unique per language (case-insensitive) |
| `name` | string | yes | non-empty letter name (e.g. `а`, `бэ`, `и краткое`) |
| `pronunciation` | string | yes | non-empty plain-English/IPA-ish pronunciation note |
| `latin` | string | yes | non-empty short romanization; unique per language (case-insensitive) |
| `note` | string | no | optional; empty/omitted stored as `NULL`/`null` |
| `words` | object[] | no* | example words; `*` required ≥2 per letter when `require_alphabet: true` |
| `cases` | object[] | no | contextual sound cases; may be empty; ≥8 letters need ≥2 when flag true |

Word object allowed keys (`target, romanization, translation, literal`), all
required non-empty strings; `target`, `romanization` and `translation` are
trimmed-checked non-empty; `literal` uses the shared rules (trimmed, ≤500
chars, no control chars/newlines). Example:
`{"target":"арбуз","romanization":"arbuz","translation":"watermelon","literal":"арбуз (watermelon)"}`.

Case object allowed keys (`id, context, sound, rule, example`), all required:
`id` unique within the language (e.g. `ru.case.a.1`), `context`/`sound`/`rule`
non-empty strings, `example` required object with allowed keys
`target, translation, literal, romanization` — all required non-empty
(`literal` shared rules). One example sentence per case. Example:

```json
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
```

`require_alphabet: true` (flag default `false`) enforces per language in
`("ru", "uk")` only: `alphabet.json` present, exactly **33 letters**,
`sort_order` values **1..33 unique**, **≥2 words** per letter, **≥8 letters
with ≥2 cases** each, and complete case examples. Languages without an
`alphabet.json` (including `zh`, `it`, `fi`) are allowed and report alphabet
counts `0`; the flag ignores them. Structural rules (`lower`/`latin`
uniqueness, strict keys, required fields, single-character `upper`/`lower`)
apply whenever an `alphabet.json` is present, even when the flag is `false`.

## Validation

`validate_content(content_path)` (used by `load_content` and
`scripts/validate_content.py`) fails with a list of all errors and writes
nothing when any of these hold:

- invalid JSON, unknown top-level keys, wrong `schema_version`
- missing/duplicate language codes, missing `seed_version`
- language directory missing files or unknown language directory
- invalid IDs, wrong language prefix, duplicate IDs
- missing `title` / `target` / `translation` / `audio_text` / `explanation`
- missing `romanization` for ru/uk/zh items, dialogue lines, examples, speak payloads
- invalid `literal` when present: non-string, empty/whitespace-only, >500 chars,
  or containing control characters/newlines (items, dialogue lines, exercise
  payloads, grammar/script examples)
- invalid `content_rules` (non-object, unknown key, non-boolean value)
- `require_literals: true` with a missing/empty `literal` on any item or
  dialogue line, including single-word items (`word (meaning)`) (error lists
  first 10 missing IDs + total count)
- `require_grammar_all_languages: true` with a non-script lesson lacking a
  grammar point linked by `lesson_id` (error lists first 10 missing lesson IDs +
  total count); `type: "script"` lessons are exempt
- `write_short` for a language without `has_writing`
- `script_modules` for a language without `romanization_required`
- unknown or cross-language references (`unit_id`, `lesson_id`, `pack_id`, `item_id`,
  `pattern_id`, `focus_word_id`)
- malformed exercise payloads (choices, answer key, `___` marker, required fields)
- core data errors (v2h): invalid/duplicate core IDs or wrong language prefix,
  `rank` outside 1..100 or duplicate within a language, invalid `group`, missing
  `word`/`translation`/`audio_text`/`literal` or invalid `literal`, missing
  `romanization` for `ru`/`uk`/`zh`, invalid `tags`; patterns missing
  `title`/`formula`/`grammar_note`; builders missing `tokens` (≥2 non-empty
  strings), joined tokens not matching `target`, missing `gap_word` or
  `gap_word` not in tokens (exact for `zh`), invalid/missing `pattern_id` or
  `focus_word_id`, missing builder `literal`/`romanization`; optional `lang`
  field not matching the language directory
- `require_core: true` with a missing `core.json` for any language, a language
  not having exactly 100 core words (missing ranks listed capped at 10 + count),
  fewer than 8 sentence patterns, or fewer than 20 sentence builders
- v2n core word forms/examples errors: invalid `pos` (when present), malformed
  `form_groups` (non-list, group/form non-object or missing/empty `label`/`form`,
  empty `forms`, unknown keys, non-string `note`), missing form `romanization`
  for `ru`/`uk`/`zh`, malformed `examples` (non-list, unknown keys, missing
  `target`/`translation`/`literal`, invalid literal, missing `romanization` for
  `ru`/`uk`/`zh`)
- `require_core_forms: true` with any core word missing/invalid `pos`, missing
  `form_groups` (<1 group), fewer than 2 total forms, a verb with fewer than 2
  form groups or fewer than 6 total forms, fewer than 2 valid `examples`, or
  any language with fewer than 10 `pos: "verb"` words (rule-level ID lists
  capped at the first 10 IDs plus `(+N more)`; verb-count errors name the
  language and found count)
- alphabet content errors (v2o): unknown keys at root/letter/word/case/example,
  invalid root/non-list `letters` or empty `letters`, invalid/duplicate/mis-prefixed
  letter IDs, missing/empty/multi-character `upper`/`lower`, missing
  `name`/`pronunciation`/`latin`, missing/invalid word fields or invalid word
  `literal`, missing/invalid case `id`/`context`/`sound`/`rule`/`example` or
  example fields, duplicate `lower` or case-insensitive `latin` within a
  language, duplicate case IDs within a language
- `require_alphabet: true` with missing `alphabet.json` for `ru` or `uk`, not
  exactly 33 letters, `sort_order` outside 1..33 / duplicate / missing values,
  fewer than 2 example words on a letter, or fewer than 8 letters with ≥2 cases
  (letter-ID lists capped at the first 10 IDs plus `(+N more)`; count and
  case-coverage errors name the language and found count)

Validation report keys added for v2n (per language and totals):
`core_words_with_forms` (core words with ≥1 form group),
`core_word_form_groups` (total form groups), `core_word_forms` (total
individual forms), `core_word_examples` (total example sentences).

Validation report keys added for v2o (per language and totals):
`alphabet_letters` (letters), `alphabet_words` (example words across letters),
`alphabet_cases` (contextual cases across letters). All three keys are present
as `0` for languages without an `alphabet.json` (including `zh`, `it`, `fi`).
Shipped seed `2026-12-18.5` totals: `core_words_with_forms=500`,
`core_word_form_groups=673`, `core_word_forms=2799`,
`core_word_examples=1000`, `alphabet_letters=66`, `alphabet_words=198`,
`alphabet_cases=74` (`ru` 33/99/40, `uk` 33/99/34).

## Loading behaviour

`load_content(content_path, db_or_conn)` validates everything first, then in a
single transaction upserts languages and all entities by ID, replaces each
dialogue's lines, preserves existing user state (`items.favourite`, SRS,
progress, sessions), and updates `content_meta` (`seed_version`,
`content_hash`, `schema_version`, `loaded_at`).

- Upsert-only: entities removed from seed files are **not** deleted from the
  database (avoids dangling user state); add an explicit cleanup migration if
  that ever matters.
- `create_app()` automatically re-seeds when `content_hash` differs from the
  database; `POST /api/admin/reseed` and `scripts/reseed.py` force a reload at
  runtime.
- The report returned by `load_content` has the shape:

```json
{
  "seed_version": "2026-12-18.5",
  "languages": {
    "it": {"units": 3, "lessons": 12, "items": 120, "dialogues": 6,
           "grammar_points": 8, "phrase_packs": 2, "script_modules": 0,
           "exercises": 48, "core_words": 100, "sentence_patterns": 8,
           "sentence_builders": 20, "core_words_with_forms": 100,
           "core_word_form_groups": 134, "core_word_forms": 584,
           "core_word_examples": 200, "alphabet_letters": 0,
           "alphabet_words": 0, "alphabet_cases": 0, "dialogue_lines": 24}
  },
  "totals": {"units": 9, "lessons": 30, "...": 0},
  "files": ["languages.json", "it/a1.json"],
  "content_hash": "…",
  "loaded_at": "2026-12-18T10:00:00+00:00"
}
```

## Minimal example file

```json
{
  "schema_version": 1,
  "units": [
    {"id": "it.u1", "title": "Primi passi", "cefr": "A1", "sort_order": 1}
  ],
  "lessons": [
    {"id": "it.l1", "unit_id": "it.u1", "title": "Ciao!", "type": "lesson"}
  ],
  "phrase_packs": [
    {"id": "it.pack.greetings", "title": "Saluti", "situation": "greetings"}
  ],
  "items": [
    {"id": "it.item.ciao", "kind": "word", "target": "Ciao",
     "translation": "Hello", "literal": "Ciao (hello)",
     "audio_text": "Ciao", "lesson_id": "it.l1"},
    {"id": "it.item.buongiorno", "kind": "phrase", "target": "Buongiorno",
     "translation": "Good morning", "literal": "Buongiorno (good morning)",
     "audio_text": "Buongiorno", "pack_id": "it.pack.greetings"}
  ],
  "exercises": [
    {
      "id": "it.ex.l1.mc", "lesson_id": "it.l1", "type": "multiple_choice",
      "prompt": "What does 'Ciao' mean?",
      "payload": {"choices": [{"key": "A", "text": "Hello"}, {"key": "B", "text": "Bye"}]},
      "answer": "A",
      "explanation": "'Ciao' means hello."
    }
  ]
}
```
