# Poly Potion — course content (v1 + v2d + v2h + v2n + v2o)

- Last updated: 28/12/2026
- Seed version: `2026-12-18.5` (schema version `1`, see `content/SCHEMA.md`)
- **Content directory unchanged in the 28/12/2026 release:** nothing inside
  `content/` (including `content/SCHEMA.md`) was modified; `seed_version` and
  the content hash stay `2026-12-18.5` and no live auto-reseed fires.
- Authoring: hand-written seed files committed under `content/`; no runtime
  generation, no placeholder seed remains.
- Languages: Italian (`it`), Finnish (`fi`), Russian (`ru`), Ukrainian (`uk`),
  Chinese/Mandarin (`zh`, simplified hanzi + pinyin).

## What ships

Content lives in `content/<lang>/*.json` (Core-100 data in
`content/<lang>/core.json`; Cyrillic alphabet data in
`content/{ru,uk}/alphabet.json`). Seed files are validated globally by the
`backend/content/` package and loaded idempotently (upsert by ID) into SQLite;
user state (SRS, favourites, progress, sessions, chat) is never touched by
seeding.

## Code layout: `backend/content/` package and `backend/languages/` profiles

- **`content/`** is the JSON data directory described in this document;
  **`backend/content/`** is the Python validator/loader/seed package split out
  of the old `backend/content.py` (the file is removed):
  - `backend/content/__init__.py` re-exports the public interface (constants,
    `ContentValidationError`, `parse_and_validate`, `validate_content`,
    `content_hash`, `read_seed_meta`, `load_content`) so existing imports keep
    working.
  - `loader.py` — `content_hash`, `read_seed_meta`, `load_content` (validates
    fully before writing, then upserts in one transaction).
  - `validator.py` — global schema/rule validation (`parse_and_validate`,
    `validate_content`, count helpers and rule constants).
  - `seed.py` — `_apply` upsert implementation for all content tables.
- **`backend/languages/`** replaces scattered per-language branches with
  profiles (`base.py` dataclass `LanguageProfile`; `registry.py` with
  `get_profile(code)` and `all_profiles()` in order `it, fi, ru, uk, zh`;
  `__init__.py` re-exports; `it.py`, `fi.py`, `ru.py`, `uk.py`, `zh.py`):

| Language | `has_writing` | `romanization_required` | `accepts_latin_translit` | `accepts_pinyin` | `has_alphabet` | `typed_recall_allowed` | Level hint / persona |
|---|---|---|---|---|---|---|---|
| `it` | true | false | false | false | false | true | A1 → conversational B1; Squinzano/Salento family warmth allowed |
| `fi` | true | false | false | false | false | true | A2–B1 everyday life in Finland |
| `ru` | false | true | true | false | true | true | A0 speaking/listening; Cyrillic + `Romanization` line |
| `uk` | false | true | true | false | true | true | A0 speaking/listening; Cyrillic + `Romanization` line |
| `zh` | false | true | false | true | false | false | A0 speaking/listening; simplified hanzi + `Pinyin` line with tone marks |

  Each profile also carries `name`, `native_name`, `level_hint`,
  `romanization` label and `level_instructions`; `prompt_dict()` feeds the AI
  prompt builder. Consumers use profile flags: drill typed-recall exclusion
  (`typed_recall_allowed`, so `zh` has no `typed_recall`), production/vocab
  transliteration & pinyin acceptance (`accepts_latin_translit`,
  `accepts_pinyin`), session writing exercises (`has_writing`), alphabet
  availability (`has_alphabet`, also content manifest
  `romanization_required`/`has_writing`). Prompt strings and grading outputs
  remain byte-identical to the previous release.
- **Content rules** remain as documented below: `content/languages.json` sets
  `require_literals`, `require_grammar_all_languages`, `require_core`,
  `require_core_forms` and `require_alphabet` all to `true`; `content/` was not
  edited in this release.

| Language | Units | Lessons | Phrase packs | Items | Dialogues (lines) | Grammar points | Script modules | Exercises | Core words | Patterns | Builders | Core forms (words/groups/forms/examples) | Alphabet (letters/words/cases) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Italian (`it`) | 4 | 13 | 4 | 158 | 13 (98) | 13 | 0 | 55 | 100 | 8 | 24 | 100 / 134 / 584 / 200 | — |
| Finnish (`fi`) | 3 | 12 | 3 | 149 | 12 (84) | 12 | 0 | 48 | 100 | 9 | 24 | 100 / 147 / 660 / 200 | — |
| Russian (`ru`) | 9 | 9 | 8 | 87 | 8 (48) | 8 | 1 | 36 | 100 | 9 | 24 | 100 / 137 / 478 / 200 | 33 / 99 / 40 |
| Ukrainian (`uk`) | 9 | 9 | 8 | 88 | 8 (48) | 8 | 1 | 36 | 100 | 9 | 24 | 100 / 137 / 480 / 200 | 33 / 99 / 34 |
| Chinese (`zh`) | 9 | 9 | 8 | 88 | 8 (48) | 8 | 1 | 36 | 100 | 9 | 24 | 100 / 118 / 597 / 200 | — |
| **Totals** | **34** | **52** | **31** | **570** | **49 (326)** | **49** | **3** | **211** | **500** | **44** | **120** | **500 / 673 / 2799 / 1000** | **66 / 198 / 74** |

