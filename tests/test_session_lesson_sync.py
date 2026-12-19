"""v2k: daily session ↔ lesson progress sync tests."""

from __future__ import annotations

import json
from pathlib import Path

from backend import db as dbmod
from backend.lessons import LESSON_XP
from backend.sessions import SESSION_BONUS_XP
from helpers import answer_for_item, copy_content, event_count, read_json, write_json

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"
NOW_ISO = "2026-12-18T10:00:00+00:00"


def _flat(outline: dict) -> dict[str, dict]:
    return {
        lesson["id"]: lesson
        for unit in outline["units"]
        for lesson in unit["lessons"]
    }


def set_active(client, *langs, daily_minutes=10):
    resp = client.put(
        "/api/settings", json={"active_languages": list(langs), "daily_minutes": daily_minutes}
    )
    assert resp.status_code == 200


def _answer(client, db, session: dict, items: list[dict]) -> None:
    for item in items:
        body = answer_for_item(db, item)
        resp = client.post(
            f"/api/sessions/{session['id']}/item/{item['seq']}/answer", json=body
        )
        assert resp.status_code == 200, resp.get_json()


def _insert_manual_session(db, session_id: str, item: dict) -> None:
    with db:
        db.execute(
            """
            INSERT INTO sessions
                (id, kind, language, date, status, daily_minutes, xp, minutes, started_at, created_at)
            VALUES (?, 'test', ?, '2026-12-18', 'in_progress', 5, 0, 0, ?, ?)
            """,
            (session_id, item["language"], NOW_ISO, NOW_ISO),
        )
        db.execute(
            """
            INSERT INTO session_items
                (session_id, seq, kind, ref_type, ref_id, language, payload, status, response, result)
            VALUES (?, 1, ?, ?, ?, ?, ?, 'pending', '{}', '{}')
            """,
            (
                session_id,
                item["kind"],
                item["ref_type"],
                item["ref_id"],
                item["language"],
                json.dumps(item.get("payload", {})),
            ),
        )


def test_daily_complete_syncs_lesson_completed_and_unlocks_next(client, db):
    set_active(client, "it", daily_minutes=2)
    session = client.post("/api/sessions/daily").get_json()
    assert [item["kind"] for item in session["items"]] == [
        "dialogue",
        "grammar",
        "quiz",
        "speak",
    ]
    sid = session["id"]

    before = _flat(client.get("/api/lessons?lang=it").get_json())
    assert before["it.l1"]["completed"] is False
    assert before["it.l1"]["progress"]["status"] == "not_started"
    assert before["it.l2"]["locked"] is True

    _answer(client, db, session, session["items"])
    xp_before = client.get(f"/api/sessions/{sid}").get_json()["xp"]

    done = client.post(f"/api/sessions/{sid}/complete", json={}).get_json()
    assert done["already_completed"] is False
    assert done["lessons_completed"] == ["it.l1"]
    assert done["xp"] == xp_before + SESSION_BONUS_XP
    assert done["xp"] != xp_before + SESSION_BONUS_XP + LESSON_XP

    progress = db.execute("SELECT * FROM lesson_progress WHERE lesson_id = 'it.l1'").fetchone()
    assert progress["status"] == "completed"
    assert progress["attempts"] == 1
    assert progress["started_at"] is not None
    assert progress["completed_at"] is not None
    assert progress["updated_at"] is not None

    events = db.execute(
        "SELECT * FROM events WHERE type = 'lesson_completed' ORDER BY id"
    ).fetchall()
    assert len(events) == 1
    event = events[0]
    assert event["language"] == "it"
    assert event["ref_type"] == "lesson"
    assert event["ref_id"] == "it.l1"
    assert event["xp"] == LESSON_XP
    assert event["date"] == "2026-12-18"

    after = _flat(client.get("/api/lessons?lang=it").get_json())
    assert after["it.l1"]["completed"] is True
    assert after["it.l1"]["progress"]["status"] == "completed"
    assert after["it.l2"]["locked"] is False
    assert after["it.l2"]["completed"] is False
    assert after["it.l2"]["progress"]["status"] == "not_started"

    detail = client.get("/api/lessons/it.l1").get_json()["lesson"]
    assert detail["completed"] is True
    assert detail["progress"]["status"] == "completed"

    prog = client.get("/api/progress").get_json()
    it_prog = next(lang for lang in prog["languages"] if lang["code"] == "it")
    assert it_prog["lessons_completed"] == 1
    assert it_prog["xp"] >= LESSON_XP

    again = client.post(f"/api/sessions/{sid}/complete", json={}).get_json()
    assert again["already_completed"] is True
    assert again["lessons_completed"] == []
    assert again["xp"] == done["xp"]
    assert event_count(db, "lesson_completed") == 1
    assert db.execute("SELECT COUNT(*) AS n FROM lesson_progress").fetchone()["n"] == 1


