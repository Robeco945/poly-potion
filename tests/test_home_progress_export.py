from datetime import datetime, timezone

from helpers import answer_all_and_complete, event_count


def test_home_shape_on_fresh_app(client, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    home = client.get("/api/home").get_json()
    assert home["date"] == "2026-12-18"
    assert home["weekday"] == "fri"
    assert home["scheduled_language"] == "ru"
    assert home["main_language"] == "ru"
    assert home["language"]["name"] == "Russian"
    assert home["active_languages"] == ["it", "fi", "ru", "uk", "zh"]
    assert home["daily_minutes"] == 15
    assert home["streak"] == {"current": 0, "best": 0}
    assert home["minutes_today"] == 0
    assert home["due_count"] == 0
    assert home["last_session"] is None
    assert home["today_session"] is None
    assert home["onboarded"] is False


def test_home_after_session_completion(client, db, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    client.put("/api/settings", json={"daily_minutes": 5, "active_languages": ["it"]})
    assert client.post("/api/phrasebook/it.item.caffe/save").status_code == 200
    home = client.get("/api/home").get_json()
    assert home["due_count"] == 1

    session = client.post("/api/sessions/daily").get_json()
    assert session["language"] == "it"
    today_session = client.get("/api/home").get_json()["today_session"]
    assert today_session["id"] == session["id"]
    assert today_session["status"] == "in_progress"

    done = answer_all_and_complete(client, db, session)
    home = client.get("/api/home").get_json()
    assert home["minutes_today"] == done["minutes"] == 5.0
    assert home["streak"] == {"current": 1, "best": 1}
    assert home["due_count"] == 0
    assert home["last_session"]["id"] == session["id"]
    assert home["last_session"]["status"] == "completed"
    assert home["today_session"]["items_done"] == session["items_total"]
    assert home["today_session"]["xp"] == done["xp"]


def test_progress_payload(client, db, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    client.put("/api/settings", json={"daily_minutes": 5, "active_languages": ["it"]})
    client.post("/api/phrasebook/it.item.caffe/save")
    client.post("/api/phrasebook/it.item.buongiorno/favourite")
    assert client.post("/api/lessons/it.l1/progress", json={"action": "complete"}).status_code == 200

    session = client.post("/api/sessions/daily").get_json()
    done = answer_all_and_complete(client, db, session)
    assert done["minutes"] == 5.0

    data = client.get("/api/progress").get_json()
    assert data["date"] == "2026-12-18"
    assert data["streak"] == {"current": 1, "best": 1}
    assert [lang["code"] for lang in data["languages"]] == ["it", "fi", "ru", "uk", "zh"]
    it = data["languages"][0]
    assert it["xp"] > 0
    assert it["minutes"] == 5.0
    assert it["words_learned"] == 1
    assert it["items_total"] == 6
    assert it["mastery"] == round(1 / 6, 3)
    assert it["cards_total"] == 1
    assert it["cards_due"] == 0
    assert it["reviews"] == 1
    assert it["lessons_completed"] == 2
    assert it["lessons_total"] == 4
    assert it["sessions_completed"] == 1

    ru = data["languages"][2]
    assert ru["xp"] == 0
    assert ru["words_learned"] == 0
    assert ru["lessons_total"] == 1

    goal = data["daily_goal"]
    assert len(goal) == 14
    assert goal[-1] == {"date": "2026-12-18", "minutes": 5.0, "goal": 5, "met": True}
    assert goal[0]["date"] == "2026-12-05"
    assert all(entry["minutes"] == 0 for entry in goal[:-1])
    assert all(entry["met"] is False for entry in goal[:-1])

    forecast = data["review_forecast"]
    assert len(forecast) == 7
    assert [f["date"] for f in forecast] == [
        "2026-12-18",
        "2026-12-19",
        "2026-12-20",
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
    ]
    assert forecast[0]["count"] == 0  # card was graded good -> due tomorrow
    assert forecast[1]["count"] == 1
    assert sum(f["count"] for f in forecast) == 1

    recent = data["recent_sessions"]
    assert len(recent) == 1
    assert recent[0]["id"] == session["id"]
    assert recent[0]["status"] == "completed"
    assert recent[0]["minutes"] == 5.0
    assert recent[0]["items_done"] == recent[0]["items_total"]


def test_export_payload(client, db, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    client.put(
        "/api/settings",
        json={"daily_minutes": 20, "onboarded": True, "active_languages": ["it", "fi"]},
    )
    client.post("/api/phrasebook/it.item.caffe/save")
    client.post("/api/srs/srs:item:it.item.caffe/grade", json={"grade": "good"})
    client.post("/api/phrasebook/it.item.buongiorno/favourite")
    client.post("/api/lessons/it.l1/progress", json={"action": "complete"})
    session = client.post("/api/sessions/daily").get_json()
    answer_all_and_complete(client, db, session)
    with db:
        db.execute(
            "INSERT INTO chat_threads (id, language, scenario, title, engine_pref, created_at, updated_at) VALUES ('th1', 'it', 'famiglia', 'Famiglia a Squinzano', 'auto', '2026-12-18T10:00:00+00:00', '2026-12-18T10:00:00+00:00')"
        )
        db.execute(
            "INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at) VALUES ('m1', 'th1', 'user', 'Ciao!', NULL, '2026-12-18T10:00:00+00:00')"
        )

    resp = client.get("/api/export")
    assert resp.status_code == 200
    data = resp.get_json()
    assert set(data.keys()) == {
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
    assert data["app"] == "poly-potion"
    assert data["export_version"] == 1
    assert data["exported_at"] == "2026-12-18T10:00:00+00:00"
    assert data["settings"]["daily_minutes"] == 20
    assert data["settings"]["onboarded"] is True
    assert data["settings"]["active_languages"] == ["it", "fi"]

    assert len(data["srs"]["cards"]) == 1
    assert data["srs"]["cards"][0]["ref_id"] == "it.item.caffe"
    assert data["srs"]["cards"][0]["state"] == "review"
    assert len(data["srs"]["reviews"]) == 1
    assert data["srs"]["reviews"][0]["grade"] == "good"

    assert len(data["progress"]["lesson_progress"]) == 2
    assert {row["lesson_id"] for row in data["progress"]["lesson_progress"]} == {"it.l1", "it.l2"}
    assert len(data["progress"]["sessions"]) == 1
    exported_session = data["progress"]["sessions"][0]
    assert exported_session["id"] == session["id"]
    assert exported_session["status"] == "completed"
    assert len(exported_session["items"]) == session["items_total"]
    assert isinstance(exported_session["items"][0]["payload"], dict)
    types = {e["type"] for e in data["progress"]["events"]}
    assert {"srs_graded", "lesson_completed", "session_completed", "item_answered"} <= types

    assert data["phrasebook"]["favourites"] == ["it.item.buongiorno"]
    assert [t["id"] for t in data["chat"]["threads"]] == ["th1"]
    assert [m["id"] for m in data["chat"]["messages"]] == ["m1"]
    assert data["content_meta"]["seed_version"] == "test-1"


def test_export_on_fresh_app_has_empty_user_state(client):
    data = client.get("/api/export").get_json()
    assert data["srs"] == {"cards": [], "reviews": []}
    assert data["progress"]["lesson_progress"] == []
    assert data["progress"]["sessions"] == []
    assert data["progress"]["events"] == []
    assert data["phrasebook"]["favourites"] == []
    assert data["chat"] == {"threads": [], "messages": []}
    assert data["tutor_memory"] == []