v2n forms/examples ship on all 500 core words with **87 verbs** total (`it` 16,
`fi` 19, `ru` 17, `uk` 17, `zh` 18). Alphabet data ships for `ru` (33 letters,
99 example words, 40 contextual cases) and `uk` (33 / 99 / 34); `it`, `fi` and
`zh` have no alphabet file and report alphabet counts `0`; `require_alphabet`
requires only `ru` and `uk`.

Exercise type breakdown:

- `it` (55): 15 multiple choice, 13 fill-in-blank, 13 write-short, 14 speak
- `fi` (48): 12 multiple choice, 12 fill-in-blank, 12 write-short, 12 speak
- `ru` / `uk` / `zh` (36 each): 18 multiple choice, 18 speak (no `write_short`)

Of the items, 49 Italian, 30 Finnish and 80 per ru/uk/zh are phrasebook entries
(items with `pack_id`); the rest are lesson vocabulary.

## v2d add-on — literal glosses + grammar for all languages (shipped in `2026-12-18.2`; carried in current `2026-12-18.5`)

The v2d backend (Task 12) and content pass (T13) shipped in seed `2026-12-18.2`
(carried in the current `2026-12-18.5`). The shipped content satisfies
`require_literals` and `require_grammar_all_languages` (alongside the v2h/v2n/v2o
flags below):

```json
"content_rules": {
  "require_literals": true,
  "require_grammar_all_languages": true,
  "require_core": true,
  "require_core_forms": true,
  "require_alphabet": true
}
```

**What ships (v2d):**

- `literal` on **all 570 items** and **all 326 dialogue lines** across all 5
  languages, including single-word items as `word (meaning)`. Speak prompts
  also carry optional `payload.literal` (80 speak exercises); `fill_blank`,
  `write_short` and `multiple_choice` payloads deliberately carry no
  `literal` (payload literals remain optional schema passthrough).
- Grammar points: **IT 13**, **FI 12**, **RU 8**, **UK 8**, **ZH 8** = **49
  total** — every non-script lesson across all languages has ≥1 grammar point
  linked by `lesson_id`. `type: "script"` lessons (`ru.l0`, `uk.l0`, `zh.l0`)
  are exempt from the grammar requirement and keep their `script_modules`.
- Every RU/UK/ZH grammar point has a unique title per language, a
  plain-English `explanation` (>40 chars) containing a `"Common mistake: …"`
  sentence (convention inside `explanation`; no separate field), and ≥3
  examples each with `target`, `translation`, non-empty `romanization` and
  `literal`.
- Validation enforces the rules: missing `literal` on any item/dialogue line,
  or a non-script lesson without a grammar point, fails `validate_content.py`
  and `load_content()` (error lists first 10 missing IDs + total count).
- Runtime behaviour: API responses include `literal` in lesson detail
  (dialogue lines, items, exercise payloads, grammar examples), phrasebook list
  items, SRS due/grade cards and daily-session payloads. Daily sessions for
  `ru`/`uk`/`zh` include a grammar step when the current pack lesson has a
  grammar point; otherwise they keep the script/grammar fallback. Script
  modules remain in lesson detail; no `write_short` for those three languages.

**`literal` convention** — word-by-word English gloss aligned to the target
words: `targetWord (gloss) targetWord (gloss) …`; single words use
`word (meaning)`. Examples:

- `it`: `"Un caffè, per favore."` → `"Un (a) caffè (coffee) per (for) favore (favour)"`
- `fi`: `"Mitä kuuluu?"` → `"Mitä (what) kuuluu (belongs)"`
- `ru`: `"Сколько стоит?"` → `"Сколько (how much) стоит (costs)"`
- `uk`: `"Скільки коштує?"` → `"Скільки (how much) коштує (costs)"`
- `zh`: `"你好吗？"` → `"你 (you) 好 (good) 吗 (question particle)"`

Constraints: string, trimmed non-empty if present, ≤500 chars, no control
characters/newlines. Full field/schema rules are in `content/SCHEMA.md`
(`content_rules`, `items[].literal`, `dialogues[].lines[].literal`,
`exercises[].payload.literal`, grammar/script example `literal`).