def test_answering_structural_item_sets_lesson_in_progress(client, db):
    set_active(client, "it", daily_minutes=2)
    session = client.post("/api/sessions/daily").get_json()
    first = session["items"][0]
    assert first["kind"] == "dialogue"

    resp = client.post(f"/api/sessions/{session['id']}/item/{first['seq']}/answer", json={})
    assert resp.status_code == 200

    row = db.execute("SELECT * FROM lesson_progress WHERE lesson_id = 'it.l1'").fetchone()
    assert row is not None
    assert row["status"] == "in_progress"
    assert row["attempts"] == 0
    assert row["started_at"] is not None
    assert row["updated_at"] is not None
    assert row["completed_at"] is None

    outline = _flat(client.get("/api/lessons?lang=it").get_json())
    l1 = outline["it.l1"]
    assert l1["completed"] is False
    assert l1["locked"] is False
    assert l1["progress"]["status"] == "in_progress"
    assert l1["progress"]["completed"] is False
    assert l1["progress"]["started_at"] is not None
    assert l1["progress"]["completed_at"] is None
    assert l1["progress"]["attempts"] == 0
    assert outline["it.l2"]["locked"] is True

    detail = client.get("/api/lessons/it.l1").get_json()["lesson"]
    assert detail["completed"] is False
    assert detail["progress"]["status"] == "in_progress"
    assert event_count(db, "lesson_completed") == 0


def test_finish_early_leaves_lesson_in_progress(client, db):
    set_active(client, "it", daily_minutes=2)
    session = client.post("/api/sessions/daily").get_json()
    _answer(client, db, session, [session["items"][0]])

    done = client.post(f"/api/sessions/{session['id']}/complete", json={}).get_json()
    assert done["already_completed"] is False
    assert done["lessons_completed"] == []
    assert done["items_skipped"] == 3

    row = db.execute("SELECT * FROM lesson_progress WHERE lesson_id = 'it.l1'").fetchone()
    assert row["status"] == "in_progress"
    assert row["attempts"] == 0
    assert row["completed_at"] is None
    assert event_count(db, "lesson_completed") == 0

    outline = _flat(client.get("/api/lessons?lang=it").get_json())
    assert outline["it.l1"]["completed"] is False
    assert outline["it.l1"]["progress"]["status"] == "in_progress"
    assert outline["it.l2"]["locked"] is True


def test_srs_only_session_never_touches_lesson_progress(client, db):
    assert client.post("/api/phrasebook/it.item.caffe/save").status_code == 200
    _insert_manual_session(
        db,
        "srs-only",
        {
            "kind": "srs",
            "ref_type": "srs_card",
            "ref_id": "srs:item:it.item.caffe",
            "language": "it",
            "payload": {"card_id": "srs:item:it.item.caffe"},
        },
    )
    resp = client.post("/api/sessions/srs-only/item/1/answer", json={"grade": "good"})
    assert resp.status_code == 200
    assert resp.get_json()["result"]["grade"] == "good"

    done = client.post("/api/sessions/srs-only/complete", json={}).get_json()
    assert done["lessons_completed"] == []
    assert db.execute("SELECT COUNT(*) AS n FROM lesson_progress").fetchone()["n"] == 0
    assert event_count(db, "lesson_completed") == 0
    outline = _flat(client.get("/api/lessons?lang=it").get_json())
    assert outline["it.l1"]["progress"]["status"] == "not_started"
    assert outline["it.l1"]["completed"] is False


