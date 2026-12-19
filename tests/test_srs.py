from datetime import datetime, timedelta, timezone

from backend import clock, srs
from backend.srs import schedule_card


NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def new_card():
    return {"ease": 2.5, "interval_days": 0.0, "reps": 0, "lapses": 0, "state": "new"}


def review_card(interval=6.0, ease=2.5, reps=2, lapses=0):
    return {
        "ease": ease,
        "interval_days": interval,
        "reps": reps,
        "lapses": lapses,
        "state": "review",
    }


def test_new_card_intervals_follow_grade_order():
    again = schedule_card(new_card(), "again", NOW)
    hard = schedule_card(new_card(), "hard", NOW)
    good = schedule_card(new_card(), "good", NOW)
    easy = schedule_card(new_card(), "easy", NOW)

    assert again["interval_days"] == round(10 / 1440, 6)
    assert clock.parse_iso(again["due_at"]) == NOW + timedelta(minutes=10)
    assert again["state"] == "learning"
    assert again["lapses"] == 0

    assert hard["interval_days"] == round(30 / 1440, 6)
    assert clock.parse_iso(hard["due_at"]) == NOW + timedelta(minutes=30)
    assert hard["state"] == "learning"

    assert good["interval_days"] == 1.0
    assert clock.parse_iso(good["due_at"]) == NOW + timedelta(days=1)
    assert good["state"] == "review"
    assert good["reps"] == 1
    assert good["ease"] == 2.5

    assert easy["interval_days"] == 4.0
    assert clock.parse_iso(easy["due_at"]) == NOW + timedelta(days=4)
    assert easy["state"] == "review"
    assert easy["reps"] == 1
    assert easy["ease"] == 2.65

    assert again["interval_days"] < hard["interval_days"] < good["interval_days"] < easy["interval_days"]


def test_sm2_good_progression():
    card = new_card()
    first = schedule_card(card, "good", NOW)
    assert first["interval_days"] == 1.0
    second = schedule_card(review_card(interval=1.0, reps=1), "good", NOW)
    assert second["interval_days"] == 6.0
    assert second["reps"] == 2
    assert second["ease"] == 2.5
    third = schedule_card(review_card(interval=6.0, reps=2, ease=2.5), "good", NOW)
    assert third["interval_days"] == 15.0
    assert third["reps"] == 3
    assert third["ease"] == 2.5


def test_review_hard_good_easy_ordering_and_ease_changes():
    hard = schedule_card(review_card(interval=6.0), "hard", NOW)
    good = schedule_card(review_card(interval=6.0), "good", NOW)
    easy = schedule_card(review_card(interval=6.0), "easy", NOW)
    assert hard["interval_days"] < good["interval_days"] < easy["interval_days"]
    assert hard["ease"] == 2.35
    assert good["ease"] == 2.5
    assert easy["ease"] == 2.65
    assert hard["due_at"] < good["due_at"] < easy["due_at"]
    assert hard["reps"] == 3 and good["reps"] == 3 and easy["reps"] == 3


def test_review_again_resets_and_counts_lapse():
    again = schedule_card(review_card(interval=15.0, ease=2.5, reps=3), "again", NOW)
    assert again["lapses"] == 1
    assert again["reps"] == 0
    assert again["state"] == "relearning"
    assert again["interval_days"] == round(10 / 1440, 6)
    assert again["ease"] == 2.3
    assert clock.parse_iso(again["due_at"]) == NOW + timedelta(minutes=10)


def test_ease_bounds():
    ease = 2.5
    for _ in range(30):
        res = schedule_card(review_card(ease=ease), "again", NOW)
        ease = res["ease"]
    assert ease == 1.3
    ease = 2.5
    for _ in range(30):
        res = schedule_card(review_card(ease=ease), "easy", NOW)
        ease = res["ease"]
    assert ease == 3.5