### Italian — `content/it/`

A path for talking with family from Squinzano (Lecce, Salento) and everyday
Italian, plus standard Italian base with regional flavour:

- **A1 — `Primi passi`** (`it.u1`, 5 lessons): greetings and introductions
  (essere), family (avere + possessives), numbers and prices, present tense
  -are/-ere/-ire verbs, `c'è / ci sono` and places.
- **A2 — `Vita quotidiana`** (`it.u2`, 4 lessons): al bar/al mercato with direct
  object pronouns (lo/la/li/le), `mi piace / mi piacciono`, daily routine with
  reflexive verbs and time expressions, passato prossimo with avere/essere.
- **B1 — `Raccontare e opinare`** (`it.u3`, 3 lessons): imperfetto vs passato
  prossimo, making plans/invitations and opinions
  (`vorrei`, `secondo me`, future), relative pronouns `che`/`cui` and `ci`/`ne`.
- **Salento e famiglia — `it.u4`** (`it.l13`, speaking_pack): the Salento /
  Squinzano family pack (details below).
- **Phrasebook packs** (`it.pack.cafe`, `it.pack.moving`, `it.pack.phone`,
  10 items each for the first three): "Al bar e al ristorante" (`cafe`),
  "In giro / trasporti" (`transport`), "Telefonare a parenti" (`phone`).
  Their items carry `pack_id` **and** `lesson_id` (linked to `it.l6`, `it.l5`,
  `it.l2` respectively) so they appear both in the phrasebook and in lesson
  detail.

Every Italian lesson has a dialogue with 7–12 lines (target text + English
translation + `audio_text`), 8–11 vocabulary items, a grammar point (plain
English, at least 3 examples and an explicit "Common mistake" tip), and four
exercises covering `multiple_choice`, `fill_blank`, `write_short` and `speak`,
each with an `explanation`. The Salento lesson additionally has 7 exercises
(3 multiple choice, fill_blank, write_short, 2 speak).

### Finnish — `content/fi/`

Everyday life in Finland with the assumption of a little prior exposure
(Finnish 1–2):

- **A1 — `Arki Suomessa`** (`fi.u1`, 5 lessons): greetings/introductions
  (olla, verb type 1, -ko/-kö questions), kaupassa (partitive singular),
  kahvilassa (verb types 1–3), bussissa/asemalla (missä/mistä/mihin location
  cases, time), kotona ja perhe (possessive suffixes, verb types 4–5).
- **A2 — `Opiskelu ja arki`** (`fi.u2`, 4 lessons): koulussa ja
  työharjoittelussa (imperfekti), puhelimessa ja naapurin kanssa (perfecti),
  lääkärissä (object case basics + `minulla on`), sää ja ruokakaupassa
  (comparatives).
- **B1 — `Sujuva arki`** (`fi.u3`, 3 lessons): työhaastattelu ja palaveri
  (imperative + passive recognition), asunnon vuokraus (conditional basics),
  mielipiteet ja tarinat (sentence connectors).
- **Phrasebook packs** (`fi.pack.shop` "Kaupassa", `fi.pack.transport`
  "Bussissa ja asemalla", `fi.pack.neighbor` "Naapurin kanssa"; 10 items each,
  linked with `lesson_id` `fi.l2`, `fi.l4`, `fi.l7`).

All 12 Finnish lessons follow the same rich structure as Italian: dialogue
with 7 lines (translation + `audio_text`), 9–11 vocabulary items, a grammar
point with at least 3 examples and a "Common mistake" tip, and four exercises
(one each of `multiple_choice`, `fill_blank`, `write_short`, `speak`) with
explanations.

### Russian, Ukrainian, Chinese — `content/{ru,uk,zh}/`

Speaking-focused A0 topic packs plus a script-reading basics lesson per
language. Each language has the same eight topics, with natural phrases in
that language (Ukrainian is written as Ukrainian, not transliterated Russian):

| # | Pack title (English) | `situation` | Content |
|---|---|---|---|
| 1 | Greetings & introductions | `greetings` | 10 phrases + 6-line dialogue |
| 2 | Polite basics / thanks | `polite` | 10 phrases + 6-line dialogue |
| 3 | Food & café | `food` | 10 phrases + 6-line dialogue |
| 4 | Directions | `directions` | 10 phrases + 6-line dialogue |
| 5 | Shopping | `shopping` | 10 phrases + 6-line dialogue |
| 6 | Numbers & money | `numbers` | 10 phrases + 6-line dialogue |
| 7 | Small talk & family | `smalltalk` | 10 phrases + 6-line dialogue |
| 8 | Help & emergency | `help` | 10 phrases + 6-line dialogue |

