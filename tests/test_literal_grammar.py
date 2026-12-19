"""v2d backend tests: literal gloss field + grammar for all languages + content rules."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend import content as content_mod
from backend import db as dbmod
from backend import schema
from helpers import copy_content, read_json, write_json

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"


def _edit(dest: Path, rel: str, mutate_fn) -> None:
    path = dest / rel
    data = read_json(path)
    mutate_fn(data)
    write_json(path, data)


def _set_rules(dest: Path, **rules) -> None:
    path = dest / "languages.json"
    data = read_json(path)
    data["content_rules"] = {**data.get("content_rules", {}), **rules}
    write_json(path, data)


def _copy(tmp_path: Path) -> Path:
    return copy_content(tmp_path, FIXTURE)


def _set_active(client, *langs, daily_minutes=10):
    resp = client.put(
        "/api/settings", json={"active_languages": list(langs), "daily_minutes": daily_minutes}
    )
    assert resp.status_code == 200


# --- schema migration ------------------------------------------------------


def test_schema_literal_columns_migrate_old_db_idempotently(tmp_path):
    db_path = tmp_path / "legacy.sqlite3"
    content_mod.load_content(FIXTURE, db_path)
    conn = dbmod.connect(db_path)
    try:
        with conn:
            conn.execute("ALTER TABLE items DROP COLUMN literal")
            conn.execute("ALTER TABLE dialogue_lines DROP COLUMN literal")
            conn.execute("UPDATE items SET translation = 'kept translation' WHERE id = 'it.item.ciao'")
        item_cols = {r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()}
        line_cols = {r[1] for r in conn.execute("PRAGMA table_info(dialogue_lines)").fetchall()}
        assert "literal" not in item_cols
        assert "literal" not in line_cols
    finally:
        conn.close()

    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        item_cols = {r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()}
        line_cols = {r[1] for r in conn.execute("PRAGMA table_info(dialogue_lines)").fetchall()}
        assert "literal" in item_cols
        assert "literal" in line_cols
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == [1]
        row = conn.execute("SELECT translation, literal FROM items WHERE id = 'it.item.ciao'").fetchone()
        assert row["translation"] == "kept translation"
        assert row["literal"] is None
        assert conn.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"] == 16
    finally:
        conn.close()

    content_mod.load_content(FIXTURE, db_path)
    conn = dbmod.connect(db_path)
    try:
        row = conn.execute("SELECT translation, literal FROM items WHERE id = 'it.item.ciao'").fetchone()
        assert row["literal"] == "Ciao (hello)"
        line = conn.execute("SELECT literal FROM dialogue_lines WHERE id = 'zh.dlg.l1:2'").fetchone()
        assert line["literal"] == "你 (you) 好 (good) 吗 (question particle)"
    finally:
        conn.close()


# --- loader persistence ----------------------------------------------------


def test_loader_persists_literal_on_items_lines_examples_and_payloads(tmp_path):
    dest = _copy(tmp_path)
    _edit(
        dest,
        "it/course.json",
        lambda data: data["items"][0].__setitem__("literal", "  Ciao (hello)  "),
    )
    db_path = tmp_path / "literals.sqlite3"
    content_mod.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        item = conn.execute("SELECT * FROM items WHERE id = 'it.item.ciao'").fetchone()
        assert item["literal"] == "Ciao (hello)"  # trimmed on load
        phrase = conn.execute("SELECT literal FROM items WHERE id = 'ru.item.privet'").fetchone()
        assert phrase["literal"] == "Привет (hi)"

        line = conn.execute("SELECT * FROM dialogue_lines WHERE id = 'it.dlg.l2:2'").fetchone()
        assert line["literal"] == "Un (a) caffè (coffee) per (for) favore (favour)"
        zh_line = conn.execute("SELECT literal FROM dialogue_lines WHERE id = 'zh.dlg.l1:2'").fetchone()
        assert zh_line["literal"] == "你 (you) 好 (good) 吗 (question particle)"

        for ex_id, expected in (
            ("it.ex.l1.mc", "Ciao (hello)"),
            ("it.ex.l1.write", "Ciao (hi) come (how) stai (are)"),
            ("it.ex.l1.speak", "Buongiorno (good morning)"),
            ("fi.ex.l1.fill", "Yksi (one) kahvi (coffee) kiitos (thanks)"),
        ):
            row = conn.execute("SELECT payload FROM exercises WHERE id = ?", (ex_id,)).fetchone()
            assert json.loads(row["payload"])["literal"] == expected

        examples = json.loads(
            conn.execute("SELECT examples FROM grammar_points WHERE id = 'it.gram.l1'").fetchone()["examples"]
        )
        assert examples[0]["literal"] == "Sono (I am) Roberto (Robert)"
        assert "literal" not in examples[1]
        script_examples = json.loads(
            conn.execute("SELECT sections FROM script_modules WHERE id = 'ru.script.cyrillic'").fetchone()["sections"]
        )
        assert script_examples[0]["examples"][0]["literal"] == "Привет (hi)"
    finally:
        conn.close()


def test_absent_literal_is_optional_when_rule_disabled(tmp_path):
    dest = _copy(tmp_path)
    _edit(dest, "it/course.json", lambda data: data["items"][0].pop("literal"))
    _edit(dest, "it/course.json", lambda data: data["dialogues"][0]["lines"][0].pop("literal"))
    report = content_mod.validate_content(dest)
    assert report["languages"]["it"]["items"] == 6

    db_path = tmp_path / "optional.sqlite3"
    content_mod.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        assert conn.execute("SELECT literal FROM items WHERE id = 'it.item.ciao'").fetchone()["literal"] is None
        assert conn.execute("SELECT literal FROM dialogue_lines WHERE id = 'it.dlg.l1:1'").fetchone()["literal"] is None
    finally:
        conn.close()


# --- literal field validation ---------------------------------------------


def test_validator_rejects_invalid_literal_values(tmp_path):
    def assert_invalid(mutate, needle):
        dest = _copy(tmp_path)
        mutate(dest)
        with pytest.raises(content_mod.ContentValidationError) as exc:
            content_mod.validate_content(dest)
        joined = " ".join(exc.value.errors)
        assert needle in joined, exc.value.errors

    def non_string(dest):
        _edit(dest, "it/course.json", lambda data: data["items"][0].__setitem__("literal", 5))
    assert_invalid(non_string, "'literal' must be a string")

    def none_value(dest):
        _edit(dest, "it/course.json", lambda data: data["items"][0].__setitem__("literal", None))
    assert_invalid(none_value, "'literal' must be a string")

    def whitespace_only(dest):
        _edit(dest, "it/course.json", lambda data: data["dialogues"][0]["lines"][0].__setitem__("literal", "   "))
    assert_invalid(whitespace_only, "'literal' must be a non-empty string")

    def too_long(dest):
        _edit(dest, "ru/pack.json", lambda data: data["items"][0].__setitem__("literal", "x" * 501))
    assert_invalid(too_long, "at most 500 characters")

    def max_boundary_ok(dest):
        _edit(dest, "ru/pack.json", lambda data: data["items"][0].__setitem__("literal", "x" * 500))
    dest = _copy(tmp_path)
    max_boundary_ok(dest)
    content_mod.validate_content(dest)

    def newline(dest):
        _edit(dest, "it/course.json", lambda data: data["items"][0].__setitem__("literal", "Ciao (hi)\nCome (how)"))
    assert_invalid(newline, "control characters or newlines")

    def tab(dest):
        _edit(dest, "fi/course.json", lambda data: data["dialogues"][0]["lines"][0].__setitem__("literal", "Hei\t(hi)"))
    assert_invalid(tab, "control characters or newlines")

    def bad_payload_literal(dest):
        _edit(dest, "zh/pack.json", lambda data: data["exercises"][1]["payload"].__setitem__("literal", ""))
    assert_invalid(bad_payload_literal, "must be a non-empty string")

    def bad_example_literal(dest):
        _edit(
            dest,
            "uk/pack.json",
            lambda data: data["grammar_points"][0]["examples"][0].__setitem__("literal", 3),
        )
    assert_invalid(bad_example_literal, "'literal' must be a string")


# --- manifest content_rules ------------------------------------------------


def test_content_rules_default_false_and_manifest_validation(tmp_path):
    dest = _copy(tmp_path)
    _edit(dest, "languages.json", lambda data: data.pop("content_rules"))
    validator = content_mod.parse_and_validate(dest)
    assert validator.content_rules == {
        "require_literals": False,
        "require_grammar_all_languages": False,
        "require_core": False,
        "require_core_forms": False,
        "require_alphabet": False,
    }

    dest = _copy(tmp_path)
    _edit(dest, "languages.json", lambda data: data.__setitem__("content_rules", ["not", "object"]))
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.parse_and_validate(dest)
    assert "'content_rules' must be an object" in " ".join(exc.value.errors)

    dest = _copy(tmp_path)
    _edit(dest, "languages.json", lambda data: data["content_rules"].__setitem__("mystery", True))
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.parse_and_validate(dest)
    assert "unknown content_rules key 'mystery'" in " ".join(exc.value.errors)

    dest = _copy(tmp_path)
    _edit(dest, "languages.json", lambda data: data["content_rules"].__setitem__("require_literals", "yes"))
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.parse_and_validate(dest)
    assert "'content_rules.require_literals' must be a boolean" in " ".join(exc.value.errors)


# --- require_literals ------------------------------------------------------


def test_require_literals_rejects_missing_item_and_line(tmp_path):
    dest = _copy(tmp_path)
    _set_rules(dest, require_literals=True)
    _edit(dest, "it/course.json", lambda data: data["items"][0].pop("literal"))
    _edit(dest, "it/course.json", lambda data: data["dialogues"][0]["lines"][0].pop("literal"))
    _edit(dest, "ru/pack.json", lambda data: data["items"][0].pop("literal"))

    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.validate_content(dest)
    joined = " ".join(exc.value.errors)
    assert "content_rules.require_literals" in joined
    assert "it.item.ciao" in joined
    assert "ru.item.privet" in joined
    assert "it.dlg.l1:1" in joined
    assert "2 items" in joined
    assert "1 dialogue lines" in joined

    db_path = tmp_path / "reject.sqlite3"
    with pytest.raises(content_mod.ContentValidationError):
        content_mod.load_content(dest, db_path)
    assert not db_path.exists()


def test_require_literals_passes_when_all_present_and_lists_capped_ids(tmp_path):
    dest = _copy(tmp_path)
    _set_rules(dest, require_literals=True)
    validator = content_mod.parse_and_validate(dest)
    assert validator.content_rules["require_literals"] is True
    report = content_mod.validate_content(dest)
    assert report["languages"]["it"]["items"] == 6

    # Remove every item literal: error should list only the first 10 IDs + count.
    _edit(dest, "it/course.json", lambda data: [i.pop("literal") for i in data["items"]])
    _edit(dest, "fi/course.json", lambda data: [i.pop("literal") for i in data["items"]])
    _edit(dest, "ru/pack.json", lambda data: [i.pop("literal") for i in data["items"]])
    _edit(dest, "uk/pack.json", lambda data: [i.pop("literal") for i in data["items"]])
    _edit(dest, "zh/pack.json", lambda data: [i.pop("literal") for i in data["items"]])
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.validate_content(dest)
    item_errors = [e for e in exc.value.errors if "16 items" in e]
    assert len(item_errors) == 1
    message = item_errors[0]
    assert "(+6 more)" in message
    assert "fi.item.kahvi" in message
    assert "it.item.caffe" in message
    assert "zh.item.xiexie" not in message
    assert len(message) < 500


def test_validate_content_cli_honors_require_literals(tmp_path):
    dest = _copy(tmp_path)
    _set_rules(dest, require_literals=True)
    _edit(dest, "uk/pack.json", lambda data: data["items"][0].pop("literal"))
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(dest)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "uk.item.pryvit" in proc.stderr
    assert "require_literals" in proc.stderr

    dest_ok = _copy(tmp_path)
    _set_rules(dest_ok, require_literals=True)
    proc_ok = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(dest_ok)],
        capture_output=True,
        text=True,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr


# --- require_grammar_all_languages ----------------------------------------


def _add_grammar_for_missing_it_fi(dest: Path) -> None:
    def add_it(data):
        data["grammar_points"].extend(
            [
                {
                    "id": "it.gram.l3",
                    "lesson_id": "it.l3",
                    "title": "Famiglia",
                    "explanation": "Family words.",
                    "sort_order": 2,
                },
                {
                    "id": "it.gram.l4",
                    "lesson_id": "it.l4",
                    "title": "Salento",
                    "explanation": "Salento greetings.",
                    "sort_order": 3,
                },
            ]
        )

    def add_fi(data):
        data["grammar_points"].append(
            {
                "id": "fi.gram.l2",
                "lesson_id": "fi.l2",
                "title": "Kahvilassa",
                "explanation": "Ordering in a cafe.",
                "sort_order": 2,
            }
        )

    _edit(dest, "it/course.json", add_it)
    _edit(dest, "fi/course.json", add_fi)


def test_require_grammar_flag_all_languages(tmp_path):
    dest = _copy(tmp_path)
    _set_rules(dest, require_grammar_all_languages=True)
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.validate_content(dest)
    joined = " ".join(exc.value.errors)
    assert "content_rules.require_grammar_all_languages" in joined
    for lid in ("it.l3", "it.l4", "fi.l2"):
        assert lid in joined

    # Cover IT/FI lessons too: fixture now satisfies the rule for all languages.
    _add_grammar_for_missing_it_fi(dest)
    content_mod.validate_content(dest)

    # Script lessons do not need a grammar point.
    def add_script_lesson(data):
        data["lessons"].append(
            {
                "id": "ru.l0",
                "unit_id": "ru.u1",
                "title": "Cyrillic",
                "type": "script",
                "cefr": "A0",
                "sort_order": 0,
            }
        )

    _edit(dest, "ru/pack.json", add_script_lesson)
    content_mod.validate_content(dest)

    # Remove RU/UK/ZH grammar points: only their non-script lessons are reported.
    def drop_grammar(data):
        data["grammar_points"] = []

    _edit(dest, "ru/pack.json", drop_grammar)
    _edit(dest, "uk/pack.json", drop_grammar)
    _edit(dest, "zh/pack.json", drop_grammar)
    with pytest.raises(content_mod.ContentValidationError) as exc:
        content_mod.validate_content(dest)
    errors = [e for e in exc.value.errors if "require_grammar_all_languages" in e]
    assert len(errors) == 1
    message = errors[0]
    assert "3 lessons" in message
    assert "ru.l1" in message and "uk.l1" in message and "zh.l1" in message
    assert "it." not in message and "fi." not in message

    db_path = tmp_path / "grammar-reject.sqlite3"
    with pytest.raises(content_mod.ContentValidationError):
        content_mod.load_content(dest, db_path)
    assert not db_path.exists()


# --- API serializers -------------------------------------------------------


def test_lesson_detail_includes_literals_without_answer_leaks(client):
    resp = client.get("/api/lessons/it.l1")
    assert resp.status_code == 200
    lesson = resp.get_json()["lesson"]
    assert lesson["dialogues"][0]["lines"][0]["literal"] == (
        "Ciao (hi) Come (how) ti (yourself) chiami (call)"
    )
    assert lesson["items"][0]["literal"] == "Ciao (hello)"
    assert lesson["grammar_points"][0]["examples"][0]["literal"] == "Sono (I am) Roberto (Robert)"
    assert "literal" not in lesson["grammar_points"][0]["examples"][1]
    by_id = {ex["id"]: ex for ex in lesson["exercises"]}
    assert by_id["it.ex.l1.mc"]["payload"]["literal"] == "Ciao (hello)"
    assert by_id["it.ex.l1.speak"]["payload"]["literal"] == "Buongiorno (good morning)"
    assert by_id["it.ex.l1.write"]["payload"]["literal"] == "Ciao (hi) come (how) stai (are)"
    for ex in lesson["exercises"]:
        assert not {"answer", "alternatives", "explanation"} & set(ex)
        assert "answer" not in ex["payload"]
        assert "explanation" not in ex["payload"]
    raw = resp.get_data(as_text=True)
    assert '"answer"' not in raw
    assert '"alternatives"' not in raw

    fi = client.get("/api/lessons/fi.l1").get_json()["lesson"]
    fi_by_id = {ex["id"]: ex for ex in fi["exercises"]}
    assert fi_by_id["fi.ex.l1.fill"]["payload"]["literal"] == "Yksi (one) kahvi (coffee) kiitos (thanks)"
    assert fi["dialogues"][0]["lines"][0]["literal"] == "Hei (hi) Mitä (what) kuuluu (belongs)"

    ru = client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert ru["items"][0]["literal"] == "Привет (hi)"
    assert ru["dialogues"][0]["lines"][1]["literal"] == "Привет (hi) Как (how) дела (things)"
    assert len(ru["grammar_points"]) == 1
    assert ru["grammar_points"][0]["id"] == "ru.gram.l1"
    assert ru["grammar_points"][0]["examples"][0]["literal"] == "Привет (hi)"
    assert ru["script_modules"][0]["id"] == "ru.script.cyrillic"
    assert "write_short" not in [ex["type"] for ex in ru["exercises"]]


def test_phrasebook_and_srs_due_cards_include_literals(client):
    data = client.get("/api/phrasebook").get_json()
    by_id = {item["id"]: item for item in data["items"]}
    assert by_id["it.item.un-caffe"]["literal"] == "Un (a) caffè (coffee) per (for) favore (favour)"
    assert by_id["it.item.caffe"]["literal"] == "caffè (coffee)"
    assert by_id["ru.item.privet"]["literal"] == "Привет (hi)"
    assert by_id["uk.item.dyakuyu"]["literal"] == "Дякую (thank you)"
    assert by_id["zh.item.nihao"]["literal"] == "你 (you) 好 (good)"

    for item_id in ("it.item.un-caffe", "ru.item.privet", "zh.item.nihao"):
        assert client.post(f"/api/phrasebook/{item_id}/save").status_code == 200
    due = client.get("/api/srs/due?limit=200").get_json()
    cards = {card["ref_id"]: card for card in due["cards"]}
    assert cards["it.item.un-caffe"]["literal"] == "Un (a) caffè (coffee) per (for) favore (favour)"
    assert cards["ru.item.privet"]["literal"] == "Привет (hi)"
    assert cards["zh.item.nihao"]["literal"] == "你 (you) 好 (good)"

    graded = client.post("/api/srs/srs:item:ru.item.privet/grade", json={"grade": "good"})
    assert graded.status_code == 200
    assert graded.get_json()["card"]["literal"] == "Привет (hi)"


def test_it_session_payloads_include_literals(client):
    _set_active(client, "it", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    kinds = [item["kind"] for item in session["items"]]
    assert kinds[:5] == ["dialogue", "grammar", "quiz", "speak", "write"]
    assert "script" not in kinds
    fetched = client.get(f"/api/sessions/{session['id']}").get_json()
    assert fetched["items"] == session["items"]

    dialogue = next(i for i in session["items"] if i["kind"] == "dialogue")
    assert dialogue["payload"]["lines"][0]["literal"] == (
        "Ciao (hi) Come (how) ti (yourself) chiami (call)"
    )
    grammar = next(i for i in session["items"] if i["kind"] == "grammar")
    assert grammar["payload"]["grammar_point_id"] == "it.gram.l1"
    assert grammar["payload"]["examples"][0]["literal"] == "Sono (I am) Roberto (Robert)"
    speak = next(i for i in session["items"] if i["kind"] == "speak")
    assert speak["payload"]["literal"] == "Buongiorno (good morning)"
    write = next(i for i in session["items"] if i["kind"] == "write")
    assert write["payload"]["literal"] == "Ciao (hi) come (how) stai (are)"
    quiz = next(i for i in session["items"] if i["kind"] == "quiz")
    assert quiz["payload"]["literal"] == "Ciao (hello)"
    for item in session["items"]:
        if item["kind"] == "grammar":
            continue
        assert "answer" not in item["payload"]
        assert "alternatives" not in item["payload"]
        assert "explanation" not in item["payload"]


def test_srs_session_item_includes_literal(client, set_now):
    assert client.post("/api/phrasebook/it.item.un-caffe/save").status_code == 200
    _set_active(client, "it", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    first = session["items"][0]
    assert first["kind"] == "srs"
    assert first["payload"]["card_id"] == "srs:item:it.item.un-caffe"
    assert first["payload"]["front"] == "Un caffè, per favore"
    assert first["payload"]["back"] == "A coffee, please"
    assert first["payload"]["literal"] == "Un (a) caffè (coffee) per (for) favore (favour)"


def test_fi_session_payloads_include_literals(client, set_now):
    set_now(datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc))
    _set_active(client, "fi", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    kinds = [item["kind"] for item in session["items"]]
    assert kinds[:5] == ["dialogue", "grammar", "quiz", "speak", "write"]
    dialogue = next(i for i in session["items"] if i["kind"] == "dialogue")
    assert dialogue["payload"]["lines"][0]["literal"] == "Hei (hi) Mitä (what) kuuluu (belongs)"
    speak = next(i for i in session["items"] if i["kind"] == "speak")
    assert speak["payload"]["literal"] == "Kiitos (thank you)"


# --- session builder grammar step for ru/uk/zh ----------------------------


def test_ru_uk_zh_session_has_grammar_when_present_and_no_write(client, set_now):
    days = {"ru": (2026, 12, 18), "uk": (2026, 12, 19), "zh": (2026, 12, 20)}
    grammar_ids = {"ru": "ru.gram.l1", "uk": "uk.gram.l1", "zh": "zh.gram.l1"}
    for lang, (year, month, day) in days.items():
        set_now(datetime(year, month, day, 10, 0, tzinfo=timezone.utc))
        _set_active(client, lang, daily_minutes=10)
        session = client.post("/api/sessions/daily").get_json()
        assert session["language"] == lang
        kinds = [item["kind"] for item in session["items"]]
        assert kinds[:4] == ["dialogue", "grammar", "quiz", "speak"], (lang, kinds)
        assert "write" not in kinds
        assert "script" not in kinds
        grammar = next(item for item in session["items"] if item["kind"] == "grammar")
        assert grammar["payload"]["grammar_point_id"] == grammar_ids[lang]
        assert grammar["payload"]["title"]
        assert grammar["payload"]["explanation"]
        assert grammar["payload"]["examples"]
        assert all(ex.get("romanization") for ex in grammar["payload"]["examples"])
        assert all(ex.get("literal") for ex in grammar["payload"]["examples"])
        dialogue = next(item for item in session["items"] if item["kind"] == "dialogue")
        assert dialogue["payload"]["lines"][0]["literal"]
        from backend.sessions import EST_SECONDS

        assert sum(EST_SECONDS[k] for k in kinds) <= 10 * 60


def test_ru_uk_zh_session_budget_respected_with_grammar(client, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    _set_active(client, "ru", daily_minutes=1)
    session = client.post("/api/sessions/daily").get_json()
    from backend.sessions import EST_SECONDS

    kinds = [item["kind"] for item in session["items"]]
    assert sum(EST_SECONDS[k] for k in kinds) <= 60
    assert kinds[0] == "dialogue"
    assert "write" not in kinds


def test_ru_session_falls_back_to_script_without_grammar_point(make_app, tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    _edit(dest, "ru/pack.json", lambda data: data.__setitem__("grammar_points", []))
    application = make_app(seed=True, content_dir=dest)
    client = application.test_client()
    _set_active(client, "ru", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    kinds = [item["kind"] for item in session["items"]]
    assert kinds[:4] == ["dialogue", "script", "quiz", "speak"], kinds
    assert "grammar" not in kinds
    assert "write" not in kinds
    script = next(item for item in session["items"] if item["kind"] == "script")
    assert script["payload"]["script_module_id"] == "ru.script.cyrillic"


def test_pack_phrase_dialogue_fallback_includes_literal(make_app, tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    _edit(dest, "ru/pack.json", lambda data: data.__setitem__("dialogues", []))
    application = make_app(seed=True, content_dir=dest)
    client = application.test_client()
    _set_active(client, "ru", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    dialogue = next(item for item in session["items"] if item["kind"] == "dialogue")
    assert dialogue["payload"]["mode"] == "phrase"
    assert dialogue["payload"]["item_id"] == "ru.item.privet"
    assert dialogue["payload"]["target"] == "Привет"
    assert dialogue["payload"]["literal"] == "Привет (hi)"
    kinds = [item["kind"] for item in session["items"]]
    assert kinds[:4] == ["dialogue", "grammar", "quiz", "speak"]


def test_ru_session_with_srs_card_keeps_grammar_and_literal(client, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    assert client.post("/api/phrasebook/ru.item.privet/save").status_code == 200
    _set_active(client, "ru", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    first = session["items"][0]
    assert first["kind"] == "srs"
    assert first["payload"]["literal"] == "Привет (hi)"
    kinds = [item["kind"] for item in session["items"]]
    assert kinds[1:5] == ["dialogue", "grammar", "quiz", "speak"]
    assert "write" not in kinds