def test_schedule_card_rejects_invalid_grade():
    try:
        schedule_card(new_card(), "perfect", NOW)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_grade_endpoint_updates_card_and_logs_review(client, db, set_now):
    set_now(NOW)
    resp = client.post("/api/phrasebook/it.item.caffe/save")
    assert resp.status_code == 200
    card_id = resp.get_json()["card_id"]
    card_row = db.execute("SELECT * FROM srs_cards WHERE id = ?", (card_id,)).fetchone()
    assert card_row["state"] == "new"
    assert clock.parse_iso(card_row["due_at"]) == NOW

    resp = client.post(f"/api/srs/{card_id}/grade", json={"grade": "good"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["grade"] == "good"
    card = data["card"]
    assert card["reps"] == 1
    assert card["state"] == "review"
    assert card["interval_days"] == 1.0
    assert clock.parse_iso(card["due_at"]) == NOW + timedelta(days=1)
    assert card["due_at_previous"] == clock.to_iso(NOW)

    reviews = db.execute("SELECT * FROM srs_reviews WHERE card_id = ?", (card_id,)).fetchall()
    assert len(reviews) == 1
    assert reviews[0]["grade"] == "good"
    assert reviews[0]["prev_state"] == "new"
    assert reviews[0]["new_state"] == "review"
    assert reviews[0]["new_interval_days"] == 1.0
    assert db.execute("SELECT COUNT(*) AS n FROM events WHERE type = 'srs_graded'").fetchone()["n"] == 1

    # Second grade moves to the 6-day step
    resp = client.post(f"/api/srs/{card_id}/grade", json={"grade": "good"})
    card = resp.get_json()["card"]
    assert card["reps"] == 2
    assert card["interval_days"] == 6.0
    assert clock.parse_iso(card["due_at"]) == NOW + timedelta(days=6)


def test_grade_endpoint_errors(client):
    resp = client.post("/api/srs/does-not-exist/grade", json={"grade": "good"})
    assert resp.status_code == 404
    resp = client.post("/api/phrasebook/it.item.caffe/save")
    card_id = resp.get_json()["card_id"]
    resp = client.post(f"/api/srs/{card_id}/grade", json={"grade": "perfect"})
    assert resp.status_code == 400
    resp = client.post(f"/api/srs/{card_id}/grade", json={})
    assert resp.status_code == 400


def test_due_ordering_main_language_first_and_limit(client, db, set_now):
    set_now(NOW)
    for item_id in ("it.item.buongiorno", "fi.item.kahvi", "ru.item.privet"):
        assert client.post(f"/api/phrasebook/{item_id}/save").status_code == 200

    # Friday main language is RU
    resp = client.get("/api/srs/due")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["main_language"] == "ru"
    assert data["total_due"] == 3
    assert data["returned"] == 3
    assert [c["language"] for c in data["cards"]][0] == "ru"
    assert {c["language"] for c in data["cards"]} == {"it", "fi", "ru"}

    # Limit keeps the main language card first
    data = client.get("/api/srs/due?limit=1").get_json()
    assert data["total_due"] == 3
    assert data["returned"] == 1
    assert data["cards"][0]["language"] == "ru"
    assert data["cards"][0]["front"] == "Привет"

    # When FI is main, FI card comes first
    client.put("/api/settings", json={"active_languages": ["fi"]})
    data = client.get("/api/srs/due").get_json()
    assert data["main_language"] == "fi"
    assert data["cards"][0]["language"] == "fi"

    # Non-main cards sorted by due_at then id
    data = client.get("/api/srs/due?lang=it").get_json()
    assert data["total_due"] == 1
    assert data["cards"][0]["id"] == "srs:item:it.item.buongiorno"


def test_due_cards_new_immediately_and_excluded_after_grading(client, db, set_now):
    set_now(NOW)
    client.post("/api/phrasebook/it.item.caffe/save")
    assert client.get("/api/srs/due").get_json()["total_due"] == 1
    card_id = "srs:item:it.item.caffe"
    client.post(f"/api/srs/{card_id}/grade", json={"grade": "good"})
    assert client.get("/api/srs/due").get_json()["total_due"] == 0

    # After the 1-day interval passes the card is due again
    set_now(NOW + timedelta(days=1, minutes=1))
    due = client.get("/api/srs/due").get_json()
    assert due["total_due"] == 1
    assert due["cards"][0]["id"] == card_id


def test_due_limit_validation(client):
    assert client.get("/api/srs/due?limit=0").status_code == 400
    assert client.get("/api/srs/due?limit=abc").status_code == 400
    assert client.get("/api/srs/due?lang=xx").status_code == 400
    assert client.get("/api/srs/due?limit=200").status_code == 200


def test_srs_pure_due_cards_sorting(db, set_now, app):
    set_now(NOW)
    from backend import db as dbmod
    from backend.schema import init_db

    conn = dbmod.connect(app.config["DB_PATH"])
    init_db(conn)
    try:
        now_iso = clock.to_iso(NOW)
        rows = [
            ("srs:item:it.item.caffe", "it", "item", "it.item.caffe", 0),
            ("srs:item:fi.item.kahvi", "fi", "item", "fi.item.kahvi", 0),
            ("srs:item:ru.item.privet", "ru", "item", "ru.item.privet", 0),
        ]
        for cid, lang, ref_type, ref_id, _ in rows:
            conn.execute(
                """
                INSERT INTO srs_cards (id, language, ref_type, ref_id, source, front, back, audio_text,
                                       ease, interval_days, due_at, reps, lapses, state, suspended, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'test', 'f', 'b', 'f', 2.5, 0, ?, 0, 0, 'new', 0, ?, ?)
                """,
                (cid, lang, ref_type, ref_id, now_iso, now_iso, now_iso),
            )
        conn.commit()
        cards = srs.due_cards(conn, NOW, main_language="it", limit=None)
        assert [c["language"] for c in cards] == ["it", "fi", "ru"]
        cards = srs.due_cards(conn, NOW, main_language="it", limit=2)
        assert [c["language"] for c in cards] == ["it", "fi"]
        cards = srs.due_cards(conn, NOW, main_language="zh", limit=None)
        assert [c["language"] for c in cards] == ["fi", "it", "ru"]  # tie-break by due_at then id
    finally:
        conn.close()
