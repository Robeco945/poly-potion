"""v2o backend tests: Alphabet API, quiz/check/complete, streak union."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone

import pytest

from app import create_app
from backend import clock
from backend import db as dbmod
from alphabet_testlib import alphabet_content_copy
from helpers import answer_all_and_complete, event_count

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def alphabet_app(tmp_path, set_now):
    set_now(NOW)
    dest = alphabet_content_copy(tmp_path)
    application = create_app(
        db_path=tmp_path / "alphabet_api.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    return application


@pytest.fixture
def alphabet_client(alphabet_app):
    return alphabet_app.test_client()


@pytest.fixture
def alphabet_db(alphabet_app):
    conn = dbmod.connect(alphabet_app.config["DB_PATH"])
    yield conn
    conn.close()


def _letters_map(client, lang="ru"):
    data = client.get(f"/api/alphabet?lang={lang}").get_json()
    return data, {letter["id"]: letter for letter in data["letters"]}


def _cases_map(letters_by_id):
    mapping = {}
    for letter in letters_by_id.values():
        for case in letter["cases"]:
            mapping[case["id"]] = (letter, case)
    return mapping


# --- GET /api/alphabet -----------------------------------------------------


def test_alphabet_get_shape_order_counts_and_missing(alphabet_client, client):
    resp = alphabet_client.get("/api/alphabet?lang=ru")
    assert resp.status_code == 200
    data = resp.get_json()
    assert set(data.keys()) == {
        "lang",
        "available",
        "title",
        "note",
        "special_notes",
        "letters",
        "counts",
    }
    assert data["lang"] == "ru"
    assert data["available"] is True
    assert data["title"] == "ru alphabet title"
    assert data["note"] == "Intro note for ru alphabet."
    assert data["special_notes"] == ["Special note ru 1", "Special note ru 2"]
    assert data["counts"] == {"letters": 33, "words": 66, "cases": 22}
    letters = data["letters"]
    assert [l["sort_order"] for l in letters] == list(range(1, 34))
    assert [l["id"] for l in letters] == [f"ru.letter.{i}" for i in range(1, 34)]
    first = letters[0]
    assert set(first.keys()) == {
        "id",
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
    assert first["upper"] == "А"
    assert first["lower"] == "а"
    assert first["name"] == "а"
    assert first["latin"] == "a"
    assert first["note"] == "Note for а"
    assert "Pronounced like a" in first["pronunciation"]
    assert first["words"][0] == {
        "target": "аword11",
        "romanization": "rurom word 1.1",
        "translation": "word meaning 1.1",
        "literal": "аword11 (word meaning 1.1)",
    }
    assert len(first["words"]) == 2
    assert first["cases"][0] == {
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
    assert len(first["cases"]) == 2
    assert letters[1]["note"] is None
    assert letters[11]["cases"] == []
    assert sum(len(l["cases"]) for l in letters) == 22

    uk = alphabet_client.get("/api/alphabet?lang=uk").get_json()
    assert uk["available"] is True
    assert uk["counts"] == {"letters": 33, "words": 66, "cases": 22}
    uk_letters = {l["id"]: l for l in uk["letters"]}
    assert uk_letters["uk.letter.5"]["upper"] == "Ґ"
    assert uk_letters["uk.letter.5"]["lower"] == "ґ"
    assert uk_letters["uk.letter.5"]["latin"] == "g"

    # Valid seeded language without alphabet content -> available:false.
    empty = alphabet_client.get("/api/alphabet?lang=it").get_json()
    assert empty == {
        "lang": "it",
        "available": False,
        "title": "",
        "note": "",
        "special_notes": [],
        "letters": [],
        "counts": {"letters": 0, "words": 0, "cases": 0},
    }
    assert client.get("/api/alphabet?lang=ru").get_json()["available"] is False

    # Inactive languages remain readable.
    assert alphabet_client.put("/api/settings", json={"active_languages": ["fi"]}).status_code == 200
    assert alphabet_client.get("/api/alphabet?lang=ru").status_code == 200

    for url, code in (
        ("/api/alphabet", "invalid_lang"),
        ("/api/alphabet?lang=", "invalid_lang"),
        ("/api/alphabet?lang=xx", "unknown_language"),
    ):
        resp = alphabet_client.get(url)
        assert resp.status_code == 400
        assert resp.get_json()["error"] == code


# --- GET /api/alphabet/quiz ------------------------------------------------


def test_alphabet_quiz_mixed_seed_shapes_and_no_leaks(alphabet_client):
    data, letters_by_id = _letters_map(alphabet_client, "ru")
    case_map = _cases_map(letters_by_id)
    resp = alphabet_client.get("/api/alphabet/quiz?lang=ru&seed=42")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert set(payload.keys()) == {"lang", "mode", "count", "seed", "questions"}
    assert payload["lang"] == "ru"
    assert payload["mode"] == "mixed"
    assert payload["count"] == 10
    assert payload["seed"] == 42
    questions = payload["questions"]
    assert len(questions) == 10
    assert Counter(q["type"] for q in questions) == {
        "letter_latin": 3,
        "latin_letter": 3,
        "word_letter": 2,
        "case_sound": 2,
    }
    assert alphabet_client.get("/api/alphabet/quiz?lang=ru&seed=42").get_json() == payload
    assert alphabet_client.get("/api/alphabet/quiz?lang=ru&seed=43").get_json()["seed"] == 43

    raw = resp.get_data(as_text=True)
    for banned in (
        '"answer"',
        '"correct"',
        '"expected"',
        '"rule"',
        '"translation"',
        '"literal"',
    ):
        assert banned not in raw

    letter_refs = []
    case_refs = []
    for q in questions:
        assert set(q.keys()) == {"qid", "ref_id", "type", "prompt", "options"}
        assert q["qid"] == f"{q['type']}:{q['ref_id']}"
        assert set(q["options"].keys()) == {"a", "b", "c", "d"}
        values = list(q["options"].values())
        assert len(set(values)) == 4
        letter = letters_by_id.get(q["ref_id"])
        if q["type"] == "letter_latin":
            letter_refs.append(q["ref_id"])
            assert set(q["prompt"].keys()) == {"letter", "name"}
            assert q["prompt"]["letter"] == letter["upper"] + letter["lower"]
            assert q["prompt"]["name"] == letter["name"]
            assert letter["latin"] in values
        elif q["type"] == "latin_letter":
            letter_refs.append(q["ref_id"])
            assert set(q["prompt"].keys()) == {"latin"}
            assert q["prompt"]["latin"] == letter["latin"]
            assert letter["upper"] + letter["lower"] in values
        elif q["type"] == "word_letter":
            letter_refs.append(q["ref_id"])
            assert set(q["prompt"].keys()) == {"letter"}
            assert q["prompt"]["letter"] == letter["upper"] + letter["lower"]
            targets = {w["target"] for w in letter["words"]}
            assert sum(1 for value in values if value in targets) == 1
            for value in values:
                if value not in targets:
                    assert letter["lower"].casefold() not in value.casefold()
        else:
            case_refs.append(q["ref_id"])
            owner, case = case_map[q["ref_id"]]
            assert set(q["prompt"].keys()) == {"sentence", "romanization", "letter"}
            assert q["prompt"]["sentence"] == case["example"]["target"]
            assert q["prompt"]["romanization"] == case["example"]["romanization"]
            assert q["prompt"]["letter"] == owner["upper"] + owner["lower"]
            assert case["sound"] in values
    assert len(letter_refs) == len(set(letter_refs)) == 8
    assert len(case_refs) == len(set(case_refs)) == 2


def test_alphabet_quiz_modes_counts_and_validation(alphabet_client, client):
    letters = alphabet_client.get("/api/alphabet/quiz?lang=uk&count=10&mode=letters&seed=7").get_json()
    assert letters["mode"] == "letters"
    assert Counter(q["type"] for q in letters["questions"]) == {
        "letter_latin": 4,
        "latin_letter": 3,
        "word_letter": 3,
    }
    refs = [q["ref_id"] for q in letters["questions"]]
    assert len(set(refs)) == 10

    cases = alphabet_client.get("/api/alphabet/quiz?lang=uk&count=10&mode=cases&seed=7").get_json()
    assert cases["mode"] == "cases"
    assert Counter(q["type"] for q in cases["questions"]) == {"case_sound": 10}
    refs = [q["ref_id"] for q in cases["questions"]]
    assert len(set(refs)) == 10

    tiny = alphabet_client.get("/api/alphabet/quiz?lang=ru&count=1&mode=mixed&seed=1").get_json()
    assert tiny["count"] == 1
    assert tiny["questions"][0]["type"] == "letter_latin"

    twenty = alphabet_client.get("/api/alphabet/quiz?lang=ru&count=20&mode=mixed&seed=3").get_json()
    assert twenty["count"] == 20
    assert Counter(q["type"] for q in twenty["questions"]) == {
        "letter_latin": 5,
        "latin_letter": 5,
        "word_letter": 5,
        "case_sound": 5,
    }
    letter_refs = [
        q["ref_id"]
        for q in twenty["questions"]
        if q["type"] != "case_sound"
    ]
    case_refs = [q["ref_id"] for q in twenty["questions"] if q["type"] == "case_sound"]
    assert len(letter_refs) == len(set(letter_refs)) == 15
    assert len(case_refs) == len(set(case_refs)) == 5

    twenty_cases = alphabet_client.get(
        "/api/alphabet/quiz?lang=ru&count=20&mode=cases&seed=4"
    ).get_json()
    assert twenty_cases["count"] == 20
    assert len({q["ref_id"] for q in twenty_cases["questions"]}) == 20

    for url, code in (
        ("/api/alphabet/quiz", "invalid_lang"),
        ("/api/alphabet/quiz?lang=", "invalid_lang"),
        ("/api/alphabet/quiz?lang=xx", "unknown_language"),
        ("/api/alphabet/quiz?lang=ru&count=0", "invalid_count"),
        ("/api/alphabet/quiz?lang=ru&count=21", "invalid_count"),
        ("/api/alphabet/quiz?lang=ru&count=abc", "invalid_count"),
        ("/api/alphabet/quiz?lang=ru&count=", "invalid_count"),
        ("/api/alphabet/quiz?lang=ru&mode=foo", "invalid_mode"),
        ("/api/alphabet/quiz?lang=ru&seed=abc", "invalid_seed"),
        ("/api/alphabet/quiz?lang=ru&seed=", "invalid_seed"),
    ):
        resp = alphabet_client.get(url)
        assert resp.status_code == 400, (url, resp.status_code)
        assert resp.get_json()["error"] == code, url

    # No alphabet content -> pool too small (both empty app and language).
    resp = client.get("/api/alphabet/quiz?lang=ru")
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "alphabet_pool_too_small"
    resp = alphabet_client.get("/api/alphabet/quiz?lang=it")
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "alphabet_pool_too_small"


def test_word_letter_question_always_uses_first_word_and_check_matches(
    alphabet_client,
):
    for lang in ("ru", "uk"):
        alphabet = alphabet_client.get(f"/api/alphabet?lang={lang}").get_json()
        letters_by_id = {letter["id"]: letter for letter in alphabet["letters"]}
        seen = 0
        for seed in (1, 2, 3):
            url = f"/api/alphabet/quiz?lang={lang}&count=10&mode=mixed&seed={seed}"
            payload = alphabet_client.get(url).get_json()
            assert alphabet_client.get(url).get_json() == payload
            for q in payload["questions"]:
                if q["type"] != "word_letter":
                    continue
                seen += 1
                letter = letters_by_id[q["ref_id"]]
                assert q["qid"] == f"word_letter:{letter['id']}"
                expected = letter["words"][0]["target"]
                values = list(q["options"].values())
                assert len(values) == 4
                assert len(set(values)) == 4
                assert values.count(expected) == 1
                own_targets = {word["target"] for word in letter["words"]}
                for value in values:
                    if value != expected:
                        assert value not in own_targets
                        assert letter["lower"].casefold() not in value.casefold()
                for value in values:
                    resp = alphabet_client.post(
                        "/api/alphabet/check",
                        json={
                            "lang": lang,
                            "type": "word_letter",
                            "ref_id": letter["id"],
                            "choice_text": value,
                        },
                    )
                    assert resp.status_code == 200
                    result = resp.get_json()
                    assert result["expected"] == expected
                    assert result["expected"] in values
                    assert result["word"] == letter["words"][0]
                    assert result["correct"] is (value == expected), (
                        lang,
                        seed,
                        letter["id"],
                        value,
                    )
        assert seen > 0, lang


# --- POST /api/alphabet/check ----------------------------------------------


def test_alphabet_check_all_types_and_feedback(alphabet_client):
    data, letters_by_id = _letters_map(alphabet_client, "ru")
    case_map = _cases_map(letters_by_id)
    ru_a = letters_by_id["ru.letter.1"]
    ru_be = letters_by_id["ru.letter.2"]
    first_word = ru_a["words"][0]
    second_word = ru_a["words"][1]

    # letter_latin
    resp = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "letter_latin",
            "ref_id": "ru.letter.1",
            "choice_text": "a",
        },
    )
    assert resp.status_code == 200
    result = resp.get_json()
    assert result["correct"] is True
    assert result["expected"] == ru_a["latin"]
    assert result["audio_text"] == ru_a["lower"]
    letter_fb = result["letter"]
    assert letter_fb["id"] == "ru.letter.1"
    assert letter_fb["upper"] == "А"
    assert letter_fb["lower"] == "а"
    assert letter_fb["name"] == "а"
    assert letter_fb["latin"] == "a"
    assert letter_fb["pronunciation"] == ru_a["pronunciation"]
    assert letter_fb["audio_text"] == "а"
    assert letter_fb["example_word"] == first_word

    tolerated = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "letter_latin",
            "ref_id": "ru.letter.1",
            "choice_text": " A! ",
        },
    ).get_json()
    assert tolerated["correct"] is True
    wrong = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "letter_latin",
            "ref_id": "ru.letter.1",
            "choice_text": "b",
        },
    ).get_json()
    assert wrong["correct"] is False
    assert wrong["expected"] == "a"
    assert wrong["letter"]["upper"] == "А"
    empty_choice = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "letter_latin",
            "ref_id": "ru.letter.1",
            "choice_text": "",
        },
    ).get_json()
    assert empty_choice["correct"] is False

    # latin_letter
    display = ru_be["upper"] + ru_be["lower"]
    resp = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "latin_letter",
            "ref_id": "ru.letter.2",
            "choice_text": display,
        },
    )
    result = resp.get_json()
    assert result["correct"] is True
    assert result["expected"] == display
    assert result["letter"]["latin"] == ru_be["latin"]
    assert result["audio_text"] == ru_be["lower"]
    tolerated = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "latin_letter",
            "ref_id": "ru.letter.2",
            "choice_text": ru_be["lower"] * 2 + "!",
        },
    ).get_json()
    assert tolerated["correct"] is True
    wrong = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "latin_letter",
            "ref_id": "ru.letter.2",
            "choice_text": "Вв",
        },
    ).get_json()
    assert wrong["correct"] is False
    assert wrong["expected"] == display

    # word_letter: only the letter's first word target is correct.
    result = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "word_letter",
            "ref_id": "ru.letter.1",
            "choice_text": first_word["target"],
        },
    ).get_json()
    assert result["correct"] is True
    assert result["expected"] == first_word["target"]
    assert result["word"] == first_word
    assert result["letter"]["id"] == "ru.letter.1"
    assert result["audio_text"] == first_word["target"]
    tolerated = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "word_letter",
            "ref_id": "ru.letter.1",
            "choice_text": first_word["target"].upper() + "!",
        },
    ).get_json()
    assert tolerated["correct"] is True
    second_word_result = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "word_letter",
            "ref_id": "ru.letter.1",
            "choice_text": second_word["target"],
        },
    ).get_json()
    assert second_word_result["correct"] is False
    assert second_word_result["expected"] == first_word["target"]
    assert second_word_result["word"] == first_word
    assert second_word_result["audio_text"] == first_word["target"]
    wrong_word = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "word_letter",
            "ref_id": "ru.letter.1",
            "choice_text": "бword21",
        },
    ).get_json()
    assert wrong_word["correct"] is False
    assert wrong_word["expected"] == first_word["target"]
    assert wrong_word["word"] == first_word

    # case_sound
    owner, case = case_map["ru.case.1.1"]
    result = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "case_sound",
            "ref_id": "ru.case.1.1",
            "choice_text": case["sound"],
        },
    ).get_json()
    assert result["correct"] is True
    assert result["expected"] == case["sound"]
    assert result["letter"]["id"] == owner["id"]
    assert result["case"] == {
        "context": case["context"],
        "rule": case["rule"],
        "sound": case["sound"],
        "example": case["example"],
    }
    assert result["explanation"] == case["rule"]
    assert result["audio_text"] == case["example"]["target"]
    tolerated = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "case_sound",
            "ref_id": "ru.case.1.1",
            "choice_text": case["sound"].upper() + "!",
        },
    ).get_json()
    assert tolerated["correct"] is True
    wrong_case = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "ru",
            "type": "case_sound",
            "ref_id": "ru.case.1.1",
            "choice_text": "ru-sound-2-1",
        },
    ).get_json()
    assert wrong_case["correct"] is False
    assert wrong_case["expected"] == case["sound"]

    # uk works too
    uk_letter = alphabet_client.get("/api/alphabet?lang=uk").get_json()["letters"][0]
    uk_result = alphabet_client.post(
        "/api/alphabet/check",
        json={
            "lang": "uk",
            "type": "letter_latin",
            "ref_id": uk_letter["id"],
            "choice_text": uk_letter["latin"],
        },
    ).get_json()
    assert uk_result["correct"] is True
    assert uk_result["letter"]["upper"] == "А"


def test_alphabet_check_validation_and_not_found(alphabet_client):
    for data, content_type in (("[]", "application/json"), ("not json", "application/json")):
        resp = alphabet_client.post("/api/alphabet/check", data=data, content_type=content_type)
        assert resp.status_code == 400
        assert resp.get_json()["error"] == "invalid_body"

    bad_cases = [
        ({}, "invalid_lang"),
        ({"lang": "xx"}, "unknown_language"),
        ({"lang": "ru"}, "invalid_type"),
        ({"lang": "ru", "type": "other"}, "invalid_type"),
        ({"lang": "ru", "type": "letter_latin"}, "invalid_ref"),
        (
            {"lang": "ru", "type": "letter_latin", "ref_id": ""},
            "invalid_ref",
        ),
        (
            {"lang": "ru", "type": "letter_latin", "ref_id": "ru.letter.1"},
            "invalid_choice",
        ),
        (
            {
                "lang": "ru",
                "type": "letter_latin",
                "ref_id": "ru.letter.1",
                "choice_text": 5,
            },
            "invalid_choice",
        ),
        (
            {
                "lang": "ru",
                "type": "case_sound",
                "ref_id": "ru.case.1.1",
                "choice_text": None,
            },
            "invalid_choice",
        ),
    ]
    for body, code in bad_cases:
        resp = alphabet_client.post("/api/alphabet/check", json=body)
        assert resp.status_code == 400, (body, resp.status_code)
        assert resp.get_json()["error"] == code, body

    not_found = [
        {
            "lang": "ru",
            "type": "letter_latin",
            "ref_id": "ru.letter.999",
            "choice_text": "a",
        },
        {
            "lang": "ru",
            "type": "letter_latin",
            "ref_id": "ru.case.1.1",
            "choice_text": "a",
        },
        {
            "lang": "ru",
            "type": "case_sound",
            "ref_id": "ru.letter.1",
            "choice_text": "a",
        },
        {
            "lang": "ru",
            "type": "case_sound",
            "ref_id": "ru.case.99.1",
            "choice_text": "a",
        },
        {
            "lang": "uk",
            "type": "letter_latin",
            "ref_id": "ru.letter.1",
            "choice_text": "a",
        },
    ]
    for body in not_found:
        resp = alphabet_client.post("/api/alphabet/check", json=body)
        assert resp.status_code == 404, body
        assert resp.get_json()["error"] == "alphabet_ref_not_found"


# --- POST /api/alphabet/quiz/complete --------------------------------------


def test_alphabet_complete_formula_events_and_validation(
    alphabet_client, alphabet_db, set_now
):
    set_now(NOW)
    assert alphabet_client.put("/api/settings", json={"daily_minutes": 5}).status_code == 200
    resp = alphabet_client.post(
        "/api/alphabet/quiz/complete",
        json={"lang": "ru", "total": 10, "correct": 7, "seconds": 120},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["xp_gained"] == 21
    assert data["minutes_credited"] == 2.0
    assert data["correct"] == 7
    assert data["total"] == 10
    assert data["streak"] == {"current": 1, "best": 1}
    assert data["daily_goal"] == {"minutes_today": 2.0, "goal": 5, "met": False}

    assert event_count(alphabet_db, "alphabet_quiz_completed") == 1
    event = alphabet_db.execute(
        "SELECT * FROM events WHERE type = 'alphabet_quiz_completed'"
    ).fetchone()
    assert event["date"] == "2026-12-18"
    assert event["created_at"] == clock.to_iso(NOW)
    assert event["language"] == "ru"
    assert event["ref_type"] == "alphabet_quiz"
    assert event["ref_id"] is None
    assert event["minutes"] == 2.0
    assert event["xp"] == 21
    assert json.loads(event["payload"]) == {
        "total": 10,
        "correct": 7,
        "seconds": 120,
        "minutes_credited": 2.0,
        "xp_gained": 21,
    }

    home = alphabet_client.get("/api/home").get_json()
    assert home["minutes_today"] == 2.0
    assert home["streak"] == {"current": 1, "best": 1}
    progress = alphabet_client.get("/api/progress").get_json()
    assert progress["daily_goal"][-1] == {
        "date": "2026-12-18",
        "minutes": 2.0,
        "goal": 5,
        "met": False,
    }
    ru = next(lang for lang in progress["languages"] if lang["code"] == "ru")
    assert ru["xp"] == 21
    assert ru["minutes"] == 2.0

    second = alphabet_client.post(
        "/api/alphabet/quiz/complete",
        json={"lang": "ru", "total": 10, "correct": 10, "seconds": 400},
    ).get_json()
    assert second["xp_gained"] == 30
    assert second["minutes_credited"] == 6.7
    assert second["streak"] == {"current": 1, "best": 1}
    assert second["daily_goal"] == {"minutes_today": 8.7, "goal": 5, "met": True}
    assert event_count(alphabet_db, "alphabet_quiz_completed") == 2

    export = alphabet_client.get("/api/export").get_json()
    assert set(export.keys()) == {
        "app",
        "export_version",
        "exported_at",
        "content_meta",
        "settings",
        "srs",
        "progress",
        "phrasebook",
        "chat",
        "tutor_memory",
    }
    types = {e["type"] for e in export["progress"]["events"]}
    assert "alphabet_quiz_completed" in types
    ev = next(
        e for e in export["progress"]["events"] if e["type"] == "alphabet_quiz_completed"
    )
    assert ev["language"] == "ru"
    assert ev["xp"] == 21
    assert ev["minutes"] == 2.0


def test_alphabet_complete_formula_bounds(alphabet_client):
    cases = [
        ({"lang": "ru", "total": 10, "correct": 0}, 0, 2.0),
        ({"lang": "ru", "total": 1, "correct": 1}, 3, 1.0),
        ({"lang": "ru", "total": 50, "correct": 20}, 60, 10.0),
        ({"lang": "uk", "total": 10, "correct": 5, "seconds": 5}, 15, 1.0),
        ({"lang": "uk", "total": 10, "correct": 9, "seconds": 3600}, 27, 60.0),
        ({"lang": "uk", "total": 10, "correct": 4, "seconds": 120.5}, 12, 2.0),
        ({"lang": "uk", "total": 10, "correct": 4, "seconds": None}, 12, 2.0),
    ]
    for body, xp, minutes in cases:
        resp = alphabet_client.post("/api/alphabet/quiz/complete", json=body)
        assert resp.status_code == 200, (body, resp.get_json())
        data = resp.get_json()
        assert data["xp_gained"] == xp, body
        assert data["minutes_credited"] == minutes, body


def test_alphabet_complete_validation_errors(alphabet_client, alphabet_db):
    for data, content_type in (("[]", "application/json"), ("not json", "application/json")):
        resp = alphabet_client.post(
            "/api/alphabet/quiz/complete", data=data, content_type=content_type
        )
        assert resp.status_code == 400
        assert resp.get_json()["error"] == "invalid_body"

    bad = [
        ({}, "invalid_lang"),
        ({"lang": "xx", "total": 10, "correct": 1}, "unknown_language"),
        ({"lang": "ru", "total": 0, "correct": 0}, "invalid_total"),
        ({"lang": "ru", "total": 51, "correct": 0}, "invalid_total"),
        ({"lang": "ru", "total": "10", "correct": 0}, "invalid_total"),
        ({"lang": "ru", "total": True, "correct": 0}, "invalid_total"),
        ({"lang": "ru", "total": 1.5, "correct": 0}, "invalid_total"),
        ({"lang": "ru", "total": 10, "correct": -1}, "invalid_correct"),
        ({"lang": "ru", "total": 10, "correct": 11}, "invalid_correct"),
        ({"lang": "ru", "total": 10, "correct": "1"}, "invalid_correct"),
        ({"lang": "ru", "total": 10, "correct": True}, "invalid_correct"),
        ({"lang": "ru", "total": 10, "correct": 1, "seconds": 4}, "invalid_seconds"),
        ({"lang": "ru", "total": 10, "correct": 1, "seconds": 3601}, "invalid_seconds"),
        ({"lang": "ru", "total": 10, "correct": 1, "seconds": "120"}, "invalid_seconds"),
        ({"lang": "ru", "total": 10, "correct": 1, "seconds": True}, "invalid_seconds"),
        ({"lang": "ru", "total": 10, "correct": 1, "seconds": 10**400}, "invalid_seconds"),
    ]
    for body, code in bad:
        resp = alphabet_client.post("/api/alphabet/quiz/complete", json=body)
        assert resp.status_code == 400, (body, resp.status_code)
        assert resp.get_json()["error"] == code, body
    assert event_count(alphabet_db, "alphabet_quiz_completed") == 0


def test_alphabet_complete_streak_union_core_sessions_and_minutes(
    alphabet_client, alphabet_db, set_now
):
    assert alphabet_client.put(
        "/api/settings", json={"active_languages": ["it"], "daily_minutes": 5}
    ).status_code == 200

    # Day 1: alphabet quiz only.
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    d1 = alphabet_client.post(
        "/api/alphabet/quiz/complete", json={"lang": "ru", "total": 10, "correct": 10}
    ).get_json()
    assert d1["streak"] == {"current": 1, "best": 1}
    assert d1["minutes_credited"] == 2.0

    # Day 2: core quiz only -> streak union counts the day.
    set_now(datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc))
    d2 = alphabet_client.post(
        "/api/core/quiz/complete", json={"lang": "it", "total": 10, "correct": 5}
    ).get_json()
    assert d2["streak"] == {"current": 2, "best": 2}

    # Day 3: daily session + alphabet quiz same day.
    set_now(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc))
    session = alphabet_client.post("/api/sessions/daily").get_json()
    done = answer_all_and_complete(alphabet_client, alphabet_db, session)
    assert done["streak"] == {"current": 3, "best": 3}
    session_minutes = done["minutes"]
    d3 = alphabet_client.post(
        "/api/alphabet/quiz/complete", json={"lang": "ru", "total": 10, "correct": 10}
    ).get_json()
    assert d3["streak"] == {"current": 3, "best": 3}
    assert d3["daily_goal"]["minutes_today"] == round(session_minutes + 2.0, 2)

    # Day 4: alphabet + core quiz same day -> one streak day, minutes sum.
    set_now(datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc))
    d4a = alphabet_client.post(
        "/api/alphabet/quiz/complete", json={"lang": "ru", "total": 10, "correct": 10}
    ).get_json()
    assert d4a["streak"] == {"current": 4, "best": 4}
    d4b = alphabet_client.post(
        "/api/core/quiz/complete", json={"lang": "it", "total": 10, "correct": 10}
    ).get_json()
    assert d4b["streak"] == {"current": 4, "best": 4}
    assert d4b["daily_goal"]["minutes_today"] == 4.0
    home = alphabet_client.get("/api/home").get_json()
    assert home["streak"] == {"current": 4, "best": 4}
    assert home["minutes_today"] == 4.0

    # Day 6: skipped day 5 resets current, preserves best.
    set_now(datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc))
    home = alphabet_client.get("/api/home").get_json()
    assert home["streak"] == {"current": 0, "best": 4}
    assert home["minutes_today"] == 0.0

    progress = alphabet_client.get("/api/progress").get_json()
    by_code = {lang["code"]: lang for lang in progress["languages"]}
    assert by_code["ru"]["xp"] == 90
    assert by_code["ru"]["minutes"] == 6.0
    goal_by_date = {entry["date"]: entry for entry in progress["daily_goal"]}
    assert goal_by_date["2026-12-18"]["minutes"] == 2.0
    assert goal_by_date["2026-12-19"]["minutes"] == 2.0
    assert goal_by_date["2026-12-20"]["minutes"] == round(session_minutes + 2.0, 2)
    assert goal_by_date["2026-12-21"]["minutes"] == 4.0
