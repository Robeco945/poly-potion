"""Per-lesson production drill ("Build from scratch") backend tests."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import create_app
from backend import db as dbmod
from backend import schema
from backend.grading import normalize_text
from drills_testlib import drills_content_copy
from helpers import event_count, read_json, write_json

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-18T10:00:00+00:00"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"
CONTENT_ROOT = Path(__file__).resolve().parent.parent / "content"
PRODUCTION_TYPES = ("produce_word", "produce_sentence")

UK_L0_LESSON = {
    "id": "uk.l0",
    "unit_id": "uk.u1",
    "title": "Українська абетка",
    "subtitle": "Read the Ukrainian alphabet aloud",
    "type": "script",
    "cefr": "A0",
    "estimated_minutes": 10,
    "sort_order": 2,
}

UK_L0_ITEMS = [
    {"id": "uk.item.script.mama", "kind": "word", "target": "мама", "translation": "mum", "literal": "мама (mum)", "romanization": "mama", "audio_text": "мама", "tags": ["script"], "notes": "м = m, а = a.", "lesson_id": "uk.l0", "sort_order": 1},
    {"id": "uk.item.script.tato", "kind": "word", "target": "тато", "translation": "dad", "literal": "тато (dad)", "romanization": "tato", "audio_text": "тато", "tags": ["script"], "notes": "т = t, о = o.", "lesson_id": "uk.l0", "sort_order": 2},
    {"id": "uk.item.script.dim", "kind": "word", "target": "дім", "translation": "house", "literal": "дім (house)", "romanization": "dim", "audio_text": "дім", "tags": ["script"], "notes": "і = i, м = m.", "lesson_id": "uk.l0", "sort_order": 3},
    {"id": "uk.item.script.kit", "kind": "word", "target": "кіт", "translation": "cat", "literal": "кіт (cat)", "romanization": "kit", "audio_text": "кіт", "tags": ["script"], "notes": "к = k, т = t.", "lesson_id": "uk.l0", "sort_order": 4},
]

ZH_L0_LESSON = {
    "id": "zh.l0",
    "unit_id": "zh.u1",
    "title": "拼音与声调",
    "subtitle": "Read pinyin aloud: initials, finals, tones and tone sandhi",
    "type": "script",
    "cefr": "A0",
    "estimated_minutes": 10,
    "sort_order": 2,
}

ZH_L0_ITEMS = [
    {"id": "zh.item.script.ma1", "kind": "word", "target": "妈", "translation": "mum (mā, first tone)", "literal": "妈 (mum)", "romanization": "mā", "audio_text": "妈", "tags": ["script"], "notes": "First tone: high and flat.", "lesson_id": "zh.l0", "sort_order": 1},
    {"id": "zh.item.script.ma3", "kind": "word", "target": "马", "translation": "horse (mǎ, third tone)", "literal": "马 (horse)", "romanization": "mǎ", "audio_text": "马", "tags": ["script"], "notes": "Third tone: dips low then rises.", "lesson_id": "zh.l0", "sort_order": 2},
    {"id": "zh.item.script.mama", "kind": "word", "target": "妈妈", "translation": "mum", "literal": "妈妈 (mum)", "romanization": "māma", "audio_text": "妈妈", "tags": ["script", "family"], "notes": "Second syllable is neutral tone.", "lesson_id": "zh.l0", "sort_order": 3},
]

ZH_LVYOU_ITEM = {
    "id": "zh.item.lvyou",
    "kind": "word",
    "target": "旅游",
    "translation": "travel",
    "literal": "旅 (travel) 游 (tour)",
    "romanization": "lǚyóu",
    "audio_text": "旅游",
    "tags": ["noun"],
    "pack_id": "zh.pack.greetings",
    "lesson_id": "zh.l1",
    "sort_order": 10,
}

ZH_EXTRA_ITEMS_FOR_PRODUCTION = [ZH_LVYOU_ITEM]

RU_YOLKA_ITEM = {
    "id": "ru.item.yolka",
    "kind": "word",
    "target": "Ёлка",
    "translation": "Christmas tree",
    "literal": "Ёлка (fir tree)",
    "romanization": "yolka",
    "audio_text": "Ёлка",
    "tags": ["noun"],
    "notes": "ё always stressed; often printed as е.",
    "pack_id": "ru.pack.greetings",
    "lesson_id": "ru.l1",
    "sort_order": 99,
}


def production_content_copy(tmp_path):
    dest = drills_content_copy(tmp_path)

    ru_path = dest / "ru" / "pack.json"
    ru = read_json(ru_path)
    ru["items"].append(RU_YOLKA_ITEM)
    write_json(ru_path, ru)

    uk_path = dest / "uk" / "pack.json"
    uk = read_json(uk_path)
    uk["lessons"].append(UK_L0_LESSON)
    uk["items"].extend(UK_L0_ITEMS)
    write_json(uk_path, uk)

    zh_path = dest / "zh" / "pack.json"
    zh = read_json(zh_path)
    zh["items"].extend(ZH_EXTRA_ITEMS_FOR_PRODUCTION)
    zh["lessons"].append(ZH_L0_LESSON)
    zh["items"].extend(ZH_L0_ITEMS)
    write_json(zh_path, zh)
    return dest


@pytest.fixture
def prod_app(tmp_path, set_now):
    set_now(NOW)
    dest = production_content_copy(tmp_path)
    application = create_app(
        db_path=tmp_path / "production.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    return application


@pytest.fixture
def prod_client(prod_app):
    return prod_app.test_client()


@pytest.fixture
def prod_db(prod_app):
    conn = dbmod.connect(prod_app.config["DB_PATH"])
    yield conn
    conn.close()


def _get(client, lesson_id: str, seed=None):
    url = f"/api/lessons/{lesson_id}/production"
    if seed is not None:
        url += f"?seed={seed}"
    return client.get(url)


def _check(client, lesson_id: str, qtype: str, ref_id: str, answer, **extra) -> dict:
    body = {"type": qtype, "ref_id": ref_id, "answer": answer, **extra}
    resp = client.post(f"/api/lessons/{lesson_id}/production/check", json=body)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


def _complete(client, lesson_id: str, body: dict):
    return client.post(f"/api/lessons/{lesson_id}/production/complete", json=body)


def _assert_run_distinct(client, lesson_id: str, seed: int) -> dict:
    payload = _get(client, lesson_id, seed=seed).get_json()
    assert payload["total"] == len(payload["questions"]), (lesson_id, seed)
    prompts: set[str] = set()
    targets: set[str] = set()
    for q in payload["questions"]:
        prompt_key = normalize_text(q["prompt"]["translation"])
        assert prompt_key not in prompts, (lesson_id, seed, "duplicate prompt", q)
        prompts.add(prompt_key)
        # Empty answer is graded wrong but still reveals the expected/target.
        res = _check(client, lesson_id, q["type"], q["ref_id"], "")
        target_key = normalize_text(res["target"])
        assert target_key not in targets, (lesson_id, seed, "duplicate target", q)
        targets.add(target_key)
    return payload


# --- GET /api/lessons/<id>/production ---------------------------------------


def test_production_payload_shape_no_leak_and_seed_behaviour(prod_client, prod_db):
    resp = _get(prod_client, "ru.l1")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["lesson_id"] == "ru.l1"
    assert data["language"] == "ru"
    assert isinstance(data["seed"], int)
    assert data["total"] == 10
    questions = data["questions"]
    assert len(questions) == 10

    # Mix: up to 5 sentence questions + the rest produce_word.
    types = Counter(q["type"] for q in questions)
    assert types == {"produce_sentence": 5, "produce_word": 5}

    lesson = prod_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    item_ids = {i["id"] for i in lesson["items"]}
    item_targets = {i["target"] for i in lesson["items"]}
    grammar_ids = {g["id"] for g in lesson["grammar_points"]}
    grammar_targets = {
        ex["target"] for g in lesson["grammar_points"] for ex in g["examples"]
    }
    line_ids = {
        f"{d['id']}:{i + 1}"
        for d in lesson["dialogues"]
        for i in range(len(d["lines"]))
    }
    line_targets = {line["target"] for d in lesson["dialogues"] for line in d["lines"]}

    for q in questions:
        assert set(q.keys()) == {"id", "type", "ref_id", "prompt"}
        assert q["type"] in PRODUCTION_TYPES
        assert set(q["prompt"].keys()) == {"translation"}
        assert isinstance(q["prompt"]["translation"], str) and q["prompt"]["translation"]
        if q["type"] == "produce_word":
            assert q["ref_id"] in item_ids
            assert q["id"] == f"produce_word:{q['ref_id']}"
        else:
            ref = q["ref_id"]
            if ref.startswith("dialogue:"):
                line_id = ref[len("dialogue:"):]
                assert line_id in line_ids
                assert q["id"] == f"produce_sentence:dialogue:{line_id}"
            else:
                point_id, _, index_raw = ref.rpartition(":")
                assert point_id in grammar_ids
                assert index_raw.isdigit()
                assert q["id"] == f"produce_sentence:grammar:{point_id}:{index_raw}"

    # No leakage of answers or feedback fields in the generated payload.
    raw = resp.get_data(as_text=True)
    for banned in (
        '"target"',
        '"romanization"',
        '"audio_text"',
        '"literal"',
        '"explanation"',
        '"notes"',
        '"expected"',
        '"correct"',
        '"answer"',
    ):
        assert banned not in raw
    for target in item_targets | grammar_targets | line_targets:
        assert target not in raw

    # Fresh seed each call; different seeds change selection/order.
    second = _get(prod_client, "ru.l1").get_json()
    assert second["total"] == 10
    assert second["seed"] != data["seed"]
    assert second["questions"] != questions

    # Same seed reproduces the exact payload; another seed differs.
    a = _get(prod_client, "ru.l1", seed=7).get_json()
    again = _get(prod_client, "ru.l1", seed=7).get_json()
    assert again == a
    assert a["seed"] == 7
    b = _get(prod_client, "ru.l1", seed=8).get_json()
    assert b["seed"] == 8
    assert a["questions"] != b["questions"]

    for bad in ("abc", ""):
        resp = _get(prod_client, "ru.l1", seed=bad)
        assert resp.status_code == 400
        assert resp.get_json()["error"] == "invalid_seed"


def test_production_composition_small_pools_and_all_languages(prod_client, tmp_path):
    # ru.l0 is a script lesson: words only, all items (7 < 10).
    assert prod_client.post("/api/lessons/ru.l1/progress", json={"action": "complete"}).status_code == 200
    ru_l0 = _get(prod_client, "ru.l0", seed=4).get_json()
    assert ru_l0["total"] == 7
    assert all(q["type"] == "produce_word" for q in ru_l0["questions"])
    assert _get(prod_client, "ru.l0", seed=4).get_json() == ru_l0

    # it.l1: one word + 2 grammar examples + 2 dialogue lines = 5 questions.
    it_l1 = _get(prod_client, "it.l1", seed=5).get_json()
    assert it_l1["total"] == 5
    assert Counter(q["type"] for q in it_l1["questions"]) == {
        "produce_word": 1,
        "produce_sentence": 4,
    }
    assert {q["ref_id"] for q in it_l1["questions"]} == {
        "it.item.ciao",
        "it.gram.l1:0",
        "it.gram.l1:1",
        "dialogue:it.dlg.l1:1",
        "dialogue:it.dlg.l1:2",
    }

    # Every lesson in all 5 languages is producible; script lessons are
    # words-only. Uses the real content tree so no lesson is skipped.
    real_app = create_app(
        db_path=tmp_path / "production_real_content.sqlite3",
        content_dir=CONTENT_ROOT,
        seed=True,
    )
    real_app.config["TESTING"] = True
    real_client = real_app.test_client()
    checked_langs = set()
    for lang in ("it", "fi", "ru", "uk", "zh"):
        outline = real_client.get(f"/api/lessons?lang={lang}").get_json()
        ordered = [
            lesson
            for unit in outline["units"]
            for lesson in unit["lessons"]
        ]
        assert ordered, lang
        checked_langs.add(lang)
        for lesson in ordered:
            payload = _get(real_client, lesson["id"]).get_json()
            assert payload["total"] >= 1, lesson["id"]
            assert len(payload["questions"]) == payload["total"], lesson["id"]
            assert payload["total"] <= 10, lesson["id"]
            qtypes = Counter(q["type"] for q in payload["questions"])
            assert set(qtypes) <= set(PRODUCTION_TYPES)
            if lesson["type"] == "script":
                assert qtypes["produce_sentence"] == 0, lesson["id"]
                assert qtypes["produce_word"] == payload["total"], lesson["id"]
            resp = real_client.post(
                f"/api/lessons/{lesson['id']}/progress", json={"action": "complete"}
            )
            assert resp.status_code == 200, lesson["id"]
    assert checked_langs == {"it", "fi", "ru", "uk", "zh"}

    # uk.l0 (words only, 4 items) and zh.l0 (words only, 3 items) serve all.
    assert prod_client.post("/api/lessons/uk.l1/progress", json={"action": "complete"}).status_code == 200
    uk_l0 = _get(prod_client, "uk.l0", seed=1).get_json()
    assert uk_l0["total"] == 4
    assert all(q["type"] == "produce_word" for q in uk_l0["questions"])
    assert prod_client.post("/api/lessons/zh.l1/progress", json={"action": "complete"}).status_code == 200
    zh_l0 = _get(prod_client, "zh.l0", seed=1).get_json()
    assert zh_l0["total"] == 3
    assert all(q["type"] == "produce_word" for q in zh_l0["questions"])


def test_production_payload_locked_403_unknown_404_empty_409(prod_client):
    # Locked lessons: 403 on all three endpoints.
    for method, url, body in (
        ("get", "/api/lessons/ru.l0/production", None),
        (
            "post",
            "/api/lessons/ru.l0/production/check",
            {"type": "produce_word", "ref_id": "ru.item.script.mama", "answer": "мама"},
        ),
        ("post", "/api/lessons/ru.l0/production/complete", {"correct": 1, "total": 1}),
        ("get", "/api/lessons/it.l2/production", None),
    ):
        resp = getattr(prod_client, method)(url, json=body) if body is not None else getattr(prod_client, method)(url)
        assert resp.status_code == 403, url
        assert resp.get_json()["error"] == "lesson_locked"

    # Unknown lesson: 404 on all three endpoints.
    for method, url, body in (
        ("get", "/api/lessons/nope/production", None),
        (
            "post",
            "/api/lessons/nope/production/check",
            {"type": "produce_word", "ref_id": "x", "answer": "x"},
        ),
        ("post", "/api/lessons/nope/production/complete", {"correct": 1, "total": 1}),
    ):
        resp = getattr(prod_client, method)(url, json=body) if body is not None else getattr(prod_client, method)(url)
        assert resp.status_code == 404, url
        assert resp.get_json()["error"] == "lesson_not_found"

    # fi.l2 is sentences-only (dialogue lines) and still fills to its 2.
    assert prod_client.post("/api/lessons/fi.l1/progress", json={"action": "complete"}).status_code == 200
    fi_l2 = _get(prod_client, "fi.l2", seed=2).get_json()
    assert fi_l2["total"] == 2
    assert all(q["type"] == "produce_sentence" for q in fi_l2["questions"])

    # it.l3 is unlocked but has zero producible content: 409 production_pool_empty.
    assert prod_client.post("/api/lessons/it.l1/progress", json={"action": "complete"}).status_code == 200
    assert prod_client.post("/api/lessons/it.l2/progress", json={"action": "complete"}).status_code == 200
    resp = _get(prod_client, "it.l3")
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "production_pool_empty"


# --- POST /api/lessons/<id>/production/check ---------------------------------


def test_production_check_word_grading_feedback_and_tolerance(prod_client):
    # Script tolerance + feedback fields.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.zdravstvuyte", "здравствуйте")
    assert res["correct"] is True
    assert res["expected"] == "Здравствуйте"
    assert res["target"] == "Здравствуйте"
    assert res["translation"] == "Hello (formal / to strangers)"
    assert res["literal"] == "Здравствуйте (hello)"
    assert res["romanization"] == "zdravstvuyte"
    assert res["audio_text"] == "Здравствуйте"
    assert res["explanation"] == "Formal or plural; safe with anyone."
    assert res["near_miss"] is False
    assert res["accent_hint"] is False
    assert res["source"] == "item"
    assert "pinyin" not in res

    # Case / punctuation / whitespace tolerance.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", "  ПРИВЕТ!! ")
    assert res["correct"] is True
    assert res["accent_hint"] is False
    assert res["expected"] == "Привет"

    # ё vs е is tolerated with an accent hint.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.yolka", "елка")
    assert res["correct"] is True
    assert res["accent_hint"] is True
    assert res["expected"] == "Ёлка"
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.yolka", "ёлка")
    assert res["correct"] is True
    assert res["accent_hint"] is False
    assert res["explanation"] == "ё always stressed; often printed as е."

    # Russian accepts Latin transliteration of the stored romanization.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", "privet")
    assert res["correct"] is True
    assert res["translit"] is True
    assert res["expected"] == "Привет"
    assert "pinyin" not in res

    # Near miss is flagged but stays incorrect.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", "Приветт")
    assert res["correct"] is False
    assert res["near_miss"] is True
    assert res["expected"] == "Привет"

    # Wrong answer still reveals the expected answer and feedback.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", "Пока")
    assert res["correct"] is False
    assert res["near_miss"] is False
    assert res["expected"] == "Привет"
    assert res["target"] == "Привет"
    assert res["translation"] == "Hi"
    assert res["romanization"] == "privet"
    assert res["audio_text"] == "Привет"

    # Empty answer is a valid string, graded wrong.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", "")
    assert res["correct"] is False
    assert res["expected"] == "Привет"
    assert res["near_miss"] is False


def test_production_check_sentence_grading_feedback_grammar_and_dialogue(prod_client):
    # Grammar example: tolerance + grammar feedback + target audio fallback.
    res = _check(
        prod_client, "ru.l1", "produce_sentence", "ru.gram.l1b:1", "  меня   зовут роберто "
    )
    assert res["correct"] is True
    assert res["expected"] == "Меня зовут Роберто."
    assert res["target"] == "Меня зовут Роберто."
    assert res["translation"] == "My name is Roberto."
    assert res["literal"] == "Меня (me-ACC) зовут (call) Роберто (Roberto)"
    assert res["romanization"] == "menya zovut Roberto"
    assert res["audio_text"] == "Меня зовут Роберто."
    assert res["explanation"].startswith("Как вас зовут? (formal)")
    assert res["grammar_id"] == "ru.gram.l1b"
    assert res["title"] == "Introducing yourself"
    assert res["source"] == "grammar"
    assert res["near_miss"] is False
    assert res["accent_hint"] is False

    res = _check(prod_client, "ru.l1", "produce_sentence", "ru.gram.l1b:1", "Меня зовут Анна.")
    assert res["correct"] is False
    assert res["expected"] == "Меня зовут Роберто."
    assert res["grammar_id"] == "ru.gram.l1b"
    assert res["title"] == "Introducing yourself"
    assert res["explanation"].startswith("Как вас зовут? (formal)")

    # Dialogue line: source/dialogue feedback.
    res = _check(
        prod_client, "ru.l1", "produce_sentence", "dialogue:ru.dlg.l1:2", "привет как дела"
    )
    assert res["correct"] is True
    assert res["expected"] == "Привет! Как дела?"
    assert res["target"] == "Привет! Как дела?"
    assert res["translation"] == "Hi! How are you?"
    assert res["literal"] == "Привет (hi) Как (how) дела (things)"
    assert res["romanization"] == "privet kak dela"
    assert res["audio_text"] == "Привет! Как дела?"
    assert res["explanation"] == "Привет (hi) Как (how) дела (things)"
    assert res["source"] == "dialogue"
    assert res["near_miss"] is False
    assert res["accent_hint"] is False

    res = _check(prod_client, "ru.l1", "produce_sentence", "dialogue:ru.dlg.l1:1", "Пока")
    assert res["correct"] is False
    assert res["expected"] == "Привет!"
    assert res["source"] == "dialogue"

    # Italian accent tolerance on a grammar example (caffè / caffe).
    assert prod_client.post("/api/lessons/it.l1/progress", json={"action": "complete"}).status_code == 200
    res = _check(
        prod_client, "it.l2", "produce_sentence", "it.gram.l2:0", "  un   CAFFE, per favore!! "
    )
    assert res["correct"] is True
    assert res["accent_hint"] is True
    assert res["expected"] == "Un caffè, per favore."
    assert res["grammar_id"] == "it.gram.l2"
    assert res["title"] == "Chiedere al bar"
    assert res["explanation"] == "Add 'per favore' to make any request polite."
    assert res["audio_text"] == "Un caffè, per favore."

    res = _check(prod_client, "it.l2", "produce_sentence", "it.gram.l2:0", "Un caffè, per favore.")
    assert res["correct"] is True
    assert res["accent_hint"] is False


def test_production_check_ru_uk_accept_latin_transliteration(prod_client):
    # Russian word: stored romanization + common variants, case/punctuation/spaces ignored.
    for answer in ("privet", "  PRIVET!! "):
        res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", answer)
        assert res["correct"] is True
        assert res["translit"] is True
        assert res["expected"] == "Привет"
        assert res["target"] == "Привет"
        assert res["romanization"] == "privet"
        assert res["near_miss"] is False
        assert res["accent_hint"] is False
        assert "pinyin" not in res

    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.dobryy-den", "dobry den")
    assert res["correct"] is True
    assert res["translit"] is True
    assert res["expected"] == "Добрый день"

    # Russian grammar sentence example.
    res = _check(prod_client, "ru.l1", "produce_sentence", "ru.gram.l1b:1", "menya zovut Roberto")
    assert res["correct"] is True
    assert res["translit"] is True
    assert res["expected"] == "Меня зовут Роберто."
    assert res["source"] == "grammar"

    # Russian dialogue line.
    res = _check(prod_client, "ru.l1", "produce_sentence", "dialogue:ru.dlg.l1:2", "privet kak dela")
    assert res["correct"] is True
    assert res["translit"] is True
    assert res["expected"] == "Привет! Как дела?"
    assert res["source"] == "dialogue"

    # Cyrillic stays correct without the translit flag.
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", "Привет")
    assert res["correct"] is True
    assert "translit" not in res

    # Clearly different Latin answers still fail (no translit flag).
    for qtype, ref_id, answer in (
        ("produce_word", "ru.item.privet", "pryvit"),
        ("produce_word", "ru.item.privet", "poka"),
        ("produce_sentence", "ru.gram.l1b:1", "menya zovut Anna"),
        ("produce_sentence", "dialogue:ru.dlg.l1:2", "privet"),
    ):
        res = _check(prod_client, "ru.l1", qtype, ref_id, answer)
        assert res["correct"] is False, (ref_id, answer)
        assert "translit" not in res, (ref_id, answer)

    # Ukrainian word and sentence accept the stored romanization and variants.
    res = _check(prod_client, "uk.l1", "produce_word", "uk.item.dyakuyu", "diakuiu")
    assert res["correct"] is True
    assert res["translit"] is True
    assert res["expected"] == "Дякую"
    assert res["romanization"] == "dyakuyu"

    res = _check(prod_client, "uk.l1", "produce_sentence", "uk.gram.l1:0", "pryvit")
    assert res["correct"] is True
    assert res["translit"] is True
    assert res["expected"] == "Привіт!"

    res = _check(prod_client, "uk.l1", "produce_word", "uk.item.pryvit", "privet")
    assert res["correct"] is False
    assert "translit" not in res

    # zh pinyin and IT/FI are unchanged (pinyin flag, no translit).
    res = _check(prod_client, "zh.l1", "produce_word", "zh.item.nihao", "ni hao")
    assert res["correct"] is True
    assert res.get("pinyin") is True
    assert "translit" not in res
    res = _check(prod_client, "zh.l1", "produce_word", "zh.item.nihao", "你好")
    assert res["correct"] is True
    assert "pinyin" not in res
    assert "translit" not in res

    res = _check(prod_client, "it.l1", "produce_word", "it.item.ciao", "Ciao")
    assert res["correct"] is True
    assert "translit" not in res
    res = _check(prod_client, "it.l1", "produce_word", "it.item.ciao", "chao")
    assert res["correct"] is False
    assert "translit" not in res
    res = _check(prod_client, "fi.l1", "produce_word", "fi.item.moi", "moi")
    assert res["correct"] is True
    assert "translit" not in res


def test_production_check_ref_scoping_and_unknown_refs(prod_client):
    missing = [
        ("produce_word", "it.item.ciao"),
        ("produce_word", "ru.item.script.mama"),
        ("produce_word", "ru.gram.l1:0"),
        ("produce_word", "dialogue:ru.dlg.l1:1"),
        ("produce_word", "nope"),
        ("produce_sentence", "ru.item.privet"),
        ("produce_sentence", "it.gram.l1:0"),
        ("produce_sentence", "ru.gram.l1:99"),
        ("produce_sentence", "ru.gram.l1:x"),
        ("produce_sentence", "ru.gram.l1:-1"),
        ("produce_sentence", "ru.gram.l1"),
        ("produce_sentence", "not-a-ref"),
        ("produce_sentence", "dialogue:it.dlg.l1:1"),
        ("produce_sentence", "dialogue:ru.dlg.l1:99"),
        ("produce_sentence", "dialogue:"),
        ("produce_sentence", "dialogue:ru.item.privet"),
    ]
    for qtype, ref_id in missing:
        resp = prod_client.post(
            f"/api/lessons/ru.l1/production/check",
            json={"type": qtype, "ref_id": ref_id, "answer": "x"},
        )
        assert resp.status_code == 404, (qtype, ref_id)
        assert resp.get_json()["error"] == "production_ref_not_found", (qtype, ref_id)


def test_production_check_zh_accepts_hanzi_or_pinyin(prod_client):
    for answer, pinyin in (
        ("你好", False),
        ("ni hao", True),
        ("NI HAO", True),
        ("Nihao", True),
        ("nǐ hǎo", True),
        ("nǐhǎo", True),
        ("  nǐ   hǎo  ", True),
        ("ni hao!", True),
    ):
        res = _check(prod_client, "zh.l1", "produce_word", "zh.item.nihao", answer)
        assert res["correct"] is True, answer
        assert res.get("pinyin", False) is pinyin, answer
        assert res["expected"] == "你好"
        assert res["target"] == "你好"
        assert res["romanization"] == "nǐ hǎo"
        assert res["literal"] == "你 (you) 好 (good)"
        assert res["audio_text"] == "你好"
        assert res["explanation"] == "你 (you) 好 (good)"
        assert res["near_miss"] is False
        assert res["accent_hint"] is False
        assert res["source"] == "item"

    res = _check(prod_client, "zh.l1", "produce_word", "zh.item.xiexie", "xie xie")
    assert res["correct"] is True
    assert res.get("pinyin") is True
    res = _check(prod_client, "zh.l1", "produce_word", "zh.item.xiexie", "xiè xiè")
    assert res["correct"] is True
    assert res.get("pinyin") is True

    # ü may be typed as u or v (tone marks/spaces optional).
    for answer in ("旅游", "lvyou", "luyou", "lǚyóu", "lv you", "LVYOU"):
        res = _check(prod_client, "zh.l1", "produce_word", "zh.item.lvyou", answer)
        assert res["correct"] is True, answer
        assert res.get("pinyin", False) is (answer != "旅游"), answer
        assert res["expected"] == "旅游"
        assert res["romanization"] == "lǚyóu"

    # Wrong pinyin or wrong Hanzi is rejected; expected stays the Hanzi target.
    for answer in ("ni hao ma", "xie xie", "totally wrong", "谢谢"):
        res = _check(prod_client, "zh.l1", "produce_word", "zh.item.nihao", answer)
        assert res["correct"] is False, answer
        assert not res.get("pinyin"), answer
        assert res["expected"] == "你好"

    # Pinyin works for sentence questions too (grammar + dialogue).
    res = _check(prod_client, "zh.l1", "produce_sentence", "zh.gram.l1:1", "ni hao ma")
    assert res["correct"] is True
    assert res.get("pinyin") is True
    assert res["expected"] == "你好吗？"
    assert res["grammar_id"] == "zh.gram.l1"
    assert res["title"] == "你好 and the question particle 吗"
    assert res["romanization"] == "nǐ hǎo ma"

    res = _check(prod_client, "zh.l1", "produce_sentence", "dialogue:zh.dlg.l1:2", "nihaoma")
    assert res["correct"] is True
    assert res.get("pinyin") is True
    assert res["expected"] == "你好吗？"
    assert res["source"] == "dialogue"

    res = _check(prod_client, "zh.l1", "produce_sentence", "zh.gram.l1:1", "ni hao")
    assert res["correct"] is False
    assert not res.get("pinyin")
    assert res["expected"] == "你好吗？"

    # Non-zh languages never accept pinyin (and wrong ru Latin gets no translit).
    res = _check(prod_client, "ru.l1", "produce_word", "ru.item.privet", "poka")
    assert res["correct"] is False
    assert "pinyin" not in res
    assert "translit" not in res


def test_production_check_validation(prod_client):
    resp = prod_client.post(
        "/api/lessons/ru.l1/production/check", data="not json", content_type="application/json"
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_body"

    resp = prod_client.post("/api/lessons/ru.l1/production/check", json=[])
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_body"

    bad = [
        ({}, "invalid_type"),
        ({"type": "typed_recall"}, "invalid_type"),
        ({"type": "produce_word"}, "invalid_ref"),
        ({"type": "produce_word", "ref_id": ""}, "invalid_ref"),
        ({"type": "produce_word", "ref_id": 5}, "invalid_ref"),
        ({"type": "produce_word", "ref_id": "ru.item.privet"}, "invalid_answer"),
        ({"type": "produce_word", "ref_id": "ru.item.privet", "answer": 5}, "invalid_answer"),
        ({"type": "produce_word", "ref_id": "ru.item.privet", "answer": None}, "invalid_answer"),
        (
            {"type": "produce_word", "ref_id": "ru.item.privet", "answer": "x", "seed": "abc"},
            "invalid_seed",
        ),
    ]
    for body, code in bad:
        resp = prod_client.post("/api/lessons/ru.l1/production/check", json=body)
        assert resp.status_code == 400, body
        assert resp.get_json()["error"] == code, body

    resp = prod_client.post("/api/lessons/ru.l1/production/check", json={"type": "other"})
    message = resp.get_json()["message"]
    assert "produce_word" in message and "produce_sentence" in message


# --- duplicate-free runs -----------------------------------------------------


def test_production_never_repeats_a_question_across_seeds(prod_client):
    # Fixture ru.l1 has word/sentence duplicates ("Привет" / "Hi", "Как дела?" /
    # "How are you?", ...); dedupe must drop them before composition.
    duplicate_pairs = [
        {"ru.item.privet", "ru.gram.l1:0"},
        {"ru.item.kak-dela", "ru.gram.l1:1"},
        {"ru.item.menya-zovut", "ru.gram.l1b:1"},
    ]
    for seed in range(15):
        payload = _assert_run_distinct(prod_client, "ru.l1", seed)
        refs = {q["ref_id"] for q in payload["questions"]}
        for pair in duplicate_pairs:
            assert not pair <= refs, (seed, pair)
        assert payload["total"] == 10
        types = Counter(q["type"] for q in payload["questions"])
        assert types == {"produce_sentence": 5, "produce_word": 5}


def test_production_no_duplicates_content_wide(tmp_path, set_now):
    set_now(NOW)
    app = create_app(
        db_path=tmp_path / "production_dedupe.sqlite3",
        content_dir=CONTENT_ROOT,
        seed=True,
    )
    app.config["TESTING"] = True
    client = app.test_client()

    lessons = []
    for lang in ("it", "fi", "ru", "uk", "zh"):
        outline = client.get(f"/api/lessons?lang={lang}").get_json()
        for unit in outline["units"]:
            for lesson in unit["lessons"]:
                resp = client.post(
                    f"/api/lessons/{lesson['id']}/progress", json={"action": "complete"}
                )
                assert resp.status_code == 200, lesson["id"]
                lessons.append(lesson)
    by_id = {lesson["id"]: lesson for lesson in lessons}
    assert len(lessons) == 52

    # Lessons the reviewer measured with duplicate questions: many seeds each.
    for lesson_id in ("ru.l1", "ru.l2", "zh.l1", "zh.l2", "it.l13"):
        for seed in range(20):
            payload = _assert_run_distinct(client, lesson_id, seed)
            assert payload["total"] == 10, (lesson_id, seed)
            types = Counter(q["type"] for q in payload["questions"])
            assert types == {"produce_sentence": 5, "produce_word": 5}, (lesson_id, seed)

    # Content-wide sweep: every lesson × several seeds.
    for lesson in lessons:
        lesson_id = lesson["id"]
        for seed in (101, 102, 103):
            payload = _assert_run_distinct(client, lesson_id, seed)
            qtypes = Counter(q["type"] for q in payload["questions"])
            if lesson["type"] == "script":
                assert payload["total"] == len(payload["questions"]) >= 1
                assert qtypes["produce_sentence"] == 0
            else:
                assert payload["total"] == 10, (lesson_id, seed)
                assert qtypes == {"produce_sentence": 5, "produce_word": 5}, (lesson_id, seed)

    # Script lessons keep every distinct item.
    assert _get(client, "ru.l0", seed=1).get_json()["total"] == 7
    assert _get(client, "uk.l0", seed=1).get_json()["total"] == 8
    assert _get(client, "zh.l0", seed=1).get_json()["total"] == 8
    assert by_id["ru.l1"]["type"] == "speaking_pack"


# --- POST /api/lessons/<id>/production/complete ------------------------------


def test_production_complete_credits_every_run_and_upserts_stats(prod_client, prod_db):
    resp = _complete(prod_client, "ru.l1", {"correct": 8, "total": 10, "seconds": 120})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["xp_gained"] == 24
    assert data["minutes_credited"] == 2.0
    assert data["correct"] == 8
    assert data["total"] == 10
    assert data["streak"] == {"current": 1, "best": 1}
    assert data["daily_goal"] == {"minutes_today": 2.0, "goal": 15, "met": False}
    assert data["best"] == 8
    assert data["attempts"] == 1
    assert data["is_new_best"] is True

    assert event_count(prod_db, "lesson_production_completed") == 1
    event = prod_db.execute(
        "SELECT * FROM events WHERE type = 'lesson_production_completed'"
    ).fetchone()
    assert event["date"] == "2026-12-18"
    assert event["created_at"] == NOW_ISO
    assert event["language"] == "ru"
    assert event["ref_type"] == "lesson_production"
    assert event["ref_id"] == "ru.l1"
    assert event["minutes"] == 2.0
    assert event["xp"] == 24
    assert json.loads(event["payload"]) == {
        "total": 10,
        "correct": 8,
        "seconds": 120,
        "minutes_credited": 2.0,
        "xp_gained": 24,
    }

    home = prod_client.get("/api/home").get_json()
    assert home["minutes_today"] == 2.0
    assert home["streak"] == {"current": 1, "best": 1}

    # A second immediate completion credits again; best stays, last score updates.
    second = _complete(prod_client, "ru.l1", {"correct": 5, "total": 10}).get_json()
    assert second["xp_gained"] == 15
    assert second["minutes_credited"] == 2.0
    assert second["best"] == 8
    assert second["attempts"] == 2
    assert second["is_new_best"] is False
    assert second["daily_goal"]["minutes_today"] == 4.0
    assert event_count(prod_db, "lesson_production_completed") == 2

    lesson = prod_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["production"] == {
        "attempts": 2,
        "best": 8,
        "last_score": 5,
        "last_at": NOW_ISO,
        "best_pct": 80,
        "last_total": 10,
    }
    assert lesson["drill"] is None

    # A better run updates the best and flags it.
    third = _complete(
        prod_client, "ru.l1", {"correct": 10, "total": 10, "seconds": 300}
    ).get_json()
    assert third["xp_gained"] == 30
    assert third["minutes_credited"] == 5.0
    assert third["best"] == 10
    assert third["attempts"] == 3
    assert third["is_new_best"] is True
    assert third["daily_goal"]["minutes_today"] == 9.0

    lesson = prod_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["production"] == {
        "attempts": 3,
        "best": 10,
        "last_score": 10,
        "last_at": NOW_ISO,
        "best_pct": 100,
        "last_total": 10,
    }

    # Production stats are independent from drill stats.
    resp = prod_client.post(
        "/api/lessons/ru.l1/drill/complete", json={"correct": 4, "total": 10, "seconds": 60}
    )
    assert resp.status_code == 200
    lesson = prod_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["production"]["attempts"] == 3
    assert lesson["drill"]["attempts"] == 1

    export = prod_client.get("/api/export").get_json()
    assert export["progress"]["lesson_production_stats"] == [
        {
            "lesson_id": "ru.l1",
            "attempts": 3,
            "best": 10,
            "last_score": 10,
            "last_at": NOW_ISO,
            "best_pct": 100,
            "last_total": 10,
        }
    ]
    assert export["progress"]["lesson_drill_stats"] == [
        {
            "lesson_id": "ru.l1",
            "attempts": 1,
            "best": 4,
            "last_score": 4,
            "last_at": NOW_ISO,
            "best_pct": 40,
            "last_total": 10,
        }
    ]
    events = [e for e in export["progress"]["events"] if e["type"] == "lesson_production_completed"]
    assert len(events) == 3
    assert all(e["ref_type"] == "lesson_production" and e["ref_id"] == "ru.l1" for e in events)
    assert events[0]["payload"]["xp_gained"] == 24
    assert events[1]["payload"]["seconds"] is None


def test_production_complete_minutes_formula_and_validation(prod_client, prod_db):
    for body, xp, minutes in (
        ({"correct": 0, "total": 10}, 0, 2.0),
        ({"correct": 1, "total": 1}, 3, 1.0),
        ({"correct": 4, "total": 10, "seconds": 5}, 12, 1.0),
        ({"correct": 9, "total": 10, "seconds": 3600}, 27, 60.0),
        ({"correct": 4, "total": 10, "seconds": 120.5}, 12, 2.0),
        ({"correct": 7, "total": 50}, 21, 10.0),
    ):
        resp = _complete(prod_client, "ru.l1", body)
        assert resp.status_code == 200, body
        data = resp.get_json()
        assert data["xp_gained"] == xp, body
        assert data["minutes_credited"] == minutes, body

    stats = prod_db.execute("SELECT * FROM lesson_production_stats WHERE lesson_id = 'ru.l1'").fetchone()
    assert stats["attempts"] == 6
    assert stats["best"] == 9
    assert stats["last_score"] == 7

    bad = [
        ({"total": 0, "correct": 0}, "invalid_total"),
        ({"total": 51, "correct": 0}, "invalid_total"),
        ({"total": "10", "correct": 0}, "invalid_total"),
        ({"total": True, "correct": 0}, "invalid_total"),
        ({"total": 1.5, "correct": 0}, "invalid_total"),
        ({"total": 10, "correct": -1}, "invalid_correct"),
        ({"total": 10, "correct": 11}, "invalid_correct"),
        ({"total": 10, "correct": "1"}, "invalid_correct"),
        ({"total": 10, "correct": True}, "invalid_correct"),
        ({"total": 10, "correct": 1, "seconds": 4}, "invalid_seconds"),
        ({"total": 10, "correct": 1, "seconds": 3601}, "invalid_seconds"),
        ({"total": 10, "correct": 1, "seconds": "120"}, "invalid_seconds"),
        ({"total": 10, "correct": 1, "seconds": True}, "invalid_seconds"),
        ({"total": 10, "correct": 1, "seconds": 10**400}, "invalid_seconds"),
    ]
    for body, code in bad:
        resp = _complete(prod_client, "ru.l1", body)
        assert resp.status_code == 400, (body, resp.get_json())
        assert resp.get_json()["error"] == code, body
    assert prod_db.execute("SELECT COUNT(*) AS n FROM lesson_production_stats").fetchone()["n"] == 1
    assert event_count(prod_db, "lesson_production_completed") == 6


# --- progress, export, lesson detail, migration ------------------------------


def test_production_events_drive_streak_and_daily_minutes(prod_client, set_now):
    first = _complete(prod_client, "ru.l1", {"correct": 4, "total": 5, "seconds": 60}).get_json()
    assert first["xp_gained"] == 12
    assert first["minutes_credited"] == 1.0
    assert first["streak"] == {"current": 1, "best": 1}

    home = prod_client.get("/api/home").get_json()
    assert home["streak"] == {"current": 1, "best": 1}
    assert home["minutes_today"] == 1.0
    progress = prod_client.get("/api/progress").get_json()
    assert progress["streak"] == {"current": 1, "best": 1}
    assert progress["daily_goal"][-1] == {
        "date": "2026-12-18",
        "minutes": 1.0,
        "goal": 15,
        "met": False,
    }
    ru = next(l for l in progress["languages"] if l["code"] == "ru")
    assert ru["xp"] == 12
    assert ru["minutes"] == 1.0

    # Next day, production only: streak continues and daily minutes roll over.
    day2 = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
    set_now(day2)
    second = _complete(prod_client, "ru.l1", {"correct": 5, "total": 5, "seconds": 300}).get_json()
    assert second["xp_gained"] == 15
    assert second["minutes_credited"] == 5.0
    assert second["streak"] == {"current": 2, "best": 2}
    assert second["daily_goal"] == {"minutes_today": 5.0, "goal": 15, "met": False}

    home = prod_client.get("/api/home").get_json()
    assert home["streak"] == {"current": 2, "best": 2}
    assert home["minutes_today"] == 5.0
    progress = prod_client.get("/api/progress").get_json()
    assert progress["streak"] == {"current": 2, "best": 2}
    assert progress["daily_goal"][-1] == {
        "date": "2026-12-19",
        "minutes": 5.0,
        "goal": 15,
        "met": False,
    }
    ru = next(l for l in progress["languages"] if l["code"] == "ru")
    assert ru["xp"] == 27
    assert ru["minutes"] == 6.0

    export = prod_client.get("/api/export").get_json()
    assert export["progress"]["lesson_production_stats"] == [
        {
            "lesson_id": "ru.l1",
            "attempts": 2,
            "best": 5,
            "last_score": 5,
            "last_at": "2026-12-19T10:00:00+00:00",
            "best_pct": 100,
            "last_total": 5,
        }
    ]
    production_events = [
        e for e in export["progress"]["events"] if e["type"] == "lesson_production_completed"
    ]
    assert len(production_events) == 2
    assert [e["date"] for e in production_events] == ["2026-12-18", "2026-12-19"]
    assert [e["minutes"] for e in production_events] == [1.0, 5.0]


def test_production_lesson_detail_block_null_then_filled(prod_client):
    lesson = prod_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["production"] is None

    resp = _complete(prod_client, "ru.l1", {"correct": 6, "total": 10, "seconds": 120})
    assert resp.status_code == 200

    lesson = prod_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["production"] == {
        "attempts": 1,
        "best": 6,
        "last_score": 6,
        "last_at": NOW_ISO,
        "best_pct": 60,
        "last_total": 10,
    }

    # Fresh app export starts with an empty production stats list.
    fresh = prod_client.get("/api/export").get_json()
    assert fresh["progress"]["lesson_production_stats"] == [
        {
            "lesson_id": "ru.l1",
            "attempts": 1,
            "best": 6,
            "last_score": 6,
            "last_at": NOW_ISO,
            "best_pct": 60,
            "last_total": 10,
        }
    ]


def test_legacy_db_migration_adds_production_stats_idempotently(tmp_path, set_now):
    set_now(NOW)
    db_path = tmp_path / "legacy.sqlite3"
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        with conn:
            conn.execute("DROP TABLE lesson_production_stats")
            conn.execute(
                """
                INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
                VALUES ('lesson_drill_completed', '2026-12-17', '2026-12-17T10:00:00+00:00',
                        'ru', 'lesson_drill', 'ru.l1', 2.0, 24, '{"total": 10}')
                """
            )
        tables = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "lesson_production_stats" not in tables
    finally:
        conn.close()

    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        schema.init_db(conn)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(lesson_production_stats)").fetchall()]
        assert cols == ["lesson_id", "attempts", "best", "last_score", "last_at", "best_pct", "last_total"]
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == [1]
        old = conn.execute("SELECT * FROM events WHERE type = 'lesson_drill_completed'").fetchone()
        assert old["ref_id"] == "ru.l1" and old["minutes"] == 2.0
    finally:
        conn.close()

    # A legacy DB opened by the app gets the table on startup and works.
    application = create_app(
        db_path=db_path,
        content_dir=FIXTURE,
        seed=True,
    )
    application.config["TESTING"] = True
    client = application.test_client()
    resp = client.post(
        "/api/lessons/ru.l1/production/complete", json={"correct": 3, "total": 5, "seconds": 60}
    )
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["best"] == 3
    lesson = client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["production"]["attempts"] == 1
    export = client.get("/api/export").get_json()
    assert export["progress"]["lesson_production_stats"][0]["lesson_id"] == "ru.l1"
    assert any(e["type"] == "lesson_drill_completed" for e in export["progress"]["events"])
