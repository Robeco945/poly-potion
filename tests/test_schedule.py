from datetime import datetime, timezone

from backend import clock, schedule
from backend.schema import DEFAULT_ACTIVE_LANGUAGES, DEFAULT_SCHEDULE


def test_default_week_schedule_all_seven_days():
    expected = {
        "mon": "it",
        "tue": "fi",
        "wed": "it",
        "thu": "fi",
        "fri": "ru",
        "sat": "zh",
        "sun": "uk",
    }
    assert DEFAULT_SCHEDULE == expected
    active = list(DEFAULT_ACTIVE_LANGUAGES)
    for day, lang in expected.items():
        result = schedule.resolve_main_language(DEFAULT_SCHEDULE, active, day)
        assert result["main_language"] == lang
        assert result["scheduled_language"] == lang
        assert result["fallback"] is False


def test_inactive_language_falls_back_to_next_active_in_map_order():
    # Friday schedules Russian; only IT/FI active -> next active in week order is Monday (IT)
    result = schedule.resolve_main_language(DEFAULT_SCHEDULE, ["it", "fi"], "fri")
    assert result == {"scheduled_language": "ru", "main_language": "it", "fallback": True}

    # Monday schedules IT; only FI/RU active -> Tuesday (FI)
    result = schedule.resolve_main_language(DEFAULT_SCHEDULE, ["fi", "ru"], "mon")
    assert result == {"scheduled_language": "it", "main_language": "fi", "fallback": True}

    # Saturday schedules ZH; only UK active -> Sunday (UK)
    result = schedule.resolve_main_language(DEFAULT_SCHEDULE, ["uk"], "sat")
    assert result == {"scheduled_language": "zh", "main_language": "uk", "fallback": True}

    # Wraparound: Sunday schedules UK; only IT active -> Monday (IT)
    result = schedule.resolve_main_language(DEFAULT_SCHEDULE, ["it"], "sun")
    assert result == {"scheduled_language": "uk", "main_language": "it", "fallback": True}


def test_single_active_language_always_main():
    for day in clock.WEEKDAYS:
        for lang in DEFAULT_ACTIVE_LANGUAGES:
            result = schedule.resolve_main_language(DEFAULT_SCHEDULE, [lang], day)
            assert result["main_language"] == lang


def test_custom_schedule_respected():
    custom = {
        "mon": "fi",
        "tue": "fi",
        "wed": "it",
        "thu": "it",
        "fri": "zh",
        "sat": "ru",
        "sun": "uk",
    }
    result = schedule.resolve_main_language(custom, DEFAULT_ACTIVE_LANGUAGES, "wed")
    assert result["main_language"] == "it"
    assert result["fallback"] is False


def test_main_language_for_date_uses_helsinki_date():
    # 2026-12-18 23:30 UTC is Saturday 01:30 in Helsinki -> Saturday schedules ZH
    late_utc = datetime(2026, 12, 18, 23, 30, tzinfo=timezone.utc)
    local = clock.local_date_for(late_utc)
    assert local == "2026-12-19"
    result = schedule.main_language_for_date(DEFAULT_SCHEDULE, list(DEFAULT_ACTIVE_LANGUAGES), local)
    assert result["weekday"] == "sat"
    assert result["main_language"] == "zh"


def test_home_endpoint_reflects_schedule_and_settings(client, set_now):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))  # Friday
    home = client.get("/api/home").get_json()
    assert home["weekday"] == "fri"
    assert home["scheduled_language"] == "ru"
    assert home["main_language"] == "ru"
    assert home["fallback"] is False
    assert home["language"]["code"] == "ru"

    # Disable RU; Friday falls back to next active day (Mon -> IT)
    resp = client.put("/api/settings", json={"active_languages": ["it", "fi"]})
    assert resp.status_code == 200
    home = client.get("/api/home").get_json()
    assert home["scheduled_language"] == "ru"
    assert home["main_language"] == "it"
    assert home["fallback"] is True

    # Custom schedule can put FI on Friday directly
    resp = client.put("/api/settings", json={"schedule": {"fri": "fi"}})
    assert resp.status_code == 200
    home = client.get("/api/home").get_json()
    assert home["main_language"] == "fi"
    assert home["fallback"] is False