Each pack item has `target`, `translation`, `romanization`, `audio_text`,
`notes` (usable register/politeness/grammar hints), `pack_id`, `lesson_id` and
tags. Every pack is one `speaking_pack` lesson (`<lang>.l1`–`<lang>.l8`,
CEFR A0) with 4 exercises: 2 `multiple_choice` comprehension questions and 2
`speak` prompts, all with explanations. There are no `write_short` exercises
for these languages (`has_writing: false`).

Script-reading lesson (`<lang>.l0`, type `script`, unit `<lang>.u0`) comes
first in the path and contains 7–8 example items, 4 exercises (2 MC + 2 speak)
and one `script_modules` entry:

- **Russian (`ru.script.cyrillic`)** — all 33 Cyrillic letters grouped into
  look-alikes (А К М О Т), false friends (В Е Н Р С У Х), new consonants
  (Б Г Д Ж З Л П Ф Ц Ч Ш Щ) and new vowels/signs (Ё И Й Ъ Ы Ь Э Ю Я), each
  with sound + example word + transliteration.
- **Ukrainian (`uk.script.abetka`)** — all 33 Ukrainian letters with explicit
  differences from Russian/Latin: `і`, `ї`, `є`, `ґ`, `и` (y, not i), `г` (h,
  not g), `ь` (soft sign) and the apostrophe.
- **Chinese (`zh.script.pinyin`)** — 7 sections: how pinyin works; all
  initials; finals; the four tones + neutral tone; tone-mark placement rules;
  tone sandhi (3rd+3rd, 不 bù→bú, 一 yī→yí/yì); tricky sounds j/q/x,
  zh/ch/sh/r, z/c/s and ü.

## Salento / Squinzano family pack notes (`it.u4`, `it.l13`, `it.pack.salento`)

- **Purpose:** the user's family is from Squinzano (Lecce, Salento, Puglia);
  the pack is for recognising and answering family talk at home, not for
  tourism.
- **Phrasebook pack:** `it.pack.salento` ("Salento a casa: frasi di famiglia",
  situation `family`), 19 entries. Every item's `notes` starts with either
  `Salentino (dialect` or `Standard Italian`, so learners can tell which is
  which; dialect items include what it means and a standard-Italian reply.
  The mix is 7 Salentino-marked entries (e.g. `Comu sta?`, `Comu t'appelli?`,
  `Bonasera`, `Te voglio bene`, `Lu pane`, `Grazie assai`, `Mo arrivo!`) and
  12 standard-Italian family/table phrases (e.g. `A tavola!`, `Buon appetito!`,
  `Ne vuoi ancora?`, `Che buono!`, `Tanti auguri!`, `Salute!`,
  `Mamma mia!`, `Ci vediamo domenica a pranzo!`, `Orecchiette`).
- **Dialogue:** `it.dlg.salento` — "A tavola con la famiglia a Squinzano"
  (12 lines, speaker + target + English translation + `audio_text` + notes
  marking dialect lines), set at Sunday lunch with Grandma and Zia Maria.
- **Culture/grammar note:** `it.gram.salento` — "Salentino vs standard
  Italian: what you'll hear at home", plain English with 4 examples and a
  "Common mistake" tip. It stresses that dialect varies by town and family,
  that everyone understands standard Italian, and that replying in standard
  Italian is always fine.
- **Practice:** 7 exercises linked to `it.l13` — 3 `multiple_choice`
  comprehension quizzes, 1 `fill_blank`, 1 `write_short`, 2 `speak` prompts.
- **Accuracy caveat:** dialect spelling and vocabulary vary from town to town
  and from family to family, and Salentino is mostly oral. Only widely used,
  confident forms are included; there are no deep or uncertain dialect forms
  and no stereotypes. Treat the notes as friendly recognition cues, not a
  dialect rulebook. If a relative's form differs, follow their lead and reply
  in standard Italian.

## Conventions for romanization and TTS

- **Russian:** readable Latin transliteration (`Привет` → `privet`,
  `Здравствуйте` → `zdravstvuyte`, `х` → `kh`, `ж` → `zh`, `ц` → `ts`,
  `ч` → `ch`, `ш` → `sh`, `щ` → `shch`, `ы` → `y`, `ю` → `yu`, `я` → `ya`,
  soft sign as `'` where useful, e.g. `мать` → `mat'`). In this readable
  scheme `сч` is written `sch`, so `счёт` → `schyot` (used for
  `ru.item.schyot`, the bill).
