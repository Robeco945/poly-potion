import json
from datetime import datetime, timedelta, timezone

from backend import clock
from backend.sessions import EST_SECONDS, SESSION_BONUS_XP, XP_CORRECT, XP_INCORRECT
from helpers import answer_all_and_complete, event_count


def set_active(client, *langs, daily_minutes=None):
    payload = {"active_languages": list(langs)}
    if daily_minutes is not None:
        payload["daily_minutes"] = daily_minutes
    resp = client.put("/api/settings", json=payload)
    assert resp.status_code == 200


def test_daily_session_it_mix_order_and_budget(client):
    set_active(client, "it", daily_minutes=15)
    resp = client.post("/api/sessions/daily")
    assert resp.status_code == 200
    session = resp.get_json()
    assert session["language"] == "it"
    assert session["date"] == "2026-12-18"
    assert session["status"] == "in_progress"
    assert session["daily_minutes"] == 15
    kinds = [i["kind"] for i in session["items"]]
    assert kinds[:5] == ["dialogue", "grammar", "quiz", "speak", "write"]
    assert "write" in kinds
    assert "script" not in kinds
    est_total = sum(EST_SECONDS[k] for k in kinds)
    assert est_total <= 15 * 60
    assert session["items_total"] == len(session["items"])
    assert [i["seq"] for i in session["items"]] == list(range(1, len(session["items"]) + 1))
    assert session["next_seq"] == 1
    # no answer keys leak into session payloads
    raw = resp.get_data(as_text=True)
    assert '"answer":' not in raw.replace('"answer": ""', "")
    assert "correct'\": true" not in raw


def test_daily_session_fi_mix(client):
    set_active(client, "fi", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    assert session["language"] == "fi"
    kinds = [i["kind"] for i in session["items"]]
    assert kinds[:5] == ["dialogue", "grammar", "quiz", "speak", "write"]
    assert all(i["language"] == "fi" for i in session["items"])
    assert session["items"][0]["payload"]["mode"] == "dialogue"


def test_ru_uk_zh_separate_days(client, set_now):
    days = {"ru": (2026, 12, 18), "uk": (2026, 12, 15), "zh": (2026, 12, 19)}
    for lang, (y, m, d) in days.items():
        set_now(datetime(y, m, d, 10, 0, tzinfo=timezone.utc))
        set_active(client, lang, daily_minutes=10)
        session = client.post("/api/sessions/daily").get_json()
        assert session["language"] == lang
        kinds = [i["kind"] for i in session["items"]]
        assert kinds[:4] == ["dialogue", "grammar", "quiz", "speak"], (lang, kinds)
        assert "write" not in kinds, (lang, kinds)
        assert "script" not in kinds, (lang, kinds)
        assert all(
            i["payload"].get("exercise_type") != "write_short"
            for i in session["items"]
            if i["kind"] == "quiz"
        )
        assert sum(EST_SECONDS[k] for k in kinds) <= 10 * 60


def test_budget_scales_srs_and_respects_minutes(client, set_now, db):
    # Save all 12 phrasebook items as due SRS cards
    items = client.get("/api/phrasebook").get_json()["items"]
    assert len(items) == 12
    for item in items:
        assert client.post(f"/api/phrasebook/{item['id']}/save").status_code == 200

    set_active(client, "it", daily_minutes=5)
    small = client.post("/api/sessions/daily").get_json()
    kinds_small = [i["kind"] for i in small["items"]]
    assert sum(EST_SECONDS[k] for k in kinds_small) <= 5 * 60
    srs_small = kinds_small.count("srs")
    assert srs_small == 4
    assert kinds_small[:srs_small] == ["srs"] * 4
    # strict per-language sessions include only the session language's cards
    srs_langs_small = [i["language"] for i in small["items"][:srs_small]]
    assert set(srs_langs_small) == {"it"}

    # 3 minutes budget is respected too (new day -> new session)
    set_now(datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc))
    assert client.put(
        "/api/settings", json={"active_languages": ["it"], "daily_minutes": 3}
    ).status_code == 200
    three = client.post("/api/sessions/daily").get_json()
    kinds_three = [i["kind"] for i in three["items"]]
    assert sum(EST_SECONDS[k] for k in kinds_three) <= 3 * 60
    assert kinds_three[0] == "srs"

    # 15-minute session next day is bigger than the 5-minute one
    set_now(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc))
    client.put("/api/settings", json={"active_languages": ["it"], "daily_minutes": 15})
    big = client.post("/api/sessions/daily").get_json()
    kinds_big = [i["kind"] for i in big["items"]]
    assert len(kinds_big) > len(kinds_small)
    assert sum(EST_SECONDS[k] for k in kinds_big) <= 15 * 60
    assert kinds_big[:4] == ["srs"] * 4
    assert all(i["language"] == "it" for i in big["items"])
    assert "dialogue" in kinds_big and "write" in kinds_big


