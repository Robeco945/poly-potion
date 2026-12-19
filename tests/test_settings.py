from backend.schema import DEFAULT_ACTIVE_LANGUAGES, DEFAULT_SCHEDULE


def test_get_default_settings(client):
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["daily_minutes"] == 15
    assert data["active_languages"] == DEFAULT_ACTIVE_LANGUAGES
    assert data["schedule"] == DEFAULT_SCHEDULE
    assert data["tts_rate"] == 0.9
    assert data["ai_engine"] == "auto"
    assert data["onboarded"] is False


def test_put_partial_settings_persists(client):
    resp = client.put("/api/settings", json={"daily_minutes": 25, "onboarded": True})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["daily_minutes"] == 25
    assert data["onboarded"] is True
    assert data["active_languages"] == DEFAULT_ACTIVE_LANGUAGES

    again = client.get("/api/settings").get_json()
    assert again["daily_minutes"] == 25
    assert again["onboarded"] is True


def test_put_multiple_settings_with_schedule_merge(client):
    resp = client.put(
        "/api/settings",
        json={
            "active_languages": ["it", "fi"],
            "schedule": {"fri": "fi", "mon": "fi"},
            "tts_rate": 1.1,
            "ai_engine": "ollama",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["active_languages"] == ["it", "fi"]
    assert data["schedule"]["fri"] == "fi"
    assert data["schedule"]["mon"] == "fi"
    assert data["schedule"]["tue"] == "fi"
    assert data["schedule"]["wed"] == "it"
    assert data["tts_rate"] == 1.1
    assert data["ai_engine"] == "ollama"


def test_validation_errors_reject_and_leave_settings_unchanged(client):
    before = client.get("/api/settings").get_json()
    bad_payloads = [
        {"daily_minutes": 0},
        {"daily_minutes": 181},
        {"daily_minutes": "15"},
        {"daily_minutes": True},
        {"daily_minutes": 12.5},
        {"active_languages": []},
        {"active_languages": ["it", "xx"]},
        {"active_languages": ["it", "it"]},
        {"active_languages": "it"},
        {"schedule": {"funday": "it"}},
        {"schedule": {"mon": "xx"}},
        {"schedule": "mon-it"},
        {"tts_rate": 0.4},
        {"tts_rate": 2.5},
        {"tts_rate": True},
        {"ai_engine": "gpt"},
        {"onboarded": "yes"},
        {"unknown_key": 1},
    ]
    for payload in bad_payloads:
        resp = client.put("/api/settings", json=payload)
        assert resp.status_code == 400, payload
        body = resp.get_json()
        assert body["error"] == "validation_error"
        assert body["messages"]
    after = client.get("/api/settings").get_json()
    assert after["daily_minutes"] == before["daily_minutes"]
    assert after["active_languages"] == before["active_languages"]
    assert after["schedule"] == before["schedule"]


def test_put_requires_json_object(client):
    resp = client.put("/api/settings", data="not json", content_type="application/json")
    assert resp.status_code == 400
    resp = client.put("/api/settings", json=[1, 2, 3])
    assert resp.status_code == 400