- **Ukrainian:** readable Latin transliteration (`Привіт` → `pryvit`,
  `Добрий день` → `dobryi den`, `Дякую` → `diakuiu`, `Будь ласка` →
  `bud laska`, `Скільки коштує?` → `skilky koshtuie?`, `я` → `ya` initially
  / `ia` after a consonant, `ї` → `yi`, `є` → `ye`/`ie`, `и` → `y`, `і` → `i`,
  `г` → `h`, `ґ` → `g`).
- **Chinese:** Hanyu Pinyin with tone marks; neutral tone unmarked (`xièxie`,
  `māma`, `ma`). Notes flag key tone changes (e.g. `你好` spoken `ní hǎo`,
  `不是` `bú shì`, `一个` `yí ge`). Simplified hanzi is reference only.
- `audio_text` is always present on items, dialogue lines and speak payloads;
  it is the text sent to the browser TTS (`tts_lang` in `content/languages.json`
  sets the voice: `it-IT`, `fi-FI`, `ru-RU`, `uk-UA`, `zh-CN`). **Rule:**
  `audio_text` must be identical to the target text (punctuation included;
  typographic quotes/dashes and whitespace may vary), so TTS never reads
  different words than the learner sees. `tests/test_content_v1.py` enforces
  this for every item, dialogue line and speak payload.
- For `ru`/`uk`/`zh`, `romanization` is required by schema and present on every
  item, dialogue line, grammar/script example and `speak` payload.

## Answer keys and grading

- Every exercise has an `answer` key plus an `explanation` (shown only after
  grading/answering, never in lesson or session payloads).
- `multiple_choice` answers are choice keys; `fill_blank`/`write_short`/`speak`
  answers are graded tolerantly (case/punctuation/whitespace/accent-tolerant;
  `alternatives` accepted where supplied).
- `tests/test_content_v1.py` checks that every answer key and alternative in
  the real content grades as correct via the grading module and
  `POST /api/exercises/<id>/check`.

## How to extend or edit content

1. Edit an existing JSON file under `content/<lang>/` or add a new `*.json`
   file in that directory (files in a language directory are merged; top-level
   keys other than `schema_version` and the entity lists in
   `content/SCHEMA.md` are rejected). Core-100 data belongs in
   `content/<lang>/core.json` (v2h/v2n) and Cyrillic alphabet data in
   `content/{ru,uk}/alphabet.json` (v2o) — see the sections above and
   `content/SCHEMA.md`.
2. Keep IDs ASCII, lowercase and prefixed with the language code plus a dot
   (`it.l14`, `fi.item.uusi`, `ru.pack.travel`), globally unique across files.
3. Link entities:
   - lesson → existing `unit_id` (and `pack_id` for a speaking pack);
   - item/exercise/dialogue/grammar/script module → `lesson_id`;
   - phrasebook item → `pack_id` **and** `lesson_id` (so lesson detail returns
     it, per the loader/API contract);
   - every exercise of a pack lesson gets `lesson_id` (and optional `item_id`).
4. Add `literal` (word-by-word English gloss, `targetWord (gloss) …`, single
   words as `word (meaning)`) to every item and every dialogue line in every
   language — the flags are `true`, so validation rejects a missing `literal`.
   Optional `payload.literal` on speak/fill/write/multiple-choice is
   passthrough only.
5. When adding a lesson, link ≥1 `grammar_points` entry via `lesson_id`
   (non-script lessons; `type: "script"` lessons are exempt). Include title,
   explanation >40 chars with a `"Common mistake: …"` sentence (no separate
   field), and ≥3 examples (`target`, `translation`, `literal`; non-empty
   `romanization` for ru/uk/zh). For `ru`/`uk`/`zh` add `romanization` to every
   item, dialogue line, example and speak payload; do **not** add `write_short`
   exercises.
6. Bump `seed_version` in `content/languages.json` when releasing changed
   content.
7. Validate:

   ```bash
   cd ~/IT/poly-potion
   .venv/bin/python scripts/validate_content.py
   ```

   It must exit 0 and print counts per language.
8. Re-seed a database (use a temp DB when testing; seeding is upsert-only and
   preserves user state):

   ```bash
   .venv/bin/python scripts/reseed.py --content content --db /tmp/poly-potion-test.sqlite3
   ```

   The running app also auto-reseeds on startup when the content hash changes,
   and `POST /api/admin/reseed` forces a reload at runtime.
