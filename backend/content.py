"""Content seed validation and idempotent loading into SQLite."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

from . import clock
from . import db as dbmod
from . import grading
from . import schema

SCHEMA_VERSION = 1
ALLOWED_EXERCISE_TYPES = {"multiple_choice", "fill_blank", "write_short", "speak"}
ALLOWED_ITEM_KINDS = {"word", "phrase", "sentence"}
ALLOWED_LESSON_TYPES = {"lesson", "speaking_pack", "script"}
CORE_GROUPS = [
    "pronouns",
    "question-words",
    "connectors",
    "politeness",
    "core-verbs",
    "grammar-words",
    "time-numbers",
    "everyday-nouns",
    "describing-words",
]
ALLOWED_CORE_GROUPS = set(CORE_GROUPS)
CORE_POS_VALUES = [
    "verb",
    "noun",
    "adjective",
    "adverb",
    "pronoun",
    "preposition",
    "particle",
    "connector",
    "phrase",
    "number",
    "determiner",
    "interjection",
]
ALLOWED_CORE_POS = set(CORE_POS_VALUES)
CORE_REQUIRED_WORDS = 100
CORE_MIN_PATTERNS = 8
CORE_MIN_BUILDERS = 20
CORE_MIN_VERBS = 10
CORE_MIN_FORMS_TOTAL = 2
CORE_VERB_MIN_GROUPS = 2
CORE_VERB_MIN_FORMS = 6
CORE_MIN_EXAMPLES = 2
CORE_STAT_KEYS = [
    "core_words_with_forms",
    "core_word_form_groups",
    "core_word_forms",
    "core_word_examples",
]
ALPHABET_REQUIRED_LANGS = ("ru", "uk")
ALPHABET_REQUIRED_LETTERS = 33
ALPHABET_MIN_WORDS = 2
ALPHABET_MIN_CASE_LETTERS = 8
ALPHABET_MIN_CASES = 2
ALPHABET_STAT_KEYS = ["alphabet_letters", "alphabet_words", "alphabet_cases"]
ENTITY_KEYS = [
    "units",
    "lessons",
    "items",
    "dialogues",
    "grammar_points",
    "phrase_packs",
    "script_modules",
    "exercises",
    "core_words",
    "sentence_patterns",
    "sentence_builders",
]
FILE_KEYS = {"schema_version", *ENTITY_KEYS}
LANG_CODE_RE = re.compile(r"^[a-z]{2}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.:-]*$")
LITERAL_MAX_LEN = 500
CONTENT_RULE_KEYS = (
    "require_literals",
    "require_grammar_all_languages",
    "require_core",
    "require_core_forms",
    "require_alphabet",
)


def _surface_norm(value: str) -> str:
    """Case-, punctuation- and whitespace-insensitive surface for tokens/targets."""
    return grading.normalize_text(value).replace(" ", "")


class ContentValidationError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


class _Validator:
    def __init__(self, content_path: Path):
        self.root = Path(content_path)
        self.errors: list[str] = []
        self.languages: list[dict] = []
        self.lang_by_code: dict[str, dict] = {}
        self.entities: dict[str, dict[str, dict]] = {key: {} for key in ENTITY_KEYS}
        self.lines: dict[str, list[dict]] = {}
        self.seed_version = ""
        self.files: list[str] = []
        self.content_rules: dict[str, bool] = {key: False for key in CONTENT_RULE_KEYS}
        self.core_file_langs: set[str] = set()
        self.core_rank_seen: dict[str, dict[int, str]] = {}
        self.alphabet_file_langs: set[str] = set()
        self.alphabet_meta: dict[str, dict] = {}
        self.alphabet_letters: dict[str, dict] = {}
        self.alphabet_lower_seen: dict[str, dict[str, str]] = {}
        self.alphabet_latin_seen: dict[str, dict[str, str]] = {}
        self.alphabet_case_ids: dict[str, set[str]] = {}

    def err(self, message: str) -> None:
        self.errors.append(message)

    def _check_id(self, table: str, entity_id, lang: str, where: str) -> str | None:
        if not _is_str(entity_id) or not ID_RE.match(entity_id):
            self.err(f"{where}: invalid id {entity_id!r}")
            return None
        if not entity_id.startswith(f"{lang}."):
            self.err(f"{where}: id {entity_id!r} must start with '{lang}.'")
            return None
        if entity_id in self.entities[table]:
            self.err(f"{where}: duplicate id {entity_id!r} in {table}")
            return None
        return entity_id

    def _opt_int(self, value, default: int, where: str, field: str) -> int:
        if value is None:
            return default
        if not _is_int(value):
            self.err(f"{where}: '{field}' must be an integer")
            return default
        return value

    def _req_str(self, obj: dict, field: str, where: str) -> str:
        value = obj.get(field)
        if not _is_str(value):
            self.err(f"{where}: missing or empty '{field}'")
            return ""
        return value

    def _req_single_char(self, obj: dict, field: str, where: str) -> str:
        value = obj.get(field)
        if not _is_str(value):
            self.err(f"{where}: missing or empty '{field}'")
            return ""
        if len(value) != 1:
            self.err(f"{where}: '{field}' must be a single character")
        return value

    def _opt_str(self, obj: dict, field: str, default: str, where: str) -> str:
        value = obj.get(field)
        if value is None:
            return default
        if not isinstance(value, str):
            self.err(f"{where}: '{field}' must be a string")
            return default
        return value

    def _romanization(self, obj: dict, lang: dict, where: str) -> str | None:
        value = obj.get("romanization")
        if lang.get("romanization_required"):
            if not _is_str(value):
                self.err(f"{where}: missing 'romanization' (required for {lang['code']})")
                return None
            return value
        if value is not None and not isinstance(value, str):
            self.err(f"{where}: 'romanization' must be a string")
            return None
        return value if value else None

    def _literal(self, obj: dict, where: str) -> str | None:
        if "literal" not in obj:
            return None
        value = obj.get("literal")
        if not isinstance(value, str):
            self.err(f"{where}: 'literal' must be a string")
            return None
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value) or "\u2028" in value or "\u2029" in value:
            self.err(f"{where}: 'literal' must not contain control characters or newlines")
            return None
        stripped = value.strip()
        if not stripped:
            self.err(f"{where}: 'literal' must be a non-empty string")
            return None
        if len(stripped) > LITERAL_MAX_LEN:
            self.err(f"{where}: 'literal' must be at most {LITERAL_MAX_LEN} characters")
            return None
        return stripped

    def _required_literal(self, obj: dict, where: str) -> str | None:
        value = self._literal(obj, where)
        if value is None and "literal" not in obj:
            self.err(f"{where}: missing or empty 'literal'")
        return value

    def _check_lang_field(self, raw: dict, code: str, where: str) -> None:
        if "lang" in raw:
            value = raw["lang"]
            if not isinstance(value, str) or value != code:
                self.err(f"{where}: 'lang' must equal {code!r}")

    def load(self) -> None:
        if not self.root.is_dir():
            raise ContentValidationError([f"content path not found: {self.root}"])
        self._load_languages()
        if self.errors:
            # Language metadata is a prerequisite for validating language folders.
            return
        self._load_language_files()
        if self.errors:
            return
        self._validate_references()
        self._validate_content_rules()
        self._validate_cross_language()

    def _read_json(self, path: Path):
        try:
            text = path.read_text(encoding="utf-8")
            return json.loads(text)
        except json.JSONDecodeError as exc:
            self.err(f"{path.name}: invalid JSON ({exc})")
            return None
        except OSError as exc:
            self.err(f"{path.name}: cannot read ({exc})")
            return None

    def _load_languages(self) -> None:
        manifest_path = self.root / "languages.json"
        if not manifest_path.is_file():
            self.err("languages.json: missing")
            return
        self.files.append("languages.json")
        data = self._read_json(manifest_path)
        if data is None:
            return
        if not isinstance(data, dict):
            self.err("languages.json: top level must be an object")
            return
        allowed = {"schema_version", "seed_version", "languages", "content_rules"}
        for key in data:
            if key not in allowed:
                self.err(f"languages.json: unknown key {key!r}")
        if data.get("schema_version") != SCHEMA_VERSION:
            self.err(f"languages.json: schema_version must be {SCHEMA_VERSION}")
        seed_version = data.get("seed_version")
        if not _is_str(seed_version):
            self.err("languages.json: missing 'seed_version'")
        else:
            self.seed_version = seed_version
        if "content_rules" in data:
            rules = data["content_rules"]
            if not isinstance(rules, dict):
                self.err("languages.json: 'content_rules' must be an object")
            else:
                for key in rules:
                    if key not in CONTENT_RULE_KEYS:
                        self.err(f"languages.json: unknown content_rules key {key!r}")
                for key in CONTENT_RULE_KEYS:
                    if key in rules:
                        value = rules[key]
                        if not isinstance(value, bool):
                            self.err(f"languages.json: 'content_rules.{key}' must be a boolean")
                        else:
                            self.content_rules[key] = value
        langs = data.get("languages")
        if not isinstance(langs, list) or not langs:
            self.err("languages.json: 'languages' must be a non-empty list")
            return
        seen = set()
        for idx, lang in enumerate(langs):
            where = f"languages.json: languages[{idx}]"
            if not isinstance(lang, dict):
                self.err(f"{where}: must be an object")
                continue
            code = lang.get("code")
            if not isinstance(code, str) or not LANG_CODE_RE.match(code):
                self.err(f"{where}: invalid code {code!r}")
                continue
            if code in seen:
                self.err(f"{where}: duplicate language code {code!r}")
                continue
            seen.add(code)
            name = self._req_str(lang, "name", where)
            native_name = self._req_str(lang, "native_name", where)
            tts_lang = self._opt_str(lang, "tts_lang", f"{code}-{code.upper()}", where)
            has_writing = lang.get("has_writing", True)
            romanization_required = lang.get("romanization_required", False)
            if not isinstance(has_writing, bool):
                self.err(f"{where}: 'has_writing' must be a boolean")
                has_writing = True
            if not isinstance(romanization_required, bool):
                self.err(f"{where}: 'romanization_required' must be a boolean")
                romanization_required = False
            allowed_lang_keys = {
                "code",
                "name",
                "native_name",
                "tts_lang",
                "has_writing",
                "romanization_required",
                "sort_order",
            }
            for key in lang:
                if key not in allowed_lang_keys:
                    self.err(f"{where}: unknown key {key!r}")
            entry = {
                "code": code,
                "name": name,
                "native_name": native_name,
                "tts_lang": tts_lang,
                "has_writing": has_writing,
                "romanization_required": romanization_required,
                "sort_order": self._opt_int(lang.get("sort_order"), idx + 1, where, "sort_order"),
            }
            self.languages.append(entry)
            self.lang_by_code[code] = entry

    def _load_language_files(self) -> None:
        known_dirs = set(self.lang_by_code)
        for entry in sorted(self.root.iterdir()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if entry.name not in known_dirs:
                self.err(f"{entry.name}/: directory does not match any language in languages.json")
        for lang in self.languages:
            code = lang["code"]
            lang_dir = self.root / code
            if not lang_dir.is_dir():
                self.err(f"{code}/: content directory missing")
                continue
            files = sorted(lang_dir.glob("*.json"))
            if not files:
                self.err(f"{code}/: no *.json seed files found")
                continue
            for path in files:
                rel = f"{code}/{path.name}"
                self.files.append(rel)
                if path.name == "core.json":
                    self.core_file_langs.add(code)
                if path.name == "alphabet.json":
                    self.alphabet_file_langs.add(code)
                data = self._read_json(path)
                if data is None:
                    continue
                if path.name == "alphabet.json":
                    self._load_alphabet_file(lang, rel, data)
                else:
                    self._load_file(lang, rel, data)

    def _load_file(self, lang: dict, rel: str, data) -> None:
        code = lang["code"]
        if not isinstance(data, dict):
            self.err(f"{rel}: top level must be an object")
            return
        for key in data:
            if key not in FILE_KEYS:
                self.err(f"{rel}: unknown key {key!r}")
        if "schema_version" in data and data["schema_version"] != SCHEMA_VERSION:
            self.err(f"{rel}: schema_version must be {SCHEMA_VERSION}")
        for key in ENTITY_KEYS:
            if key in data and not isinstance(data[key], list):
                self.err(f"{rel}: '{key}' must be a list")
                continue
            for idx, raw in enumerate(data.get(key, [])):
                where = f"{rel}: {key}[{idx}]"
                if not isinstance(raw, dict):
                    self.err(f"{where}: must be an object")
                    continue
                handler = getattr(self, f"_load_{key[:-1] if key.endswith('s') else key}")
                handler(lang, raw, where)

    # --- entities ---------------------------------------------------------

    def _load_unit(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        uid = self._check_id("units", raw.get("id"), code, where)
        if uid is None:
            return
        self.entities["units"][uid] = {
            "id": uid,
            "language": code,
            "title": self._req_str(raw, "title", where),
            "description": self._opt_str(raw, "description", "", where),
            "cefr": self._opt_str(raw, "cefr", "A1", where),
            "theme": self._opt_str(raw, "theme", "", where),
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_phrase_pack(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        pid = self._check_id("phrase_packs", raw.get("id"), code, where)
        if pid is None:
            return
        self.entities["phrase_packs"][pid] = {
            "id": pid,
            "language": code,
            "title": self._req_str(raw, "title", where),
            "description": self._opt_str(raw, "description", "", where),
            "situation": self._req_str(raw, "situation", where),
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_lesson(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        lid = self._check_id("lessons", raw.get("id"), code, where)
        if lid is None:
            return
        ltype = raw.get("type", "lesson")
        if ltype not in ALLOWED_LESSON_TYPES:
            self.err(f"{where}: invalid type {ltype!r}")
        est = self._opt_int(raw.get("estimated_minutes"), 10, where, "estimated_minutes")
        if est <= 0:
            self.err(f"{where}: 'estimated_minutes' must be positive")
        self.entities["lessons"][lid] = {
            "id": lid,
            "unit_id": self._req_str(raw, "unit_id", where),
            "language": code,
            "title": self._req_str(raw, "title", where),
            "subtitle": self._opt_str(raw, "subtitle", "", where),
            "type": ltype if ltype in ALLOWED_LESSON_TYPES else "lesson",
            "cefr": self._opt_str(raw, "cefr", "A1", where),
            "pack_id": raw.get("pack_id"),
            "estimated_minutes": est,
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_item(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        iid = self._check_id("items", raw.get("id"), code, where)
        if iid is None:
            return
        kind = raw.get("kind", "word")
        if kind not in ALLOWED_ITEM_KINDS:
            self.err(f"{where}: invalid kind {kind!r}")
            kind = "word"
        tags = raw.get("tags", [])
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            self.err(f"{where}: 'tags' must be a list of strings")
            tags = []
        self.entities["items"][iid] = {
            "id": iid,
            "language": code,
            "kind": kind,
            "target": self._req_str(raw, "target", where),
            "translation": self._req_str(raw, "translation", where),
            "romanization": self._romanization(raw, lang, where),
            "literal": self._literal(raw, where),
            "audio_text": self._req_str(raw, "audio_text", where),
            "tags": tags,
            "notes": self._opt_str(raw, "notes", "", where),
            "lesson_id": raw.get("lesson_id"),
            "pack_id": raw.get("pack_id"),
            "situation": raw.get("situation"),
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_dialogue(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        did = self._check_id("dialogues", raw.get("id"), code, where)
        if did is None:
            return
        lines = raw.get("lines")
        if not isinstance(lines, list) or not lines:
            self.err(f"{where}: 'lines' must be a non-empty list")
            lines = []
        cleaned_lines = []
        for idx, line in enumerate(lines):
            lwhere = f"{where}.lines[{idx}]"
            if not isinstance(line, dict):
                self.err(f"{lwhere}: must be an object")
                continue
            target = self._req_str(line, "target", lwhere)
            audio_text = line.get("audio_text")
            if audio_text is None:
                audio_text = target
            elif not _is_str(audio_text):
                self.err(f"{lwhere}: 'audio_text' must be a non-empty string")
                audio_text = target
            cleaned_lines.append(
                {
                    "seq": idx + 1,
                    "speaker": self._opt_str(line, "speaker", "", lwhere),
                    "target": target,
                    "translation": self._req_str(line, "translation", lwhere),
                    "romanization": self._romanization(line, lang, lwhere),
                    "literal": self._literal(line, lwhere),
                    "audio_text": audio_text,
                    "notes": self._opt_str(line, "notes", "", lwhere),
                }
            )
        self.lines[did] = cleaned_lines
        self.entities["dialogues"][did] = {
            "id": did,
            "language": code,
            "lesson_id": raw.get("lesson_id"),
            "pack_id": raw.get("pack_id"),
            "title": self._req_str(raw, "title", where),
            "description": self._opt_str(raw, "description", "", where),
            "situation": self._opt_str(raw, "situation", "", where),
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _validate_examples(self, lang: dict, examples, where: str) -> list[dict]:
        if examples is None:
            return []
        if not isinstance(examples, list):
            self.err(f"{where}: 'examples' must be a list")
            return []
        cleaned = []
        for idx, ex in enumerate(examples):
            ewhere = f"{where}.examples[{idx}]"
            if not isinstance(ex, dict):
                self.err(f"{ewhere}: must be an object")
                continue
            cleaned_example = {
                "target": self._req_str(ex, "target", ewhere),
                "translation": self._req_str(ex, "translation", ewhere),
                "romanization": self._romanization(ex, lang, ewhere),
            }
            literal = self._literal(ex, ewhere)
            if literal is not None:
                cleaned_example["literal"] = literal
            cleaned.append(cleaned_example)
        return cleaned

    def _load_grammar_point(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        gid = self._check_id("grammar_points", raw.get("id"), code, where)
        if gid is None:
            return
        self.entities["grammar_points"][gid] = {
            "id": gid,
            "language": code,
            "lesson_id": raw.get("lesson_id"),
            "title": self._req_str(raw, "title", where),
            "explanation": self._req_str(raw, "explanation", where),
            "examples": self._validate_examples(lang, raw.get("examples"), where),
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_script_module(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        if not lang.get("romanization_required"):
            self.err(f"{where}: script_modules are only allowed for non-Latin script languages")
        sid = self._check_id("script_modules", raw.get("id"), code, where)
        if sid is None:
            return
        sections = raw.get("sections")
        if not isinstance(sections, list) or not sections:
            self.err(f"{where}: 'sections' must be a non-empty list")
            sections = []
        cleaned_sections = []
        for idx, sec in enumerate(sections):
            swhere = f"{where}.sections[{idx}]"
            if not isinstance(sec, dict):
                self.err(f"{swhere}: must be an object")
                continue
            cleaned_sections.append(
                {
                    "title": self._req_str(sec, "title", swhere),
                    "body": self._req_str(sec, "body", swhere),
                    "examples": self._validate_examples(lang, sec.get("examples"), swhere),
                }
            )
        self.entities["script_modules"][sid] = {
            "id": sid,
            "language": code,
            "lesson_id": raw.get("lesson_id"),
            "title": self._req_str(raw, "title", where),
            "description": self._opt_str(raw, "description", "", where),
            "sections": cleaned_sections,
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_exercise(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        eid = self._check_id("exercises", raw.get("id"), code, where)
        if eid is None:
            return
        etype = raw.get("type")
        if etype not in ALLOWED_EXERCISE_TYPES:
            self.err(f"{where}: invalid type {etype!r}")
            return
        if etype == "write_short" and not lang.get("has_writing"):
            self.err(f"{where}: write_short is not allowed for {code} (no writing requirement)")
        payload = raw.get("payload", {})
        if not isinstance(payload, dict):
            self.err(f"{where}: 'payload' must be an object")
            payload = {}
        if "literal" in payload:
            literal = self._literal(payload, f"{where}.payload")
            if literal is None:
                payload = {key: value for key, value in payload.items() if key != "literal"}
            else:
                payload = {**payload, "literal": literal}
        answer = raw.get("answer")
        alternatives = raw.get("alternatives", [])
        if not isinstance(alternatives, list) or not all(_is_str(a) for a in alternatives):
            self.err(f"{where}: 'alternatives' must be a list of non-empty strings")
            alternatives = []
        prompt = self._req_str(raw, "prompt", where)

        if etype == "multiple_choice":
            choices = payload.get("choices")
            if not isinstance(choices, list) or len(choices) < 2:
                self.err(f"{where}: multiple_choice requires payload.choices with >= 2 entries")
                choices = []
            keys = []
            cleaned_choices = []
            for idx, ch in enumerate(choices):
                cwhere = f"{where}.payload.choices[{idx}]"
                if not isinstance(ch, dict) or not _is_str(ch.get("key")) or not _is_str(ch.get("text")):
                    self.err(f"{cwhere}: needs non-empty 'key' and 'text'")
                    continue
                if ch["key"] in keys:
                    self.err(f"{cwhere}: duplicate choice key {ch['key']!r}")
                keys.append(ch["key"])
                cleaned_choices.append({"key": ch["key"], "text": ch["text"]})
            payload = {**payload, "choices": cleaned_choices}
            if not _is_str(answer) or (keys and answer not in keys):
                self.err(f"{where}: multiple_choice answer must be one of the choice keys")
            if alternatives:
                self.err(f"{where}: multiple_choice must not define alternatives")
        elif etype == "fill_blank":
            sentence = payload.get("sentence")
            if not _is_str(sentence) or "___" not in sentence:
                self.err(f"{where}: fill_blank payload.sentence must be a string containing '___'")
            if not _is_str(answer):
                self.err(f"{where}: fill_blank requires a non-empty string answer")
        elif etype == "write_short":
            if not _is_str(answer):
                self.err(f"{where}: write_short requires a non-empty string answer")
        elif etype == "speak":
            target = payload.get("target")
            if not _is_str(target):
                self.err(f"{where}: speak payload.target is required")
            if not _is_str(payload.get("translation")):
                self.err(f"{where}: speak payload.translation is required")
            if not _is_str(payload.get("audio_text")):
                self.err(f"{where}: speak payload.audio_text is required")
            self._romanization(payload, lang, f"{where}.payload")
            if answer is None:
                answer = target if _is_str(target) else ""
            if not _is_str(answer):
                self.err(f"{where}: speak requires a non-empty answer or payload.target")

        if not _is_str(answer):
            answer = ""
        self.entities["exercises"][eid] = {
            "id": eid,
            "language": code,
            "lesson_id": raw.get("lesson_id"),
            "item_id": raw.get("item_id"),
            "type": etype,
            "prompt": prompt,
            "payload": payload,
            "answer": answer,
            "alternatives": alternatives,
            "explanation": self._opt_str(raw, "explanation", "", where),
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _core_form_groups(self, lang: dict, raw: dict, wid: str, where: str) -> list[dict]:
        raw_groups = raw.get("form_groups")
        if raw_groups is None:
            return []
        if not isinstance(raw_groups, list):
            self.err(f"{where}: core word {wid!r}: 'form_groups' must be a list")
            return []
        cleaned_groups: list[dict] = []
        for gi, group_raw in enumerate(raw_groups):
            gwhere = f"{where}: core word {wid!r}: form_groups[{gi}]"
            if not isinstance(group_raw, dict):
                self.err(f"{gwhere}: must be an object")
                continue
            for key in group_raw:
                if key not in ("label", "forms"):
                    self.err(f"{gwhere}: unknown key {key!r}")
            label = group_raw.get("label")
            if not _is_str(label):
                self.err(f"{gwhere}: missing or empty 'label'")
                label = ""
            forms_raw = group_raw.get("forms")
            cleaned_forms: list[dict] = []
            if not isinstance(forms_raw, list) or len(forms_raw) < 1:
                self.err(f"{gwhere}: 'forms' must be a non-empty list")
            else:
                for fi, form_raw in enumerate(forms_raw):
                    fwhere = f"{gwhere}.forms[{fi}]"
                    if not isinstance(form_raw, dict):
                        self.err(f"{fwhere}: must be an object")
                        continue
                    for key in form_raw:
                        if key not in ("label", "form", "romanization", "note"):
                            self.err(f"{fwhere}: unknown key {key!r}")
                    flabel = form_raw.get("label")
                    if not _is_str(flabel):
                        self.err(f"{fwhere}: missing or empty 'label'")
                        flabel = ""
                    fform = form_raw.get("form")
                    if not _is_str(fform):
                        self.err(f"{fwhere}: missing or empty 'form'")
                        fform = ""
                    roman = self._romanization(form_raw, lang, fwhere)
                    note_val = None
                    if "note" in form_raw and form_raw.get("note") is not None:
                        note_raw = form_raw.get("note")
                        if not isinstance(note_raw, str):
                            self.err(f"{fwhere}: 'note' must be a string")
                        elif note_raw.strip():
                            note_val = note_raw.strip()
                    entry = {"label": flabel, "form": fform, "romanization": roman}
                    if note_val is not None:
                        entry["note"] = note_val
                    cleaned_forms.append(entry)
            cleaned_groups.append({"label": label, "forms": cleaned_forms})
        return cleaned_groups

    def _core_examples(self, lang: dict, raw: dict, wid: str, where: str) -> list[dict]:
        raw_examples = raw.get("examples")
        if raw_examples is None:
            return []
        if not isinstance(raw_examples, list):
            self.err(f"{where}: core word {wid!r}: 'examples' must be a list")
            return []
        cleaned: list[dict] = []
        for ei, ex_raw in enumerate(raw_examples):
            ewhere = f"{where}: core word {wid!r}: examples[{ei}]"
            if not isinstance(ex_raw, dict):
                self.err(f"{ewhere}: must be an object")
                continue
            for key in ex_raw:
                if key not in ("target", "translation", "literal", "romanization"):
                    self.err(f"{ewhere}: unknown key {key!r}")
            cleaned.append(
                {
                    "target": self._req_str(ex_raw, "target", ewhere),
                    "translation": self._req_str(ex_raw, "translation", ewhere),
                    "literal": self._required_literal(ex_raw, ewhere),
                    "romanization": self._romanization(ex_raw, lang, ewhere),
                }
            )
        return cleaned

    def _load_core_word(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        self._check_lang_field(raw, code, where)
        wid = self._check_id("core_words", raw.get("id"), code, where)
        if wid is None:
            return
        rank = raw.get("rank")
        if not _is_int(rank) or not 1 <= rank <= 100:
            self.err(f"{where}: 'rank' must be an integer between 1 and 100")
            rank_val = 0
        else:
            rank_val = rank
            seen = self.core_rank_seen.setdefault(code, {})
            if rank_val in seen:
                self.err(
                    f"{where}: duplicate rank {rank_val} for {code} (already used by {seen[rank_val]!r})"
                )
            else:
                seen[rank_val] = wid
        group = raw.get("group")
        if not isinstance(group, str) or group not in ALLOWED_CORE_GROUPS:
            self.err(f"{where}: invalid group {group!r} (allowed: {', '.join(CORE_GROUPS)})")
            group = group if isinstance(group, str) else ""
        pos_val = None
        pos_raw = raw.get("pos")
        if pos_raw is not None:
            if not isinstance(pos_raw, str) or pos_raw not in ALLOWED_CORE_POS:
                self.err(
                    f"{where}: core word {wid!r}: invalid 'pos' {pos_raw!r} "
                    f"(allowed: {', '.join(CORE_POS_VALUES)})"
                )
            else:
                pos_val = pos_raw
        form_groups = self._core_form_groups(lang, raw, wid, where)
        examples = self._core_examples(lang, raw, wid, where)
        tags = raw.get("tags", [])
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            self.err(f"{where}: 'tags' must be a list of strings")
            tags = []
        self.entities["core_words"][wid] = {
            "id": wid,
            "language": code,
            "rank": rank_val,
            "word": self._req_str(raw, "word", where),
            "translation": self._req_str(raw, "translation", where),
            "literal": self._required_literal(raw, where),
            "romanization": self._romanization(raw, lang, where),
            "audio_text": self._req_str(raw, "audio_text", where),
            "group": group,
            "tags": tags,
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
            "pos": pos_val,
            "form_groups": form_groups,
            "examples": examples,
        }

    def _load_sentence_pattern(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        self._check_lang_field(raw, code, where)
        pid = self._check_id("sentence_patterns", raw.get("id"), code, where)
        if pid is None:
            return
        self.entities["sentence_patterns"][pid] = {
            "id": pid,
            "language": code,
            "title": self._req_str(raw, "title", where),
            "formula": self._req_str(raw, "formula", where),
            "grammar_note": self._req_str(raw, "grammar_note", where),
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_sentence_builder(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        self._check_lang_field(raw, code, where)
        bid = self._check_id("sentence_builders", raw.get("id"), code, where)
        if bid is None:
            return
        pattern_id = raw.get("pattern_id")
        if not _is_str(pattern_id):
            self.err(f"{where}: missing or empty 'pattern_id'")
            pattern_id = None
        focus_word_id = raw.get("focus_word_id")
        if not _is_str(focus_word_id):
            self.err(f"{where}: missing or empty 'focus_word_id'")
            focus_word_id = None
        target = self._req_str(raw, "target", where)
        tokens_raw = raw.get("tokens")
        tokens: list[str] = []
        if not isinstance(tokens_raw, list) or len(tokens_raw) < 2 or not all(_is_str(t) for t in tokens_raw):
            self.err(f"{where}: 'tokens' must be a list of at least 2 non-empty strings")
        else:
            tokens = [t.strip() for t in tokens_raw]
        gap_raw = raw.get("gap_word")
        gap_word = gap_raw.strip() if _is_str(gap_raw) else None
        if gap_word is None:
            self.err(f"{where}: missing or empty 'gap_word'")
        if tokens and target and _surface_norm(" ".join(tokens)) != _surface_norm(target):
            self.err(
                f"{where}: joined 'tokens' must match 'target' (ignoring case, punctuation and whitespace)"
            )
        if gap_word is not None and tokens:
            if code == "zh":
                matched = any(t == gap_word for t in tokens)
            else:
                matched = any(t.casefold() == gap_word.casefold() for t in tokens)
            if not matched:
                self.err(f"{where}: 'gap_word' {gap_word!r} must be one of the 'tokens'")
        self.entities["sentence_builders"][bid] = {
            "id": bid,
            "language": code,
            "pattern_id": pattern_id,
            "target": target,
            "translation": self._req_str(raw, "translation", where),
            "literal": self._required_literal(raw, where),
            "romanization": self._romanization(raw, lang, where),
            "tokens": tokens,
            "gap_word": gap_word if gap_word is not None else (gap_raw if isinstance(gap_raw, str) else ""),
            "focus_word_id": focus_word_id,
            "sort_order": self._opt_int(raw.get("sort_order"), 0, where, "sort_order"),
        }

    def _load_alphabet_file(self, lang: dict, rel: str, data) -> None:
        code = lang["code"]
        if not isinstance(data, dict):
            self.err(f"{rel}: top level must be an object")
            return
        allowed_root = {"schema_version", "title", "note", "special_notes", "letters"}
        for key in data:
            if key not in allowed_root:
                self.err(f"{rel}: unknown key {key!r}")
        if "schema_version" in data and data["schema_version"] != SCHEMA_VERSION:
            self.err(f"{rel}: schema_version must be {SCHEMA_VERSION}")
        title = ""
        if data.get("title") is not None:
            if isinstance(data["title"], str):
                title = data["title"]
            else:
                self.err(f"{rel}: 'title' must be a string")
        note = ""
        if data.get("note") is not None:
            if isinstance(data["note"], str):
                note = data["note"]
            else:
                self.err(f"{rel}: 'note' must be a string")
        special_notes: list[str] = []
        raw_notes = data.get("special_notes")
        if raw_notes is not None:
            if not isinstance(raw_notes, list) or not all(_is_str(s) for s in raw_notes):
                self.err(f"{rel}: 'special_notes' must be a list of non-empty strings")
            else:
                special_notes = list(raw_notes)
        self.alphabet_meta[code] = {
            "title": title,
            "note": note,
            "special_notes": special_notes,
        }
        raw_letters = data.get("letters")
        if not isinstance(raw_letters, list) or not raw_letters:
            self.err(f"{rel}: 'letters' must be a non-empty list")
            raw_letters = []
        for idx, raw in enumerate(raw_letters):
            where = f"{rel}: letters[{idx}]"
            if not isinstance(raw, dict):
                self.err(f"{where}: must be an object")
                continue
            self._load_alphabet_letter(lang, raw, where)

    def _load_alphabet_letter(self, lang: dict, raw: dict, where: str) -> None:
        code = lang["code"]
        self._check_lang_field(raw, code, where)
        allowed = {
            "id",
            "lang",
            "sort_order",
            "upper",
            "lower",
            "name",
            "pronunciation",
            "latin",
            "note",
            "words",
            "cases",
        }
        for key in raw:
            if key not in allowed:
                self.err(f"{where}: unknown key {key!r}")
        letter_id = raw.get("id")
        cleaned_id = None
        if not _is_str(letter_id) or not ID_RE.match(letter_id):
            self.err(f"{where}: invalid id {letter_id!r}")
        elif not letter_id.startswith(f"{code}."):
            self.err(f"{where}: id {letter_id!r} must start with '{code}.'")
        elif letter_id in self.alphabet_letters:
            self.err(f"{where}: duplicate id {letter_id!r} in alphabet_letters")
        else:
            cleaned_id = letter_id
        lid = cleaned_id if cleaned_id is not None else (letter_id if isinstance(letter_id, str) else "?")
        lwhere = f"{where} ({lid})"
        upper = self._req_single_char(raw, "upper", lwhere)
        lower = self._req_single_char(raw, "lower", lwhere)
        name = self._req_str(raw, "name", lwhere)
        pronunciation = self._req_str(raw, "pronunciation", lwhere)
        latin = self._req_str(raw, "latin", lwhere)
        sort_order = self._opt_int(raw.get("sort_order"), 0, lwhere, "sort_order")
        note_val = None
        if raw.get("note") is not None:
            note_raw = raw.get("note")
            if not isinstance(note_raw, str):
                self.err(f"{lwhere}: 'note' must be a string")
            elif note_raw.strip():
                note_val = note_raw.strip()
        if cleaned_id is not None:
            if lower:
                lower_seen = self.alphabet_lower_seen.setdefault(code, {})
                lkey = lower.casefold()
                if lkey in lower_seen:
                    self.err(
                        f"{lwhere}: duplicate lower {lower!r} for {code} "
                        f"(already used by {lower_seen[lkey]!r})"
                    )
                else:
                    lower_seen[lkey] = cleaned_id
            if latin:
                latin_seen = self.alphabet_latin_seen.setdefault(code, {})
                lkey = latin.casefold()
                if lkey in latin_seen:
                    self.err(
                        f"{lwhere}: duplicate latin {latin!r} for {code} "
                        f"(case-insensitive; already used by {latin_seen[lkey]!r})"
                    )
                else:
                    latin_seen[lkey] = cleaned_id
        words: list[dict] = []
        raw_words = raw.get("words")
        if raw_words is not None:
            if not isinstance(raw_words, list):
                self.err(f"{lwhere}: 'words' must be a list")
            else:
                for wi, wraw in enumerate(raw_words):
                    wwhere = f"{lwhere}: words[{wi}]"
                    if not isinstance(wraw, dict):
                        self.err(f"{wwhere}: must be an object")
                        continue
                    for key in wraw:
                        if key not in ("target", "romanization", "translation", "literal"):
                            self.err(f"{wwhere}: unknown key {key!r}")
                    words.append(
                        {
                            "target": self._req_str(wraw, "target", wwhere).strip(),
                            "romanization": self._req_str(wraw, "romanization", wwhere).strip(),
                            "translation": self._req_str(wraw, "translation", wwhere).strip(),
                            "literal": self._required_literal(wraw, wwhere),
                        }
                    )
        cases: list[dict] = []
        raw_cases = raw.get("cases")
        case_ids = self.alphabet_case_ids.setdefault(code, set())
        if raw_cases is not None:
            if not isinstance(raw_cases, list):
                self.err(f"{lwhere}: 'cases' must be a list")
            else:
                for ci, craw in enumerate(raw_cases):
                    cwhere = f"{lwhere}: cases[{ci}]"
                    if not isinstance(craw, dict):
                        self.err(f"{cwhere}: must be an object")
                        continue
                    for key in craw:
                        if key not in ("id", "context", "sound", "rule", "example"):
                            self.err(f"{cwhere}: unknown key {key!r}")
                    case_id = craw.get("id")
                    if not _is_str(case_id):
                        self.err(f"{cwhere}: missing or empty 'id'")
                        case_id_val = ""
                    elif case_id in case_ids:
                        self.err(f"{cwhere}: duplicate case id {case_id!r} for {code}")
                        case_id_val = case_id
                    else:
                        case_ids.add(case_id)
                        case_id_val = case_id
                    context = self._req_str(craw, "context", cwhere).strip()
                    sound = self._req_str(craw, "sound", cwhere).strip()
                    rule = self._req_str(craw, "rule", cwhere).strip()
                    example = {
                        "target": "",
                        "translation": "",
                        "literal": None,
                        "romanization": "",
                    }
                    ex_raw = craw.get("example")
                    if not isinstance(ex_raw, dict):
                        self.err(f"{cwhere}: missing or invalid 'example' (must be an object)")
                    else:
                        ewhere = f"{cwhere}.example"
                        for key in ex_raw:
                            if key not in ("target", "translation", "literal", "romanization"):
                                self.err(f"{ewhere}: unknown key {key!r}")
                        example = {
                            "target": self._req_str(ex_raw, "target", ewhere).strip(),
                            "translation": self._req_str(ex_raw, "translation", ewhere).strip(),
                            "literal": self._required_literal(ex_raw, ewhere),
                            "romanization": self._req_str(ex_raw, "romanization", ewhere).strip(),
                        }
                    cases.append(
                        {
                            "id": case_id_val,
                            "context": context,
                            "sound": sound,
                            "rule": rule,
                            "example": example,
                        }
                    )
        if cleaned_id is not None:
            self.alphabet_letters[cleaned_id] = {
                "id": cleaned_id,
                "language": code,
                "lang": code,
                "sort_order": sort_order,
                "upper": upper,
                "lower": lower,
                "name": name,
                "pronunciation": pronunciation,
                "latin": latin,
                "note": note_val,
                "words": words,
                "cases": cases,
            }

    # --- reference validation ---------------------------------------------

    def _check_ref(self, table: str, ref_id, lang: str, where: str, field: str) -> None:
        if ref_id is None:
            return
        if not _is_str(ref_id):
            self.err(f"{where}: '{field}' must be a string id")
            return
        target = self.entities[table].get(ref_id)
        if target is None:
            self.err(f"{where}: unknown {field} {ref_id!r}")
        elif target["language"] != lang:
            self.err(f"{where}: {field} {ref_id!r} belongs to another language")

    def _validate_references(self) -> None:
        for eid, lesson in self.entities["lessons"].items():
            where = f"lessons[{eid}]"
            self._check_ref("units", lesson.get("unit_id") or "", lesson["language"], where, "unit_id")
            self._check_ref("phrase_packs", lesson.get("pack_id"), lesson["language"], where, "pack_id")
        for iid, item in self.entities["items"].items():
            where = f"items[{iid}]"
            self._check_ref("lessons", item.get("lesson_id"), item["language"], where, "lesson_id")
            self._check_ref("phrase_packs", item.get("pack_id"), item["language"], where, "pack_id")
            if item.get("situation") is None and item.get("pack_id"):
                pack = self.entities["phrase_packs"].get(item["pack_id"])
                if pack is not None:
                    item["situation"] = pack["situation"]
            elif item.get("situation") is not None and not isinstance(item["situation"], str):
                self.err(f"{where}: 'situation' must be a string")
                item["situation"] = None
        for did, dialogue in self.entities["dialogues"].items():
            where = f"dialogues[{did}]"
            self._check_ref("lessons", dialogue.get("lesson_id"), dialogue["language"], where, "lesson_id")
            self._check_ref("phrase_packs", dialogue.get("pack_id"), dialogue["language"], where, "pack_id")
        for gid, grammar in self.entities["grammar_points"].items():
            where = f"grammar_points[{gid}]"
            self._check_ref("lessons", grammar.get("lesson_id"), grammar["language"], where, "lesson_id")
        for sid, module in self.entities["script_modules"].items():
            where = f"script_modules[{sid}]"
            self._check_ref("lessons", module.get("lesson_id"), module["language"], where, "lesson_id")
        for eid, exercise in self.entities["exercises"].items():
            where = f"exercises[{eid}]"
            self._check_ref("lessons", exercise.get("lesson_id"), exercise["language"], where, "lesson_id")
            self._check_ref("items", exercise.get("item_id"), exercise["language"], where, "item_id")
        for bid, builder in self.entities["sentence_builders"].items():
            where = f"sentence_builders[{bid}]"
            self._check_ref(
                "sentence_patterns", builder.get("pattern_id"), builder["language"], where, "pattern_id"
            )
            self._check_ref(
                "core_words", builder.get("focus_word_id"), builder["language"], where, "focus_word_id"
            )

    def _validate_content_rules(self) -> None:
        if self.content_rules.get("require_literals"):
            missing_items = sorted(
                iid for iid, item in self.entities["items"].items() if not item.get("literal")
            )
            if missing_items:
                self.err(self._missing_ids_message("require_literals", "items", missing_items))
            missing_lines: list[str] = []
            for did in sorted(self.lines):
                for line in sorted(self.lines[did], key=lambda l: l.get("seq", 0)):
                    if not line.get("literal"):
                        missing_lines.append(f"{did}:{line.get('seq')}")
            if missing_lines:
                self.err(self._missing_ids_message("require_literals", "dialogue lines", missing_lines))
        if self.content_rules.get("require_grammar_all_languages"):
            covered = {
                g.get("lesson_id")
                for g in self.entities["grammar_points"].values()
                if g.get("lesson_id")
            }
            missing_lessons = sorted(
                lid
                for lid, lesson in self.entities["lessons"].items()
                if lesson.get("type") != "script" and lid not in covered
            )
            if missing_lessons:
                shown = ", ".join(missing_lessons[:10])
                extra = f" (+{len(missing_lessons) - 10} more)" if len(missing_lessons) > 10 else ""
                self.err(
                    "content_rules.require_grammar_all_languages: missing grammar point for "
                    f"{len(missing_lessons)} lessons: {shown}{extra}"
                )
        if self.content_rules.get("require_core"):
            missing_files = [
                lang["code"] for lang in self.languages if lang["code"] not in self.core_file_langs
            ]
            if missing_files:
                shown = ", ".join(missing_files[:10])
                extra = f" (+{len(missing_files) - 10} more)" if len(missing_files) > 10 else ""
                self.err(
                    "content_rules.require_core: missing core.json for "
                    f"{len(missing_files)} languages: {shown}{extra}"
                )
            for lang in self.languages:
                code = lang["code"]
                if code not in self.core_file_langs:
                    continue
                words = [w for w in self.entities["core_words"].values() if w["language"] == code]
                patterns = [
                    p for p in self.entities["sentence_patterns"].values() if p["language"] == code
                ]
                builders = [
                    b for b in self.entities["sentence_builders"].values() if b["language"] == code
                ]
                if len(words) != CORE_REQUIRED_WORDS:
                    present_ranks = {
                        w["rank"] for w in words if _is_int(w.get("rank")) and 1 <= w["rank"] <= 100
                    }
                    missing_ranks = [
                        str(r) for r in range(1, CORE_REQUIRED_WORDS + 1) if r not in present_ranks
                    ]
                    msg = (
                        f"content_rules.require_core: {code} must have exactly {CORE_REQUIRED_WORDS} "
                        f"core_words (found {len(words)})"
                    )
                    if missing_ranks:
                        shown = ", ".join(missing_ranks[:10])
                        extra = f" (+{len(missing_ranks) - 10} more)" if len(missing_ranks) > 10 else ""
                        msg += f"; missing ranks: {shown}{extra}"
                    self.err(msg)
                if len(patterns) < CORE_MIN_PATTERNS:
                    self.err(
                        f"content_rules.require_core: {code} must have at least {CORE_MIN_PATTERNS} "
                        f"sentence_patterns (found {len(patterns)})"
                    )
                if len(builders) < CORE_MIN_BUILDERS:
                    self.err(
                        f"content_rules.require_core: {code} must have at least {CORE_MIN_BUILDERS} "
                        f"sentence_builders (found {len(builders)})"
                    )
        if self.content_rules.get("require_core_forms"):
            missing_pos: list[str] = []
            missing_groups: list[str] = []
            few_forms: list[str] = []
            verb_groups: list[str] = []
            verb_forms: list[str] = []
            few_examples: list[str] = []
            for wid, word in sorted(self.entities["core_words"].items()):
                pos = word.get("pos")
                if not pos:
                    missing_pos.append(wid)
                groups = word.get("form_groups") or []
                total_forms = sum(len(g.get("forms") or []) for g in groups)
                if len(groups) < 1:
                    missing_groups.append(wid)
                elif total_forms < CORE_MIN_FORMS_TOTAL:
                    few_forms.append(wid)
                if pos == "verb":
                    if len(groups) < CORE_VERB_MIN_GROUPS:
                        verb_groups.append(wid)
                    if total_forms < CORE_VERB_MIN_FORMS:
                        verb_forms.append(wid)
                if len(word.get("examples") or []) < CORE_MIN_EXAMPLES:
                    few_examples.append(wid)
            self._rule_ids_error(
                "require_core_forms", "missing or invalid 'pos'", missing_pos
            )
            self._rule_ids_error(
                "require_core_forms",
                "missing 'form_groups' (need at least 1 group)",
                missing_groups,
            )
            self._rule_ids_error(
                "require_core_forms",
                f"fewer than {CORE_MIN_FORMS_TOTAL} total forms",
                few_forms,
            )
            self._rule_ids_error(
                "require_core_forms",
                f"verb with fewer than {CORE_VERB_MIN_GROUPS} form_groups",
                verb_groups,
            )
            self._rule_ids_error(
                "require_core_forms",
                f"verb with fewer than {CORE_VERB_MIN_FORMS} total forms",
                verb_forms,
            )
            self._rule_ids_error(
                "require_core_forms",
                f"fewer than {CORE_MIN_EXAMPLES} valid 'examples'",
                few_examples,
            )
            for lang in self.languages:
                code = lang["code"]
                verb_count = sum(
                    1
                    for w in self.entities["core_words"].values()
                    if w["language"] == code and w.get("pos") == "verb"
                )
                if verb_count < CORE_MIN_VERBS:
                    self.err(
                        f"content_rules.require_core_forms: {code} must have at least "
                        f"{CORE_MIN_VERBS} core_words with pos 'verb' (found {verb_count})"
                    )
        if self.content_rules.get("require_alphabet"):
            missing_files = [
                code for code in ALPHABET_REQUIRED_LANGS if code not in self.alphabet_file_langs
            ]
            if missing_files:
                shown = ", ".join(missing_files[:10])
                extra = f" (+{len(missing_files) - 10} more)" if len(missing_files) > 10 else ""
                self.err(
                    "content_rules.require_alphabet: missing alphabet.json for "
                    f"{len(missing_files)} languages: {shown}{extra}"
                )
            for code in ALPHABET_REQUIRED_LANGS:
                if code not in self.alphabet_file_langs:
                    continue
                letters = [
                    letter
                    for letter in self.alphabet_letters.values()
                    if letter["language"] == code
                ]
                if len(letters) != ALPHABET_REQUIRED_LETTERS:
                    self.err(
                        f"content_rules.require_alphabet: {code} must have exactly "
                        f"{ALPHABET_REQUIRED_LETTERS} letters (found {len(letters)})"
                    )
                order_counts: dict[int, int] = {}
                for letter in letters:
                    order = letter.get("sort_order", 0)
                    order_counts[order] = order_counts.get(order, 0) + 1
                out_of_range = sorted(
                    letter["id"]
                    for letter in letters
                    if not 1 <= letter.get("sort_order", 0) <= ALPHABET_REQUIRED_LETTERS
                )
                if out_of_range:
                    self._alphabet_ids_error(
                        "letters with sort_order outside 1..33", out_of_range
                    )
                dup_order_ids = sorted(
                    letter["id"]
                    for letter in letters
                    if order_counts.get(letter.get("sort_order", 0), 0) > 1
                )
                if dup_order_ids:
                    self._alphabet_ids_error("duplicate sort_order", dup_order_ids)
                missing_orders = [
                    n for n in range(1, ALPHABET_REQUIRED_LETTERS + 1) if n not in order_counts
                ]
                if missing_orders:
                    shown = ", ".join(str(n) for n in missing_orders[:10])
                    extra = (
                        f" (+{len(missing_orders) - 10} more)"
                        if len(missing_orders) > 10
                        else ""
                    )
                    self.err(
                        f"content_rules.require_alphabet: {code} missing sort_order values: "
                        f"{shown}{extra}"
                    )
                few_words = sorted(
                    letter["id"]
                    for letter in letters
                    if len(letter.get("words") or []) < ALPHABET_MIN_WORDS
                )
                if few_words:
                    self._alphabet_ids_error(
                        f"fewer than {ALPHABET_MIN_WORDS} example words", few_words
                    )
                case_letters = sum(
                    1
                    for letter in letters
                    if len(letter.get("cases") or []) >= ALPHABET_MIN_CASES
                )
                if case_letters < ALPHABET_MIN_CASE_LETTERS:
                    self.err(
                        f"content_rules.require_alphabet: {code} must have at least "
                        f"{ALPHABET_MIN_CASE_LETTERS} letters with at least "
                        f"{ALPHABET_MIN_CASES} contextual cases (found {case_letters})"
                    )

    def _alphabet_ids_error(self, what: str, ids: list[str]) -> None:
        shown = ", ".join(ids[:10])
        extra = f" (+{len(ids) - 10} more)" if len(ids) > 10 else ""
        self.err(
            f"content_rules.require_alphabet: {what} on {len(ids)} letters: {shown}{extra}"
        )

    def _rule_ids_error(self, rule: str, what: str, ids: list[str]) -> None:
        if not ids:
            return
        shown = ", ".join(ids[:10])
        extra = f" (+{len(ids) - 10} more)" if len(ids) > 10 else ""
        self.err(f"content_rules.{rule}: {what} on {len(ids)} core_words: {shown}{extra}")

    def _missing_ids_message(self, rule: str, what: str, ids: list[str]) -> str:
        shown = ", ".join(ids[:10])
        extra = f" (+{len(ids) - 10} more)" if len(ids) > 10 else ""
        return f"content_rules.{rule}: missing 'literal' on {len(ids)} {what}: {shown}{extra}"

    def _validate_cross_language(self) -> None:
        for lang in self.languages:
            code = lang["code"]
            has_any = any(
                any(e["language"] == code for e in self.entities[key].values())
                for key in ("units", "lessons", "items", "phrase_packs")
            )
            if not has_any:
                self.err(f"{code}/: language has no seed entities")


def parse_and_validate(content_path: str | Path) -> _Validator:
    validator = _Validator(Path(content_path))
    validator.load()
    if validator.errors:
        raise ContentValidationError(validator.errors)
    return validator


def content_hash(content_path: str | Path) -> str:
    root = Path(content_path)
    digest = hashlib.sha256()
    files = [root / "languages.json"]
    for lang_dir in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        files.extend(sorted(lang_dir.glob("*.json")))
    for path in files:
        if path.is_file():
            digest.update(str(path.relative_to(root)).encode("utf-8"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


def read_seed_meta(content_path: str | Path) -> dict:
    manifest = Path(content_path) / "languages.json"
    if not manifest.is_file():
        return {"seed_version": "", "content_hash": ""}
    data = json.loads(manifest.read_text(encoding="utf-8"))
    return {
        "seed_version": data.get("seed_version", ""),
        "content_hash": content_hash(content_path),
    }


def _counts_for(validator: _Validator) -> dict:
    report: dict[str, dict[str, int]] = {}
    keys = [
        "units",
        "lessons",
        "items",
        "dialogues",
        "grammar_points",
        "phrase_packs",
        "script_modules",
        "exercises",
        "core_words",
        "sentence_patterns",
        "sentence_builders",
    ]
    for lang in validator.languages:
        code = lang["code"]
        counts = {key: 0 for key in keys}
        for stat_key in CORE_STAT_KEYS:
            counts[stat_key] = 0
        for stat_key in ALPHABET_STAT_KEYS:
            counts[stat_key] = 0
        counts["dialogue_lines"] = 0
        for key in keys:
            counts[key] = sum(1 for e in validator.entities[key].values() if e["language"] == code)
        counts["dialogue_lines"] = sum(
            len(validator.lines.get(did, []))
            for did, d in validator.entities["dialogues"].items()
            if d["language"] == code
        )
        for word in validator.entities["core_words"].values():
            if word["language"] != code:
                continue
            groups = word.get("form_groups") or []
            if groups:
                counts["core_words_with_forms"] += 1
            counts["core_word_form_groups"] += len(groups)
            counts["core_word_forms"] += sum(len(g.get("forms") or []) for g in groups)
            counts["core_word_examples"] += len(word.get("examples") or [])
        for letter in validator.alphabet_letters.values():
            if letter["language"] != code:
                continue
            counts["alphabet_letters"] += 1
            counts["alphabet_words"] += len(letter.get("words") or [])
            counts["alphabet_cases"] += len(letter.get("cases") or [])
        report[code] = counts
    totals = {key: sum(c[key] for c in report.values()) for key in next(iter(report.values()))} if report else {}
    return {"seed_version": validator.seed_version, "languages": report, "totals": totals, "files": validator.files}


def validate_content(content_path: str | Path) -> dict:
    """Validate content and return the counts report; raises ContentValidationError."""
    validator = parse_and_validate(content_path)
    return _counts_for(validator)


def _upsert(
    conn: sqlite3.Connection,
    table: str,
    values: dict,
    conflict_update: list[str] | None = None,
    conflict_col: str = "id",
) -> None:
    columns = list(values.keys())
    placeholders = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
    if conflict_update:
        sets = ", ".join(f"{col} = excluded.{col}" for col in conflict_update)
        sql += f" ON CONFLICT({conflict_col}) DO UPDATE SET {sets}"
    conn.execute(sql, [values[col] for col in columns])


def _apply(conn: sqlite3.Connection, validator: _Validator) -> None:
    now = dbmod.now_iso()
    for lang in validator.languages:
        _upsert(
            conn,
            "languages",
            {
                "code": lang["code"],
                "name": lang["name"],
                "native_name": lang["native_name"],
                "tts_lang": lang["tts_lang"],
                "has_writing": 1 if lang["has_writing"] else 0,
                "romanization_required": 1 if lang["romanization_required"] else 0,
                "sort_order": lang["sort_order"],
            },
            ["name", "native_name", "tts_lang", "has_writing", "romanization_required", "sort_order"],
            conflict_col="code",
        )

    for uid, unit in validator.entities["units"].items():
        _upsert(conn, "units", unit, ["language", "title", "description", "cefr", "theme", "sort_order"])

    for pid, pack in validator.entities["phrase_packs"].items():
        _upsert(conn, "phrase_packs", pack, ["language", "title", "description", "situation", "sort_order"])

    for lid, lesson in validator.entities["lessons"].items():
        _upsert(
            conn,
            "lessons",
            lesson,
            ["unit_id", "language", "title", "subtitle", "type", "cefr", "pack_id", "estimated_minutes", "sort_order"],
        )

    for iid, item in validator.entities["items"].items():
        values = {
            "id": item["id"],
            "language": item["language"],
            "kind": item["kind"],
            "target": item["target"],
            "translation": item["translation"],
            "romanization": item["romanization"],
            "literal": item["literal"],
            "audio_text": item["audio_text"],
            "tags": dbmod.dumps(item["tags"]),
            "notes": item["notes"],
            "lesson_id": item["lesson_id"],
            "pack_id": item["pack_id"],
            "situation": item["situation"],
            "sort_order": item["sort_order"],
            "created_at": now,
            "updated_at": now,
        }
        _upsert(
            conn,
            "items",
            values,
            [
                "language",
                "kind",
                "target",
                "translation",
                "romanization",
                "literal",
                "audio_text",
                "tags",
                "notes",
                "lesson_id",
                "pack_id",
                "situation",
                "sort_order",
                "updated_at",
            ],
        )

    for did, dialogue in validator.entities["dialogues"].items():
        _upsert(
            conn,
            "dialogues",
            dialogue,
            ["language", "lesson_id", "pack_id", "title", "description", "situation", "sort_order"],
        )
        conn.execute("DELETE FROM dialogue_lines WHERE dialogue_id = ?", (did,))
        for line in validator.lines.get(did, []):
            conn.execute(
                """
                INSERT INTO dialogue_lines
                    (id, dialogue_id, seq, speaker, target, translation, romanization, literal, audio_text, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"{did}:{line['seq']}",
                    did,
                    line["seq"],
                    line["speaker"],
                    line["target"],
                    line["translation"],
                    line["romanization"],
                    line["literal"],
                    line["audio_text"],
                    line["notes"],
                ),
            )

    for gid, grammar in validator.entities["grammar_points"].items():
        _upsert(
            conn,
            "grammar_points",
            {
                "id": grammar["id"],
                "language": grammar["language"],
                "lesson_id": grammar["lesson_id"],
                "title": grammar["title"],
                "explanation": grammar["explanation"],
                "examples": dbmod.dumps(grammar["examples"]),
                "sort_order": grammar["sort_order"],
            },
            ["language", "lesson_id", "title", "explanation", "examples", "sort_order"],
        )

    for sid, module in validator.entities["script_modules"].items():
        _upsert(
            conn,
            "script_modules",
            {
                "id": module["id"],
                "language": module["language"],
                "lesson_id": module["lesson_id"],
                "title": module["title"],
                "description": module["description"],
                "sections": dbmod.dumps(module["sections"]),
                "sort_order": module["sort_order"],
            },
            ["language", "lesson_id", "title", "description", "sections", "sort_order"],
        )

    for eid, exercise in validator.entities["exercises"].items():
        _upsert(
            conn,
            "exercises",
            {
                "id": exercise["id"],
                "language": exercise["language"],
                "lesson_id": exercise["lesson_id"],
                "item_id": exercise["item_id"],
                "type": exercise["type"],
                "prompt": exercise["prompt"],
                "payload": dbmod.dumps(exercise["payload"]),
                "answer": exercise["answer"],
                "alternatives": dbmod.dumps(exercise["alternatives"]),
                "explanation": exercise["explanation"],
                "sort_order": exercise["sort_order"],
            },
            [
                "language",
                "lesson_id",
                "item_id",
                "type",
                "prompt",
                "payload",
                "answer",
                "alternatives",
                "explanation",
                "sort_order",
            ],
        )

    for wid, word in validator.entities["core_words"].items():
        _upsert(
            conn,
            "core_words",
            {
                "id": word["id"],
                "lang": word["language"],
                "rank": word["rank"],
                "word": word["word"],
                "translation": word["translation"],
                "literal": word["literal"],
                "romanization": word["romanization"],
                "audio_text": word["audio_text"],
                "group_name": word["group"],
                "tags": dbmod.dumps(word["tags"]),
                "sort_order": word["sort_order"],
                "pos": word.get("pos"),
                "form_groups": dbmod.dumps(word.get("form_groups") or []),
                "examples": dbmod.dumps(word.get("examples") or []),
            },
            [
                "lang",
                "rank",
                "word",
                "translation",
                "literal",
                "romanization",
                "audio_text",
                "group_name",
                "tags",
                "sort_order",
                "pos",
                "form_groups",
                "examples",
            ],
        )

    for pid, pattern in validator.entities["sentence_patterns"].items():
        _upsert(
            conn,
            "sentence_patterns",
            {
                "id": pattern["id"],
                "lang": pattern["language"],
                "title": pattern["title"],
                "formula": pattern["formula"],
                "grammar_note": pattern["grammar_note"],
                "sort_order": pattern["sort_order"],
            },
            ["lang", "title", "formula", "grammar_note", "sort_order"],
        )

    for bid, builder in validator.entities["sentence_builders"].items():
        _upsert(
            conn,
            "sentence_builders",
            {
                "id": builder["id"],
                "lang": builder["language"],
                "pattern_id": builder["pattern_id"],
                "target": builder["target"],
                "translation": builder["translation"],
                "literal": builder["literal"],
                "romanization": builder["romanization"],
                "tokens": dbmod.dumps(builder["tokens"]),
                "gap_word": builder["gap_word"],
                "focus_word_id": builder["focus_word_id"],
                "sort_order": builder["sort_order"],
            },
            [
                "lang",
                "pattern_id",
                "target",
                "translation",
                "literal",
                "romanization",
                "tokens",
                "gap_word",
                "focus_word_id",
                "sort_order",
            ],
        )

    for code, alphabet_meta in validator.alphabet_meta.items():
        _upsert(
            conn,
            "alphabet_meta",
            {
                "lang": code,
                "title": alphabet_meta["title"],
                "note": alphabet_meta["note"],
                "special_notes": dbmod.dumps(alphabet_meta["special_notes"]),
            },
            ["title", "note", "special_notes"],
            conflict_col="lang",
        )

    for lid, letter in validator.alphabet_letters.items():
        _upsert(
            conn,
            "alphabet_letters",
            {
                "id": lid,
                "lang": letter["language"],
                "sort_order": letter["sort_order"],
                "upper": letter["upper"],
                "lower": letter["lower"],
                "name": letter["name"],
                "pronunciation": letter["pronunciation"],
                "latin": letter["latin"],
                "note": letter["note"],
                "words": dbmod.dumps(letter["words"]),
                "cases": dbmod.dumps(letter["cases"]),
            },
            [
                "lang",
                "sort_order",
                "upper",
                "lower",
                "name",
                "pronunciation",
                "latin",
                "note",
                "words",
                "cases",
            ],
        )

    meta = {
        "seed_version": validator.seed_version,
        "content_hash": content_hash(validator.root),
        "schema_version": str(SCHEMA_VERSION),
        "loaded_at": now,
    }
    for key, value in meta.items():
        conn.execute(
            """
            INSERT INTO content_meta (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )


def load_content(content_path: str | Path, db_or_conn=None) -> dict:
    """Validate and upsert all seed content. Idempotent; validates fully before writing."""
    validator = parse_and_validate(content_path)
    report = _counts_for(validator)
    report["content_hash"] = content_hash(content_path)

    own = False
    if isinstance(db_or_conn, sqlite3.Connection):
        conn = db_or_conn
    else:
        conn = dbmod.connect(db_or_conn if db_or_conn is not None else dbmod.DEFAULT_DB_PATH)
        own = True
    try:
        schema.init_db(conn)
        with conn:
            _apply(conn, validator)
        report["loaded_at"] = clock.to_iso(clock.now_utc())
        return report
    finally:
        if own:
            conn.close()
