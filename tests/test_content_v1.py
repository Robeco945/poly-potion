"""Hand-written v1 content contract tests for all five languages."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from app import create_app
from backend import content as content_mod
from backend import db as dbmod
from backend import grading
from helpers import copy_content, read_json, write_json

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"

CJK_RE = re.compile(r"[\u3400-\u9fff]")
CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
TONE_MARKS = set("āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ")

RU_ALPHABET = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
UK_ALPHABET = "АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ"
EXPECTED_TOPIC_SITUATIONS = {
    "greetings",
    "polite",
    "food",
    "directions",
    "shopping",
    "numbers",
    "smalltalk",
    "help",
}


@pytest.fixture(scope="module")
def validator():
    return content_mod.parse_and_validate(CONTENT)


@pytest.fixture(scope="module")
def report():
    return content_mod.validate_content(CONTENT)


@pytest.fixture
def repo_app(tmp_path):
    application = create_app(
        db_path=tmp_path / "repo-content.sqlite3",
        content_dir=CONTENT,
        seed=True,
    )
    application.config["TESTING"] = True
    return application


def _ents(v, table: str, lang: str) -> list[dict]:
    return [e for e in v.entities[table].values() if e["language"] == lang]


def _by_id(v, table: str, lang: str) -> dict[str, dict]:
    return {e["id"]: e for e in _ents(v, table, lang)}


def _expected_lesson_order(v, lang: str) -> list[str]:
    units = _by_id(v, "units", lang)
    lessons = _ents(v, "lessons", lang)
    ordered = sorted(
        lessons,
        key=lambda lesson: (
            units[lesson["unit_id"]]["sort_order"],
            units[lesson["unit_id"]]["id"],
            lesson["sort_order"],
            lesson["id"],
        ),
    )
    return [lesson["id"] for lesson in ordered]


def _items_for_lesson(v, lesson: dict, lang: str) -> set[str]:
    ids = {
        item["id"]
        for item in _ents(v, "items", lang)
        if item.get("lesson_id") == lesson["id"]
    }
    if lesson.get("pack_id"):
        pack_ids = {
            item["id"]
            for item in _ents(v, "items", lang)
            if item.get("pack_id") == lesson["pack_id"]
            and item.get("lesson_id") != lesson["id"]
        }
        ids |= pack_ids
    return ids


def _exercises_for_lesson(v, lesson: dict, lang: str) -> set[str]:
    ids = {
        ex["id"]
        for ex in _ents(v, "exercises", lang)
        if ex.get("lesson_id") == lesson["id"]
    }
    if lesson.get("pack_id"):
        pack_item_ids = {
            item["id"]
            for item in _ents(v, "items", lang)
            if item.get("pack_id") == lesson["pack_id"]
        }
        ids |= {
            ex["id"]
            for ex in _ents(v, "exercises", lang)
            if ex.get("lesson_id") != lesson["id"]
            and ex.get("item_id") in pack_item_ids
        }
    return ids


def _all_text_files() -> list[Path]:
    return sorted(CONTENT.glob("*/*.json")) + [CONTENT / "languages.json"]


def _audio_norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    for old, new in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("—", "-"), ("–", "-")):
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text).strip()


def _literal_ok(value) -> bool:
    if not isinstance(value, str):
        return False
    if value != value.strip() or not value or len(value) > 500:
        return False
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return False
    return "\u2028" not in value and "\u2029" not in value


def _no_control_chars(value: str) -> bool:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return False
    return "\u2028" not in value and "\u2029" not in value


def _surface_norm(value: str) -> str:
    return grading.normalize_text(value).replace(" ", "")


# --- manifest and minimum counts ------------------------------------------


def test_v1_manifest_and_minimum_counts(validator, report):
    assert report["seed_version"] == "2026-12-18.5"
    assert set(report["languages"]) == {"it", "fi", "ru", "uk", "zh"}
    assert not list(CONTENT.glob("*/placeholder.json"))

    langs = validator.lang_by_code
    assert langs["it"]["name"] == "Italian"
    assert langs["it"]["native_name"] == "Italiano"
    assert langs["fi"]["native_name"] == "Suomi"
    assert langs["ru"]["native_name"] == "Русский"
    assert langs["uk"]["native_name"] == "Українська"
    assert langs["zh"]["native_name"] == "中文"
    for code in ("it", "fi"):
        assert langs[code]["has_writing"] is True
        assert langs[code]["romanization_required"] is False
    for code in ("ru", "uk", "zh"):
        assert langs[code]["has_writing"] is False
        assert langs[code]["romanization_required"] is True

    it = report["languages"]["it"]
    assert it["units"] == 4
    assert it["lessons"] == 13
    assert it["lessons"] >= 12
    assert it["phrase_packs"] == 4
    assert it["items"] >= 120
    assert it["exercises"] >= 48
    assert it["grammar_points"] == 13

    fi = report["languages"]["fi"]
    assert fi["units"] == 3
    assert fi["lessons"] == 12
    assert fi["phrase_packs"] >= 3
    assert fi["items"] >= 100
    assert fi["exercises"] >= 48
    assert fi["grammar_points"] == 12

    for code in ("ru", "uk", "zh"):
        counts = report["languages"][code]
        assert counts["phrase_packs"] == 8, code
        assert counts["lessons"] >= 8, code
        assert counts["units"] >= 8, code
        assert counts["items"] >= 64, code
        assert counts["dialogues"] == 8, code
        assert counts["script_modules"] == 1, code
        assert counts["exercises"] >= 32, code

    assert report["totals"]["script_modules"] == 3
    assert report["totals"]["lessons"] == 52

    # Nothing placeholder-ish remains in the seed text.
    for path in _all_text_files():
        text = path.read_text(encoding="utf-8").lower()
        assert "lorem ipsum" not in text, path
        assert "placeholder" not in text, path


# --- v2d: literal glosses and grammar for all languages -------------------


def test_v2d_manifest_rules_literals_and_grammar(validator, report):
    manifest = json.loads((CONTENT / "languages.json").read_text(encoding="utf-8"))
    assert manifest["seed_version"] == "2026-12-18.5"
    assert manifest["content_rules"] == {
        "require_literals": True,
        "require_grammar_all_languages": True,
        "require_core": True,
        "require_core_forms": True,
        "require_alphabet": True,
    }
    assert validator.content_rules == {
        "require_literals": True,
        "require_grammar_all_languages": True,
        "require_core": True,
        "require_core_forms": True,
        "require_alphabet": True,
    }

    assert report["totals"]["lessons"] == 52
    assert report["totals"]["items"] == 570
    assert report["totals"]["exercises"] == 211
    assert report["totals"]["dialogue_lines"] == 326
    assert report["totals"]["grammar_points"] == 49
    assert sum(1 for item in validator.entities["items"].values() if item.get("pack_id")) == 319

    items = list(validator.entities["items"].values())
    assert len(items) == 570
    for item in items:
        assert _literal_ok(item.get("literal")), item["id"]

    lines = [line for did in sorted(validator.lines) for line in validator.lines[did]]
    assert len(lines) == 326
    for did, dialogue_lines in validator.lines.items():
        for line in dialogue_lines:
            assert _literal_ok(line.get("literal")), f"{did}:{line['seq']}"

    for ex in validator.entities["exercises"].values():
        if ex["type"] in ("fill_blank", "write_short", "multiple_choice"):
            assert "literal" not in ex["payload"], ex["id"]

    expected_grammar = {"it": 13, "fi": 12, "ru": 8, "uk": 8, "zh": 8}
    for code, expected in expected_grammar.items():
        lessons = _by_id(validator, "lessons", code)
        grammar = _ents(validator, "grammar_points", code)
        assert len(grammar) == expected, code
        assert report["languages"][code]["grammar_points"] == expected
        covered = {g["lesson_id"] for g in grammar if g.get("lesson_id")}
        non_script = {lid for lid, lesson in lessons.items() if lesson["type"] != "script"}
        assert non_script <= covered, (code, sorted(non_script - covered))
        for point in grammar:
            assert point.get("lesson_id") in lessons, point["id"]
            assert lessons[point["lesson_id"]]["language"] == code
        script_lessons = sorted(lid for lid, lesson in lessons.items() if lesson["type"] == "script")
        if code in ("ru", "uk", "zh"):
            assert script_lessons == [f"{code}.l0"], code
        else:
            assert script_lessons == []
    assert sum(expected_grammar.values()) == 49

    for code in ("ru", "uk", "zh"):
        grammar = sorted(_ents(validator, "grammar_points", code), key=lambda g: g["id"])
        titles = [g["title"] for g in grammar]
        assert len(titles) == len(set(titles)), code
        for point in grammar:
            assert point["title"].strip(), point["id"]
            assert len(point["explanation"].strip()) > 40, point["id"]
            assert "common mistake" in point["explanation"].lower(), point["id"]
            assert len(point["examples"]) >= 3, point["id"]
            for example in point["examples"]:
                for field in ("target", "translation", "romanization", "literal"):
                    assert isinstance(example.get(field), str) and example[field].strip(), (
                        point["id"],
                        field,
                    )

    caffe = validator.entities["items"]["it.ph.caffe"]
    assert "caffè (coffee)" in caffe["literal"]
    assert validator.entities["grammar_points"]["ru.gram.l1"]["lesson_id"] == "ru.l1"
    assert validator.entities["grammar_points"]["uk.gram.l8"]["lesson_id"] == "uk.l8"
    assert validator.entities["grammar_points"]["zh.gram.l2"]["lesson_id"] == "zh.l2"


def test_v2d_real_content_validation_and_literal_mutation(tmp_path):
    report = content_mod.validate_content(CONTENT)
    assert report["seed_version"] == "2026-12-18.5"
    assert content_mod.parse_and_validate(CONTENT).content_rules == {
        "require_literals": True,
        "require_grammar_all_languages": True,
        "require_core": True,
        "require_core_forms": True,
        "require_alphabet": True,
    }

    dest = copy_content(tmp_path, CONTENT)
    path = dest / "it" / "a1.json"
    data = read_json(path)
    removed_id = data["items"][0]["id"]
    data["items"][0].pop("literal")
    write_json(path, data)
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.validate_content(dest)
    joined = " ".join(exc.value.errors)
    assert "require_literals" in joined
    assert removed_id in joined


# --- v2h: Core 100 + sentence patterns/builders ----------------------------


def test_v2h_core_content(validator, report):
    checked = content_mod.validate_content(CONTENT)
    expected_rules = {
        "require_literals": True,
        "require_grammar_all_languages": True,
        "require_core": True,
        "require_core_forms": True,
        "require_alphabet": True,
    }
    assert checked["seed_version"] == "2026-12-18.5"
    assert report["seed_version"] == "2026-12-18.5"
    assert checked["seed_version"] == report["seed_version"]
    assert validator.content_rules == expected_rules

    allowed_groups = set(content_mod.CORE_GROUPS)
    assert len(allowed_groups) == 9

    total_core = total_patterns = total_builders = 0
    all_core_ids: list[str] = []
    for code in ("it", "fi", "ru", "uk", "zh"):
        words = _ents(validator, "core_words", code)
        patterns = _ents(validator, "sentence_patterns", code)
        builders = _ents(validator, "sentence_builders", code)
        expected_patterns = 8 if code == "it" else 9
        assert len(words) == 100, code
        assert len(patterns) == expected_patterns, code
        assert len(builders) == 24, code
        assert report["languages"][code]["core_words"] == 100, code
        assert report["languages"][code]["sentence_patterns"] == expected_patterns, code
        assert report["languages"][code]["sentence_builders"] == 24, code
        total_core += len(words)
        total_patterns += len(patterns)
        total_builders += len(builders)
        all_core_ids.extend(word["id"] for word in words)

        assert sorted(word["rank"] for word in words) == list(range(1, 101)), code
        assert len({word["id"] for word in words}) == 100, code
        groups = {word["group"] for word in words}
        assert groups <= allowed_groups, (code, groups - allowed_groups)
        assert groups == allowed_groups, (code, allowed_groups - groups)
        assert len({word["word"].casefold() for word in words}) == 100, code
        for word in words:
            assert word["id"].startswith(f"{code}.core."), word["id"]
            for field in ("word", "translation", "audio_text"):
                value = word[field]
                assert isinstance(value, str) and value.strip(), (word["id"], field)
                assert _no_control_chars(value), (word["id"], field)
            assert _literal_ok(word["literal"]), word["id"]
            if code in ("ru", "uk", "zh"):
                romanization = word["romanization"]
                assert isinstance(romanization, str) and romanization.strip(), word["id"]
                assert _no_control_chars(romanization), word["id"]
            else:
                assert word["romanization"] in (None, ""), word["id"]

        pattern_ids = {pattern["id"] for pattern in patterns}
        assert len(pattern_ids) == expected_patterns, code
        for pattern in patterns:
            assert pattern["id"].startswith(f"{code}.pattern."), pattern["id"]
            for field in ("title", "formula", "grammar_note"):
                value = pattern[field]
                assert isinstance(value, str) and value.strip(), (pattern["id"], field)

        word_ids = {word["id"] for word in words}
        builders_per_pattern = {pattern_id: 0 for pattern_id in pattern_ids}
        for builder in builders:
            assert builder["id"].startswith(f"{code}.sb."), builder["id"]
            assert builder["pattern_id"] in pattern_ids, builder["id"]
            builders_per_pattern[builder["pattern_id"]] += 1
            tokens = builder["tokens"]
            assert isinstance(tokens, list) and len(tokens) >= 2, builder["id"]
            assert all(
                isinstance(token, str) and token.strip() and _no_control_chars(token)
                for token in tokens
            ), builder["id"]
            assert _surface_norm(" ".join(tokens)) == _surface_norm(builder["target"]), builder["id"]
            assert _literal_ok(builder["literal"]), builder["id"]
            for field in ("target", "translation"):
                value = builder[field]
                assert isinstance(value, str) and value.strip(), (builder["id"], field)
                assert _no_control_chars(value), (builder["id"], field)
            gap_word = builder["gap_word"]
            assert isinstance(gap_word, str) and gap_word.strip(), builder["id"]
            if code == "zh":
                assert any(token == gap_word for token in tokens), builder["id"]
            else:
                assert any(token.casefold() == gap_word.casefold() for token in tokens), builder["id"]
            assert builder["focus_word_id"] in word_ids, builder["id"]
            if code in ("ru", "uk", "zh"):
                romanization = builder["romanization"]
                assert isinstance(romanization, str) and romanization.strip(), builder["id"]
                assert _no_control_chars(romanization), builder["id"]
            else:
                assert builder["romanization"] in (None, ""), builder["id"]
        assert set(builders_per_pattern) == pattern_ids, code
        assert all(count >= 2 for count in builders_per_pattern.values()), (
            code,
            builders_per_pattern,
        )

    assert len(all_core_ids) == len(set(all_core_ids)) == 500
    assert report["totals"]["core_words"] == total_core == 500
    assert report["totals"]["sentence_patterns"] == total_patterns == 44
    assert report["totals"]["sentence_builders"] == total_builders == 120

    assert validator.entities["core_words"]["it.core.1"]["word"] == "io"
    assert validator.entities["core_words"]["ru.core.1"]["word"] == "я"
    assert validator.entities["core_words"]["zh.core.1"]["romanization"] == "wǒ"
    assert validator.entities["core_words"]["fi.core.40"]["word"] == "minulla on"
    it_sb1 = validator.entities["sentence_builders"]["it.sb.1"]
    assert it_sb1["tokens"] == ["Sono", "studente"]
    assert it_sb1["literal"] == "Sono (I am) studente (student)"
    assert "У мене є" in validator.entities["sentence_builders"]["uk.sb.1"]["target"]


# --- v2n: Core word forms/variants + examples -----------------------------


def test_v2n_core_forms_and_examples(validator, report):
    checked = content_mod.validate_content(CONTENT)
    expected_rules = {
        "require_literals": True,
        "require_grammar_all_languages": True,
        "require_core": True,
        "require_core_forms": True,
        "require_alphabet": True,
    }
    assert checked["seed_version"] == "2026-12-18.5"
    assert validator.content_rules == expected_rules

    allowed_pos = {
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
    }
    assert set(content_mod.CORE_POS_VALUES) == allowed_pos

    expected = {
        # code: (words_with_forms, form_groups, forms, examples, verbs)
        "it": (100, 134, 584, 200, 16),
        "fi": (100, 147, 660, 200, 19),
        "ru": (100, 137, 478, 200, 17),
        "uk": (100, 137, 480, 200, 17),
        "zh": (100, 118, 597, 200, 18),
    }
    total_words = total_groups = total_forms = total_examples = total_verbs = 0
    for code, (exp_words, exp_groups, exp_forms, exp_examples, exp_verbs) in expected.items():
        words = _ents(validator, "core_words", code)
        counts = report["languages"][code]
        assert counts["core_words"] == 100
        assert counts["core_words_with_forms"] == exp_words == 100
        assert counts["core_word_form_groups"] == exp_groups
        assert counts["core_word_forms"] == exp_forms
        assert counts["core_word_examples"] == exp_examples == 200

        with_forms = 0
        group_count = form_count = example_count = 0
        verbs = []
        for word in words:
            pos = word.get("pos")
            assert pos in allowed_pos, (word["id"], pos)
            groups = word.get("form_groups")
            assert isinstance(groups, list) and len(groups) >= 1, word["id"]
            with_forms += 1
            word_forms = 0
            for group in groups:
                assert isinstance(group, dict) and set(group) == {"label", "forms"}, word["id"]
                group_label = group["label"]
                assert isinstance(group_label, str) and group_label.strip(), word["id"]
                assert _no_control_chars(group_label), word["id"]
                forms = group["forms"]
                assert isinstance(forms, list) and len(forms) >= 1, word["id"]
                for form in forms:
                    assert isinstance(form, dict), word["id"]
                    assert set(form) <= {"label", "form", "romanization", "note"}, word["id"]
                    for field in ("label", "form"):
                        value = form.get(field)
                        assert isinstance(value, str) and value.strip(), (word["id"], field)
                        assert _no_control_chars(value), (word["id"], field)
                    if "note" in form:
                        assert isinstance(form["note"], str) and form["note"].strip(), word["id"]
                    if code in ("ru", "uk", "zh"):
                        romanization = form.get("romanization")
                        assert isinstance(romanization, str) and romanization.strip(), word["id"]
                    else:
                        assert form.get("romanization") in (None, ""), word["id"]
                    word_forms += 1
            group_count += len(groups)
            form_count += word_forms
            assert word_forms >= 2, word["id"]
            if pos == "verb":
                verbs.append(word)
                assert len(groups) >= 2, word["id"]
                assert word_forms >= 6, word["id"]

            examples = word.get("examples")
            assert isinstance(examples, list) and len(examples) >= 2, word["id"]
            example_count += len(examples)
            for example in examples:
                assert isinstance(example, dict), word["id"]
                assert set(example) == {
                    "target",
                    "translation",
                    "literal",
                    "romanization",
                }, word["id"]
                for field in ("target", "translation"):
                    value = example.get(field)
                    assert isinstance(value, str) and value.strip(), (word["id"], field)
                    assert _no_control_chars(value), (word["id"], field)
                assert _literal_ok(example.get("literal")), word["id"]
                if code in ("ru", "uk", "zh"):
                    romanization = example.get("romanization")
                    assert isinstance(romanization, str) and romanization.strip(), word["id"]
                else:
                    assert example.get("romanization") in (None, ""), word["id"]

        assert with_forms == exp_words == 100
        assert group_count == exp_groups
        assert form_count == exp_forms
        assert example_count == exp_examples == 200
        assert len(verbs) == exp_verbs and len(verbs) >= 10
        total_words += len(words)
        total_groups += group_count
        total_forms += form_count
        total_examples += example_count
        total_verbs += len(verbs)

    assert total_words == 500
    assert total_groups == 673
    assert total_forms == 2799
    assert total_examples == 1000
    assert total_verbs == 87
    assert report["totals"]["core_words_with_forms"] == 500
    assert report["totals"]["core_word_form_groups"] == 673
    assert report["totals"]["core_word_forms"] == 2799
    assert report["totals"]["core_word_examples"] == 1000

    it_words = _ents(validator, "core_words", "it")
    it_verb = next(word for word in it_words if word.get("pos") == "verb")
    assert len(it_verb["form_groups"]) >= 2
    assert sum(len(group["forms"]) for group in it_verb["form_groups"]) >= 6
    assert any(word.get("pos") == "phrase" for word in it_words)


# --- v2o: Cyrillic alphabet drills + contextual cases ----------------------


def test_v2o_alphabet_content(validator, report):
    checked = content_mod.validate_content(CONTENT)
    expected_rules = {
        "require_literals": True,
        "require_grammar_all_languages": True,
        "require_core": True,
        "require_core_forms": True,
        "require_alphabet": True,
    }
    assert checked["seed_version"] == "2026-12-18.5"
    assert validator.content_rules == expected_rules
    assert content_mod.ALPHABET_REQUIRED_LANGS == ("ru", "uk")

    expected = {
        "it": (0, 0, 0),
        "fi": (0, 0, 0),
        "ru": (33, 99, 40),
        "uk": (33, 99, 34),
        "zh": (0, 0, 0),
    }
    total_letters = total_words = total_cases = 0
    for code, (exp_letters, exp_words, exp_cases) in expected.items():
        counts = report["languages"][code]
        assert counts["alphabet_letters"] == exp_letters, code
        assert counts["alphabet_words"] == exp_words, code
        assert counts["alphabet_cases"] == exp_cases, code
        total_letters += exp_letters
        total_words += exp_words
        total_cases += exp_cases
    assert total_letters == 66
    assert total_words == 198
    assert total_cases == 74
    assert report["totals"]["alphabet_letters"] == 66
    assert report["totals"]["alphabet_words"] == 198
    assert report["totals"]["alphabet_cases"] == 74

    alphabet_letters_by_lang = {
        code: [
            letter
            for letter in validator.alphabet_letters.values()
            if letter["language"] == code
        ]
        for code in ("it", "fi", "ru", "uk", "zh")
    }
    for code in ("it", "fi", "zh"):
        assert alphabet_letters_by_lang[code] == [], code
        assert not (CONTENT / code / "alphabet.json").exists(), code
    assert set(validator.alphabet_meta) == {"ru", "uk"}

    expected_upper = {"ru": RU_ALPHABET, "uk": UK_ALPHABET}
    for code in ("ru", "uk"):
        raw_path = CONTENT / code / "alphabet.json"
        assert raw_path.is_file()
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        assert raw["schema_version"] == 1

        letters = sorted(alphabet_letters_by_lang[code], key=lambda letter: letter["sort_order"])
        assert len(letters) == 33
        assert [letter["sort_order"] for letter in letters] == list(range(1, 34))
        assert "".join(letter["upper"] for letter in letters) == expected_upper[code]
        assert len({letter["id"] for letter in letters}) == 33
        assert len({letter["lower"].casefold() for letter in letters}) == 33
        assert len({letter["latin"].casefold() for letter in letters}) == 33

        word_count = case_count = 0
        multi_case_letters = 0
        all_case_ids: list[str] = []
        for letter in letters:
            assert letter["id"].startswith(f"{code}.letter."), letter["id"]
            assert len(letter["upper"]) == 1 and len(letter["lower"]) == 1, letter["id"]
            for field in ("name", "pronunciation", "latin"):
                value = letter[field]
                assert isinstance(value, str) and value.strip(), (letter["id"], field)
                assert _no_control_chars(value), (letter["id"], field)
            words = letter["words"]
            assert isinstance(words, list) and len(words) >= 2, letter["id"]
            word_count += len(words)
            for word in words:
                for field in ("target", "romanization", "translation"):
                    value = word.get(field)
                    assert isinstance(value, str) and value.strip(), (letter["id"], field)
                    assert _no_control_chars(value), (letter["id"], field)
                assert _literal_ok(word.get("literal")), letter["id"]
            cases = letter["cases"]
            assert isinstance(cases, list), letter["id"]
            if len(cases) >= 2:
                multi_case_letters += 1
            case_count += len(cases)
            for case in cases:
                assert isinstance(case, dict), letter["id"]
                assert set(case) == {"id", "context", "sound", "rule", "example"}, letter["id"]
                assert isinstance(case["id"], str) and case["id"].strip(), letter["id"]
                assert _no_control_chars(case["id"]), letter["id"]
                all_case_ids.append(case["id"])
                for field in ("context", "sound", "rule"):
                    value = case[field]
                    assert isinstance(value, str) and value.strip(), (case["id"], field)
                    assert _no_control_chars(value), (case["id"], field)
                example = case["example"]
                assert isinstance(example, dict), case["id"]
                assert set(example) == {
                    "target",
                    "translation",
                    "literal",
                    "romanization",
                }, case["id"]
                for field in ("target", "translation", "romanization"):
                    value = example[field]
                    assert isinstance(value, str) and value.strip(), (case["id"], field)
                    assert _no_control_chars(value), (case["id"], field)
                assert _literal_ok(example["literal"]), case["id"]
            if code == "ru" and letter["id"] == "ru.letter.g":
                assert letter["latin"] == "g"
                assert len(letter["cases"]) >= 2
                assert any(case["sound"] == "v" for case in letter["cases"])
            if code == "uk" and letter["id"] == "uk.letter.v":
                assert len(letter["cases"]) >= 2
                sounds = " ".join(case["sound"] for case in letter["cases"])
                assert "[v]" in sounds and "[w]" in sounds

        assert word_count == expected[code][1] == 99
        assert case_count == expected[code][2]
        assert multi_case_letters >= 8
        assert len(all_case_ids) == len(set(all_case_ids)) == case_count

    cases_by_id = {
        case["id"]: case
        for letters in alphabet_letters_by_lang.values()
        for letter in letters
        for case in letter["cases"]
    }
    assert cases_by_id["ru.case.l.1"]["example"]["target"] == "Лампа там."
    assert cases_by_id["uk.case.e.2"]["example"]["romanization"] == "Vy hovoryte anhliyskoiu?"


def test_it_fi_cefr_units_and_order(validator):
    for code in ("it", "fi"):
        units = _ents(validator, "units", code)
        by_theme_or_order = sorted(units, key=lambda u: u["sort_order"])
        standard = [u for u in by_theme_or_order if u["theme"] in ("standard", "everyday-finland")]
        assert [u["cefr"] for u in standard] == ["A1", "A2", "B1"], code
        for unit in standard:
            assert unit["title"]
            unit_lessons = [l for l in _ents(validator, "lessons", code) if l["unit_id"] == unit["id"]]
            assert len(unit_lessons) >= 3, unit["id"]
        lessons = _ents(validator, "lessons", code)
        assert len(lessons) >= 12
        assert {l["cefr"] for l in lessons} >= {"A1", "A2", "B1"}

    it_units = _by_id(validator, "units", "it")
    assert [it_units[f"it.u{i}"]["cefr"] for i in (1, 2, 3)] == ["A1", "A2", "B1"]
    assert [it_units[f"it.u{i}"]["sort_order"] for i in (1, 2, 3)] == [1, 2, 3]
    assert it_units["it.u4"]["theme"] == "salento"
    assert [u["cefr"] for u in sorted(_ents(validator, "units", "fi"), key=lambda u: u["sort_order"])] == ["A1", "A2", "B1"]


# --- Italian and Finnish lesson structure ---------------------------------


def test_it_fi_every_lesson_is_complete(validator):
    for code in ("it", "fi"):
        lessons = _ents(validator, "lessons", code)
        for lesson in lessons:
            lid = lesson["id"]
            own_items = [
                i for i in _ents(validator, "items", code)
                if i.get("lesson_id") == lid and not i.get("pack_id")
            ]
            all_items = [
                i for i in _ents(validator, "items", code) if i.get("lesson_id") == lid
            ]
            if lesson["type"] != "speaking_pack":
                assert len(own_items) >= 6, lid
            assert len(all_items) >= 6, lid
            for item in all_items:
                assert item["translation"].strip(), item["id"]
                assert item["audio_text"].strip(), item["id"]

            dialogues = [
                d for d in _ents(validator, "dialogues", code)
                if d.get("lesson_id") == lid
            ]
            assert len(dialogues) >= 1, lid
            for dialogue in dialogues:
                lines = validator.lines[dialogue["id"]]
                min_lines = 8 if dialogue["id"] == "it.dlg.salento" else 6
                assert len(lines) >= min_lines, dialogue["id"]
                for line in lines:
                    assert line["target"].strip()
                    assert line["translation"].strip(), dialogue["id"]
                    assert line["audio_text"].strip(), dialogue["id"]

            grammar = [
                g for g in _ents(validator, "grammar_points", code)
                if g.get("lesson_id") == lid
            ]
            assert len(grammar) >= 1, lid
            for point in grammar:
                assert point["title"].strip()
                assert len(point["explanation"].strip()) > 40
                assert "common mistake" in point["explanation"].lower(), point["id"]
                assert len(point["examples"]) >= 3, point["id"]
                for ex in point["examples"]:
                    assert ex["target"].strip() and ex["translation"].strip()

            exercises = [
                e for e in _ents(validator, "exercises", code)
                if e.get("lesson_id") == lid
            ]
            types = {e["type"] for e in exercises}
            assert {"multiple_choice", "fill_blank", "write_short", "speak"} <= types, (lid, types)
            assert len(exercises) >= 4, lid
            for exercise in exercises:
                assert exercise["explanation"].strip(), exercise["id"]
                if exercise["type"] == "multiple_choice":
                    assert len(exercise["payload"]["choices"]) >= 3, exercise["id"]
                if exercise["type"] == "fill_blank":
                    assert "___" in exercise["payload"]["sentence"]
                if exercise["type"] == "speak":
                    assert exercise["payload"]["target"].strip()
                    assert exercise["payload"]["translation"].strip()
                    assert exercise["payload"]["audio_text"].strip()


def test_it_phrase_packs_are_in_phrasebook_with_lessons(validator):
    packs = _by_id(validator, "phrase_packs", "it")
    assert set(packs) == {
        "it.pack.cafe",
        "it.pack.moving",
        "it.pack.phone",
        "it.pack.salento",
    }
    assert packs["it.pack.cafe"]["situation"] == "cafe"
    assert packs["it.pack.moving"]["situation"] == "transport"
    assert packs["it.pack.phone"]["situation"] == "phone"
    assert packs["it.pack.salento"]["situation"] == "family"

    lessons = _by_id(validator, "lessons", "it")
    for pack_id in ("it.pack.cafe", "it.pack.moving", "it.pack.phone"):
        items = [i for i in _ents(validator, "items", "it") if i.get("pack_id") == pack_id]
        assert 8 <= len(items) <= 12, pack_id
        for item in items:
            assert item.get("lesson_id") in lessons, item["id"]
            assert item["translation"].strip(), item["id"]
            assert item["audio_text"].strip(), item["id"]
            assert item["kind"] in ("phrase", "word", "sentence")

    it_pack_items = [i for i in _ents(validator, "items", "it") if i.get("pack_id")]
    assert len(it_pack_items) >= 45
    assert all(i.get("lesson_id") for i in it_pack_items)


def test_salento_pack_is_informal_family_register(validator):
    item = validator.entities["items"]["it.sal.comu-sta"]
    assert item["translation"] == "How are you?"
    assert "polite" not in item["tags"]
    assert "polite" not in item["notes"].lower()
    assert "informal" in item["notes"].lower()
    assert "Come stai?" in item["notes"]
    assert "e tu?" in item["notes"]
    assert "Lei" not in item["notes"]

    lines = validator.lines["it.dlg.salento"]
    for line in lines:
        assert "Lei" not in line["target"], line
        assert "Lei" not in line["audio_text"], line
    nonna_reply = next(line for line in lines if line["target"].startswith("Sto bene"))
    assert nonna_reply["target"] == "Sto bene, grazie, nonna. E tu?"
    assert nonna_reply["audio_text"] == nonna_reply["target"]
    assert "tu" in nonna_reply["notes"]

    mc = validator.entities["exercises"]["it.ex.sal.mc2"]
    choices = {choice["key"]: choice["text"] for choice in mc["payload"]["choices"]}
    assert mc["answer"] == "A"
    assert mc["answer"] in choices
    assert choices[mc["answer"]] == "Sto bene, grazie, e tu?"
    for choice in choices.values():
        assert "Lei" not in choice
    assert "Lei" not in mc["explanation"]
    assert "Come stai" in mc["explanation"]
    assert "natural informal standard reply" in mc["explanation"].lower()

    for sal_item in _ents(validator, "items", "it"):
        if sal_item.get("pack_id") == "it.pack.salento":
            assert "E Lei" not in sal_item["notes"], sal_item["id"]
            assert "polite" not in sal_item["translation"].lower(), sal_item["id"]
    for ex in _ents(validator, "exercises", "it"):
        if ex.get("lesson_id") == "it.l13" and ex["type"] == "multiple_choice":
            for choice in ex["payload"]["choices"]:
                assert "Lei" not in choice["text"], ex["id"]


def test_audio_text_matches_target_everywhere(validator):
    mismatches = []
    for item in validator.entities["items"].values():
        if _audio_norm(item["audio_text"]) != _audio_norm(item["target"]):
            mismatches.append((item["id"], item["target"], item["audio_text"]))
    for did, dialogue in validator.entities["dialogues"].items():
        for line in validator.lines[did]:
            if _audio_norm(line["audio_text"]) != _audio_norm(line["target"]):
                mismatches.append((f"{did}:{line['seq']}", line["target"], line["audio_text"]))
    for eid, exercise in validator.entities["exercises"].items():
        if exercise["type"] == "speak":
            payload = exercise["payload"]
            if _audio_norm(payload["audio_text"]) != _audio_norm(payload["target"]):
                mismatches.append((eid, payload["target"], payload["audio_text"]))
    assert not mismatches, mismatches

    # The Russian shop dialogue line that previously had a mismatched case.
    line3 = next(line for line in validator.lines["ru.dlg.l5"] if line["seq"] == 3)
    assert line3["target"] == "Да, вот эта. Она стоит тысячу рублей."
    assert line3["audio_text"] == line3["target"]


def test_review_followup_content_fixes(validator):
    # Formulaic past participle allomorphs in the Finnish perfect explanation.
    fi_l7 = validator.entities["grammar_points"]["fi.gram.l7"]
    assert "-luut" not in fi_l7["explanation"]
    assert "-lut/-lyt" in fi_l7["explanation"]
    assert "-llut/-llyt" in fi_l7["explanation"]
    # Type 4 includes -ätä/-ötä (pelätä → pelkään).
    fi_l5 = validator.entities["grammar_points"]["fi.gram.l5"]
    assert "-ätä/-ötä" in fi_l5["explanation"]
    # ru.ex.l0.speak2 has no misleading item_id reference.
    ru_speak = validator.entities["exercises"]["ru.ex.l0.speak2"]
    assert ru_speak.get("item_id") is None
    ru_script_items = [
        i for i in _ents(validator, "items", "ru") if i.get("lesson_id") == "ru.l0"
    ]
    assert len(ru_script_items) == 7
    # Russian счёт uses the systematic сч → sch romanization (schyot).
    assert validator.entities["items"]["ru.item.schyot"]["romanization"] == "schyot, pozhaluysta"


def test_it_salento_family_pack(validator):
    pack = _by_id(validator, "phrase_packs", "it")["it.pack.salento"]
    assert pack["situation"] == "family"
    items = [i for i in _ents(validator, "items", "it") if i.get("pack_id") == "it.pack.salento"]
    assert 15 <= len(items) <= 20
    dialect = [i for i in items if i["notes"].startswith("Salentino (dialect")]
    standard = [i for i in items if i["notes"].startswith("Standard Italian")]
    assert len(dialect) >= 5
    assert len(standard) >= 8
    assert len(dialect) + len(standard) == len(items), [
        i["id"] for i in items if i not in dialect and i not in standard
    ]
    for item in items:
        assert item["lesson_id"] == "it.l13"
        assert item["translation"].strip()
        assert item["audio_text"].strip()
    targets = {i["target"] for i in items}
    assert {"A tavola!", "Comu sta?", "Te voglio bene", "Lu pane", "Buon appetito!"} <= targets

    dialogue = _by_id(validator, "dialogues", "it")["it.dlg.salento"]
    assert dialogue["title"] == "A tavola con la famiglia a Squinzano"
    assert dialogue["lesson_id"] == "it.l13"
    assert dialogue["pack_id"] == "it.pack.salento"
    lines = validator.lines["it.dlg.salento"]
    assert len(lines) >= 8
    assert any("Salentino (dialect" in line["notes"] for line in lines)
    for line in lines:
        assert line["translation"].strip() and line["audio_text"].strip()

    grammar = _by_id(validator, "grammar_points", "it")["it.gram.salento"]
    assert grammar["lesson_id"] == "it.l13"
    text = grammar["explanation"]
    assert "Salento" in text
    assert "dialect" in text.lower()
    assert "family" in text.lower()
    assert "common mistake" in text.lower()
    assert len(grammar["examples"]) >= 3

    lesson = _by_id(validator, "lessons", "it")["it.l13"]
    assert lesson["type"] == "speaking_pack"
    assert lesson["pack_id"] == "it.pack.salento"
    exercises = [e for e in _ents(validator, "exercises", "it") if e["lesson_id"] == "it.l13"]
    assert sum(1 for e in exercises if e["type"] == "multiple_choice") >= 2
    assert sum(1 for e in exercises if e["type"] == "speak") >= 2
    assert all(e["explanation"].strip() for e in exercises)


def test_fi_phrase_packs_are_in_phrasebook_with_lessons(validator):
    packs = _by_id(validator, "phrase_packs", "fi")
    assert set(packs) == {"fi.pack.shop", "fi.pack.transport", "fi.pack.neighbor"}
    assert packs["fi.pack.shop"]["situation"] == "shop"
    assert packs["fi.pack.transport"]["situation"] == "transport"
    assert packs["fi.pack.neighbor"]["situation"] == "neighbor"
    lessons = _by_id(validator, "lessons", "fi")
    total = 0
    for pack_id in packs:
        items = [i for i in _ents(validator, "items", "fi") if i.get("pack_id") == pack_id]
        assert 8 <= len(items) <= 12, pack_id
        total += len(items)
        for item in items:
            assert item.get("lesson_id") in lessons, item["id"]
            assert item["translation"].strip(), item["id"]
            assert item["audio_text"].strip(), item["id"]
    assert total >= 24


# --- Russian, Ukrainian, Chinese topic packs ------------------------------


def test_ru_uk_zh_eight_topic_packs(validator):
    for code in ("ru", "uk", "zh"):
        packs = _ents(validator, "phrase_packs", code)
        assert len(packs) == 8, code
        assert {p["situation"] for p in packs} == EXPECTED_TOPIC_SITUATIONS, code
        assert [p["situation"] for p in sorted(packs, key=lambda p: p["sort_order"])] == [
            "greetings", "polite", "food", "directions",
            "shopping", "numbers", "smalltalk", "help",
        ], code
        lessons = _by_id(validator, "lessons", code)
        for pack in packs:
            pack_lessons = [l for l in lessons.values() if l.get("pack_id") == pack["id"]]
            assert len(pack_lessons) == 1, pack["id"]
            lesson = pack_lessons[0]
            assert lesson["type"] == "speaking_pack"
            assert lesson["cefr"] == "A0"

            items = [i for i in _ents(validator, "items", code) if i.get("pack_id") == pack["id"]]
            assert 8 <= len(items) <= 10, (pack["id"], len(items))
            for item in items:
                assert item["lesson_id"] == lesson["id"], item["id"]
                assert item["translation"].strip(), item["id"]
                assert item["audio_text"].strip(), item["id"]
                assert item["romanization"].strip(), item["id"]
                assert not CJK_RE.search(item["romanization"]), item["id"]
                assert not CYRILLIC_RE.search(item["romanization"]), item["id"]

            dialogues = [
                d for d in _ents(validator, "dialogues", code)
                if d.get("pack_id") == pack["id"] or d.get("lesson_id") == lesson["id"]
            ]
            assert len(dialogues) == 1, pack["id"]
            lines = validator.lines[dialogues[0]["id"]]
            assert 4 <= len(lines) <= 6, dialogues[0]["id"]
            for line in lines:
                assert line["translation"].strip(), dialogues[0]["id"]
                assert line["audio_text"].strip(), dialogues[0]["id"]
                assert line["romanization"].strip(), dialogues[0]["id"]
                assert not CYRILLIC_RE.search(line["romanization"]), dialogues[0]["id"]
                assert not CJK_RE.search(line["romanization"]), dialogues[0]["id"]

            exercises = [e for e in _ents(validator, "exercises", code) if e["lesson_id"] == lesson["id"]]
            types = [e["type"] for e in exercises]
            assert "write_short" not in types, lesson["id"]
            assert types.count("multiple_choice") >= 2, lesson["id"]
            assert types.count("speak") >= 2, lesson["id"]
            for exercise in exercises:
                assert exercise["explanation"].strip(), exercise["id"]
                if exercise["type"] == "speak":
                    payload = exercise["payload"]
                    assert payload["target"].strip()
                    assert payload["translation"].strip()
                    assert payload["audio_text"].strip()
                    assert payload["romanization"].strip()
                    assert not CYRILLIC_RE.search(payload["romanization"]), exercise["id"]
                    assert not CJK_RE.search(payload["romanization"]), exercise["id"]
            # Comprehension MC choices should expose the target script or romanization.
            for exercise in exercises:
                if exercise["type"] == "multiple_choice":
                    assert len(exercise["payload"]["choices"]) >= 2

        # No write_short anywhere in the language.
        assert all(e["type"] != "write_short" for e in _ents(validator, "exercises", code)), code


def test_ru_uk_zh_script_modules_teach_reading(validator):
    # Russian alphabet module: all 33 letters plus the signs.
    ru_module = _ents(validator, "script_modules", "ru")[0]
    ru_text = " ".join(f"{section['title']} {section['body']}" for section in ru_module["sections"])
    assert len(ru_module["sections"]) >= 4
    for letter in RU_ALPHABET:
        assert letter in ru_text, f"missing Russian letter {letter}"
    assert "hard sign" in ru_text.lower()
    assert "soft sign" in ru_text.lower()
    assert "false friends" in ru_text.lower()

    # Ukrainian alphabet: all 33 letters and explicit notes on the differences.
    uk_module = _ents(validator, "script_modules", "uk")[0]
    uk_text = " ".join(f"{section['title']} {section['body']}" for section in uk_module["sections"])
    assert len(uk_module["sections"]) >= 4
    for letter in UK_ALPHABET:
        assert letter in uk_text, f"missing Ukrainian letter {letter}"
    for marker in ("і", "ї", "є", "ґ", "и", "г"):
        assert marker in uk_text
    assert "Russian" in uk_text
    assert "soft sign" in uk_text.lower()
    assert "apostrophe" in uk_text.lower()
    assert "not 'g' as in russian" in uk_text.lower()

    for code in ("ru", "uk"):
        module = _ents(validator, "script_modules", code)[0]
        lessons = _by_id(validator, "lessons", code)
        assert module["lesson_id"] in lessons
        assert lessons[module["lesson_id"]]["type"] == "script"
        for section in module["sections"]:
            assert section["title"].strip() and section["body"].strip()
            assert len(section["examples"]) >= 3, section["title"]
            for ex in section["examples"]:
                assert ex["target"].strip()
                assert ex["translation"].strip()
                assert ex["romanization"].strip()
        script_lesson = lessons[module["lesson_id"]]
        assert _items_for_lesson(validator, script_lesson, code)
        script_exercises = [e for e in _ents(validator, "exercises", code) if e["lesson_id"] == script_lesson["id"]]
        assert len(script_exercises) >= 3
        assert any(e["type"] == "speak" for e in script_exercises)

    # Chinese pinyin module: initials, finals, tones, tone-mark rules,
    # sandhi and tricky sounds, all with readable examples.
    zh_module = _ents(validator, "script_modules", "zh")[0]
    zh_text = " ".join(section["body"] for section in zh_module["sections"])
    zh_titles = " ".join(section["title"] for section in zh_module["sections"])
    combined = (zh_text + " " + zh_titles).lower()
    assert len(zh_module["sections"]) >= 6
    for keyword in ("initial", "final", "tone", "sandhi", "ü"):
        assert keyword in combined, keyword
    assert "first tone" in zh_text.lower()
    assert "fourth tone" in zh_text.lower()
    assert "neutral tone" in zh_text.lower()
    assert "j, q, x" in zh_text
    assert "zh, ch, sh, r" in zh_text
    assert "z, c, s" in zh_text
    for syllable in ("mā", "má", "mǎ", "mà", "ma"):
        assert syllable in zh_text, syllable
    for section in zh_module["sections"]:
        assert section["title"].strip() and section["body"].strip()
        assert len(section["examples"]) >= 2, section["title"]
        for ex in section["examples"]:
            assert ex["target"].strip()
            assert ex["translation"].strip()
            assert ex["romanization"].strip()
            assert CJK_RE.search(ex["target"]), ex["target"]
            assert not CJK_RE.search(ex["romanization"]), ex["romanization"]

    zh_lesson = _by_id(validator, "lessons", "zh")[zh_module["lesson_id"]]
    assert zh_lesson["type"] == "script"
    assert _items_for_lesson(validator, zh_lesson, "zh")


def test_chinese_pinyin_uses_tone_marks_and_no_stray_scripts(validator):
    checked = []

    def check(value: str, where: str) -> None:
        assert value.strip(), where
        assert not CJK_RE.search(value), where
        assert not CYRILLIC_RE.search(value), where
        checked.append((where, value))

    for item in _ents(validator, "items", "zh"):
        check(item["romanization"], item["id"])
    for did, dialogue in validator.entities["dialogues"].items():
        if dialogue["language"] != "zh":
            continue
        for line in validator.lines[did]:
            check(line["romanization"], f"{did}:{line['seq']}")
    for module in _ents(validator, "script_modules", "zh"):
        for section in module["sections"]:
            for ex in section["examples"]:
                check(ex["romanization"], f"{module['id']}:{ex['target']}")
    for ex in _ents(validator, "exercises", "zh"):
        if ex["type"] == "speak":
            check(ex["payload"]["romanization"], ex["id"])
        if ex["type"] == "multiple_choice":
            for choice in ex["payload"]["choices"]:
                assert not CYRILLIC_RE.search(choice["text"])

    without_tone = [(w, v) for w, v in checked if not any(ch in TONE_MARKS for ch in v)]
    # Neutral-tone-only entries are allowed (e.g. the question particle 'ma').
    assert all(v.strip() == "ma" for _, v in without_tone), without_tone
    assert len(without_tone) <= 5
    # All items and dialogue lines carry at least one tone mark.
    for item in _ents(validator, "items", "zh"):
        assert any(ch in TONE_MARKS for ch in item["romanization"]), item["id"]
    for did, dialogue in validator.entities["dialogues"].items():
        if dialogue["language"] == "zh":
            for line in validator.lines[did]:
                assert any(ch in TONE_MARKS for ch in line["romanization"]), did


def test_ru_uk_content_is_distinct_language(validator):
    ru_targets = {i["target"] for i in _ents(validator, "items", "ru")}
    uk_targets = {i["target"] for i in _ents(validator, "items", "uk")}
    assert {"Привет", "Спасибо", "Пожалуйста", "Сколько это стоит?"} <= ru_targets
    assert {"Привіт", "Дякую", "Будь ласка", "Скільки коштує?"} <= uk_targets
    assert "Спасибо" not in uk_targets
    assert "Дякую" not in ru_targets
    overlap = len(ru_targets & uk_targets)
    assert overlap < len(ru_targets) // 3


# --- exercise answer keys -------------------------------------------------


def test_all_answer_keys_and_alternatives_grade_correct(validator):
    total = 0
    for eid, exercise in validator.entities["exercises"].items():
        total += 1
        assert exercise["explanation"].strip(), eid
        result = grading.check_exercise(exercise, exercise["answer"])
        assert result["correct"] is True, (eid, result)
        assert result["expected"] == exercise["answer"], eid
        for alt in exercise.get("alternatives") or []:
            alt_result = grading.check_exercise(exercise, alt)
            assert alt_result["correct"] is True, (eid, alt, alt_result)
        if exercise["type"] == "multiple_choice":
            keys = [c["key"] for c in exercise["payload"]["choices"]]
            assert exercise["answer"] in keys, eid
            wrong = next(k for k in keys if k != exercise["answer"])
            assert grading.check_exercise(exercise, wrong)["correct"] is False, eid
        else:
            assert grading.check_exercise(exercise, "zzzzzz")["correct"] is False, eid
    assert total >= 200


def test_real_content_accent_tolerant_grading_example(validator):
    exercise = validator.entities["exercises"]["it.ex.l7.write"]
    result = grading.check_exercise(exercise, "mi piace il caffe")
    assert result["correct"] is True
    assert result["accent_hint"] is True


# --- API contracts --------------------------------------------------------


def test_api_every_exercise_check_endpoint(repo_app, validator):
    client = repo_app.test_client()
    for eid, exercise in validator.entities["exercises"].items():
        resp = client.post(f"/api/exercises/{eid}/check", json={"answer": exercise["answer"]})
        assert resp.status_code == 200, (eid, resp.get_json())
        data = resp.get_json()
        assert data["correct"] is True, (eid, data)
        assert data["expected"] == exercise["answer"], eid
        assert data["explanation"] == exercise["explanation"], eid
        if exercise["type"] == "multiple_choice":
            wrong = next(
                c["key"] for c in exercise["payload"]["choices"] if c["key"] != exercise["answer"]
            )
            resp_wrong = client.post(f"/api/exercises/{eid}/check", json={"answer": wrong})
            assert resp_wrong.status_code == 200
            assert resp_wrong.get_json()["correct"] is False, eid


def test_api_lesson_path_returns_all_linked_content_and_unlocks(repo_app, validator):
    client = repo_app.test_client()
    outline_all = client.get("/api/lessons").get_json()
    assert [lang["code"] for lang in outline_all["languages"]] == ["it", "fi", "ru", "uk", "zh"]

    for code in ("it", "fi", "ru", "uk", "zh"):
        outline = client.get(f"/api/lessons?lang={code}").get_json()
        assert outline["code"] == code
        ordered_ids = [lesson["id"] for unit in outline["units"] for lesson in unit["lessons"]]
        assert ordered_ids == _expected_lesson_order(validator, code)
        first_lessons = [lesson for unit in outline["units"] for lesson in unit["lessons"]]
        assert first_lessons[0]["locked"] is False
        assert all(lesson["locked"] is True for lesson in first_lessons[1:])

        # A locked lesson cannot be opened or completed before the previous one.
        if len(ordered_ids) > 1:
            locked_id = ordered_ids[1]
            assert client.get(f"/api/lessons/{locked_id}").status_code == 403
            assert client.post(f"/api/lessons/{locked_id}/progress", json={"action": "complete"}).status_code == 403

        for idx, lesson_id in enumerate(ordered_ids):
            lesson_meta = _by_id(validator, "lessons", code)[lesson_id]
            resp = client.get(f"/api/lessons/{lesson_id}")
            assert resp.status_code == 200, (lesson_id, resp.get_json())
            detail = resp.get_json()["lesson"]
            assert detail["locked"] is False
            assert detail["language"] == code
            assert detail["title"] == lesson_meta["title"]

            # T1 contract: every item linked to the lesson (and its pack) is returned.
            expected_items = _items_for_lesson(validator, lesson_meta, code)
            returned_items = {item["id"] for item in detail["items"]}
            assert returned_items
            assert returned_items == expected_items, lesson_id
            assert all(item["audio_text"].strip() and item["translation"].strip() for item in detail["items"])
            if code in ("ru", "uk", "zh"):
                assert all(item["romanization"] for item in detail["items"]), lesson_id
            if lesson_meta.get("pack_id"):
                assert detail["phrase_pack"]["id"] == lesson_meta["pack_id"]
                pack_item_ids = {
                    i["id"] for i in _ents(validator, "items", code)
                    if i.get("pack_id") == lesson_meta["pack_id"]
                }
                assert pack_item_ids <= returned_items, lesson_id

            expected_exercises = _exercises_for_lesson(validator, lesson_meta, code)
            returned_exercises = {ex["id"] for ex in detail["exercises"]}
            assert returned_exercises
            assert returned_exercises == expected_exercises, lesson_id
            for ex in detail["exercises"]:
                assert not {"answer", "alternatives", "explanation"} & set(ex), ex["id"]
                assert "answer" not in ex["payload"], ex["id"]
                if ex["type"] == "multiple_choice":
                    assert ex["payload"]["choices"], ex["id"]
                if ex["type"] == "speak":
                    assert ex["payload"]["audio_text"], ex["id"]
                    if code in ("ru", "uk", "zh"):
                        assert ex["payload"]["romanization"], ex["id"]
            if code in ("it", "fi"):
                assert detail["grammar_points"], lesson_id
                for grammar in detail["grammar_points"]:
                    assert len(grammar["examples"]) >= 3
                assert detail["dialogues"], lesson_id
                for dialogue in detail["dialogues"]:
                    assert len(dialogue["lines"]) >= 6
            if lesson_meta["type"] == "script":
                assert detail["script_modules"], lesson_id
                module = detail["script_modules"][0]
                assert module["sections"], lesson_id
            else:
                assert detail["dialogues"], lesson_id
                for dialogue in detail["dialogues"]:
                    assert dialogue["lines"], lesson_id
                    for line in dialogue["lines"]:
                        assert line["translation"].strip() and line["audio_text"].strip()
                        if code in ("ru", "uk", "zh"):
                            assert line["romanization"].strip()
                if code in ("ru", "uk", "zh"):
                    assert detail["items"], lesson_id

            next_id = ordered_ids[idx + 1] if idx + 1 < len(ordered_ids) else None
            progress = client.post(f"/api/lessons/{lesson_id}/progress", json={"action": "complete"})
            assert progress.status_code == 200, (lesson_id, progress.get_json())
            assert progress.get_json()["completed"] is True
            assert progress.get_json()["next_lesson_id"] == next_id

        final_outline = client.get(f"/api/lessons?lang={code}").get_json()
        final_lessons = [lesson for unit in final_outline["units"] for lesson in unit["lessons"]]
        assert all(lesson["completed"] is True for lesson in final_lessons)
        assert all(lesson["locked"] is False for lesson in final_lessons)


def test_api_phrasebook_real_content_filters_and_srs_toggle(repo_app, validator):
    client = repo_app.test_client()
    pack_items = [i for i in validator.entities["items"].values() if i.get("pack_id")]
    expected_total = len(pack_items)
    assert expected_total == 319

    data = client.get("/api/phrasebook").get_json()
    assert data["total"] == expected_total
    assert {item["language"] for item in data["items"]} == {"it", "fi", "ru", "uk", "zh"}
    assert {pack["id"] for pack in data["packs"]} == {
        "it.pack.cafe", "it.pack.moving", "it.pack.phone", "it.pack.salento",
        "fi.pack.shop", "fi.pack.transport", "fi.pack.neighbor",
        *{f"{code}.pack.{s}" for code in ("ru", "uk", "zh") for s in EXPECTED_TOPIC_SITUATIONS},
    }
    for item in data["items"]:
        assert item["translation"].strip()
        assert item["audio_text"].strip()
        assert item["situation"] in {
            e["situation"] for e in validator.entities["phrase_packs"].values()
        }
        if item["language"] in ("ru", "uk", "zh"):
            assert item["romanization"], item["id"]
        else:
            assert item["romanization"] is None, item["id"]

    situations = {s["situation"] for s in data["situations"]}
    assert {
        "cafe", "transport", "phone", "family", "shop", "neighbor",
        *EXPECTED_TOPIC_SITUATIONS,
    } <= situations

    def total(query: str) -> int:
        resp = client.get(f"/api/phrasebook?{query}")
        assert resp.status_code == 200, query
        return resp.get_json()["total"]

    assert total("lang=it") == 49
    assert total("lang=fi") == 30
    assert total("lang=ru") == 80
    assert total("lang=uk") == 80
    assert total("lang=zh") == 80
    assert total("lang=it&situation=cafe") == 10
    assert total("lang=fi&situation=shop") == 10
    assert total("lang=uk&situation=help") == 10
    assert total("lang=zh&situation=greetings") == 10
    assert total("lang=ru&situation=numbers") == 10
    assert total("situation=greetings") == 30
    assert total("lang=it&situation=greetings") == 0
    assert total("q=privet") == 1
    assert total("q=caffè") == 1
    assert total("q=Salentino") >= 6

    salento = client.get("/api/phrasebook?q=Salentino").get_json()
    assert all("Salentino (dialect" in item["notes"] for item in salento["items"])
    ru_privet = client.get("/api/phrasebook?q=privet").get_json()["items"][0]
    assert ru_privet["id"] == "ru.item.privet"
    assert ru_privet["romanization"] == "privet"
    assert "ru.pack.greetings" == ru_privet["pack_id"]
    assert client.get("/api/phrasebook?lang=xx").status_code == 400

    # Favourite and save-to-SRS toggles work on the real phrasebook.
    fav = client.post("/api/phrasebook/zh.item.ni-hao/favourite")
    assert fav.status_code == 200
    assert fav.get_json() == {"item_id": "zh.item.ni-hao", "favourite": True}
    favs = client.get("/api/phrasebook?fav=1&lang=zh").get_json()
    assert favs["total"] == 1
    assert favs["items"][0]["id"] == "zh.item.ni-hao"

    save = client.post("/api/phrasebook/uk.item.diakuiu/save")
    assert save.status_code == 200
    saved = save.get_json()
    assert saved["saved"] is True
    assert saved["card_id"] == "srs:item:uk.item.diakuiu"
    due = client.get("/api/srs/due?lang=uk").get_json()
    assert any(card["id"] == "srs:item:uk.item.diakuiu" for card in due["cards"])
    lang_rows = client.get("/api/phrasebook?lang=uk&q=Дякую").get_json()
    assert any(item["id"] == "uk.item.diakuiu" and item["saved_to_srs"] for item in lang_rows["items"])
    unsave = client.post("/api/phrasebook/uk.item.diakuiu/save").get_json()
    assert unsave["saved"] is False
    assert unsave["card_id"] is None


# --- loader, reseed, auto-seed --------------------------------------------


def test_loader_idempotent_with_real_content(tmp_path):
    db_path = tmp_path / "real.sqlite3"
    first = content_mod.load_content(CONTENT, db_path)
    conn = dbmod.connect(db_path)
    try:
        tables = [
            "languages", "units", "lessons", "items", "dialogues", "dialogue_lines",
            "grammar_points", "phrase_packs", "script_modules", "exercises",
        ]
        counts_first = {t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] for t in tables}
        assert counts_first["languages"] == 5
        assert counts_first["units"] == first["totals"]["units"]
        assert counts_first["lessons"] == first["totals"]["lessons"]
        assert counts_first["items"] == first["totals"]["items"]
        assert counts_first["dialogues"] == first["totals"]["dialogues"]
        assert counts_first["dialogue_lines"] == first["totals"]["dialogue_lines"]
        assert counts_first["grammar_points"] == first["totals"]["grammar_points"]
        assert counts_first["phrase_packs"] == first["totals"]["phrase_packs"]
        assert counts_first["script_modules"] == first["totals"]["script_modules"]
        assert counts_first["exercises"] == first["totals"]["exercises"]
        with conn:
            conn.execute("UPDATE items SET favourite = 1 WHERE id = 'it.sal.comu-sta'")
    finally:
        conn.close()

    second = content_mod.load_content(CONTENT, db_path)
    assert second["languages"] == first["languages"]
    assert second["totals"] == first["totals"]
    assert second["seed_version"] == "2026-12-18.5"
    conn = dbmod.connect(db_path)
    try:
        counts_second = {t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] for t in tables}
        assert counts_second == counts_first
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM content_meta")}
        assert meta["seed_version"] == "2026-12-18.5"
        assert meta["schema_version"] == "1"
        row = conn.execute("SELECT favourite FROM items WHERE id = 'it.sal.comu-sta'").fetchone()
        assert row["favourite"] == 1
    finally:
        conn.close()


def test_validate_and_reseed_scripts_on_real_content(tmp_path):
    validate = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(CONTENT)],
        capture_output=True,
        text=True,
    )
    assert validate.returncode == 0, validate.stderr
    assert "seed_version: 2026-12-18.5" in validate.stdout
    assert "it: units=4, lessons=13" in validate.stdout
    assert "fi: units=3, lessons=12" in validate.stdout
    assert "ru: units=9, lessons=9" in validate.stdout
    assert "script_modules=1" in validate.stdout
    last_line = validate.stdout.strip().splitlines()[-1]
    payload = json.loads(last_line)
    assert payload["ok"] is True
    assert payload["languages"]["it"]["lessons"] == 13

    db_path = tmp_path / "reseed-cli.sqlite3"
    reports = []
    for _ in range(2):
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "reseed.py"),
                "--content", str(CONTENT),
                "--db", str(db_path),
            ],
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stderr
        reports.append(json.loads(proc.stdout))
    assert reports[0]["seed_version"] == "2026-12-18.5"
    assert reports[0]["languages"] == reports[1]["languages"]
    assert reports[0]["totals"] == reports[1]["totals"]
    assert reports[0]["totals"]["lessons"] == 52
    assert reports[0]["totals"]["items"] == 570
    assert reports[0]["totals"]["exercises"] == 211

    conn = dbmod.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM lessons").fetchone()["n"] == 52
        assert conn.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"] == 570
        assert conn.execute("SELECT COUNT(*) AS n FROM exercises").fetchone()["n"] == 211
        assert conn.execute("SELECT COUNT(*) AS n FROM languages").fetchone()["n"] == 5
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM content_meta")}
        assert meta["seed_version"] == "2026-12-18.5"
    finally:
        conn.close()


def test_create_app_auto_seeds_real_content(tmp_path):
    db_path = tmp_path / "auto.sqlite3"
    app = create_app(db_path=db_path, content_dir=CONTENT, seed=True)
    app.config["TESTING"] = True
    client = app.test_client()
    home = client.get("/api/home")
    assert home.status_code == 200
    assert client.get("/api/lessons?lang=it").status_code == 200

    conn = dbmod.connect(db_path)
    try:
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM content_meta")}
        assert meta["seed_version"] == "2026-12-18.5"
        first = {
            t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]
            for t in ("units", "lessons", "items", "exercises", "script_modules")
        }
    finally:
        conn.close()
    assert first["lessons"] == 52
    assert first["items"] == 570
    assert first["exercises"] == 211
    assert first["script_modules"] == 3

    # A second app on the same DB/content does not duplicate rows.
    app2 = create_app(db_path=db_path, content_dir=CONTENT, seed=True)
    assert app2.test_client().get("/api/lessons?lang=fi").status_code == 200
    conn = dbmod.connect(db_path)
    try:
        second = {
            t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]
            for t in ("units", "lessons", "items", "exercises", "script_modules")
        }
    finally:
        conn.close()
    assert second == first
