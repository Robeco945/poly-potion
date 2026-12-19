from backend.grading import check_exercise, grade_text_answer, normalize_text, strip_accents


def test_normalize_text_case_punctuation_whitespace():
    assert normalize_text("  Ciao,   COME stai?! ") == "ciao come stai"
    assert normalize_text("Un caffè, per favore.") == "un caffè per favore"
    assert normalize_text("L’acqua") == normalize_text("l'acqua")
    assert normalize_text("") == ""


def test_strip_accents_keeps_letters():
    assert strip_accents("caffè") == "caffe"
    assert strip_accents("Città") == "Citta"
    assert strip_accents("hyvää päivää") == "hyvaa paivaa"
    assert strip_accents("nǐ hǎo") == "ni hao"


def test_case_and_punctuation_insensitive():
    res = grade_text_answer("ciao come stai", "Ciao, come stai?")
    assert res["correct"] is True
    assert res["accent_hint"] is False
    assert res["near_miss"] is False
    assert res["matched"] == "Ciao, come stai?"

    res = grade_text_answer("  GRAZIE!! ", "Grazie")
    assert res["correct"] is True


def test_accent_mismatch_is_correct_with_hint():
    res = grade_text_answer("caffe", "caffè")
    assert res["correct"] is True
    assert res["accent_hint"] is True
    res = grade_text_answer("CAFFE", "caffè")
    assert res["correct"] is True
    assert res["accent_hint"] is True
    res = grade_text_answer("caffè", "caffè")
    assert res["correct"] is True
    assert res["accent_hint"] is False


def test_alternatives_accepted():
    res = grade_text_answer("io sono roberto", "Sono Roberto", ["Io sono Roberto"])
    assert res["correct"] is True
    assert res["matched"] == "Io sono Roberto"
    assert res["accent_hint"] is False


def test_near_miss_is_flagged_but_incorrect():
    res = grade_text_answer("Ciao come staii?", "Ciao, come stai?")
    assert res["correct"] is False
    assert res["near_miss"] is True
    assert res["accent_hint"] is False
    res = grade_text_answer("cita", "città")
    assert res["correct"] is False
    assert res["near_miss"] is True


def test_wrong_and_empty_answers():
    res = grade_text_answer("Arrivederci", "Ciao, come stai?")
    assert res["correct"] is False
    assert res["near_miss"] is False
    for empty in ("", "   ", None):
        res = grade_text_answer(empty, "Grazie")
        assert res["correct"] is False
        assert res["near_miss"] is False
        assert res["accent_hint"] is False


def test_multiple_choice_exact_key():
    exercise = {
        "type": "multiple_choice",
        "answer": "B",
        "alternatives": [],
        "explanation": "Because B is right.",
        "payload": {},
    }
    assert check_exercise(exercise, "B")["correct"] is True
    assert check_exercise(exercise, " B ")["correct"] is True
    assert check_exercise(exercise, "b")["correct"] is False
    assert check_exercise(exercise, "A")["correct"] is False
    res = check_exercise(exercise, "A")
    assert res["expected"] == "B"
    assert res["near_miss"] is False
    assert res["explanation"] == "Because B is right."


def test_check_endpoint_returns_expected_shape(client):
    resp = client.post("/api/exercises/it.ex.l1.fill/check", json={"answer": "Caffe"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["exercise_id"] == "it.ex.l1.fill"
    assert data["type"] == "fill_blank"
    assert data["correct"] is True
    assert data["accent_hint"] is True
    assert data["near_miss"] is False
    assert data["expected"] == "caffè"
    assert "accent" in data["explanation"].lower()
    assert data["expected_text"] is None


def test_check_endpoint_multiple_choice_and_write(client):
    data = client.post("/api/exercises/it.ex.l1.mc/check", json={"answer": "B"}).get_json()
    assert data["correct"] is True
    assert data["expected"] == "B"
    assert data["expected_text"] == "Hello / Hi"

    data = client.post("/api/exercises/it.ex.l1.mc/check", json={"answer": "A"}).get_json()
    assert data["correct"] is False
    assert data["expected_text"] == "Hello / Hi"

    data = client.post("/api/exercises/it.ex.l1.write/check", json={"answer": "come stai"}).get_json()
    assert data["correct"] is True
    assert data["expected"] == "Ciao, come stai?"


def test_check_endpoint_errors(client):
    assert client.post("/api/exercises/nope/check", json={"answer": "x"}).status_code == 404
    assert client.post("/api/exercises/it.ex.l1.mc/check", json={}).status_code == 400
    assert client.post("/api/exercises/it.ex.l1.mc/check", json={"answer": 3}).status_code == 400


def test_lesson_detail_never_leaks_answer_keys(client):
    resp = client.get("/api/lessons/it.l1")
    assert resp.status_code == 200
    lesson = resp.get_json()["lesson"]
    assert len(lesson["exercises"]) == 4
    for ex in lesson["exercises"]:
        assert set(ex.keys()) == {"id", "type", "prompt", "payload", "sort_order"}
        assert "answer" not in ex
        assert "alternatives" not in ex
        assert "explanation" not in ex
        assert "answer" not in ex["payload"]
        assert "explanation" not in ex["payload"]
    raw = resp.get_data(as_text=True)
    assert "Ciao, come stai?" not in raw
    assert "caffè" not in raw
    assert '"answer"' not in raw
    assert '"alternatives"' not in raw
    # Multiple choice choices are present for rendering
    mc = next(ex for ex in lesson["exercises"] if ex["id"] == "it.ex.l1.mc")
    assert [c["key"] for c in mc["payload"]["choices"]] == ["A", "B", "C"]