def test_daily_exercises_rotate_via_question_history(client, db, set_now):
    set_active(client, "it", daily_minutes=5)
    day1 = client.post("/api/sessions/daily", json={"lang": "it"}).get_json()
    day1_ex = {i["ref_id"] for i in day1["items"] if i["ref_type"] == "exercise"}
    assert day1_ex
    rows = db.execute(
        "SELECT scope, ref_id, last_served_at, seen_count FROM question_history"
    ).fetchall()
    assert {r["scope"] for r in rows} == {"daily:it"}
    assert {r["ref_id"] for r in rows} == {f"exercise:{ex}" for ex in day1_ex}
    assert all(
        r["last_served_at"] == "2026-12-18T10:00:00+00:00" and r["seen_count"] == 1
        for r in rows
    )

    # Resuming the same day's session does not re-serve or bump history.
    resumed = client.post("/api/sessions/daily", json={"lang": "it"}).get_json()
    assert resumed["id"] == day1["id"]
    counts = [r["seen_count"] for r in db.execute("SELECT seen_count FROM question_history")]
    assert counts and all(c == 1 for c in counts)

    # The next day prefers never-served exercises instead of the same first items.
    set_now(datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc))
    day2 = client.post("/api/sessions/daily", json={"lang": "it"}).get_json()
    day2_ex = {i["ref_id"] for i in day2["items"] if i["ref_type"] == "exercise"}
    assert day2_ex - day1_ex, "daily extras repeated the same exercises on day 2"
    seen_scope = {
        r["ref_id"]: r["seen_count"]
        for r in db.execute("SELECT ref_id, seen_count FROM question_history WHERE scope = 'daily:it'")
    }
    assert set(seen_scope) == {f"exercise:{ex}" for ex in day1_ex | day2_ex}
    for ex in day2_ex:
        assert seen_scope[f"exercise:{ex}"] >= 1


def test_tiny_budget_one_minute(client):
    set_active(client, "it", daily_minutes=1)
    session = client.post("/api/sessions/daily").get_json()
    kinds = [i["kind"] for i in session["items"]]
    assert sum(EST_SECONDS[k] for k in kinds) <= 60
    assert kinds[0] == "dialogue"


def test_partial_progress_and_resume(client, db):
    set_active(client, "it", daily_minutes=10)
    first = client.post("/api/sessions/daily").get_json()
    sid = first["id"]
    assert [i["kind"] for i in first["items"][:2]] == ["dialogue", "grammar"]

    resp = client.post(f"/api/sessions/{sid}/item/1/answer", json={})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["item"]["status"] == "done"
    assert data["result"] == {"seen": True}
    assert data["session"]["next_seq"] == 2
    assert data["session"]["current_index"] == 2
    assert data["session"]["items_done"] == 1

    resp = client.post(f"/api/sessions/{sid}/item/2/answer", json={})
    assert resp.status_code == 200
    assert resp.get_json()["session"]["next_seq"] == 3

    # Re-answering a done item is rejected
    assert client.post(f"/api/sessions/{sid}/item/1/answer", json={}).status_code == 409

    # Starting again resumes the same session with progress intact
    resumed = client.post("/api/sessions/daily").get_json()
    assert resumed["id"] == sid
    assert resumed["items"][0]["status"] == "done"
    assert resumed["items"][1]["status"] == "done"
    assert resumed["items"][2]["status"] == "pending"
    assert resumed["next_seq"] == 3
    assert resumed["items_done"] == 2

    fetched = client.get(f"/api/sessions/{sid}").get_json()
    assert fetched["id"] == sid
    assert fetched["next_seq"] == 3
    assert fetched["items"][1]["kind"] == "grammar"


