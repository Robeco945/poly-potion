"""Generated Core-100 content helpers for backend tests (temp copies only)."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"
ALL_LANGS = ("it", "fi", "ru", "uk", "zh")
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


OTHER_CORE_POS = [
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


def core_words_for(lang: str, count: int = 100) -> list[dict]:
    words = []
    needs_rom = lang in ("ru", "uk", "zh")
    for n in range(1, count + 1):
        group = CORE_GROUPS[(n - 1) % len(CORE_GROUPS)]
        word = f"{lang}word{n}"
        translation = f"meaning {lang} {n}"
        if n <= 10:
            pos = "verb"
            group_specs = [("Present", 3), ("Past", 3)]
        else:
            pos = OTHER_CORE_POS[(n - 11) % len(OTHER_CORE_POS)]
            group_specs = [("Variants", 2 if n % 2 == 0 else 3)]
        form_groups = []
        for gidx, (glabel, form_count) in enumerate(group_specs, start=1):
            forms = []
            for fidx in range(1, form_count + 1):
                entry = {
                    "label": f"form {fidx}",
                    "form": f"{word}-form-{gidx}-{fidx}",
                    "romanization": (
                        f"{lang}rom form {n}-{gidx}-{fidx}" if needs_rom else None
                    ),
                }
                if gidx == 1 and fidx == 1 and n % 2 == 1:
                    entry["note"] = f"usage note {n}"
                forms.append(entry)
            form_groups.append({"label": glabel, "forms": forms})
        examples = [
            {
                "target": f"{word} example {eidx}.",
                "translation": f"Example sentence {n}.{eidx}.",
                "literal": f"{word} (word) example {eidx}",
                "romanization": (
                    f"{lang}rom example {n}.{eidx}" if needs_rom else None
                ),
            }
            for eidx in (1, 2)
        ]
        words.append(
            {
                "id": f"{lang}.core.{n}",
                "lang": lang,
                "rank": n,
                "word": word,
                "translation": translation,
                "literal": f"{word} ({translation})",
                "romanization": f"{lang}rom{n}" if needs_rom else None,
                "audio_text": word,
                "group": group,
                "tags": ["core"],
                "sort_order": n,
                "pos": pos,
                "form_groups": form_groups,
                "examples": examples,
            }
        )
    return words


def patterns_for(lang: str, count: int = 8) -> list[dict]:
    return [
        {
            "id": f"{lang}.pattern.{idx}",
            "lang": lang,
            "title": f"Pattern {idx}",
            "formula": "[subject] + [verb] + [object]",
            "grammar_note": f"Plain-English grammar note for pattern {idx}.",
            "sort_order": idx,
        }
        for idx in range(1, count + 1)
    ]


def builders_for(lang: str, pattern_count: int = 8, count: int = 20) -> list[dict]:
    builders = []
    for idx in range(1, count + 1):
        pattern_id = f"{lang}.pattern.{((idx - 1) % pattern_count) + 1}"
        tokens = [f"{lang}tok{idx}a", f"{lang}tok{idx}b", f"{lang}tok{idx}c"]
        builders.append(
            {
                "id": f"{lang}.sb.{idx}",
                "lang": lang,
                "pattern_id": pattern_id,
                "sort_order": idx,
                "target": " ".join(tokens) + ".",
                "translation": f"Builder sentence {lang} {idx}.",
                "literal": (
                    f"{tokens[0]} (a) {tokens[1]} (b) {tokens[2]} (c)"
                ),
                "romanization": (
                    f"{lang}rom sentence {idx}" if lang in ("ru", "uk", "zh") else None
                ),
                "tokens": tokens,
                "gap_word": tokens[1],
                "focus_word_id": f"{lang}.core.1",
            }
        )
    return builders


def core_document(
    lang: str,
    words: int = 100,
    patterns: int = 8,
    builders: int = 20,
) -> dict:
    return {
        "schema_version": 1,
        "core_words": core_words_for(lang, words),
        "sentence_patterns": patterns_for(lang, patterns),
        "sentence_builders": builders_for(lang, patterns, builders),
    }


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def copy_fixture(tmp_path: Path) -> Path:
    dest = tmp_path / f"content_core_{uuid.uuid4().hex[:8]}"
    shutil.copytree(FIXTURE, dest)
    return dest


def write_core_files(
    dest: Path,
    langs=ALL_LANGS,
    words: int = 100,
    patterns: int = 8,
    builders: int = 20,
) -> Path:
    for lang in langs:
        write_json(dest / lang / "core.json", core_document(lang, words, patterns, builders))
    return dest


def core_content_copy(
    tmp_path: Path,
    langs=ALL_LANGS,
    words: int = 100,
    patterns: int = 8,
    builders: int = 20,
) -> Path:
    dest = copy_fixture(tmp_path)
    return write_core_files(dest, langs=langs, words=words, patterns=patterns, builders=builders)


def set_rules(dest: Path, **rules) -> None:
    path = dest / "languages.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["content_rules"] = {**data.get("content_rules", {}), **rules}
    write_json(path, data)
