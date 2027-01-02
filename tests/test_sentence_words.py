"""Sentence-level word diff and slipping-word tracker tests."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import create_app
from backend import db as dbmod
from backend import sentence_words

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-18T10:00:00+00:00"
CONTENT_ROOT = Path(__file__).resolve().parent.parent / "content"


@pytest.fixture
def sw_app(tmp_path, set_now):
    set_now(NOW)
    application = create_app(
        db_path=tmp_path / "sentence_words.sqlite3", content_dir=CONTENT_ROOT, seed=True
    )
    application.config["TESTING"] = True
    return application


@pytest.fixture
def sw_client(sw_app):
    return sw_app.test_client()


@pytest.fixture
def sw_db(sw_app):
    conn = dbmod.connect(sw_app.config["DB_PATH"])
    with conn:
        for lesson_id in ("ru.l0", "ru.l1", "ru.l2", "ru.l3"):
            conn.execute(
                """
                INSERT OR REPLACE INTO lesson_progress
                    (lesson_id, status, attempts, started_at, completed_at, updated_at)
                VALUES (?, 'completed', 1, ?, ?, ?)
                """,
                (lesson_id, NOW_ISO, NOW_ISO, NOW_ISO),
            )
    yield conn
    conn.close()


def _check(client, ref_id: str, answer: str) -> dict:
    resp = client.post(
        "/api/lessons/ru.l4/production/check",
        json={"type": "produce_sentence", "ref_id": ref_id, "answer": answer},
    )
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


def test_diff_sentence_identifies_missing_extra_and_swapped_words():
    diff = sentence_words.diff_sentence("Как пройти к вокзалу?", "как я в вокзалу")
    assert diff["expected_tokens"] == ["Как", "пройти", "к", "вокзалу"]
    assert diff["user_tokens"] == ["как", "я", "в", "вокзалу"]
    assert diff["missing"] == ["пройти"]
    assert diff["extra"] == ["я"]
    assert diff["substituted"] == [{"expected": "к", "got": "в"}]
    assert diff["tokens"] == [
        {"word": "Как", "status": "correct"},
        {"word": "пройти", "status": "missing"},
        {"word": "к", "status": "substituted", "got": "в"},
        {"word": "вокзалу", "status": "correct"},
    ]

    # Correct overall answer collapses punctuation/case/accent differences.
    ok = sentence_words.diff_sentence("Как пройти к вокзалу?", "как пройти к вокзалу!!", correct=True)
    assert ok["missing"] == [] and ok["substituted"] == [] and ok["extra"] == []
    assert all(t["status"] == "correct" for t in ok["tokens"])

    # Spelling near-misses are substitutions, unrelated long words are missed + extra.
    typo = sentence_words.diff_sentence("Как пройти к вокзалу?", "как пройти к вакзалу")
    assert typo["substituted"] == [{"expected": "вокзалу", "got": "вакзалу"}]
    assert typo["missing"] == [] and typo["extra"] == []


def test_sentence_words_tracker_persists_evidence_and_returns_it(sw_client, sw_db):
    # Blank answers do not record tracker evidence.
    blank = _check(sw_client, "ru.gram.l4:1", "")
    assert blank["correct"] is False
    assert blank["word_diff"]["missing"] == ["Как", "пройти", "к", "вокзалу"]
    assert sw_db.execute("SELECT COUNT(*) FROM sentence_word_stats").fetchone()[0] == 0

    res = _check(sw_client, "ru.gram.l4:1", "как я в вокзалу")
    assert res["correct"] is False
    assert res["word_diff"]["missing"] == ["пройти"]
    assert res["word_diff"]["substituted"] == [{"expected": "к", "got": "в"}]
    assert res["word_diff"]["extra"] == ["я"]

    rows = {
        r["word_key"]: dict(r)
        for r in sw_db.execute(
            "SELECT * FROM sentence_word_stats WHERE language = 'ru'"
        ).fetchall()
    }
    assert set(rows) == {"как", "пройти", "к", "вокзалу"}
    assert rows["как"]["correct_count"] == 1 and rows["вокзалу"]["correct_count"] == 1
    assert rows["пройти"]["missed_count"] == 1 and rows["пройти"]["last_outcome"] == "missing"
    assert rows["к"]["substituted_count"] == 1 and rows["к"]["last_outcome"] == "substituted"
    assert rows["к"]["last_got"] == "в"
    for row in rows.values():
        assert row["last_target"] == "Как пройти к вокзалу?"
        assert row["last_translation"] == "How do I get to the station?"
        assert row["last_lesson_id"] == "ru.l4"
        assert row["last_seen_at"] == NOW_ISO

    # Tracker endpoint: slipping words first with counts/context/lesson link.
    resp = sw_client.get("/api/languages/ru/sentence-words")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["language"] == "ru"
    assert data["total"] == 4 and data["slipping"] == 2
    assert data["limit"] == 50 and data["only_mistakes"] is False
    assert [w["word"] for w in data["words"][:2]] == ["к", "пройти"]
    k_row = data["words"][0]
    assert k_row["display"] == "к"
    assert k_row["correct"] == 0 and k_row["missed"] == 0 and k_row["substituted"] == 1
    assert k_row["wrong"] == 1 and k_row["attempts"] == 1 and k_row["accuracy"] == 0.0
    assert k_row["last_outcome"] == "substituted" and k_row["last_got"] == "в"
    assert k_row["last_target"] == "Как пройти к вокзалу?"
    assert k_row["last_translation"] == "How do I get to the station?"
    assert k_row["last_lesson_id"] == "ru.l4"
    assert k_row["last_seen_at"] == NOW_ISO

    only = sw_client.get("/api/languages/ru/sentence-words?only_mistakes=1&limit=1").get_json()
    assert only["total"] == 4 and only["slipping"] == 2 and only["limit"] == 1
    assert only["only_mistakes"] is True and len(only["words"]) == 1
    assert only["words"][0]["wrong"] == 1

    # A later correct sentence adds right evidence and clears that word's slip record.
    ok = _check(sw_client, "ru.gram.l4:1", "Как пройти к вокзалу?")
    assert ok["correct"] is True
    assert ok["word_diff"]["tokens"] == [
        {"word": "Как", "status": "correct"},
        {"word": "пройти", "status": "correct"},
        {"word": "к", "status": "correct"},
        {"word": "вокзалу", "status": "correct"},
    ]
    rows = {
        r["word_key"]: dict(r)
        for r in sw_db.execute(
            "SELECT * FROM sentence_word_stats WHERE language = 'ru'"
        ).fetchall()
    }
    assert rows["пройти"]["correct_count"] == 1 and rows["пройти"]["missed_count"] == 1
    assert rows["пройти"]["last_outcome"] == "correct"
    assert rows["к"]["correct_count"] == 1 and rows["к"]["substituted_count"] == 1
    # Historical slips still count as active slipping words (reinforcement still needed).
    after = sw_client.get("/api/languages/ru/sentence-words?only_mistakes=1").get_json()
    assert after["slipping"] == 2

    # Export includes persistent sentence-word evidence.
    export = sw_client.get("/api/export").get_json()
    exported = export["progress"]["sentence_word_stats"]
    assert len(exported) == 4
    assert {r["word_key"] for r in exported} == {"как", "пройти", "к", "вокзалу"}

    # Endpoint validation.
    assert sw_client.get("/api/languages/xx/sentence-words").status_code == 404
    for bad_limit in ("0", "201", "abc", "1.5"):
        r = sw_client.get(f"/api/languages/ru/sentence-words?limit={bad_limit}")
        assert r.status_code == 400 and r.get_json()["error"] == "invalid_limit"


def test_gap_evidence_prioritizes_slipping_sentence_next_run(sw_client, sw_db):
    res = _check(sw_client, "ru.gram.l4:1", "как я в вокзалу")
    assert res["correct"] is False

    payload = sw_client.get("/api/lessons/ru.l4/production?count=5").get_json()
    sentence_refs = [q["ref_id"] for q in payload["questions"] if q["type"] == "produce_sentence"]
    assert sentence_refs, payload
    assert "ru.gram.l4:1" in sentence_refs


def test_other_languages_do_not_leak_sentence_words(sw_client, sw_db):
    _check(sw_client, "ru.gram.l4:1", "как я в вокзалу")
    other = sw_client.get("/api/languages/it/sentence-words").get_json()
    assert other["total"] == 0 and other["slipping"] == 0 and other["words"] == []