def test_answering_quiz_grades_and_awards_xp(client, db):
    set_active(client, "it", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    sid = session["id"]
    quiz_item = next(i for i in session["items"] if i["kind"] == "quiz")
    ex_id = quiz_item["payload"]["exercise_id"]
    assert quiz_item["payload"]["exercise_type"] in ("multiple_choice", "fill_blank")
    answer_row = db.execute("SELECT answer FROM exercises WHERE id = ?", (ex_id,)).fetchone()
    correct_answer = answer_row["answer"]

    # Wrong answer
    wrong = "Z" if correct_answer != "Z" else "Y"
    resp = client.post(
        f"/api/sessions/{sid}/item/{quiz_item['seq']}/answer", json={"answer": wrong}
    )
    assert resp.status_code == 200
    result = resp.get_json()["result"]
    assert result["correct"] is False
    assert result["expected"] == correct_answer
    assert result["explanation"]
    assert resp.get_json()["session"]["xp"] == XP_INCORRECT

    # Correct answer on another quiz or fill item
    next_quiz = next(
        (
            i
            for i in session["items"]
            if i["kind"] == "quiz" and i["seq"] != quiz_item["seq"]
        ),
        None,
    )
    if next_quiz is not None:
        ex2 = next_quiz["payload"]["exercise_id"]
        ans2 = db.execute("SELECT answer FROM exercises WHERE id = ?", (ex2,)).fetchone()["answer"]
        resp = client.post(
            f"/api/sessions/{sid}/item/{next_quiz['seq']}/answer", json={"answer": ans2}
        )
        assert resp.get_json()["result"]["correct"] is True
        assert resp.get_json()["session"]["xp"] == XP_INCORRECT + XP_CORRECT

    events = db.execute("SELECT type, xp, language, ref_type, ref_id FROM events WHERE type = 'item_answered'").fetchall()
    assert len(events) >= 1
    assert all(e["language"] == "it" for e in events)


def test_answering_speak_and_srs_item(client, db, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    assert client.post("/api/phrasebook/it.item.caffe/save").status_code == 200
    set_active(client, "it", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    sid = session["id"]
    first = session["items"][0]
    assert first["kind"] == "srs"
    assert first["payload"]["card_id"] == "srs:item:it.item.caffe"
    assert first["payload"]["front"] == "caffè"
    assert first["payload"]["back"] == "coffee"

    resp = client.post(f"/api/sessions/{sid}/item/{first['seq']}/answer", json={"grade": "good"})
    assert resp.status_code == 200
    result = resp.get_json()["result"]
    assert result["grade"] == "good"
    assert result["interval_days"] == 1.0
    assert resp.get_json()["session"]["xp"] == 2
    assert card_row_state(db, "srs:item:it.item.caffe") == "review"
    assert event_count(db, "srs_graded") == 1

    speak = next(i for i in session["items"] if i["kind"] == "speak")
    resp = client.post(
        f"/api/sessions/{sid}/item/{speak['seq']}/answer",
        json={"score": 82, "self_rating": 2, "transcript": "Buongiorno"},
    )
    assert resp.status_code == 200
    result = resp.get_json()["result"]
    assert result == {"score": 82.0, "passed": True, "self_rating": 2, "transcript": "Buongiorno"}

    # invalid speak inputs
    # (use a fresh day to get a fresh session)
    assert client.get(f"/api/sessions/{sid}").status_code == 200


def test_speak_validation_errors(client):
    set_active(client, "it", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    speak = next(i for i in session["items"] if i["kind"] == "speak")
    sid = session["id"]
    assert client.post(f"/api/sessions/{sid}/item/{speak['seq']}/answer", json={"score": 150}).status_code == 400
    assert client.post(f"/api/sessions/{sid}/item/{speak['seq']}/answer", json={"self_rating": 0}).status_code == 400
    assert client.post(f"/api/sessions/{sid}/item/{speak['seq']}/answer", json={"self_rating": "good"}).status_code == 400
    assert client.post(f"/api/sessions/{sid}/item/{speak['seq']}/answer", json={"transcript": 5}).status_code == 400
    resp = client.post(f"/api/sessions/{sid}/item/{speak['seq']}/answer", json={})
    assert resp.status_code == 200
    assert resp.get_json()["result"]["score"] is None


def card_row_state(db, card_id):
    return db.execute("SELECT state FROM srs_cards WHERE id = ?", (card_id,)).fetchone()["state"]


def test_complete_skips_pending_and_computes_minutes_idempotently(client, db):
    set_active(client, "it", daily_minutes=10)
    session = client.post("/api/sessions/daily").get_json()
    sid = session["id"]
    # Answer dialogue (45s) + grammar (30s) + quiz (20s) = 95s -> 2 minutes
    for seq in (1, 2):
        assert client.post(f"/api/sessions/{sid}/item/{seq}/answer", json={}).status_code == 200
    quiz = next(i for i in session["items"] if i["kind"] == "quiz")
    ex_id = quiz["payload"]["exercise_id"]
    ans = db.execute("SELECT answer FROM exercises WHERE id = ?", (ex_id,)).fetchone()["answer"]
    assert client.post(f"/api/sessions/{sid}/item/{quiz['seq']}/answer", json={"answer": ans}).status_code == 200

    resp = client.post(f"/api/sessions/{sid}/complete", json={})
    assert resp.status_code == 200
    done = resp.get_json()
    assert done["status"] == "completed"
    assert done["already_completed"] is False
    assert done["minutes"] == 2.0
    assert done["items_done"] == 3
    assert done["items_skipped"] == done["items_total"] - 3
    assert done["next_seq"] is None
    assert done["current_index"] == 0
    assert done["streak"] == {"current": 1, "best": 1}
    assert event_count(db, "session_completed") == 1
    ev = db.execute("SELECT * FROM events WHERE type = 'session_completed'").fetchone()
    assert ev["date"] == "2026-12-18"
    assert ev["minutes"] == 2.0
    assert ev["language"] == "it"
    assert ev["xp"] == SESSION_BONUS_XP

    xp_after_first = done["xp"]
    # Idempotent repeat
    resp = client.post(f"/api/sessions/{sid}/complete", json={})
    again = resp.get_json()
    assert again["already_completed"] is True
    assert again["minutes"] == 2.0
    assert again["xp"] == xp_after_first
    assert again["streak"] == {"current": 1, "best": 1}
    assert event_count(db, "session_completed") == 1

    # Cannot answer items after completion
    resp = client.post(f"/api/sessions/{sid}/item/3/answer", json={})
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "session_completed"

    # New session same day is not created: POST daily returns the completed session
    same = client.post("/api/sessions/daily").get_json()
    assert same["id"] == sid
    assert same["status"] == "completed"


def test_streak_across_days(client, set_now, db):
    set_active(client, "it", daily_minutes=5)

    # Day 1: Friday 18/12
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    s1 = client.post("/api/sessions/daily").get_json()
    done = answer_all_and_complete(client, db, s1)
    assert done["streak"] == {"current": 1, "best": 1}

    # Day 2: Saturday 19/12
    set_now(datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc))
    s2 = client.post("/api/sessions/daily").get_json()
    assert s2["id"] != s1["id"]
    assert s2["date"] == "2026-12-19"
    done = answer_all_and_complete(client, db, s2)
    assert done["streak"] == {"current": 2, "best": 2}

    # Day 3: Sunday 20/12, not done yet -> current streak stays alive through yesterday
    set_now(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc))
    home = client.get("/api/home").get_json()
    assert home["date"] == "2026-12-20"
    assert home["streak"] == {"current": 2, "best": 2}
    assert home["last_session"]["date"] == "2026-12-19"
    assert home["today_session"] is None

    # Day 4: Monday 21/12, missed Sunday -> current resets, best preserved
    set_now(datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc))
    home = client.get("/api/home").get_json()
    assert home["streak"] == {"current": 0, "best": 2}
    s4 = client.post("/api/sessions/daily").get_json()
    assert s4["language"] == "it"  # only active language
    done = answer_all_and_complete(client, db, s4)
    assert done["streak"] == {"current": 1, "best": 2}
    assert client.get("/api/progress").get_json()["streak"] == {"current": 1, "best": 2}


def test_streak_uses_helsinki_date(client, set_now, db):
    set_active(client, "it", daily_minutes=5)
    # 23:30 UTC on 18/12 is 01:30 on 19/12 in Helsinki
    set_now(datetime(2026, 12, 18, 23, 30, tzinfo=timezone.utc))
    session = client.post("/api/sessions/daily").get_json()
    assert session["date"] == "2026-12-19"
    done = answer_all_and_complete(client, db, session)
    assert done["streak"] == {"current": 1, "best": 1}
    # 21:30 UTC on 01/07 is 00:30 on 02/07 in Helsinki (summer time UTC+3)
    assert clock.local_date_for(datetime(2026, 7, 1, 21, 30, tzinfo=timezone.utc)) == "2026-07-02"
    assert clock.local_date_for(datetime(2026, 7, 1, 20, 30, tzinfo=timezone.utc)) == "2026-07-01"


def test_session_errors(client):
    assert client.get("/api/sessions/nope").status_code == 404
    assert client.post("/api/sessions/nope/complete").status_code == 404
    assert client.post("/api/sessions/nope/item/1/answer", json={}).status_code == 404

    set_active(client, "it", daily_minutes=5)
    session = client.post("/api/sessions/daily").get_json()
    sid = session["id"]
    assert client.post(f"/api/sessions/{sid}/item/999/answer", json={}).status_code == 404
    srs_item = next((i for i in session["items"] if i["kind"] == "srs"), None)
    if srs_item:
        assert client.post(f"/api/sessions/{sid}/item/{srs_item['seq']}/answer", json={"grade": "bad"}).status_code == 400
    resp = client.post(
        f"/api/sessions/{sid}/item/1/answer",
        data=json.dumps([1]),
        content_type="application/json",
    )
    assert resp.status_code == 400