9. Run tests:

   ```bash
   cd ~/IT/poly-potion
   .venv/bin/python -m pytest -q
   ```

   `tests/test_content_v1.py` asserts the v1 minimums (Italian ≥12 lessons +
   Salento pack + phrase packs, Finnish ≥12 lessons + phrase packs, RU/UK/ZH 8
   topic packs + script module each), romanization rules, no `write_short` for
   ru/uk/zh, lesson detail completeness (items/exercises/dialogues/grammar/
   script modules), sequential unlock, answer-key grading, phrasebook coverage
   and filters, loader idempotency, and the CLI validate/reseed scripts. It
   also asserts the v2d contract: all five `content_rules` flags `true`,
   non-empty `literal` on all 570 items and 326 dialogue lines, no `literal` in
   fill/write/multiple-choice payloads, grammar coverage (IT 13 / FI 12 /
   RU 8 / UK 8 / ZH 8; non-script lessons; script lessons exempt), and RU/UK/ZH
   grammar point quality (explanation with common mistake, ≥3 examples with
   romanization + literal, unique titles). It also asserts the v2h Core-100
   contract: 100 core words per language (ranks 1..100, 9 groups, unique words,
   literal/romanization rules), 44 patterns, 120 builders (tokens/target match,
   gap word, focus word, ≥2 per pattern), and totals 500/44/120. It also
   asserts the v2n forms/examples contract (500 words with valid `pos`, 673
   groups / 2799 forms / 1000 examples, 87 verbs with per-language counts and
   verb minimums) and the v2o alphabet contract (ru/uk 33 letters in exact
   order, 99 words each, 40/34 cases, 66/198/74 totals, zh allowed with 0
   counts).

## v2h add-on — Core 100 + sentence patterns/builders (shipped in `2026-12-18.3`; carried in current `2026-12-18.5`)

The v2h backend (Task 20) and content pass (T21) shipped in seed `2026-12-18.3`
(carried in the current `2026-12-18.5`). The backend provides `core.json` schema/loader/validator
(`backend/content/` package), additive tables `core_words`, `sentence_patterns`,
`sentence_builders`, APIs `GET /api/core`, `GET /api/core/quiz`,
`POST /api/core/check`, `POST /api/core/quiz/complete`,
`POST /api/core/words/<id>/save`, plus SRS `core_word` card resolution and
streak/daily-goal credit from `core_quiz_completed` events. See
`content/SCHEMA.md` for exact field rules and `docs/API.md` for endpoint shapes.

**Shipped content (`content/<lang>/core.json` for all five languages):**

- **Core words: 500 total** — exactly 100 per language (`it`, `fi`, `ru`,
  `uk`, `zh`), ranks 1..100 unique per language, all 9 fixed groups present
  (`pronouns`, `question-words`, `connectors`, `politeness`, `core-verbs`,
  `grammar-words`, `time-numbers`, `everyday-nouns`, `describing-words`).
  Words are unique case-insensitively per language; every entry has non-empty
  `word`, `translation`, `audio_text`, and word-by-word `literal`, plus
  non-empty `romanization` for ru/uk/zh (null for it/fi).
- **Sentence patterns: 44 total** — `it` 8, `fi` 9, `ru` 9, `uk` 9, `zh` 9;
  each pattern has a unique ID, title, formula and plain-English
  `grammar_note`.
- **Sentence builders: 120 total** — 24 per language (≥2 per pattern, shipped
  2–3). Each has `tokens` (≥2 non-empty strings whose normalized join equals
  the normalized `target`), `gap_word` present in `tokens` (exact match for
  `zh`, case-insensitive for the others), a same-language `focus_word_id`,
  `translation`, `literal`, and non-empty `romanization` for ru/uk/zh.
- **Flags:** `content_rules.require_core: true` (alongside the other four
  `content_rules` flags in `content/languages.json`). With
  `require_core: true`, every manifest language must have a `core.json` with
  exactly 100 core words (missing ranks capped at first 10 + count), ≥8
  sentence patterns and ≥20 sentence builders; missing core files list missing
  languages capped at 10 + count.
- **Validation:** `.venv/bin/python scripts/validate_content.py` exits 0 and
  reports per-language `core_words=100`, `sentence_patterns=8` (it) or `9`
  (fi/ru/uk/zh), `sentence_builders=24`, and totals `core_words=500`,
  `sentence_patterns=44`, `sentence_builders=120` alongside the existing
  counts (52 lessons, 570 items, 326 dialogue lines, 49 grammar points, 211
  exercises, 3 script modules, 31 phrase packs).

**Extending Core data:** edit `content/<lang>/core.json` (do not rename the
file — the `require_core` check only counts `core.json`). Keep exactly 100
`core_words` with ranks 1..100 and the 9 groups, and keep each builder's
`pattern_id`/`focus_word_id` pointing to same-language patterns/words and its
`tokens` normalized-matching `target` with `gap_word` among the tokens. Run
`scripts/validate_content.py`, bump `seed_version` when releasing, and reseed
with `scripts/reseed.py --content content --db /tmp/poly-potion-test.sqlite3`
(seeding upserts core tables by ID and preserves user state such as SRS
`core_word` cards, progress and events).

## v2n add-on — Core word forms/variants + examples (shipped in `2026-12-18.5`)

