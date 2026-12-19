"""v2h backend tests: Core-100 content schema, loader, validator and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend import content as content_mod
from backend import db as dbmod
from backend import schema
from core_testlib import (
    ALL_LANGS,
    copy_fixture,
    core_content_copy,
    set_rules,
)
from helpers import read_json, table_count, write_json as helpers_write_json

ROOT = Path(__file__).resolve().parent.parent


def _edit(dest: Path, rel: str, mutate_fn) -> None:
    path = dest / rel
    data = read_json(path)
    mutate_fn(data)
    helpers_write_json(path, data)


def _invalid(dest: Path, needle: str):
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.validate_content(dest)
    joined = " ".join(exc.value.errors)
    assert needle in joined, exc.value.errors
    return exc.value.errors


# --- loader, report, idempotency -------------------------------------------


def test_core_content_loads_reports_and_reloads(tmp_path):
    dest = core_content_copy(tmp_path)
    report = content_mod.validate_content(dest)
    it = report["languages"]["it"]
    assert it["core_words"] == 100
    assert it["sentence_patterns"] == 8
    assert it["sentence_builders"] == 20
    assert report["totals"]["core_words"] == 500
    assert report["totals"]["sentence_patterns"] == 40
    assert report["totals"]["sentence_builders"] == 100
    assert it["core_words_with_forms"] == 100
    assert it["core_word_form_groups"] == 110
    assert it["core_word_forms"] == 285
    assert it["core_word_examples"] == 200
    assert report["totals"]["core_words_with_forms"] == 500
    assert report["totals"]["core_word_form_groups"] == 550
    assert report["totals"]["core_word_forms"] == 1425
    assert report["totals"]["core_word_examples"] == 1000
    assert "it/core.json" in report["files"]

    db_path = tmp_path / "core.sqlite3"
    report = content_mod.load_content(dest, db_path)
    connector = dbmod.connect(db_path)
    try:
        assert table_count(connector, "core_words") == 500
        assert table_count(connector, "sentence_patterns") == 40
        assert table_count(connector, "sentence_builders") == 100
        word = connector.execute("SELECT * FROM core_words WHERE id = 'it.core.1'").fetchone()
        assert word["lang"] == "it"
        assert word["rank"] == 1
        assert word["word"] == "itword1"
        assert word["translation"] == "meaning it 1"
        assert word["literal"] == "itword1 (meaning it 1)"
        assert word["romanization"] is None
        assert word["group_name"] == "pronouns"
        assert json.loads(word["tags"]) == ["core"]
        assert word["audio_text"] == "itword1"
        assert word["pos"] == "verb"
        stored_groups = json.loads(word["form_groups"])
        assert [g["label"] for g in stored_groups] == ["Present", "Past"]
        assert len(stored_groups[0]["forms"]) == 3
        assert stored_groups[0]["forms"][0] == {
            "label": "form 1",
            "form": "itword1-form-1-1",
            "romanization": None,
            "note": "usage note 1",
        }
        stored_examples = json.loads(word["examples"])
        assert len(stored_examples) == 2
        assert stored_examples[0] == {
            "target": "itword1 example 1.",
            "translation": "Example sentence 1.1.",
            "literal": "itword1 (word) example 1",
            "romanization": None,
        }
        ru_word = connector.execute("SELECT * FROM core_words WHERE id = 'ru.core.1'").fetchone()
        assert ru_word["romanization"] == "rurom1"
        ru_groups = json.loads(ru_word["form_groups"])
        assert ru_groups[0]["forms"][0]["romanization"] == "rurom form 1-1-1"
        ru_examples = json.loads(ru_word["examples"])
        assert ru_examples[0]["romanization"] == "rurom example 1.1"

        pattern = connector.execute(
            "SELECT * FROM sentence_patterns WHERE id = 'it.pattern.1'"
        ).fetchone()
        assert pattern["lang"] == "it"
        assert pattern["title"] == "Pattern 1"
        assert pattern["formula"] == "[subject] + [verb] + [object]"
        assert pattern["grammar_note"] == "Plain-English grammar note for pattern 1."
        assert pattern["sort_order"] == 1

        builder = connector.execute(
            "SELECT * FROM sentence_builders WHERE id = 'it.sb.1'"
        ).fetchone()
        assert builder["lang"] == "it"
        assert builder["pattern_id"] == "it.pattern.1"
        assert json.loads(builder["tokens"]) == ["ittok1a", "ittok1b", "ittok1c"]
        assert builder["gap_word"] == "ittok1b"
        assert builder["focus_word_id"] == "it.core.1"
        assert builder["romanization"] is None
        ru_builder = connector.execute(
            "SELECT * FROM sentence_builders WHERE id = 'ru.sb.1'"
        ).fetchone()
        assert ru_builder["romanization"] == "rurom sentence 1"

        with connector:
            connector.execute(
                """
                INSERT INTO srs_cards (id, language, ref_type, ref_id, source, front, back, romanization,
                                       audio_text, ease, interval_days, due_at, reps, lapses, state,
                                       suspended, created_at, updated_at)
                VALUES ('srs:core:it.core.1', 'it', 'core_word', 'it.core.1', 'core',
                        'itword1', 'meaning it 1', NULL, 'itword1', 2.5, 0,
                        '2026-12-18T10:00:00+00:00', 0, 0, 'new', 0,
                        '2026-12-18T10:00:00+00:00', '2026-12-18T10:00:00+00:00')
                """
            )
    finally:
        connector.close()

    # Re-seed updates content and preserves user SRS state.
    def update_word(data):
        data["core_words"][0]["translation"] = "updated meaning"
        data["core_words"][0]["literal"] = "itword1 (updated meaning)"

    _edit(dest, "it/core.json", update_word)
    report2 = content_mod.load_content(dest, db_path)
    assert report2["languages"]["it"]["core_words"] == 100
    connector = dbmod.connect(db_path)
    try:
        word = connector.execute("SELECT translation FROM core_words WHERE id = 'it.core.1'").fetchone()
        assert word["translation"] == "updated meaning"
        card = connector.execute("SELECT * FROM srs_cards WHERE ref_id = 'it.core.1'").fetchone()
        assert card is not None and card["ref_type"] == "core_word"
    finally:
        connector.close()

    # Upsert-only: removing a seed entity does not delete it from the DB.
    def drop_last_word(data):
        data["core_words"] = data["core_words"][:-1]

    _edit(dest, "it/core.json", drop_last_word)
    report3 = content_mod.load_content(dest, db_path)
    assert report3["languages"]["it"]["core_words"] == 99
    connector = dbmod.connect(db_path)
    try:
        assert table_count(connector, "core_words") == 500
        assert connector.execute(
            "SELECT 1 FROM core_words WHERE id = 'it.core.100'"
        ).fetchone() is not None
    finally:
        connector.close()


# --- require_core flag -----------------------------------------------------


def test_require_core_defaults_false_and_manifest_validation(tmp_path):
    dest = copy_fixture(tmp_path)
    validator = content_mod.parse_and_validate(dest)
    assert validator.content_rules == {
        "require_literals": False,
        "require_grammar_all_languages": False,
        "require_core": False,
        "require_core_forms": False,
        "require_alphabet": False,
    }
    report = content_mod.validate_content(dest)
    assert report["languages"]["it"]["core_words"] == 0
    assert report["languages"]["it"]["sentence_patterns"] == 0
    assert report["languages"]["it"]["sentence_builders"] == 0
    assert report["totals"]["core_words"] == 0
    assert report["totals"]["sentence_patterns"] == 0
    assert report["totals"]["sentence_builders"] == 0
    assert report["languages"]["it"]["core_words_with_forms"] == 0
    assert report["languages"]["it"]["core_word_form_groups"] == 0
    assert report["languages"]["it"]["core_word_forms"] == 0
    assert report["languages"]["it"]["core_word_examples"] == 0
    assert report["totals"]["core_words_with_forms"] == 0
    assert report["totals"]["core_word_examples"] == 0

    set_rules(dest, require_core="yes")
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.parse_and_validate(dest)
    assert "'content_rules.require_core' must be a boolean" in " ".join(exc.value.errors)

    set_rules(dest, require_core_forms="yes")
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.parse_and_validate(dest)
    assert "'content_rules.require_core_forms' must be a boolean" in " ".join(
        exc.value.errors
    )

    missing = copy_fixture(tmp_path)
    set_rules(missing, require_core=True)
    errors = _invalid(missing, "content_rules.require_core")
    joined = " ".join(errors)
    assert "missing core.json for 5 languages" in joined
    for code in ALL_LANGS:
        assert code in joined


def test_require_core_passes_all_languages_and_enforces_minimums(tmp_path):
    dest = core_content_copy(tmp_path)
    set_rules(dest, require_core=True)
    report = content_mod.validate_content(dest)
    assert report["totals"]["core_words"] == 500

    missing_file = core_content_copy(tmp_path)
    set_rules(missing_file, require_core=True)
    (missing_file / "uk" / "core.json").unlink()
    errors = _invalid(missing_file, "missing core.json for 1 languages: uk")
    assert all("require_core" in e for e in errors)

    # Word count + capped missing-rank list.
    dest_words = core_content_copy(tmp_path)
    set_rules(dest_words, require_core=True)
    _edit(dest_words, "it/core.json", lambda data: data.__setitem__("core_words", data["core_words"][:15]))
    errors = _invalid(dest_words, "it must have exactly 100 core_words (found 15)")
    joined = " ".join(errors)
    assert "missing ranks: 16, 17" in joined
    assert "(+75 more)" in joined
    assert all("require_core" in e for e in errors)

    dest_patterns = core_content_copy(tmp_path)
    set_rules(dest_patterns, require_core=True)

    def fewer_patterns(data):
        data["sentence_patterns"] = data["sentence_patterns"][:7]
        for builder in data["sentence_builders"]:
            if builder["pattern_id"] == "fi.pattern.8":
                builder["pattern_id"] = "fi.pattern.1"

    _edit(dest_patterns, "fi/core.json", fewer_patterns)
    errors = _invalid(
        dest_patterns, "fi must have at least 8 sentence_patterns (found 7)"
    )
    assert all("require_core" in e for e in errors)

    dest_builders = core_content_copy(tmp_path)
    set_rules(dest_builders, require_core=True)
    _edit(
        dest_builders,
        "fi/core.json",
        lambda data: data.__setitem__("sentence_builders", data["sentence_builders"][:19]),
    )
    errors = _invalid(
        dest_builders, "fi must have at least 20 sentence_builders (found 19)"
    )
    assert all("require_core" in e for e in errors)


# --- require_core_forms flag (v2n) -----------------------------------------


def _strip_word_forms(data):
    for word in data["core_words"]:
        word.pop("pos", None)
        word.pop("form_groups", None)
        word.pop("examples", None)


def _forms_invalid(tmp_path, mutate, needle, lang="it"):
    dest = core_content_copy(tmp_path)
    _edit(dest, f"{lang}/core.json", mutate)
    set_rules(dest, require_core_forms=True)
    errors = _invalid(dest, needle)
    return errors, " ".join(errors)


def test_require_core_forms_flag_false_allows_missing_and_valid_passes(tmp_path):
    dest = core_content_copy(tmp_path, langs=("it",))
    _edit(dest, "it/core.json", _strip_word_forms)
    report = content_mod.validate_content(dest)
    it_counts = report["languages"]["it"]
    assert it_counts["core_words"] == 100
    assert it_counts["core_words_with_forms"] == 0
    assert it_counts["core_word_form_groups"] == 0
    assert it_counts["core_word_forms"] == 0
    assert it_counts["core_word_examples"] == 0

    set_rules(dest, require_core_forms=False)
    content_mod.validate_content(dest)

    full = core_content_copy(tmp_path)
    set_rules(full, require_core_forms=True)
    report = content_mod.validate_content(full)
    assert report["languages"]["it"]["core_words_with_forms"] == 100
    assert report["languages"]["it"]["core_word_form_groups"] == 110
    assert report["languages"]["it"]["core_word_forms"] == 285
    assert report["languages"]["it"]["core_word_examples"] == 200
    assert report["totals"]["core_words_with_forms"] == 500
    assert report["totals"]["core_word_form_groups"] == 550
    assert report["totals"]["core_word_forms"] == 1425
    assert report["totals"]["core_word_examples"] == 1000


def test_require_core_forms_rejects_pos_and_form_group_issues(tmp_path):
    # Missing pos (non-verb word so verb count stays 10).
    _forms_invalid(
        tmp_path,
        lambda d: d["core_words"][10].pop("pos"),
        "missing or invalid 'pos' on 1 core_words: it.core.11",
    )

    # Invalid pos present (structural error includes word id).
    def bad_pos(d):
        d["core_words"][10]["pos"] = "bogus"

    dest = core_content_copy(tmp_path)
    _edit(dest, "it/core.json", bad_pos)
    set_rules(dest, require_core_forms=True)
    errors = _invalid(dest, "invalid 'pos' 'bogus'")
    assert any("it.core.11" in e for e in errors)

    # Missing or empty form_groups.
    for mutate in (
        lambda d: d["core_words"][10].pop("form_groups"),
        lambda d: d["core_words"][10].__setitem__("form_groups", []),
    ):
        _forms_invalid(
            tmp_path,
            mutate,
            "missing 'form_groups' (need at least 1 group) on 1 core_words: it.core.11",
        )

    # Fewer than 2 total forms.
    _forms_invalid(
        tmp_path,
        lambda d: d["core_words"][10].__setitem__(
            "form_groups",
            [
                {
                    "label": "Only",
                    "forms": [{"label": "f", "form": "v", "romanization": None}],
                }
            ],
        ),
        "fewer than 2 total forms on 1 core_words: it.core.11",
    )

    # Group missing label / empty forms (structural errors include word id).
    for mutate, needle in (
        (
            lambda d: d["core_words"][10]["form_groups"][0].pop("label"),
            "missing or empty 'label'",
        ),
        (
            lambda d: d["core_words"][10]["form_groups"][0].__setitem__("forms", []),
            "'forms' must be a non-empty list",
        ),
        (
            lambda d: d["core_words"][10]["form_groups"][0]["forms"][0].pop("label"),
            "missing or empty 'label'",
        ),
        (
            lambda d: d["core_words"][10]["form_groups"][0]["forms"][0].pop("form"),
            "missing or empty 'form'",
        ),
        (
            lambda d: d["core_words"][10]["form_groups"][0].__setitem__("bogus", 1),
            "unknown key 'bogus'",
        ),
        (
            lambda d: d["core_words"][10]["form_groups"][0]["forms"][0].__setitem__(
                "bogus", 1
            ),
            "unknown key 'bogus'",
        ),
    ):
        dest = core_content_copy(tmp_path)
        _edit(dest, "it/core.json", mutate)
        set_rules(dest, require_core_forms=True)
        errors = _invalid(dest, needle)
        assert any("it.core.11" in e for e in errors), errors

    # note must be a string when present.
    dest = core_content_copy(tmp_path)
    _edit(
        dest,
        "it/core.json",
        lambda d: d["core_words"][10]["form_groups"][0]["forms"][0].__setitem__(
            "note", 5
        ),
    )
    set_rules(dest, require_core_forms=True)
    errors = _invalid(dest, "'note' must be a string")
    assert any("it.core.11" in e for e in errors)


def test_require_core_forms_rejects_verb_requirements_and_verb_count(tmp_path):
    # Verb with <2 form groups (one group of 3 forms).
    _forms_invalid(
        tmp_path,
        lambda d: d["core_words"][0].__setitem__(
            "form_groups", d["core_words"][0]["form_groups"][:1]
        ),
        "verb with fewer than 2 form_groups on 1 core_words: it.core.1",
    )

    # Verb with 2 groups but <6 total forms (2 + 2).
    def short_verb(d):
        d["core_words"][0]["form_groups"] = [
            {
                "label": "A",
                "forms": [
                    {"label": "f1", "form": "a1", "romanization": None},
                    {"label": "f2", "form": "a2", "romanization": None},
                ],
            },
            {
                "label": "B",
                "forms": [
                    {"label": "f1", "form": "b1", "romanization": None},
                    {"label": "f2", "form": "b2", "romanization": None},
                ],
            },
        ]

    _forms_invalid(
        tmp_path,
        short_verb,
        "verb with fewer than 6 total forms on 1 core_words: it.core.1",
    )

    # Fewer than 10 verbs in a language.
    _forms_invalid(
        tmp_path,
        lambda d: d["core_words"][9].__setitem__("pos", "noun"),
        "it must have at least 10 core_words with pos 'verb' (found 9)",
    )


def test_require_core_forms_rejects_romanization_example_and_cap_errors(tmp_path):
    # Romanization required on forms and examples for ru/uk/zh.
    for lang in ("ru", "uk", "zh"):
        for idx in (0, 10):
            dest = core_content_copy(tmp_path)
            _edit(
                dest,
                f"{lang}/core.json",
                lambda d, idx=idx: d["core_words"][idx]["form_groups"][0]["forms"][
                    0
                ].pop("romanization"),
            )
            set_rules(dest, require_core_forms=True)
            errors = _invalid(dest, f"missing 'romanization' (required for {lang})")
            assert any(f"{lang}.core." in e for e in errors), errors

        dest = core_content_copy(tmp_path)
        _edit(
            dest,
            f"{lang}/core.json",
            lambda d: d["core_words"][10]["examples"][0].pop("romanization"),
        )
        set_rules(dest, require_core_forms=True)
        errors = _invalid(dest, f"missing 'romanization' (required for {lang})")
        assert any(f"{lang}.core.11" in e for e in errors), errors

    # Missing / too few examples.
    for mutate in (
        lambda d: d["core_words"][10].pop("examples"),
        lambda d: d["core_words"][10].__setitem__(
            "examples", d["core_words"][10]["examples"][:1]
        ),
    ):
        _forms_invalid(
            tmp_path,
            mutate,
            "fewer than 2 valid 'examples' on 1 core_words: it.core.11",
        )

    # Example structural errors and literal rules.
    for mutate, needle in (
        (
            lambda d: d["core_words"][10]["examples"][0].pop("target"),
            "missing or empty 'target'",
        ),
        (
            lambda d: d["core_words"][10]["examples"][0].pop("translation"),
            "missing or empty 'translation'",
        ),
        (
            lambda d: d["core_words"][10]["examples"][0].pop("literal"),
            "missing or empty 'literal'",
        ),
        (
            lambda d: d["core_words"][10]["examples"][0].__setitem__(
                "literal", "x" * 501
            ),
            "at most 500 characters",
        ),
        (
            lambda d: d["core_words"][10]["examples"][0].__setitem__(
                "literal", "line\nbreak"
            ),
            "control characters or newlines",
        ),
        (
            lambda d: d["core_words"][10]["examples"][0].__setitem__("bogus", 1),
            "unknown key 'bogus'",
        ),
        (
            lambda d: d["core_words"][10]["examples"][0].__setitem__("romanization", 5),
            "'romanization' must be a string",
        ),
    ):
        dest = core_content_copy(tmp_path)
        _edit(dest, "it/core.json", mutate)
        set_rules(dest, require_core_forms=True)
        errors = _invalid(dest, needle)
        assert any("it.core.11" in e for e in errors), errors

    # Capped missing-examples error: first 10 IDs + (+90 more).
    dest = core_content_copy(tmp_path)
    set_rules(dest, require_core_forms=True)

    def clear_examples(data):
        for word in data["core_words"]:
            word["examples"] = []

    _edit(dest, "it/core.json", clear_examples)
    errors = _invalid(dest, "fewer than 2 valid 'examples' on 100 core_words")
    msg = next(e for e in errors if "fewer than 2 valid 'examples'" in e)
    assert "(+90 more)" in msg
    assert "it.core.1" in msg
    assert len(msg) < 600

    # Capped missing-pos error too.
    dest = core_content_copy(tmp_path)
    set_rules(dest, require_core_forms=True)
    _edit(
        dest,
        "it/core.json",
        lambda d: [w.pop("pos", None) for w in d["core_words"]],
    )
    errors = _invalid(dest, "missing or invalid 'pos' on 100 core_words")
    pos_msg = next(e for e in errors if "missing or invalid 'pos'" in e)
    assert "(+90 more)" in pos_msg


# --- core_words validation -------------------------------------------------


def test_core_word_validation_errors(tmp_path):
    def check(mutate, needle, langs=("it",)):
        dest = core_content_copy(tmp_path, langs=langs)
        _edit(dest, f"{langs[0]}/core.json", mutate)
        _invalid(dest, needle)

    check(lambda d: d["core_words"][1].__setitem__("id", d["core_words"][0]["id"]), "duplicate id")
    check(lambda d: d["core_words"][0].__setitem__("id", "fi.core.x"), "must start with 'it.'")
    check(lambda d: d["core_words"][0].__setitem__("id", "it.CORE 1"), "invalid id")
    check(lambda d: d["core_words"][1].__setitem__("rank", 1), "duplicate rank 1 for it")
    check(lambda d: d["core_words"][0].__setitem__("rank", 0), "'rank' must be an integer between 1 and 100")
    check(lambda d: d["core_words"][0].__setitem__("rank", 101), "'rank' must be an integer between 1 and 100")
    check(lambda d: d["core_words"][0].__setitem__("rank", "1"), "'rank' must be an integer between 1 and 100")
    check(lambda d: d["core_words"][0].__setitem__("rank", True), "'rank' must be an integer between 1 and 100")
    check(lambda d: d["core_words"][0].__setitem__("group", "nouns"), "invalid group 'nouns'")
    check(lambda d: d["core_words"][0].pop("group"), "invalid group None")
    for field in ("word", "translation", "audio_text"):
        check(lambda d, f=field: d["core_words"][0].pop(f), f"missing or empty '{field}'")
    check(lambda d: d["core_words"][0].pop("literal"), "missing or empty 'literal'")
    check(lambda d: d["core_words"][0].__setitem__("literal", ""), "'literal' must be a non-empty string")
    check(
        lambda d: d["core_words"][0].__setitem__("literal", "x" * 501),
        "at most 500 characters",
    )
    check(
        lambda d: d["core_words"][0].__setitem__("literal", "word\n(gloss)"),
        "control characters or newlines",
    )
    check(lambda d: d["core_words"][0].__setitem__("romanization", 5), "'romanization' must be a string")
    check(lambda d: d["core_words"][0].__setitem__("tags", "core"), "'tags' must be a list of strings")
    check(lambda d: d["core_words"][0].__setitem__("lang", "fi"), "'lang' must equal 'it'")
    check(lambda d: d.__setitem__("bogus", []), "unknown key 'bogus'")

    # romanization is required for ru/uk/zh core words
    for lang in ("ru", "uk", "zh"):
        dest = core_content_copy(tmp_path, langs=(lang,))
        _edit(dest, f"{lang}/core.json", lambda d: d["core_words"][0].pop("romanization"))
        _invalid(dest, f"missing 'romanization' (required for {lang})")

    # optional top-level lang field on words is accepted when matching
    dest = core_content_copy(tmp_path, langs=("it",))
    content_mod.validate_content(dest)


# --- sentence_patterns / sentence_builders validation ----------------------


def test_pattern_and_builder_validation_errors(tmp_path):
    def check(mutate, needle, langs=("it",), rel_lang="it"):
        dest = core_content_copy(tmp_path, langs=langs)
        _edit(dest, f"{rel_lang}/core.json", mutate)
        _invalid(dest, needle)

    for field in ("title", "formula", "grammar_note"):
        check(
            lambda d, f=field: d["sentence_patterns"][0].pop(f),
            f"missing or empty '{field}'",
        )
    check(
        lambda d: d["sentence_patterns"][1].__setitem__("id", d["sentence_patterns"][0]["id"]),
        "duplicate id",
    )
    check(
        lambda d: d["sentence_patterns"][0].__setitem__("id", "fi.pattern.x"),
        "must start with 'it.'",
    )
    check(
        lambda d: d["sentence_patterns"][0].__setitem__("lang", "fi"),
        "'lang' must equal 'it'",
    )

    check(lambda d: d["sentence_builders"][0].pop("pattern_id"), "missing or empty 'pattern_id'")
    check(
        lambda d: d["sentence_builders"][0].__setitem__("pattern_id", "it.pattern.99"),
        "unknown pattern_id",
    )
    check(lambda d: d["sentence_builders"][0].pop("focus_word_id"), "missing or empty 'focus_word_id'")
    check(
        lambda d: d["sentence_builders"][0].__setitem__("focus_word_id", "it.core.999"),
        "unknown focus_word_id",
    )
    check(
        lambda d: d["sentence_builders"][0].__setitem__("pattern_id", "fi.pattern.1"),
        "belongs to another language",
        langs=("it", "fi"),
    )
    check(
        lambda d: d["sentence_builders"][0].__setitem__("focus_word_id", "fi.core.1"),
        "belongs to another language",
        langs=("it", "fi"),
    )
    for field in ("target", "translation"):
        check(
            lambda d, f=field: d["sentence_builders"][0].pop(f),
            f"missing or empty '{field}'",
        )
    check(lambda d: d["sentence_builders"][0].pop("literal"), "missing or empty 'literal'")
    check(
        lambda d: d["sentence_builders"][0].__setitem__("literal", "   "),
        "'literal' must be a non-empty string",
    )
    check(
        lambda d: d["sentence_builders"][0].__setitem__("romanization", 7),
        "'romanization' must be a string",
    )
    check(
        lambda d: d["sentence_builders"][0].__setitem__("tokens", ["onlyone"]),
        "'tokens' must be a list of at least 2 non-empty strings",
    )
    check(
        lambda d: d["sentence_builders"][0].__setitem__("tokens", ["a", ""]),
        "'tokens' must be a list of at least 2 non-empty strings",
    )
    check(
        lambda d: d["sentence_builders"][0].__setitem__("tokens", "a b"),
        "'tokens' must be a list of at least 2 non-empty strings",
    )
    check(
        lambda d: d["sentence_builders"][0]["tokens"].__setitem__(1, "different"),
        "joined 'tokens' must match 'target'",
    )
    check(lambda d: d["sentence_builders"][0].pop("gap_word"), "missing or empty 'gap_word'")
    check(
        lambda d: d["sentence_builders"][0].__setitem__("gap_word", "notatoken"),
        "'gap_word' 'notatoken' must be one of the 'tokens'",
    )

    # romanization required for ru/uk/zh builders
    for lang in ("ru", "uk", "zh"):
        dest = core_content_copy(tmp_path, langs=(lang,))
        _edit(dest, f"{lang}/core.json", lambda d: d["sentence_builders"][0].pop("romanization"))
        _invalid(dest, f"missing 'romanization' (required for {lang})")


def test_gap_word_case_rules_it_vs_zh(tmp_path):
    dest = core_content_copy(tmp_path, langs=("it",))
    _edit(
        dest,
        "it/core.json",
        lambda d: d["sentence_builders"][0].update(
            {"tokens": ["Ciao", "come", "stai"], "target": "Ciao come stai", "gap_word": "CIAO"}
        ),
    )
    content_mod.validate_content(dest)

    dest_zh = core_content_copy(tmp_path, langs=("zh",))

    def zh_mismatch(d):
        d["sentence_builders"][0].update(
            {"tokens": ["Ni", "hao"], "target": "Ni hao", "gap_word": "ni"}
        )

    _edit(dest_zh, "zh/core.json", zh_mismatch)
    _invalid(dest_zh, "'gap_word' 'ni' must be one of the 'tokens'")

    def zh_exact(d):
        d["sentence_builders"][0].update(
            {"tokens": ["Ni", "hao"], "target": "Ni hao", "gap_word": "Ni"}
        )

    _edit(dest_zh, "zh/core.json", zh_exact)
    content_mod.validate_content(dest_zh)


# --- CLI / schema migration ------------------------------------------------


def test_validate_content_cli_reports_core_counts_and_require_core(tmp_path):
    dest = core_content_copy(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(dest)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "core_words=100" in proc.stdout
    assert "sentence_patterns=8" in proc.stdout
    assert "sentence_builders=20" in proc.stdout
    assert "core_words=500" in proc.stdout
    assert "core_words_with_forms=100" in proc.stdout
    assert "core_words_with_forms=500" in proc.stdout
    assert "core_word_form_groups=110" in proc.stdout
    assert "core_word_forms=285" in proc.stdout
    assert "core_word_examples=200" in proc.stdout

    failing = core_content_copy(tmp_path)
    set_rules(failing, require_core=True)
    _edit(
        failing,
        "it/core.json",
        lambda d: d.__setitem__("core_words", d["core_words"][:-1]),
    )
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(failing)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "require_core" in proc.stderr
    assert "it must have exactly 100 core_words (found 99)" in proc.stderr

    failing_forms = core_content_copy(tmp_path)
    set_rules(failing_forms, require_core_forms=True)
    _edit(
        failing_forms,
        "it/core.json",
        lambda d: d["core_words"][10].pop("pos"),
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "validate_content.py"),
            "--content",
            str(failing_forms),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "require_core_forms" in proc.stderr
    assert "it.core.11" in proc.stderr


def test_core_tables_created_additively_and_idempotently(tmp_path):
    db_path = tmp_path / "core_schema.sqlite3"
    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        assert {"core_words", "sentence_patterns", "sentence_builders"} <= tables
        assert [r["name"] for r in conn.execute("PRAGMA table_info(core_words)").fetchall()] == [
            "id",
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
        ]
        assert [r["name"] for r in conn.execute("PRAGMA table_info(sentence_patterns)").fetchall()] == [
            "id",
            "lang",
            "title",
            "formula",
            "grammar_note",
            "sort_order",
        ]
        assert [r["name"] for r in conn.execute("PRAGMA table_info(sentence_builders)").fetchall()] == [
            "id",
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
        ]
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == [1]
    finally:
        conn.close()

    # Simulated pre-v2h DB: drop only the new tables; init_db recreates them
    # without touching existing tables/user rows.
    conn = dbmod.connect(db_path)
    try:
        with conn:
            conn.execute("DROP TABLE sentence_builders")
            conn.execute("DROP TABLE sentence_patterns")
            conn.execute("DROP TABLE core_words")
            conn.execute("UPDATE settings SET daily_minutes = 25 WHERE id = 1")
    finally:
        conn.close()
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        for table in ("core_words", "sentence_patterns", "sentence_builders"):
            assert conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
            ).fetchone() is not None
        assert conn.execute("SELECT daily_minutes FROM settings WHERE id = 1").fetchone()[0] == 25
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == [1]
    finally:
        conn.close()


def test_core_word_columns_migrate_legacy_db_and_reseed_updates(tmp_path):
    db_path = tmp_path / "legacy_core_columns.sqlite3"
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        with conn:
            conn.execute("DROP TABLE sentence_builders")
            conn.execute("DROP TABLE sentence_patterns")
            conn.execute("DROP TABLE core_words")
            conn.execute(
                """
                CREATE TABLE core_words (
                    id TEXT PRIMARY KEY,
                    lang TEXT NOT NULL REFERENCES languages(code),
                    rank INTEGER NOT NULL,
                    word TEXT NOT NULL,
                    translation TEXT NOT NULL,
                    literal TEXT,
                    romanization TEXT,
                    audio_text TEXT NOT NULL,
                    group_name TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '[]',
                    sort_order INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                "INSERT INTO languages (code, name, native_name, tts_lang, has_writing, "
                "romanization_required, sort_order) VALUES ('it', 'Italian', 'Italiano', "
                "'it-IT', 1, 0, 1)"
            )
            conn.execute(
                """
                INSERT INTO core_words
                    (id, lang, rank, word, translation, literal, romanization, audio_text,
                     group_name, tags, sort_order)
                VALUES ('it.core.1', 'it', 1, 'io', 'I', 'io (I)', NULL, 'io',
                        'pronouns', '["core"]', 1)
                """
            )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(core_words)").fetchall()}
        assert "pos" not in cols and "form_groups" not in cols and "examples" not in cols
    finally:
        conn.close()

    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(core_words)").fetchall()]
        assert cols[-3:] == ["pos", "form_groups", "examples"]
        row = conn.execute("SELECT * FROM core_words WHERE id = 'it.core.1'").fetchone()
        assert row["word"] == "io"
        assert row["translation"] == "I"
        assert row["pos"] is None
        assert row["form_groups"] == "[]"
        assert row["examples"] == "[]"
        versions = [
            r["version"]
            for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        assert versions == [1]
    finally:
        conn.close()

    dest = core_content_copy(tmp_path)
    content_mod.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        row = conn.execute("SELECT * FROM core_words WHERE id = 'it.core.1'").fetchone()
        assert row["pos"] == "verb"
        groups = json.loads(row["form_groups"])
        assert len(groups) == 2
        assert groups[0]["label"] == "Present"
        examples = json.loads(row["examples"])
        assert len(examples) == 2
        assert examples[0]["target"] == "itword1 example 1."
    finally:
        conn.close()