def test_already_completed_lesson_not_double_awarded(client, db):
    set_active(client, "it", daily_minutes=2)
    assert client.post("/api/lessons/it.l1/progress", json={"action": "complete"}).status_code == 200
    assert event_count(db, "lesson_completed") == 1
    started_l1 = db.execute(
        "SELECT started_at FROM lesson_progress WHERE lesson_id = 'it.l1'"
    ).fetchone()["started_at"]

    # Answering a structural item for an already-completed lesson never downgrades it.
    _insert_manual_session(
        db,
        "review-l1",
        {"kind": "dialogue", "ref_type": "dialogue", "ref_id": "it.dlg.l1", "language": "it"},
    )
    assert client.post("/api/sessions/review-l1/item/1/answer", json={}).status_code == 200
    l1_row = db.execute("SELECT * FROM lesson_progress WHERE lesson_id = 'it.l1'").fetchone()
    assert l1_row["status"] == "completed"
    assert l1_row["attempts"] == 1
    assert l1_row["started_at"] == started_l1
    review_done = client.post("/api/sessions/review-l1/complete", json={}).get_json()
    assert review_done["lessons_completed"] == []
    assert event_count(db, "lesson_completed") == 1

    # Daily session now starts from the next lesson (it.l2).
    session = client.post("/api/sessions/daily").get_json()
    assert session["items"][0]["ref_type"] == "dialogue"
    assert session["items"][0]["ref_id"] == "it.dlg.l2"
    _answer(client, db, session, session["items"])
    done = client.post(f"/api/sessions/{session['id']}/complete", json={}).get_json()
    assert done["lessons_completed"] == ["it.l2"]

    events = db.execute(
        "SELECT ref_id, xp FROM events WHERE type = 'lesson_completed' ORDER BY id"
    ).fetchall()
    assert len(events) == 2
    assert [event["ref_id"] for event in events] == ["it.l1", "it.l2"]
    assert all(event["xp"] == LESSON_XP for event in events)
    assert db.execute(
        "SELECT COUNT(*) AS n FROM events WHERE type = 'lesson_completed' AND ref_id = 'it.l1'"
    ).fetchone()["n"] == 1
    rows = {
        row["lesson_id"]: row
        for row in db.execute("SELECT * FROM lesson_progress").fetchall()
    }
    assert rows["it.l1"]["status"] == "completed"
    assert rows["it.l1"]["attempts"] == 1
    assert rows["it.l2"]["status"] == "completed"
    assert rows["it.l2"]["attempts"] == 1

    outline = _flat(client.get("/api/lessons?lang=it").get_json())
    assert outline["it.l1"]["completed"] is True
    assert outline["it.l2"]["completed"] is True
    assert outline["it.l3"]["locked"] is False

    # Lessons-tab complete on the synced lesson is idempotent (no extra event/XP).
    tab = client.post("/api/lessons/it.l2/progress", json={"action": "complete"}).get_json()
    assert tab["already_completed"] is True
    assert tab["xp_gained"] == 0
    assert event_count(db, "lesson_completed") == 2


