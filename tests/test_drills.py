"""Per-lesson dynamic drill API tests (Russian-first: ru.l1 pack, ru.l0 script)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone

import pytest

from app import create_app
from backend import clock
from backend import db as dbmod
from drills_testlib import drills_content_copy
from helpers import event_count, read_json, write_json

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-18T10:00:00+00:00"
VOCAB_TYPES = ("meaning_mc", "word_mc", "typed_recall")


@pytest.fixture
def drills_app(tmp_path, set_now):
    set_now(NOW)
    dest = drills_content_copy(tmp_path)
    application = create_app(
        db_path=tmp_path / "drills.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    return application


@pytest.fixture
def drills_client(drills_app):
    return drills_app.test_client()


@pytest.fixture
def drills_db(drills_app):
    conn = dbmod.connect(drills_app.config["DB_PATH"])
    yield conn
    conn.close()


def _drill(client, lesson_id: str, seed=None) -> dict:
    url = f"/api/lessons/{lesson_id}/drill"
    if seed is not None:
        url += f"?seed={seed}"
    return client.get(url).get_json()


def _expected_answer(db, question: dict) -> str:
    qtype = question["type"]
    if qtype in VOCAB_TYPES:
        row = db.execute("SELECT * FROM items WHERE id = ?", (question["ref_id"],)).fetchone()
        return row["translation"] if qtype == "meaning_mc" else row["target"]
    if qtype == "grammar_mc":
        point_id, index, direction = question["ref_id"].rsplit(":", 2)
        row = db.execute("SELECT examples FROM grammar_points WHERE id = ?", (point_id,)).fetchone()
        example = json.loads(row["examples"])[int(index)]
        return example["translation"] if direction == "t2e" else example["target"]
    row = db.execute("SELECT * FROM exercises WHERE id = ?", (question["ref_id"],)).fetchone()
    return row["answer"]


def _wrong_answer(db, question: dict, expected: str) -> str:
    if question["type"] in ("meaning_mc", "word_mc", "grammar_mc"):
        return next(v for v in question["options"].values() if v != expected)
    if question["type"] == "exercise" and question["exercise_type"] == "multiple_choice":
        keys = [ch["key"] for ch in question["payload"]["choices"]]
        return next(k for k in keys if k != expected)
    return "zzz-not-a-word"


def _check(client, lesson_id: str, question: dict, answer: str, seed=None) -> dict:
    body = {"type": question["type"], "ref_id": question["ref_id"], "answer": answer}
    if seed is not None:
        body["seed"] = seed
    resp = client.post(f"/api/lessons/{lesson_id}/drill/check", json=body)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


# --- GET /api/lessons/<id>/drill -------------------------------------------


def test_full_lesson_drill_is_dynamic_and_lesson_scoped(drills_client):
    first = drills_client.get("/api/lessons/ru.l1/drill").get_json()
    assert first["lesson_id"] == "ru.l1"
    assert first["language"] == "ru"
    assert first["total"] == 10
    assert isinstance(first["seed"], int)
    questions = first["questions"]
    assert len(questions) == 10

    types = Counter(q["type"] for q in questions)
    assert types["grammar_mc"] == 2
    assert types["exercise"] == 2
    assert sum(types[t] for t in VOCAB_TYPES) == 6

    lesson = drills_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    item_ids = {i["id"] for i in lesson["items"]}
    item_translations = {i["translation"] for i in lesson["items"]}
    item_targets = {i["target"] for i in lesson["items"]}
    grammar_ids = {g["id"] for g in lesson["grammar_points"]}
    exercise_ids = {e["id"] for e in lesson["exercises"]}

    for q in questions:
        assert q["id"] == f"{q['type']}:{q['ref_id']}"
        if q["type"] in VOCAB_TYPES:
            assert q["ref_id"] in item_ids
        elif q["type"] == "grammar_mc":
            assert q["ref_id"].rsplit(":", 2)[0] in grammar_ids
        else:
            assert q["ref_id"] in exercise_ids
            assert q["exercise_type"] in ("multiple_choice", "fill_blank")
            assert "answer" not in q["payload"] and "alternatives" not in q["payload"]
        if q["type"] in ("meaning_mc", "word_mc", "grammar_mc"):
            assert set(q["options"]) == {"a", "b", "c", "d"}
            assert len(set(q["options"].values())) == 4
        if q["type"] == "meaning_mc":
            # Pack lesson: romanization travels with the target.
            row = next(i for i in lesson["items"] if i["id"] == q["ref_id"])
            assert q["prompt"] == {
                "target": row["target"],
                "romanization": row["romanization"],
                "audio_text": row["audio_text"],
            }
            assert set(q["options"].values()) <= item_translations
        elif q["type"] == "word_mc":
            row = next(i for i in lesson["items"] if i["id"] == q["ref_id"])
            assert q["prompt"] == {"translation": row["translation"]}
            assert set(q["options"].values()) <= item_targets
        elif q["type"] == "typed_recall":
            row = next(i for i in lesson["items"] if i["id"] == q["ref_id"])
            assert q["prompt"] == {"translation": row["translation"]}

    raw = drills_client.get("/api/lessons/ru.l1/drill?seed=1").get_data(as_text=True)
    for banned in ('"answer"', '"alternatives"', '"correct"', '"expected"'):
        assert banned not in raw

    second = drills_client.get("/api/lessons/ru.l1/drill").get_json()
    assert second["total"] == 10
    assert second["seed"] != first["seed"]
    assert second["questions"] != first["questions"]


def test_drill_seed_reproducible_and_varies_across_seeds(drills_client):
    a = _drill(drills_client, "ru.l1", seed=7)
    again = _drill(drills_client, "ru.l1", seed=7)
    assert again == a
    assert a["seed"] == 7

    b = _drill(drills_client, "ru.l1", seed=8)
    assert b["seed"] == 8
    assert a["questions"] != b["questions"]
    # Same grammar question ref, fresh distractor draw and letter assignment.
    ref = "grammar_mc:ru.gram.l1b:2:e2t"
    qa = next(q for q in a["questions"] if q["id"] == ref)
    qb = next(q for q in b["questions"] if q["id"] == ref)
    assert qa["options"] != qb["options"]

    resp = drills_client.get("/api/lessons/ru.l1/drill?seed=abc")
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_seed"
    resp = drills_client.get("/api/lessons/ru.l1/drill?seed=")
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_seed"


def test_script_lesson_drill_is_vocab_only(drills_client):
    assert drills_client.post("/api/lessons/ru.l1/progress", json={"action": "complete"}).status_code == 200
    data = _drill(drills_client, "ru.l0", seed=4)
    assert data["lesson_id"] == "ru.l0"
    assert data["total"] == 7
    assert len(data["questions"]) == 7
    assert all(q["type"] in VOCAB_TYPES for q in data["questions"])
    expected_ids = {f"ru.item.script.{name}" for name in ("mama", "papa", "dom", "kot", "da", "net", "privet")}
    assert {q["ref_id"] for q in data["questions"]} == expected_ids
    assert _drill(drills_client, "ru.l0", seed=4) == data


def test_zh_drill_excludes_typed_recall(drills_client):
    data = _drill(drills_client, "zh.l1", seed=9)
    assert data["total"] == 5
    types = Counter(q["type"] for q in data["questions"])
    assert set(types) <= {"meaning_mc", "word_mc", "exercise"}
    assert "typed_recall" not in types
    assert sum(types[t] for t in ("meaning_mc", "word_mc")) == 4


# --- POST /api/lessons/<id>/drill/check -------------------------------------


def test_drill_check_grades_each_type_correct_and_wrong(drills_client, drills_db):
    data = _drill(drills_client, "ru.l1", seed=1)
    by_type = {q["type"]: q for q in data["questions"]}
    assert set(by_type) == {"meaning_mc", "word_mc", "typed_recall", "grammar_mc", "exercise"}

    for qtype, question in by_type.items():
        expected = _expected_answer(drills_db, question)
        result = _check(drills_client, "ru.l1", question, expected, seed=data["seed"])
        assert result["correct"] is True, (qtype, result)
        assert result["expected"] == expected

        wrong = _wrong_answer(drills_db, question, expected)
        result = _check(drills_client, "ru.l1", question, wrong, seed=data["seed"])
        assert result["correct"] is False, (qtype, wrong)
        assert result["expected"] == expected
        assert result["explanation"], qtype

    meaning = by_type["meaning_mc"]
    expected = _expected_answer(drills_db, meaning)
    item = drills_db.execute("SELECT * FROM items WHERE id = ?", (meaning["ref_id"],)).fetchone()
    result = _check(drills_client, "ru.l1", meaning, f"  {expected.upper()}!! ")
    assert result["correct"] is True
    assert result["target"] == item["target"]
    assert result["translation"] == item["translation"]
    assert result["literal"] == item["literal"]
    assert result["romanization"] == item["romanization"]
    assert result["audio_text"] == item["audio_text"]

    grammar = by_type["grammar_mc"]
    point_id = grammar["ref_id"].rsplit(":", 2)[0]
    point = drills_db.execute("SELECT * FROM grammar_points WHERE id = ?", (point_id,)).fetchone()
    result = _check(drills_client, "ru.l1", grammar, _expected_answer(drills_db, grammar))
    assert result["grammar_id"] == point_id
    assert result["title"] == point["title"]
    assert result["explanation"] == point["explanation"]

    exercise = by_type["exercise"]
    result = _check(drills_client, "ru.l1", exercise, _expected_answer(drills_db, exercise))
    assert result["exercise_id"] == exercise["ref_id"]
    assert result["exercise_type"] == exercise["exercise_type"]
    if exercise["exercise_type"] == "multiple_choice":
        row = drills_db.execute("SELECT * FROM exercises WHERE id = ?", (exercise["ref_id"],)).fetchone()
        choices = json.loads(row["payload"])["choices"]
        expected_text = next(c["text"] for c in choices if c["key"] == row["answer"])
        assert result["expected_text"] == expected_text


def test_drill_check_typed_recall_tolerance_and_near_miss(drills_client, drills_db):
    data = _drill(drills_client, "ru.l1", seed=3)
    question = next(q for q in data["questions"] if q["type"] == "typed_recall")
    target = _expected_answer(drills_db, question)

    lower = _check(drills_client, "ru.l1", question, target.lower())
    assert lower["correct"] is True

    unpunctuated = _check(drills_client, "ru.l1", question, target.replace("?", "").replace(".", "").upper())
    assert unpunctuated["correct"] is True

    near = _check(drills_client, "ru.l1", question, target + "а")
    assert near["correct"] is False
    assert near["near_miss"] is True
    assert near["accent_hint"] is False
    assert near["expected"] == target

    wrong = _check(drills_client, "ru.l1", question, "совсем нет")
    assert wrong["correct"] is False
    assert wrong["near_miss"] is False


def test_drill_check_typed_recall_accepts_latin_transliteration(tmp_path, set_now):
    set_now(NOW)
    dest = drills_content_copy(tmp_path)
    ru_path = dest / "ru" / "pack.json"
    ru = read_json(ru_path)
    ru["items"].append(
        {
            "id": "ru.item.ya-ne-znayu",
            "kind": "sentence",
            "target": "Я не знаю.",
            "translation": "I don't know.",
            "literal": "Я (I) не (not) знаю (know)",
            "romanization": "ya ne znayu",
            "audio_text": "Я не знаю.",
            "tags": ["basic"],
            "pack_id": "ru.pack.greetings",
            "lesson_id": "ru.l1",
            "sort_order": 20,
        }
    )
    write_json(ru_path, ru)
    application = create_app(
        db_path=tmp_path / "translit.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    client = application.test_client()

    def check(lesson_id: str, qtype: str, ref_id: str, answer: str) -> dict:
        resp = client.post(
            f"/api/lessons/{lesson_id}/drill/check",
            json={"type": qtype, "ref_id": ref_id, "answer": answer},
        )
        assert resp.status_code == 200, resp.get_json()
        return resp.get_json()

    # Russian typed_recall: app romanization + common variants accepted as Latin.
    for answer in ("ya ne znayu", "ja ne znaju", "ya ne znaiu", "YANEZNAYU!!"):
        res = check("ru.l1", "typed_recall", "ru.item.ya-ne-znayu", answer)
        assert res["correct"] is True, answer
        assert res["translit"] is True, answer
        assert res["expected"] == "Я не знаю."
        assert res["target"] == "Я не знаю."
        assert res["romanization"] == "ya ne znayu"
        assert res["literal"] == "Я (I) не (not) знаю (know)"
        assert res["translation"] == "I don't know."
        assert res["near_miss"] is False
        assert res["accent_hint"] is False

    # Cyrillic is unchanged and carries no translit flag.
    res = check("ru.l1", "typed_recall", "ru.item.ya-ne-znayu", "я не знаю")
    assert res["correct"] is True
    assert "translit" not in res
    assert res["accent_hint"] is False

    # Wrong Latin is rejected and has no translit flag.
    for answer in ("net", "ya znayu", "privet"):
        res = check("ru.l1", "typed_recall", "ru.item.ya-ne-znayu", answer)
        assert res["correct"] is False, answer
        assert "translit" not in res, answer

    # Ukrainian: stored romanization and common variant accepted.
    res = check("uk.l1", "typed_recall", "uk.item.dyakuyu", "dyakuyu")
    assert res["correct"] is True
    assert res["translit"] is True
    assert res["expected"] == "Дякую"
    res = check("uk.l1", "typed_recall", "uk.item.dyakuyu", "diakuiu")
    assert res["correct"] is True
    assert res["translit"] is True
    res = check("uk.l1", "typed_recall", "uk.item.pryvit", "privet")
    assert res["correct"] is False
    assert "translit" not in res

    # IT/FI typed_recall are unaffected (Latin targets, no translit folding).
    res = check("it.l1", "typed_recall", "it.item.ciao", "Ciao")
    assert res["correct"] is True
    assert "translit" not in res
    res = check("it.l1", "typed_recall", "it.item.ciao", "chao")
    assert res["correct"] is False
    assert "translit" not in res
    res = check("fi.l1", "typed_recall", "fi.item.moi", "Moi")
    assert res["correct"] is True
    assert "translit" not in res


def test_drill_check_validation_and_scoping(drills_client):
    body = {"type": "meaning_mc", "ref_id": "ru.item.privet", "answer": "Hi"}
    assert drills_client.post("/api/lessons/ru.l1/drill/check", data="not json", content_type="application/json").status_code == 400
    for partial, code in (
        ({}, "invalid_type"),
        ({"type": "other"}, "invalid_type"),
        ({"type": "meaning_mc"}, "invalid_ref"),
        ({"type": "meaning_mc", "ref_id": ""}, "invalid_ref"),
        ({"type": "meaning_mc", "ref_id": "ru.item.privet"}, "invalid_answer"),
        ({"type": "meaning_mc", "ref_id": "ru.item.privet", "answer": 5}, "invalid_answer"),
        ({"type": "typed_recall", "ref_id": "ru.item.privet", "answer": "x", "seed": "abc"}, "invalid_seed"),
    ):
        resp = drills_client.post("/api/lessons/ru.l1/drill/check", json=partial)
        assert resp.status_code == 400, partial
        assert resp.get_json()["error"] == code, partial

    # A well-formed body must reference this lesson's content.
    not_found = [
        {"type": "meaning_mc", "ref_id": "it.item.ciao", "answer": "Hi"},
        {"type": "typed_recall", "ref_id": "ru.item.script.mama", "answer": "мама"},
        {"type": "exercise", "ref_id": "ru.ex.l1.speak", "answer": "Привет"},
        {"type": "grammar_mc", "ref_id": "it.gram.l1:0:t2e", "answer": "x"},
        {"type": "grammar_mc", "ref_id": "ru.gram.l1:99:t2e", "answer": "x"},
    ]
    for body in not_found:
        resp = drills_client.post("/api/lessons/ru.l1/drill/check", json=body)
        assert resp.status_code == 404, body
        assert resp.get_json()["error"] == "drill_ref_not_found", body

    resp = drills_client.post(
        "/api/lessons/ru.l1/drill/check",
        json={"type": "grammar_mc", "ref_id": "ru.gram.l1:0:upside_down", "answer": "x"},
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_ref"


# --- POST /api/lessons/<id>/drill/complete ----------------------------------


def test_drill_complete_credits_every_run_and_upserts_stats(drills_client, drills_db):
    resp = drills_client.post(
        "/api/lessons/ru.l1/drill/complete", json={"correct": 8, "total": 10, "seconds": 120}
    )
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

    assert event_count(drills_db, "lesson_drill_completed") == 1
    event = drills_db.execute(
        "SELECT * FROM events WHERE type = 'lesson_drill_completed'"
    ).fetchone()
    assert event["date"] == "2026-12-18"
    assert event["created_at"] == NOW_ISO
    assert event["language"] == "ru"
    assert event["ref_type"] == "lesson_drill"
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

    # Drill minutes count toward the daily goal and streak like the Core quiz.
    home = drills_client.get("/api/home").get_json()
    assert home["minutes_today"] == 2.0
    assert home["streak"] == {"current": 1, "best": 1}

    # A second immediate completion credits again; best stays, last score updates.
    second = drills_client.post(
        "/api/lessons/ru.l1/drill/complete", json={"correct": 5, "total": 10}
    ).get_json()
    assert second["xp_gained"] == 15
    assert second["minutes_credited"] == 2.0
    assert second["best"] == 8
    assert second["attempts"] == 2
    assert second["is_new_best"] is False
    assert second["daily_goal"]["minutes_today"] == 4.0
    assert event_count(drills_db, "lesson_drill_completed") == 2

    lesson = drills_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["drill"] == {
        "attempts": 2,
        "best": 8,
        "last_score": 5,
        "last_at": NOW_ISO,
        "best_pct": 80,
        "last_total": 10,
    }

    # A better run updates the best and flags it.
    third = drills_client.post(
        "/api/lessons/ru.l1/drill/complete", json={"correct": 10, "total": 10, "seconds": 300}
    ).get_json()
    assert third["xp_gained"] == 30
    assert third["best"] == 10
    assert third["attempts"] == 3
    assert third["is_new_best"] is True


def test_drill_complete_minutes_formula_and_validation(drills_client, drills_db):
    for body, xp, minutes in (
        ({"correct": 0, "total": 10}, 0, 2.0),
        ({"correct": 1, "total": 1}, 3, 1.0),
        ({"correct": 4, "total": 10, "seconds": 5}, 12, 1.0),
        ({"correct": 9, "total": 10, "seconds": 3600}, 27, 60.0),
        ({"correct": 4, "total": 10, "seconds": 120.5}, 12, 2.0),
        ({"correct": 7, "total": 50}, 21, 10.0),
    ):
        resp = drills_client.post("/api/lessons/ru.l1/drill/complete", json=body)
        assert resp.status_code == 200, body
        data = resp.get_json()
        assert data["xp_gained"] == xp, body
        assert data["minutes_credited"] == minutes, body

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
        resp = drills_client.post("/api/lessons/ru.l1/drill/complete", json=body)
        assert resp.status_code == 400, (body, resp.get_json())
        assert resp.get_json()["error"] == code, body
    assert drills_db.execute("SELECT COUNT(*) AS n FROM lesson_drill_stats").fetchone()["n"] == 1


# --- locking, unknown lessons, empty pools -----------------------------------


def test_drill_endpoints_locking_not_found_and_pool_empty(drills_client, client):
    # Locked lesson: 403 on every drill endpoint (ru.l0 sits after ru.l1).
    for method, url in (
        ("GET", "/api/lessons/ru.l0/drill"),
        ("POST", "/api/lessons/ru.l0/drill/check"),
        ("POST", "/api/lessons/ru.l0/drill/complete"),
    ):
        resp = getattr(drills_client, method.lower())(url, json={} if method == "POST" else None)
        assert resp.status_code == 403, url
        assert resp.get_json()["error"] == "lesson_locked"

    # Same on the shared outline (it.l2 locked behind it.l1).
    for method, url in (
        ("GET", "/api/lessons/it.l2/drill"),
        ("POST", "/api/lessons/it.l2/drill/check"),
        ("POST", "/api/lessons/it.l2/drill/complete"),
    ):
        resp = getattr(client, method.lower())(url, json={} if method == "POST" else None)
        assert resp.status_code == 403, url

    # Unknown lesson: 404 on every drill endpoint.
    for method, url in (
        ("GET", "/api/lessons/nope/drill"),
        ("POST", "/api/lessons/nope/drill/check"),
        ("POST", "/api/lessons/nope/drill/complete"),
    ):
        resp = getattr(client, method.lower())(url, json={} if method == "POST" else None)
        assert resp.status_code == 404, url
        assert resp.get_json()["error"] == "lesson_not_found"

    # Unlocked lesson with zero drillable content: 409 drill_pool_empty.
    assert client.post("/api/lessons/it.l1/progress", json={"action": "complete"}).status_code == 200
    assert client.post("/api/lessons/it.l2/progress", json={"action": "complete"}).status_code == 200
    resp = client.get("/api/lessons/it.l3/drill")
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "drill_pool_empty"


# --- cross-language sanity + export ------------------------------------------


def test_it_lesson_drill_and_export_includes_stats(client, db):
    data = _drill(client, "it.l1", seed=5)
    assert data["lesson_id"] == "it.l1"
    assert data["language"] == "it"
    # One vocab item plus every drillable exercise; grammar alone cannot form MC.
    assert data["total"] == 4
    assert Counter(q["type"] for q in data["questions"]) == {
        "exercise": 3,
        "typed_recall": 1,
    }
    exercise_ids = {e["id"] for e in client.get("/api/lessons/it.l1").get_json()["lesson"]["exercises"]}
    assert all(q["type"] != "exercise" or q["ref_id"] in exercise_ids for q in data["questions"])

    fill = next(q for q in data["questions"] if q["ref_id"] == "it.ex.l1.fill")
    result = _check(client, "it.l1", fill, "CAFFE")
    assert result["correct"] is True
    assert result["accent_hint"] is True
    assert result["expected"] == "caffè"

    write = next(q for q in data["questions"] if q["ref_id"] == "it.ex.l1.write")
    result = _check(client, "it.l1", write, "Olen Roberto")
    assert result["correct"] is False
    assert result["expected"] == "Ciao, come stai?"

    resp = client.post("/api/lessons/it.l1/drill/complete", json={"correct": 4, "total": 4, "seconds": 60})
    assert resp.status_code == 200
    assert resp.get_json()["xp_gained"] == 12
    assert resp.get_json()["minutes_credited"] == 1.0

    export = client.get("/api/export").get_json()
    assert export["progress"]["lesson_drill_stats"] == [
        {
            "lesson_id": "it.l1",
            "attempts": 1,
            "best": 4,
            "last_score": 4,
            "last_at": NOW_ISO,
            "best_pct": 100,
            "last_total": 4,
        }
    ]
    types = {e["type"] for e in export["progress"]["events"]}
    assert "lesson_drill_completed" in types
    event = next(e for e in export["progress"]["events"] if e["type"] == "lesson_drill_completed")
    assert event["ref_type"] == "lesson_drill"
    assert event["ref_id"] == "it.l1"
    assert event["language"] == "it"
    assert event["payload"]["minutes_credited"] == 1.0
