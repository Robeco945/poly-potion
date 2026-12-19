def _lessons_by_id(outline_units):
    result = {}
    for unit in outline_units:
        for lesson in unit["lessons"]:
            result[lesson["id"]] = lesson
    return result


def test_outline_all_languages_and_first_lesson_unlocked(client):
    data = client.get("/api/lessons").get_json()
    assert [lang["code"] for lang in data["languages"]] == ["it", "fi", "ru", "uk", "zh"]
    for lang in data["languages"]:
        lessons = [l for u in lang["units"] for l in u["lessons"]]
        assert lessons, lang["code"]
        assert lessons[0]["locked"] is False
        assert lessons[0]["completed"] is False
        assert all(l["locked"] is True for l in lessons[1:])


def test_outline_for_single_language_order_and_locks(client):
    data = client.get("/api/lessons?lang=it").get_json()
    assert data["code"] == "it"
    assert [u["id"] for u in data["units"]] == ["it.u1", "it.u2", "it.u3"]
    lessons = _lessons_by_id(data["units"])
    assert list(lessons.keys()) == ["it.l1", "it.l2", "it.l3", "it.l4"]
    assert lessons["it.l1"]["locked"] is False
    assert lessons["it.l2"]["locked"] is True
    assert lessons["it.l3"]["locked"] is True
    assert lessons["it.l4"]["locked"] is True
    assert lessons["it.l1"]["progress"]["status"] == "not_started"


def test_outline_unknown_language(client):
    assert client.get("/api/lessons?lang=xx").status_code == 404


def test_lesson_detail_shape(client):
    resp = client.get("/api/lessons/it.l1")
    assert resp.status_code == 200
    lesson = resp.get_json()["lesson"]
    assert lesson["id"] == "it.l1"
    assert lesson["language"] == "it"
    assert lesson["unit_title"] == "Primi passi"
    assert lesson["locked"] is False
    assert lesson["completed"] is False
    assert len(lesson["dialogues"]) == 1
    dlg = lesson["dialogues"][0]
    assert dlg["id"] == "it.dlg.l1"
    assert len(dlg["lines"]) == 2
    assert dlg["lines"][0]["target"] == "Ciao! Come ti chiami?"
    assert dlg["lines"][0]["translation"] == "Hi! What's your name?"
    assert [i["id"] for i in lesson["items"]] == ["it.item.ciao"]
    assert lesson["items"][0]["tags"] == ["greeting"]
    assert len(lesson["grammar_points"]) == 1
    assert lesson["grammar_points"][0]["examples"][0]["target"] == "Sono Roberto."
    assert [e["type"] for e in lesson["exercises"]] == [
        "multiple_choice",
        "fill_blank",
        "write_short",
        "speak",
    ]
    assert lesson["script_modules"] == []


def test_ru_lesson_has_script_module_and_no_write_exercise(client):
    resp = client.get("/api/lessons/ru.l1")
    assert resp.status_code == 200
    lesson = resp.get_json()["lesson"]
    assert lesson["type"] == "speaking_pack"
    assert lesson["phrase_pack"]["id"] == "ru.pack.greetings"
    assert lesson["script_modules"][0]["id"] == "ru.script.cyrillic"
    assert lesson["items"][0]["romanization"] == "privet"
    assert "write_short" not in [e["type"] for e in lesson["exercises"]]
    assert "speak" in [e["type"] for e in lesson["exercises"]]


def test_locked_lesson_detail_and_progress_forbidden(client):
    assert client.get("/api/lessons/it.l2").status_code == 403
    resp = client.post("/api/lessons/it.l2/progress", json={"action": "complete"})
    assert resp.status_code == 403
    assert resp.get_json()["error"] == "lesson_locked"


def test_complete_lesson_unlocks_next_and_is_idempotent(client, db):
    resp = client.post("/api/lessons/it.l1/progress", json={"action": "complete"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data == {
        "lesson_id": "it.l1",
        "completed": True,
        "already_completed": False,
        "xp_gained": 50,
        "next_lesson_id": "it.l2",
    }

    outline = _lessons_by_id(client.get("/api/lessons?lang=it").get_json()["units"])
    assert outline["it.l1"]["completed"] is True
    assert outline["it.l1"]["locked"] is False
    assert outline["it.l1"]["progress"]["status"] == "completed"
    assert outline["it.l2"]["locked"] is False
    assert outline["it.l3"]["locked"] is True

    # Detail is now accessible
    assert client.get("/api/lessons/it.l2").status_code == 200

    # Idempotent repeat: no second event / xp
    resp = client.post("/api/lessons/it.l1/progress", json={"action": "complete"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["already_completed"] is True
    assert data["xp_gained"] == 0
    assert data["next_lesson_id"] == "it.l2"
    assert db.execute("SELECT COUNT(*) AS n FROM events WHERE type = 'lesson_completed'").fetchone()["n"] == 1
    assert db.execute("SELECT SUM(xp) AS xp FROM events WHERE type = 'lesson_completed'").fetchone()["xp"] == 50

    # Unlock chain across units
    assert client.post("/api/lessons/it.l2/progress", json={"action": "complete"}).get_json()["next_lesson_id"] == "it.l3"
    assert client.post("/api/lessons/it.l3/progress", json={"action": "complete"}).get_json()["next_lesson_id"] == "it.l4"
    last = client.post("/api/lessons/it.l4/progress", json={"action": "complete"}).get_json()
    assert last["next_lesson_id"] is None
    outline = _lessons_by_id(client.get("/api/lessons?lang=it").get_json()["units"])
    assert all(l["completed"] for l in outline.values())

    # Other language tracks are independent
    fi_outline = _lessons_by_id(client.get("/api/lessons?lang=fi").get_json()["units"])
    assert fi_outline["fi.l1"]["locked"] is False
    assert fi_outline["fi.l2"]["locked"] is True


def test_lesson_progress_errors(client):
    assert client.post("/api/lessons/nope/progress", json={"action": "complete"}).status_code == 404
    assert client.post("/api/lessons/it.l1/progress", json={"action": "start"}).status_code == 400
    assert client.post("/api/lessons/it.l1/progress", json={}).status_code == 400
    assert client.get("/api/lessons/nope").status_code == 404
