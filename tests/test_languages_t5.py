from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend import ai_prompt, clock
from backend.languages import LanguageProfile, all_profiles, get_profile
from helpers import answer_all_and_complete, table_count


def _now(year=2026, month=12, day=18, hour=10, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def set_active(client, *langs, daily_minutes=None):
    payload = {"active_languages": list(langs)}
    if daily_minutes is not None:
        payload["daily_minutes"] = daily_minutes
    resp = client.put("/api/settings", json=payload)
    assert resp.status_code == 200


def _insert_due_cards(db, language, count, *, prefix="srs:test"):
    now = _now()
    base = now - timedelta(minutes=60)
    rows = []
    for i in range(1, count + 1):
        due = clock.to_iso(base + timedelta(minutes=(i + 1) // 2))
        card_id = f"{prefix}:{language}:{i:02d}"
        ref_id = f"{language}.test.item{i:02d}"
        rows.append((card_id, due, ref_id))
    with db:
        for card_id, due, ref_id in reversed(rows):
            db.execute(
                """
                INSERT INTO srs_cards
                    (id, language, ref_type, ref_id, source, front, back, audio_text, due_at, created_at, updated_at)
                VALUES (?, ?, 'item', ?, 'test', ?, ?, ?, ?, ?, ?)
                """,
                (
                    card_id,
                    language,
                    ref_id,
                    f"front {card_id}",
                    f"back {card_id}",
                    f"front {card_id}",
                    due,
                    clock.to_iso(now),
                    clock.to_iso(now),
                ),
            )
    expected = [
        card_id
        for card_id, _due, _ref_id in sorted(
            rows, key=lambda row: (row[1], row[0])
        )
    ]
    return expected


# --- AC25: language profiles + content package ---------------------------


def test_language_profiles_match_flags_and_prompt_metadata():
    profiles = all_profiles()
    assert isinstance(profiles, list)
    assert [p.code for p in profiles] == ["it", "fi", "ru", "uk", "zh"]
    assert all(isinstance(p, LanguageProfile) for p in profiles)

    expected = {
        "it": (True, False, False, False, False, True),
        "fi": (True, False, False, False, False, True),
        "ru": (False, True, True, False, True, True),
        "uk": (False, True, True, False, True, True),
        "zh": (False, True, False, True, False, False),
    }
    content_langs = {
        lang["code"]: lang
        for lang in json.loads(
            (Path(__file__).resolve().parent.parent / "content" / "languages.json").read_text(
                encoding="utf-8"
            )
        )["languages"]
    }
    for code, flags in expected.items():
        profile = get_profile(code)
        assert profile is not None
        assert profile.code == code
        assert (
            profile.has_writing,
            profile.romanization_required,
            profile.accepts_latin_translit,
            profile.accepts_pinyin,
            profile.has_alphabet,
            profile.typed_recall_allowed,
        ) == flags
        assert profile.has_writing == content_langs[code]["has_writing"]
        assert (
            profile.romanization_required
            == content_langs[code]["romanization_required"]
        )
        assert profile.name and profile.native_name
        assert profile.level_hint and profile.level_instructions
        assert ai_prompt.LANGUAGE_PROFILES[code] == profile.prompt_dict()

    assert get_profile("xx") is None
    assert get_profile(None) is None


def test_content_package_reexports_legacy_public_interface():
    from backend import content as content_pkg

    required = [
        "SCHEMA_VERSION",
        "ALLOWED_EXERCISE_TYPES",
        "ALLOWED_ITEM_KINDS",
        "ALLOWED_LESSON_TYPES",
        "CORE_GROUPS",
        "ALLOWED_CORE_GROUPS",
        "CORE_POS_VALUES",
        "ALLOWED_CORE_POS",
        "CORE_REQUIRED_WORDS",
        "CORE_MIN_PATTERNS",
        "CORE_MIN_BUILDERS",
        "CORE_MIN_VERBS",
        "CORE_MIN_FORMS_TOTAL",
        "CORE_VERB_MIN_GROUPS",
        "CORE_VERB_MIN_FORMS",
        "CORE_MIN_EXAMPLES",
        "CORE_STAT_KEYS",
        "ALPHABET_REQUIRED_LANGS",
        "ALPHABET_REQUIRED_LETTERS",
        "ALPHABET_MIN_WORDS",
        "ALPHABET_MIN_CASE_LETTERS",
        "ALPHABET_MIN_CASES",
        "ALPHABET_STAT_KEYS",
        "ENTITY_KEYS",
        "FILE_KEYS",
        "LANG_CODE_RE",
        "ID_RE",
        "LITERAL_MAX_LEN",
        "CONTENT_RULE_KEYS",
        "ContentValidationError",
        "parse_and_validate",
        "content_hash",
        "read_seed_meta",
        "validate_content",
        "load_content",
    ]
    for attr in required:
        assert hasattr(content_pkg, attr), attr
    import backend.content.loader as loader
    import backend.content.seed as seed
    import backend.content.validator as validator

    assert loader.load_content and seed._apply and validator.validate_content
    fixture = Path(__file__).resolve().parent / "fixtures" / "content"
    meta = content_pkg.read_seed_meta(fixture)
    assert meta["seed_version"] == "test-1"
    assert len(meta["content_hash"]) == 64


# --- AC12: per-language daily sessions -----------------------------------


def test_daily_lang_sessions_are_distinct_and_resumable(client, set_now):
    set_now(_now())
    it = client.post("/api/sessions/daily", json={"lang": "it"})
    assert it.status_code == 200
    it = it.get_json()
    assert it["kind"] == "daily"
    assert it["language"] == "it"
    it_items_before = it["items"]

    set_now(_now(hour=10, minute=0) + timedelta(seconds=2))
    ru = client.post("/api/sessions/daily", json={"lang": "ru"}).get_json()
    assert ru["kind"] == "daily"
    assert ru["language"] == "ru"
    assert ru["id"] != it["id"]

    # Repeat calls return the same per-language rows, without mutating IT.
    assert client.post("/api/sessions/daily", json={"lang": "ru"}).get_json()["id"] == ru["id"]
    assert client.post("/api/sessions/daily", json={"lang": "it"}).get_json()["id"] == it["id"]
    stored_it = client.get(f"/api/sessions/{it['id']}").get_json()
    assert stored_it["items"] == it_items_before
    assert stored_it["language"] == "it"

    export = client.get("/api/export").get_json()
    exported_ids = {s["id"] for s in export["progress"]["sessions"]}
    assert {it["id"], ru["id"]} <= exported_ids


def test_daily_legacy_absent_or_null_lang_resumes_across_languages(client, set_now):
    set_now(_now())
    legacy = client.post("/api/sessions/daily", json={}).get_json()
    assert legacy["kind"] == "daily"
    assert legacy["language"] == "ru"  # Friday scheduled main language
    assert legacy["id"] == client.post("/api/sessions/daily", json={"lang": None}).get_json()["id"]

    set_now(_now() + timedelta(seconds=2))
    fi = client.post("/api/sessions/daily", json={"lang": "fi"}).get_json()
    assert fi["id"] != legacy["id"]
    # Legacy resume picks the latest daily session across languages.
    assert client.post("/api/sessions/daily").get_json()["id"] == fi["id"]


def test_daily_lang_validation_errors_and_zero_writes(client, db):
    bad = [
        (["it"], "invalid_body"),
        ("it", "invalid_body"),
        ({"lang": 5}, "invalid_lang"),
        ({"lang": ""}, "invalid_lang"),
        ({"lang": "   "}, "invalid_lang"),
        ({"lang": []}, "invalid_lang"),
        ({"lang": "xx"}, "unknown_language"),
    ]
    for body, error in bad:
        resp = client.post("/api/sessions/daily", json=body)
        assert resp.status_code == 400, (body, resp.status_code)
        assert resp.get_json()["error"] == error, body
    assert table_count(db, "sessions") == 0
    assert table_count(db, "session_items") == 0


# --- AC13: strict language filtering + review sessions -------------------

def test_new_daily_sessions_are_strictly_language_filtered(client, db, set_now):
    set_now(_now())
    for item_id in (
        "ru.item.privet",
        "ru.item.spasibo",
        "it.item.caffe",
        "it.item.buongiorno",
    ):
        assert client.post(f"/api/phrasebook/{item_id}/save").status_code == 200

    it_session = client.post("/api/sessions/daily", json={"lang": "it"}).get_json()
    assert it_session["language"] == "it"
    assert all(item["language"] == "it" for item in it_session["items"])
    it_srs = [item for item in it_session["items"] if item["kind"] == "srs"]
    assert len(it_srs) == 2
    assert all(item["payload"]["language"] == "it" for item in it_srs)
    assert all(item["ref_id"].startswith("srs:item:it.") for item in it_srs)

    # Next day, legacy daily uses the scheduled language and excludes IT cards.
    set_now(_now(day=19))
    assert client.put("/api/settings", json={"schedule": {"sat": "ru"}}).status_code == 200
    legacy = client.post("/api/sessions/daily", json={}).get_json()
    assert legacy["language"] == "ru"
    assert all(item["language"] == "ru" for item in legacy["items"])
    ru_srs = [item for item in legacy["items"] if item["kind"] == "srs"]
    assert len(ru_srs) == 2
    assert all(item["payload"]["language"] == "ru" for item in ru_srs)
    assert all(item["ref_id"].startswith("srs:item:ru.") for item in ru_srs)


def test_review_session_creation_order_resume_and_no_due(client, db, set_now):
    set_now(_now())

    # Zero due cards -> 409 with no writes.
    resp = client.post("/api/sessions/review", json={"lang": "fi"})
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "no_due_cards"
    assert table_count(db, "sessions") == 0
    assert table_count(db, "session_items") == 0

    expected_ids = _insert_due_cards(db, "ru", 25)
    resp = client.post("/api/sessions/review", json={"lang": "ru"})
    assert resp.status_code == 200
    review = resp.get_json()
    assert review["kind"] == "review"
    assert review["language"] == "ru"
    assert review["status"] == "in_progress"
    assert review["items_total"] == 20
    assert [item["kind"] for item in review["items"]] == ["srs"] * 20
    assert all(item["language"] == "ru" for item in review["items"])
    assert all(item["payload"]["language"] == "ru" for item in review["items"])
    assert [item["payload"]["card_id"] for item in review["items"]] == expected_ids[:20]
    assert [item["ref_id"] for item in review["items"]] == expected_ids[:20]

    # Repeating while in progress resumes the same session.
    again = client.post("/api/sessions/review", json={"lang": "ru"}).get_json()
    assert again["id"] == review["id"]
    assert table_count(db, "sessions") == 1


def test_review_session_validation_errors(client, db):
    for body, error in [
        ({}, "invalid_lang"),
        ({"lang": None}, "invalid_lang"),
        ({"lang": 5}, "invalid_lang"),
        ({"lang": ""}, "invalid_lang"),
        ({"lang": "   "}, "invalid_lang"),
        ({"lang": "xx"}, "unknown_language"),
    ]:
        resp = client.post("/api/sessions/review", json=body)
        assert resp.status_code == 400, (body, resp.status_code)
        assert resp.get_json()["error"] == error, body

    for raw, error in [("not-json", "invalid_body"), (["ru"], "invalid_body")]:
        resp = client.post("/api/sessions/review", json=raw)
        assert resp.status_code == 400, (raw, resp.status_code)
        assert resp.get_json()["error"] == error, raw
    assert table_count(db, "sessions") == 0


def test_review_completion_grades_srs_credits_and_leaves_lessons(client, db, set_now):
    set_now(_now())
    expected_ids = _insert_due_cards(db, "ru", 25)
    review = client.post("/api/sessions/review", json={"lang": "ru"}).get_json()
    assert table_count(db, "lesson_progress") == 0

    done = answer_all_and_complete(client, db, review)
    assert done["status"] == "completed"
    assert done["lessons_completed"] == []
    assert done["items_done"] == 20
    assert table_count(db, "lesson_progress") == 0
    assert table_count(db, "srs_reviews") == 20
    assert table_count(db, "events") >= 1

    ev = db.execute(
        "SELECT * FROM events WHERE type = 'session_completed' AND ref_id = ?",
        (review["id"],),
    ).fetchone()
    assert ev is not None
    assert ev["language"] == "ru"
    assert ev["minutes"] == done["minutes"] > 0
    assert ev["xp"] == 20
    home = client.get("/api/home").get_json()
    assert home["streak"] == {"current": 1, "best": 1}
    assert home["minutes_today"] == done["minutes"]

    # Remaining 5 cards are still due -> a new review session is created.
    second = client.post("/api/sessions/review", json={"lang": "ru"}).get_json()
    assert second["id"] != review["id"]
    assert second["kind"] == "review"
    assert second["language"] == "ru"
    assert second["items_total"] == 5
    assert [item["payload"]["card_id"] for item in second["items"]] == expected_ids[20:]


def test_srs_due_lang_filter_regression(client, db, set_now):
    set_now(_now())
    for item_id in (
        "it.item.caffe",
        "ru.item.privet",
        "ru.item.spasibo",
        "uk.item.pryvit",
    ):
        assert client.post(f"/api/phrasebook/{item_id}/save").status_code == 200
    due = client.get("/api/srs/due?lang=ru").get_json()
    assert due["total_due"] == 2
    assert due["returned"] == 2
    assert all(card["language"] == "ru" for card in due["cards"])
    assert {card["ref_id"] for card in due["cards"]} == {
        "ru.item.privet",
        "ru.item.spasibo",
    }
    db_due = db.execute(
        "SELECT COUNT(*) AS n FROM srs_cards WHERE language = 'ru' AND suspended = 0 AND due_at <= ?",
        (clock.to_iso(_now()),),
    ).fetchone()["n"]
    assert due["total_due"] == db_due


# --- AC14: overview ------------------------------------------------------


def test_languages_overview_shape_and_read_only(client, db, set_now):
    set_now(_now())
    tables = (
        "sessions",
        "session_items",
        "events",
        "srs_cards",
        "srs_reviews",
        "lesson_progress",
        "question_history",
        "word_mastery",
    )
    before = {name: table_count(db, name) for name in tables}

    resp = client.get("/api/languages/overview")
    assert resp.status_code == 200
    data = resp.get_json()
    assert set(data) == {
        "date",
        "weekday",
        "suggested_language",
        "fallback",
        "global",
        "languages",
    }
    assert data["date"] == "2026-12-18"
    assert data["weekday"] == "fri"
    assert data["suggested_language"] == "ru"
    assert data["fallback"] is False
    assert data["global"] == {
        "minutes_today": 0.0,
        "daily_minutes": 15,
        "streak": {"current": 0, "best": 0},
        "due_count_total": 0,
    }
    assert [lang["code"] for lang in data["languages"]] == [
        "it",
        "fi",
        "ru",
        "uk",
        "zh",
    ]
    keys = {
        "code",
        "name",
        "native_name",
        "active",
        "suggested_today",
        "due_count",
        "xp_total",
        "xp_today",
        "minutes_today",
        "lessons_completed",
        "lessons_total",
        "next_lesson",
        "learned_words_total",
        "today_session",
    }
    for entry in data["languages"]:
        assert set(entry) == keys
        assert entry["active"] is True
        assert entry["suggested_today"] is (entry["code"] == "ru")
        assert entry["due_count"] == 0
        assert entry["xp_total"] == 0
        assert entry["xp_today"] == 0
        assert entry["minutes_today"] == 0.0
        assert entry["learned_words_total"] == 0
        assert entry["today_session"] is None
        assert entry["next_lesson"]["id"].startswith(entry["code"] + ".")
        outline = client.get(f"/api/lessons?lang={entry['code']}").get_json()
        first_lesson = outline["units"][0]["lessons"][0]
        assert entry["next_lesson"] == {
            "id": first_lesson["id"],
            "title": first_lesson["title"],
        }
    assert sum(lang["due_count"] for lang in data["languages"]) == data["global"]["due_count_total"]
    assert {name: table_count(db, name) for name in tables} == before


def test_languages_overview_state_today_session_and_review_exclusion(
    client, db, set_now
):
    set_now(_now())
    assert client.post("/api/lessons/it.l1/progress", json={"action": "complete"}).status_code == 200

    it_daily = client.post("/api/sessions/daily", json={"lang": "it"}).get_json()
    assert client.post(f"/api/sessions/{it_daily['id']}/item/1/answer", json={}).status_code == 200

    # Save a RU card and complete a RU review session today.
    assert client.post("/api/phrasebook/ru.item.privet/save").status_code == 200
    assert client.post("/api/phrasebook/ru.item.spasibo/save").status_code == 200
    ru_review = client.post("/api/sessions/review", json={"lang": "ru"}).get_json()
    review_done = answer_all_and_complete(client, db, ru_review)
    assert review_done["minutes"] > 0

    data = client.get("/api/languages/overview").get_json()
    by_code = {lang["code"]: lang for lang in data["languages"]}
    it = by_code["it"]
    ru = by_code["ru"]
    assert it["today_session"]["id"] == it_daily["id"]
    assert it["today_session"]["language"] == "it"
    assert it["today_session"]["status"] == "in_progress"
    assert it["today_session"]["items_done"] == 1
    assert it["today_session"]["items_total"] == it_daily["items_total"]
    assert it["today_session"]["xp"] == client.get(f"/api/sessions/{it_daily['id']}").get_json()["xp"]
    # Review sessions never appear as a language's today_session.
    assert ru["today_session"] is None
    assert ru["due_count"] == 0
    assert ru["xp_today"] > 0
    assert ru["minutes_today"] == review_done["minutes"]
    assert data["global"]["minutes_today"] == review_done["minutes"]
    assert data["global"]["streak"] == {"current": 1, "best": 1}

    # Lesson progress reflects completion and learned pool defaults.
    assert it["lessons_completed"] == 1
    assert it["lessons_total"] == 4
    assert it["next_lesson"]["id"] == "it.l2"
    assert it["xp_today"] == 55  # lesson_completed (50) + answered dialogue (5)
    it_words = client.get("/api/languages/it/words").get_json()
    assert it["learned_words_total"] == it_words["total"] > 0
    assert ru["learned_words_total"] == 0  # saved phrase is excluded by default
    assert sum(lang["due_count"] for lang in data["languages"]) == data["global"]["due_count_total"]


def test_languages_overview_due_counts_and_active_flags(client, db, set_now):
    set_now(_now())
    set_active(client, "ru", daily_minutes=20)
    for item_id in ("ru.item.privet", "it.item.caffe", "uk.item.pryvit"):
        assert client.post(f"/api/phrasebook/{item_id}/save").status_code == 200
    data = client.get("/api/languages/overview").get_json()
    by_code = {lang["code"]: lang for lang in data["languages"]}
    assert [code for code, lang in by_code.items() if lang["active"]] == ["ru"]
    assert by_code["ru"]["due_count"] == 1
    assert by_code["it"]["due_count"] == 1
    assert by_code["uk"]["due_count"] == 1
    assert by_code["fi"]["due_count"] == 0
    assert by_code["zh"]["due_count"] == 0
    assert data["global"]["daily_minutes"] == 20
    assert data["global"]["due_count_total"] == 3
    assert sum(lang["due_count"] for lang in data["languages"]) == 3


# --- AC15: per-language progress ----------------------------------------


def _insert_completed_session(db, session_id, language, completed_at, *, items=None):
    with db:
        db.execute(
            """
            INSERT INTO sessions
                (id, kind, language, date, status, daily_minutes, xp, minutes,
                 started_at, completed_at, created_at)
            VALUES (?, 'daily', ?, '2026-12-18', 'completed', 15, 10, 2.5, ?, ?, ?)
            """,
            (
                session_id,
                language,
                completed_at,
                completed_at,
                completed_at,
            ),
        )
        for seq, status in enumerate(items or [], start=1):
            db.execute(
                """
                INSERT INTO session_items
                    (session_id, seq, kind, ref_type, ref_id, language, payload, status, response, result)
                VALUES (?, ?, 'dialogue', 'dialogue', ?, ?, '{}', ?, '{}', '{}')
                """,
                (session_id, seq, f"dlg{seq}", language, status),
            )
        if language:
            db.execute(
                """
                INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
                VALUES ('session_completed', '2026-12-18', ?, ?, 'session', ?, 2.5, 10, '{}')
                """,
                (completed_at, language, session_id),
            )


def test_language_progress_endpoint(client, db, set_now):
    set_now(_now())
    base = _now(hour=9, minute=0)
    for i in range(1, 13):
        stamp = clock.to_iso(base + timedelta(minutes=i))
        items = ["done", "skipped"] if i == 12 else []
        _insert_completed_session(db, f"s-it-{i:02d}", "it", stamp, items=items)
    for i in range(1, 3):
        stamp = clock.to_iso(base + timedelta(minutes=30 + i))
        _insert_completed_session(db, f"s-ru-{i:02d}", "ru", stamp)
    with db:
        db.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('vocab_test_completed', '2026-12-18', ?, 'it', 'language', 'it', 3.5, 12, '{}')
            """,
            (clock.to_iso(_now()),),
        )
        db.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('item_answered', '2026-12-18', ?, 'it', 'exercise', 'ex1', 0, 5, '{}')
            """,
            (clock.to_iso(_now()),),
        )
        db.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('core_quiz_completed', '2026-12-17', ?, 'it', 'language', 'it', 9, 100, '{}')
            """,
            (clock.to_iso(_now() - timedelta(days=1)),),
        )

    progress = client.get("/api/progress").get_json()
    it_entry = next(lang for lang in progress["languages"] if lang["code"] == "it")
    ru_entry = next(lang for lang in progress["languages"] if lang["code"] == "ru")
    assert set(it_entry) == {
        "code",
        "name",
        "native_name",
        "xp",
        "minutes",
        "words_learned",
        "items_total",
        "mastery",
        "cards_total",
        "cards_due",
        "reviews",
        "lessons_completed",
        "lessons_total",
        "sessions_completed",
    }

    resp = client.get("/api/languages/it/progress")
    assert resp.status_code == 200
    data = resp.get_json()
    assert set(data) == {
        "code",
        "language",
        "minutes_today",
        "xp_today",
        "recent_sessions",
    }
    assert data["code"] == "it"
    assert data["language"] == it_entry

    xp_row = db.execute(
        "SELECT COALESCE(SUM(xp), 0) AS xp FROM events WHERE language = 'it' AND date = '2026-12-18'"
    ).fetchone()
    min_row = db.execute(
        """
        SELECT COALESCE(SUM(minutes), 0) AS minutes FROM events
        WHERE language = 'it' AND date = '2026-12-18'
          AND type IN ('session_completed', 'core_quiz_completed', 'alphabet_quiz_completed',
                       'lesson_drill_completed', 'lesson_production_completed', 'vocab_test_completed')
        """
    ).fetchone()
    assert data["xp_today"] == int(xp_row["xp"])
    assert data["minutes_today"] == round(float(min_row["minutes"]), 2)

    recent = data["recent_sessions"]
    assert len(recent) == 10
    assert [row["id"] for row in recent] == [f"s-it-{i:02d}" for i in range(12, 2, -1)]
    assert all(row["language"] == "it" and row["status"] == "completed" for row in recent)
    assert set(recent[0]) == {
        "id",
        "kind",
        "language",
        "date",
        "status",
        "xp",
        "minutes",
        "items_done",
        "items_total",
    }
    assert recent[0]["items_done"] == 1
    assert recent[0]["items_total"] == 2
    assert recent[0]["kind"] == "daily"

    ru_data = client.get("/api/languages/ru/progress").get_json()
    assert ru_data["language"] == ru_entry
    assert [row["id"] for row in ru_data["recent_sessions"]] == ["s-ru-02", "s-ru-01"]
    assert all(row["language"] == "ru" for row in ru_data["recent_sessions"])


def test_language_progress_unknown_language(client):
    resp = client.get("/api/languages/xx/progress")
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "unknown_language"