def test_mixed_done_lesson_items_with_skipped_srs_still_completes(client, db):
    set_active(client, "it", daily_minutes=3)
    assert client.post("/api/phrasebook/it.item.caffe/save").status_code == 200
    session = client.post("/api/sessions/daily").get_json()
    kinds = [item["kind"] for item in session["items"]]
    assert kinds[0] == "srs"
    assert kinds[1:] == ["dialogue", "grammar", "quiz", "speak", "write"]

    structural = [item for item in session["items"] if item["kind"] != "srs"]
    _answer(client, db, session, structural)

    done = client.post(f"/api/sessions/{session['id']}/complete", json={}).get_json()
    assert done["lessons_completed"] == ["it.l1"]
    assert done["items_skipped"] == 1
    assert event_count(db, "lesson_completed") == 1
    row = db.execute("SELECT * FROM lesson_progress WHERE lesson_id = 'it.l1'").fetchone()
    assert row["status"] == "completed"
    assert row["attempts"] == 1


def test_script_lesson_daily_completion_unlocks_next(make_app, tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    path = dest / "ru" / "pack.json"
    data = read_json(path)
    data["lessons"].append(
        {
            "id": "ru.l0",
            "unit_id": "ru.u1",
            "title": "Cyrillic basics",
            "subtitle": "Letters first",
            "type": "script",
            "cefr": "A0",
            "estimated_minutes": 6,
            "sort_order": 0,
        }
    )
    for module in data["script_modules"]:
        module["lesson_id"] = "ru.l0"
    for exercise in data["exercises"]:
        if exercise.get("lesson_id") == "ru.l1":
            exercise["lesson_id"] = "ru.l0"
    write_json(path, data)

    application = make_app(seed=True, content_dir=dest)
    client = application.test_client()
    set_active(client, "ru", daily_minutes=2)
    session = client.post("/api/sessions/daily").get_json()
    kinds = [item["kind"] for item in session["items"]]
    assert kinds[0] == "dialogue"
    assert "script" in kinds

    conn = dbmod.connect(application.config["DB_PATH"])
    try:
        _answer(client, conn, session, session["items"])
        before = _flat(client.get("/api/lessons?lang=ru").get_json())
        assert before["ru.l0"]["progress"]["status"] == "in_progress"
        assert before["ru.l1"]["locked"] is True

        done = client.post(f"/api/sessions/{session['id']}/complete", json={}).get_json()
        assert done["lessons_completed"] == ["ru.l0"]
        assert event_count(conn, "lesson_completed") == 1
        event = conn.execute("SELECT * FROM events WHERE type = 'lesson_completed'").fetchone()
        assert event["ref_id"] == "ru.l0"
        assert event["language"] == "ru"
        assert event["xp"] == LESSON_XP

        after = _flat(client.get("/api/lessons?lang=ru").get_json())
        assert after["ru.l0"]["completed"] is True
        assert after["ru.l0"]["progress"]["status"] == "completed"
        assert after["ru.l1"]["locked"] is False
        assert after["ru.l1"]["completed"] is False
        assert after["ru.l1"]["progress"]["status"] == "not_started"
    finally:
        conn.close()


def test_locked_lesson_session_item_stays_in_progress(client, db):
    set_active(client, "it", daily_minutes=10)
    _insert_manual_session(
        db,
        "locked-lesson",
        {"kind": "dialogue", "ref_type": "dialogue", "ref_id": "it.dlg.l2", "language": "it"},
    )
    assert client.post("/api/sessions/locked-lesson/item/1/answer", json={}).status_code == 200
    done = client.post("/api/sessions/locked-lesson/complete", json={}).get_json()
    assert done["lessons_completed"] == []

    row = db.execute("SELECT * FROM lesson_progress WHERE lesson_id = 'it.l2'").fetchone()
    assert row is not None
    assert row["status"] == "in_progress"
    assert row["completed_at"] is None
    assert event_count(db, "lesson_completed") == 0

    outline = _flat(client.get("/api/lessons?lang=it").get_json())
    l2 = outline["it.l2"]
    assert l2["locked"] is True
    assert l2["completed"] is False
    assert l2["progress"]["status"] == "in_progress"
    assert outline["it.l1"]["progress"]["status"] == "not_started"