The v2n backend (Task 25) and content pass (T26) are shipped in seed
`2026-12-18.5`: additive `core_words` columns `pos` (TEXT), `form_groups`
(JSON), `examples` (JSON) with a legacy-safe PRAGMA guard/`ALTER` migration
(`schema_migrations` stays `[1]`); loader/validator support
(`backend/content/` package); `GET /api/core` words include `pos`, `form_groups`,
`examples`; quiz/check/complete/save unchanged. Exact field shape and
strict-key rules are in `content/SCHEMA.md`; the API shape is in `docs/API.md`
(v2h section).

**Shipped content (all 500 core words, seed `2026-12-18.5`):**

| Language | Words with forms | Form groups | Forms | Examples | Verbs |
|---|---|---|---|---|---|
| Italian (`it`) | 100 | 134 | 584 | 200 | 16 |
| Finnish (`fi`) | 100 | 147 | 660 | 200 | 19 |
| Russian (`ru`) | 100 | 137 | 478 | 200 | 17 |
| Ukrainian (`uk`) | 100 | 137 | 480 | 200 | 17 |
| Chinese (`zh`) | 100 | 118 | 597 | 200 | 18 |
| **Totals** | **500** | **673** | **2799** | **1000** | **87** |

- Every one of the 500 core words has `pos` from the allowed set (`verb`,
  `noun`, `adjective`, `adverb`, `pronoun`, `preposition`, `particle`,
  `connector`, `phrase`, `number`, `determiner`, `interjection`), ≥1
  `form_groups` group with non-empty `label` and ≥1 form, ≥2 forms total, and
  2 valid `examples` (200 per language / 1000 total). Each form is
  `{label, form, romanization?, note?}` with non-empty `label`/`form`; each
  example is `{target, translation, literal, romanization}` with non-empty
  target/translation, required single-line `literal`, and non-empty
  `romanization` on **every** form and example for `ru`/`uk`/`zh`
  (optional/null for `it`/`fi`).
- Verbs (`pos: "verb"`) have ≥2 form groups and ≥6 forms total; shipped verb
  counts are `it` 16, `fi` 19, `ru` 17, `uk` 17, `zh` 18 (87 total; ≥10 per
  language required).
- `content_rules.require_core_forms: true` (with the other four flags in
  `content/languages.json`). Validation report keys:
  `core_words_with_forms`, `core_word_form_groups`, `core_word_forms`,
  `core_word_examples` (per language + totals); `scripts/validate_content.py`
  exits 0 with the strict flag on.

**Extending forms/examples:** edit `content/<lang>/core.json`; keep `pos`,
`form_groups` (≥1 group, non-empty labels/forms, ≥2 forms total; verbs ≥2
groups / ≥6 forms; ≥10 verbs per language) and `examples` (≥2 per word, with
literal + romanization rules) valid for every core word. Authoring guidance by
language:

- **Italian (`it`):** verbs — `Presente indicativo`, `Passato prossimo` (incl.
  essere/avere agreement), `Imperfetto`, `Imperativo`/`Futuro`; nouns singular/
  plural; adjectives gender/number + comparative; pronouns subject/clitic/
  tonic; articles/prepositions (`il/lo/la/i/gli/le`, `al/del/...`); chunks like
  `per favore` / `per piacere`.
- **Finnish (`fi`):** verbs — `Preesens`, `Imperfekti`, `Negatiivi`,
  `Perfekti`/`Imperatiivi`; nouns nominative/genitive/partitive/locative cases;
  adjectives comparative/superlative; chunks `minulla on` → `sinulla on`,
  `hänellä on`, …, plus `minulla ei ole`.
- **Russian (`ru`):** romanization non-empty on every form and example; verbs
  future/present, past (`m/f/n/pl`), imperative, aspect notes; nouns/adjectives/
  pronouns case forms; chunks `у меня есть` → `у тебя есть`, `у него есть`,
  `у меня нет`.
- **Ukrainian (`uk`):** romanization non-empty on every form and example; use
  distinct Ukrainian forms (not Russian); verbs future/present, past
  (`я був`/`я була`/`воно було`/`вони були`), imperative, aspect notes; cases;
  chunks `у мене є` → `у тебе є`, `у нього є`, `у мене немає`.
- **Chinese (`zh`):** pinyin with tone marks non-empty on every form and
  example; verbs do not inflect — use aspect/particle groups (`了`, `过`,
  `着`) plus compounds/complements; nouns/pronouns plural `们` and measure-word
  combinations; particles/connectors usage variants; chunks like `一下`.
