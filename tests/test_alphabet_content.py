"""v2o backend tests: Alphabet content schema, loader, validator and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend import content as content_mod
from backend import db as dbmod
from backend import schema
from alphabet_testlib import (
    ALPHABET_LANGS,
    alphabet_content_copy,
    alphabet_letters_for,
    copy_fixture,
    write_alphabet_files,
)
from core_testlib import set_rules
from helpers import read_json, table_count, write_json

ROOT = Path(__file__).resolve().parent.parent


def _edit(dest: Path, rel: str, mutate_fn) -> None:
    path = dest / rel
    data = read_json(path)
    mutate_fn(data)
    write_json(path, data)


def _invalid(dest: Path, needle: str):
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.validate_content(dest)
    joined = " ".join(exc.value.errors)
    assert needle in joined, exc.value.errors
    return exc.value.errors


# --- flag / report / loader ------------------------------------------------


def test_alphabet_absent_flag_false_and_manifest_validation(tmp_path):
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
    for code in ("it", "fi", "ru", "uk", "zh"):
        assert report["languages"][code]["alphabet_letters"] == 0
        assert report["languages"][code]["alphabet_words"] == 0
        assert report["languages"][code]["alphabet_cases"] == 0
    assert report["totals"]["alphabet_letters"] == 0
    assert report["totals"]["alphabet_words"] == 0
    assert report["totals"]["alphabet_cases"] == 0

    set_rules(dest, require_alphabet="yes")
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.parse_and_validate(dest)
    assert "'content_rules.require_alphabet' must be a boolean" in " ".join(
        exc.value.errors
    )

    missing = copy_fixture(tmp_path)
    set_rules(missing, require_alphabet=True)
    errors = _invalid(missing, "content_rules.require_alphabet")
    joined = " ".join(errors)
    assert "missing alphabet.json for 2 languages: ru, uk" in joined

    partial = copy_fixture(tmp_path)
    write_alphabet_files(partial, langs=("ru",))
    set_rules(partial, require_alphabet=True)
    _invalid(partial, "missing alphabet.json for 1 languages: uk")

    valid = alphabet_content_copy(tmp_path)
    set_rules(valid, require_alphabet=True)
    report = content_mod.validate_content(valid)
    for code in ALPHABET_LANGS:
        assert report["languages"][code]["alphabet_letters"] == 33
        assert report["languages"][code]["alphabet_words"] == 66
        assert report["languages"][code]["alphabet_cases"] == 22
    assert report["totals"]["alphabet_letters"] == 66
    assert report["totals"]["alphabet_words"] == 132
    assert report["totals"]["alphabet_cases"] == 44


def test_require_alphabet_exact_minimums_and_valid_content_structure(tmp_path):
    dest = alphabet_content_copy(tmp_path, case_letters=8)
    set_rules(dest, require_alphabet=True)
    report = content_mod.validate_content(dest)
    assert report["languages"]["ru"]["alphabet_cases"] == 16
    assert report["languages"]["uk"]["alphabet_cases"] == 16
    validator = content_mod.parse_and_validate(dest)
    meta = validator.alphabet_meta["ru"]
    assert meta["title"] == "ru alphabet title"
    assert meta["note"] == "Intro note for ru alphabet."
    assert meta["special_notes"] == ["Special note ru 1", "Special note ru 2"]
    letter = validator.alphabet_letters["ru.letter.1"]
    assert letter["upper"] == "А" and letter["lower"] == "а"
    assert letter["latin"] == "a"
    assert letter["note"] == "Note for а"
    assert len(letter["words"]) == 2
    assert len(letter["cases"]) == 2
    assert letter["cases"][0]["example"]["target"] == "Example sentence 1.1."


def test_alphabet_content_loads_reports_and_reloads(tmp_path):
    dest = alphabet_content_copy(tmp_path)
    report = content_mod.validate_content(dest)
    assert report["totals"]["alphabet_letters"] == 66
    db_path = tmp_path / "alphabet.sqlite3"
    content_mod.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        assert table_count(conn, "alphabet_letters") == 66
        assert table_count(conn, "alphabet_meta") == 2
        row = conn.execute(
            "SELECT * FROM alphabet_letters WHERE id = 'ru.letter.1'"
        ).fetchone()
        assert row["lang"] == "ru"
        assert row["sort_order"] == 1
        assert row["upper"] == "А"
        assert row["lower"] == "а"
        assert row["name"] == "а"
        assert row["latin"] == "a"
        assert row["note"] == "Note for а"
        assert "Pronounced like a" in row["pronunciation"]
        words = json.loads(row["words"])
        assert len(words) == 2
        assert words[0] == {
            "target": "аword11",
            "romanization": "rurom word 1.1",
            "translation": "word meaning 1.1",
            "literal": "аword11 (word meaning 1.1)",
        }
        cases = json.loads(row["cases"])
        assert len(cases) == 2
        assert cases[0] == {
            "id": "ru.case.1.1",
            "context": "Context 1.1",
            "sound": "ru-sound-1-1",
            "rule": "Rule for letter а in case 1.",
            "example": {
                "target": "Example sentence 1.1.",
                "translation": "Example translation 1.1.",
                "literal": "Example (example) sentence (sentence) 1.1",
                "romanization": "rurom sentence 1.1.",
            },
        }
        uk_row = conn.execute(
            "SELECT * FROM alphabet_letters WHERE id = 'uk.letter.1'"
        ).fetchone()
        assert uk_row["lang"] == "uk"
        meta = conn.execute("SELECT * FROM alphabet_meta WHERE lang = 'ru'").fetchone()
        assert meta["title"] == "ru alphabet title"
        assert meta["note"] == "Intro note for ru alphabet."
        assert json.loads(meta["special_notes"]) == [
            "Special note ru 1",
            "Special note ru 2",
        ]
    finally:
        conn.close()

    def update_letter(data):
        data["letters"][0]["pronunciation"] = "updated pronunciation"
        data["letters"][0]["words"][0]["translation"] = "updated word meaning"

    _edit(dest, "ru/alphabet.json", update_letter)
    content_mod.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM alphabet_letters WHERE id = 'ru.letter.1'"
        ).fetchone()
        assert row["pronunciation"] == "updated pronunciation"
        assert json.loads(row["words"])[0]["translation"] == "updated word meaning"
    finally:
        conn.close()

    # Upsert-only: removing a letter from seed does not delete it from the DB.
    _edit(dest, "ru/alphabet.json", lambda d: d.__setitem__("letters", d["letters"][:-1]))
    report2 = content_mod.load_content(dest, db_path)
    assert report2["languages"]["ru"]["alphabet_letters"] == 32
    conn = dbmod.connect(db_path)
    try:
        assert table_count(conn, "alphabet_letters") == 66
        assert conn.execute(
            "SELECT 1 FROM alphabet_letters WHERE id = 'ru.letter.33'"
        ).fetchone() is not None
    finally:
        conn.close()


# --- validation errors -----------------------------------------------------


def test_alphabet_validation_root_letters_and_uniqueness(tmp_path):
    def check(mutate, needle, flag=True, lang="ru"):
        dest = alphabet_content_copy(tmp_path)
        _edit(dest, f"{lang}/alphabet.json", mutate)
        if flag:
            set_rules(dest, require_alphabet=True)
        _invalid(dest, needle)

    check(lambda d: d.__setitem__("letters", d["letters"][:32]), "ru must have exactly 33 letters (found 32)")
    check(
        lambda d: d.__setitem__("letters", alphabet_letters_for("ru", 34)),
        "ru must have exactly 33 letters (found 34)",
    )
    check(
        lambda d: d["letters"][1].__setitem__("sort_order", 1),
        "duplicate sort_order",
    )
    check(
        lambda d: d["letters"][0].__setitem__("sort_order", 0),
        "letters with sort_order outside 1..33 on 1 letters: ru.letter.1",
    )
    check(
        lambda d: d["letters"][0].__setitem__("sort_order", 34),
        "letters with sort_order outside 1..33 on 1 letters: ru.letter.1",
    )
    check(
        lambda d: d["letters"][0].pop("sort_order"),
        "letters with sort_order outside 1..33 on 1 letters: ru.letter.1",
    )
    check(
        lambda d: d["letters"][1].__setitem__("lower", d["letters"][0]["lower"]),
        "duplicate lower 'а' for ru",
    )
    check(
        lambda d: d["letters"][1].__setitem__("latin", d["letters"][0]["latin"].upper()),
        "duplicate latin 'A' for ru",
    )
    check(
        lambda d: d["letters"][1].__setitem__("id", d["letters"][0]["id"]),
        "duplicate id 'ru.letter.1' in alphabet_letters",
    )
    check(
        lambda d: d["letters"][0].__setitem__("id", "uk.letter.1"),
        "must start with 'ru.'",
    )
    check(
        lambda d: d["letters"][0].__setitem__("lang", "uk"),
        "'lang' must equal 'ru'",
    )
    for field in ("upper", "lower", "name", "pronunciation", "latin"):
        check(
            lambda d, f=field: d["letters"][0].pop(f),
            f"missing or empty '{field}'",
        )
    check(
        lambda d: d["letters"][0].__setitem__("upper", "АБ"),
        "'upper' must be a single character",
    )
    check(
        lambda d: d["letters"][0].__setitem__("lower", "аб"),
        "'lower' must be a single character",
    )
    check(
        lambda d: d["letters"][0].__setitem__("bogus", 1),
        "unknown key 'bogus'",
    )
    check(
        lambda d: d["letters"][0].__setitem__("note", 5),
        "'note' must be a string",
    )
    check(
        lambda d: d.pop("letters"),
        "'letters' must be a non-empty list",
    )
    check(lambda d: d.__setitem__("letters", []), "'letters' must be a non-empty list")
    check(lambda d: d.__setitem__("title", 5), "'title' must be a string")
    check(lambda d: d.__setitem__("note", 5), "'note' must be a string")
    check(
        lambda d: d.__setitem__("special_notes", "nope"),
        "'special_notes' must be a list of non-empty strings",
    )
    check(
        lambda d: d.__setitem__("bogus", []),
        "unknown key 'bogus'",
        flag=False,
    )
    check(
        lambda d: d.__setitem__("schema_version", 2),
        "schema_version must be 1",
        flag=False,
    )

    dest = alphabet_content_copy(tmp_path)
    (dest / "ru" / "alphabet.json").write_text("[]", encoding="utf-8")
    _invalid(dest, "top level must be an object")


def test_alphabet_validation_words_cases_and_caps(tmp_path):
    def check(mutate, needle, flag=True):
        dest = alphabet_content_copy(tmp_path)
        _edit(dest, "ru/alphabet.json", mutate)
        if flag:
            set_rules(dest, require_alphabet=True)
        errors = _invalid(dest, needle)
        return errors

    # Words count + cap.
    check(
        lambda d: d["letters"][0]["words"].__delitem__(slice(1, None)),
        "fewer than 2 example words on 1 letters: ru.letter.1",
    )
    dest = alphabet_content_copy(tmp_path)
    set_rules(dest, require_alphabet=True)

    def one_word_each(data):
        for letter in data["letters"]:
            letter["words"] = letter["words"][:1]

    _edit(dest, "ru/alphabet.json", one_word_each)
    errors = _invalid(dest, "fewer than 2 example words on 33 letters")
    msg = next(e for e in errors if "fewer than 2 example words" in e)
    assert "(+23 more)" in msg
    assert "ru.letter.1" in msg
    assert len(msg) < 600

    # Word structural errors.
    for field in ("target", "romanization", "translation", "literal"):
        dest = alphabet_content_copy(tmp_path)
        _edit(
            dest,
            "ru/alphabet.json",
            lambda d, f=field: d["letters"][0]["words"][0].pop(f),
        )
        errors = _invalid(dest, f"missing or empty '{field}'")
        assert any("ru.letter.1" in e for e in errors), errors
    check(
        lambda d: d["letters"][0]["words"][0].__setitem__("bogus", 1),
        "unknown key 'bogus'",
    )
    check(
        lambda d: d["letters"][0]["words"][0].__setitem__("literal", "x" * 501),
        "at most 500 characters",
    )
    check(
        lambda d: d["letters"][0]["words"][0].__setitem__("literal", "a\nb"),
        "control characters or newlines",
    )
    check(
        lambda d: d["letters"][0].__setitem__("words", "nope"),
        "'words' must be a list",
    )

    # Contextual case minimum (>=8 letters with >=2 cases).
    dest = alphabet_content_copy(tmp_path)
    set_rules(dest, require_alphabet=True)

    def seven_case_letters(data):
        for letter in data["letters"][7:11]:
            letter["cases"] = []

    _edit(dest, "ru/alphabet.json", seven_case_letters)
    _invalid(
        dest,
        "ru must have at least 8 letters with at least 2 contextual cases (found 7)",
    )

    # Case structural errors.
    for field in ("context", "sound", "rule"):
        dest = alphabet_content_copy(tmp_path)
        _edit(
            dest,
            "ru/alphabet.json",
            lambda d, f=field: d["letters"][0]["cases"][0].pop(f),
        )
        errors = _invalid(dest, f"missing or empty '{field}'")
        assert any("ru.letter.1" in e for e in errors), errors
    check(
        lambda d: d["letters"][0]["cases"][0].pop("id"),
        "missing or empty 'id'",
    )
    check(
        lambda d: d["letters"][0]["cases"][0].pop("example"),
        "missing or invalid 'example'",
    )
    check(
        lambda d: d["letters"][1]["cases"][0].__setitem__(
            "id", d["letters"][0]["cases"][0]["id"]
        ),
        "duplicate case id 'ru.case.1.1' for ru",
    )
    for field in ("target", "translation", "literal", "romanization"):
        dest = alphabet_content_copy(tmp_path)
        _edit(
            dest,
            "ru/alphabet.json",
            lambda d, f=field: d["letters"][0]["cases"][0]["example"].pop(f),
        )
        errors = _invalid(dest, f"missing or empty '{field}'")
        assert any("ru.letter.1" in e for e in errors), errors
    check(
        lambda d: d["letters"][0]["cases"][0].__setitem__("bogus", 1),
        "unknown key 'bogus'",
    )
    check(
        lambda d: d["letters"][0]["cases"][0]["example"].__setitem__("bogus", 1),
        "unknown key 'bogus'",
    )
    check(
        lambda d: d["letters"][0].__setitem__("cases", "nope"),
        "'cases' must be a list",
    )

    # Flag true with no cases at all.
    dest = alphabet_content_copy(tmp_path, case_letters=0)
    set_rules(dest, require_alphabet=True)
    _invalid(
        dest,
        "ru must have at least 8 letters with at least 2 contextual cases (found 0)",
    )


# --- CLI / schema migration ------------------------------------------------


def test_validate_content_cli_reports_alphabet_and_require_alphabet(tmp_path):
    dest = alphabet_content_copy(tmp_path)
    set_rules(dest, require_alphabet=True)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(dest)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "alphabet_letters=33" in proc.stdout
    assert "alphabet_words=66" in proc.stdout
    assert "alphabet_cases=22" in proc.stdout
    assert "alphabet_letters=66" in proc.stdout
    assert "alphabet_words=132" in proc.stdout
    assert "alphabet_cases=44" in proc.stdout

    failing = copy_fixture(tmp_path)
    set_rules(failing, require_alphabet=True)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(failing)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "require_alphabet" in proc.stderr
    assert "missing alphabet.json" in proc.stderr


def test_alphabet_tables_migrate_legacy_db_idempotently(tmp_path):
    db_path = tmp_path / "alphabet_schema.sqlite3"
    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        assert {"alphabet_letters", "alphabet_meta"} <= tables
        assert [r["name"] for r in conn.execute("PRAGMA table_info(alphabet_letters)").fetchall()] == [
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
        ]
        assert [r["name"] for r in conn.execute("PRAGMA table_info(alphabet_meta)").fetchall()] == [
            "lang",
            "title",
            "note",
            "special_notes",
        ]
        versions = [
            r["version"]
            for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        assert versions == [1]
    finally:
        conn.close()

    # Simulated legacy DB without alphabet tables: init_db recreates them and
    # preserves existing rows/settings; re-seed upserts and updates.
    conn = dbmod.connect(db_path)
    try:
        with conn:
            conn.execute("DROP TABLE alphabet_letters")
            conn.execute("DROP TABLE alphabet_meta")
            conn.execute("UPDATE settings SET daily_minutes = 27 WHERE id = 1")
    finally:
        conn.close()
    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        for table in ("alphabet_letters", "alphabet_meta"):
            assert conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
            ).fetchone() is not None
        assert conn.execute("SELECT daily_minutes FROM settings WHERE id = 1").fetchone()[0] == 27
        versions = [
            r["version"]
            for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        assert versions == [1]
    finally:
        conn.close()

    dest = alphabet_content_copy(tmp_path)
    content_mod.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        assert table_count(conn, "alphabet_letters") == 66
        assert table_count(conn, "alphabet_meta") == 2
    finally:
        conn.close()
    _edit(
        dest,
        "ru/alphabet.json",
        lambda d: d["letters"][0].__setitem__("name", "updated name"),
    )
    content_mod.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        row = conn.execute(
            "SELECT name FROM alphabet_letters WHERE id = 'ru.letter.1'"
        ).fetchone()
        assert row["name"] == "updated name"
        assert table_count(conn, "alphabet_letters") == 66
    finally:
        conn.close()