- **Other POS:** nouns/adjectives/pronouns/determiners/prepositions get 1–2
  groups of key variants (≥2 forms); adverbs/particles/connectors get usage
  variants; interjections/numbers get variants; phrase chunks get
  person/tense/negation variants. Keep labels short/clear and examples natural
  with word-by-word `literal`.

## v2o add-on — Cyrillic alphabet drills + contextual sound cases (shipped in `2026-12-18.5`)

The v2o backend (Task 28) and content pass (T29) are shipped in seed
`2026-12-18.5`: `content/<lang>/alphabet.json` parser/validator
(`backend/content/` package), additive `alphabet_letters` + `alphabet_meta` tables
(`backend/schema.py`, legacy-safe `_ensure_alphabet_tables`), APIs
`GET /api/alphabet`, `GET /api/alphabet/quiz`, `POST /api/alphabet/check`,
`POST /api/alphabet/quiz/complete` (`backend/alphabet*.py`), and progress
aggregation for `alphabet_quiz_completed` (streak union + daily minutes +
language XP/minutes; export unchanged). Exact field/schema rules are in
`content/SCHEMA.md`; API shapes are in `docs/API.md` (alphabet section).

**Shipped content:**

| Language | File | Letters | Example words | Contextual cases | Letters with ≥2 cases |
|---|---|---|---|---|---|
| Russian (`ru`) | `content/ru/alphabet.json` | 33 | 99 | 40 | 18 |
| Ukrainian (`uk`) | `content/uk/alphabet.json` | 33 | 99 | 34 | 15 |
| **Totals** | — | **66** | **198** | **74** | — |

- Exact alphabet order: Russian `АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ`, Ukrainian
  `АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ`; `sort_order` 1..33 unique, unique
  `lower` and case-insensitive unique `latin`, non-empty
  `name`/`pronunciation`/`latin` per letter.
- Every letter has ≥2 example `words` (shipped 3) with non-empty `target`,
  `romanization`, `translation`, `literal`; `cases` have unique IDs per
  language and a complete `example` (`target`, `translation`, `literal`,
  `romanization`); ≥8 letters per language have ≥2 contextual cases (shipped
  ru 18, uk 15).
- `it`, `fi` and `zh` have no `alphabet.json`; their alphabet report counts are
  `0`. `require_alphabet` requires only `ru` and `uk`
  (`ALPHABET_REQUIRED_LANGS = ("ru", "uk")`), so other languages are
  allowed/ignored. `GET /api/alphabet?lang=ru|uk` serves the content
  (`available: true`); valid languages without alphabet content return
  `available: false` and quiz returns `409 alphabet_pool_too_small`.
- `content_rules.require_alphabet: true` (all five flags `true` in
  `content/languages.json`). Report keys: `alphabet_letters`,
  `alphabet_words`, `alphabet_cases` (per language + totals:
  ru 33/99/40, uk 33/99/34, totals 66/198/74); `scripts/validate_content.py`
  exits 0 with the strict flag on.

**Extending alphabet content:** edit `content/<lang>/alphabet.json` (the file
must be named `alphabet.json`); keep exactly 33 letters in `sort_order` 1..33,
≥2 words per letter, and ≥8 letters with ≥2 cases; strict unknown-key rules
apply. Run `scripts/validate_content.py`, bump `seed_version` when releasing,
and reseed. Contextual-case coverage guidance:

- **Russian (`ru`):** stressed vs unstressed reduction for `а`/`о`/`е`, `я`/
  `ю`/`ё` iotation/softness, `г` `[g]` vs `[v]` in `-ого`/`-его`, `в`
  devoicing/assimilation, final devoicing for voiced consonants, `и`/`ы`,
  `ь`/`ъ`, `ч`/`ш`/`щ`/`ц` and `й`.
- **Ukrainian (`uk`):** stressed/unstressed `а`/`о`/`е`/`и`, `в` `[v]` vs
  `[w]`, `г` `[h]` vs `ґ` `[g]`, devoicing/assimilation, `я`/`ю`/`є`/`ї`
  iotation, `ь`/`ьо` and apostrophe separation, `ч`/`ш`/`щ`/`дж`/`дз`/`й`.

## Loader and contract notes

- `load_content` validates everything before writing and upserts by ID.
  Removed seed entities are not deleted from SQLite (avoids dangling SRS/user
  rows); if IDs are ever retired, add an explicit cleanup migration.
- Every item and exercise belonging to a lesson carries `lesson_id`; pack
  items additionally carry `pack_id`. `backend/lessons.py` also has a small
  `pack_id` fallback for pack items without `lesson_id` and for exercises
  linked through a pack item, while `lesson_id` remains the primary contract.
- Ad-hoc unit review scripts in this repo should use temp DB paths, never
  `data/poly-potion.sqlite3` unless `data/` is intentionally empty (it is
  empty in the repo by default).
