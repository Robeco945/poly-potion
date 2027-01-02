"""Streak, home, progress aggregation and export helpers."""

from __future__ import annotations

from datetime import datetime

from . import clock
from . import db as dbmod
from . import schedule
from . import sentence_words
from . import srs
from .settings import get_settings


CREDITED_MINUTE_EVENT_TYPES = (
    "session_completed",
    "core_quiz_completed",
    "alphabet_quiz_completed",
    "lesson_drill_completed",
    "lesson_production_completed",
    "vocab_test_completed",
)


def completed_dates(conn) -> list[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT date FROM sessions WHERE status = 'completed'
        UNION
        SELECT DISTINCT date FROM events
        WHERE type IN ('core_quiz_completed', 'alphabet_quiz_completed', 'lesson_drill_completed', 'lesson_production_completed', 'vocab_test_completed')
        ORDER BY date
        """
    ).fetchall()
    return [r["date"] for r in rows]


def streak_info(conn, today: str | None = None) -> dict:
    today = today or clock.local_date()
    dates = completed_dates(conn)
    date_set = set(dates)
    best = 0
    run = 0
    prev = None
    for d in dates:
        if prev is not None and clock.date_add_days(prev, 1) == d:
            run += 1
        else:
            run = 1
        if run > best:
            best = run
        prev = d
    if today in date_set:
        cursor = today
    elif clock.date_add_days(today, -1) in date_set:
        cursor = clock.date_add_days(today, -1)
    else:
        cursor = None
    current = 0
    while cursor and cursor in date_set:
        current += 1
        cursor = clock.date_add_days(cursor, -1)
    return {"current": current, "best": best}


def minutes_by_date(conn) -> dict[str, float]:
    placeholders = ", ".join("?" for _ in CREDITED_MINUTE_EVENT_TYPES)
    rows = conn.execute(
        f"SELECT date, COALESCE(SUM(minutes), 0) AS minutes FROM events "
        f"WHERE type IN ({placeholders}) GROUP BY date",
        CREDITED_MINUTE_EVENT_TYPES,
    ).fetchall()
    return {r["date"]: round(float(r["minutes"]), 2) for r in rows}


def minutes_on(conn, date_str: str) -> float:
    placeholders = ", ".join("?" for _ in CREDITED_MINUTE_EVENT_TYPES)
    row = conn.execute(
        f"SELECT COALESCE(SUM(minutes), 0) AS minutes FROM events "
        f"WHERE type IN ({placeholders}) AND date = ?",
        (*CREDITED_MINUTE_EVENT_TYPES, date_str),
    ).fetchone()
    return round(float(row["minutes"]), 2)


def minutes_for_language_on(conn, language: str, date_str: str) -> float:
    placeholders = ", ".join("?" for _ in CREDITED_MINUTE_EVENT_TYPES)
    row = conn.execute(
        f"SELECT COALESCE(SUM(minutes), 0) AS minutes FROM events "
        f"WHERE type IN ({placeholders}) AND language = ? AND date = ?",
        (*CREDITED_MINUTE_EVENT_TYPES, language, date_str),
    ).fetchone()
    return round(float(row["minutes"]), 2)


def xp_for_language_on(conn, language: str, date_str: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(xp), 0) AS xp FROM events WHERE language = ? AND date = ?",
        (language, date_str),
    ).fetchone()
    return int(row["xp"])


def session_summary(conn, row) -> dict | None:
    if row is None:
        return None
    counts = conn.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done,
               SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending
        FROM session_items WHERE session_id = ?
        """,
        (row["id"],),
    ).fetchone()
    return {
        "id": row["id"],
        "kind": row["kind"],
        "language": row["language"],
        "date": row["date"],
        "status": row["status"],
        "daily_minutes": row["daily_minutes"],
        "xp": row["xp"],
        "minutes": round(float(row["minutes"]), 2),
        "items_total": int(counts["total"] or 0),
        "items_done": int(counts["done"] or 0),
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
    }


def _language_name(conn, code: str) -> dict:
    row = conn.execute("SELECT code, name, native_name FROM languages WHERE code = ?", (code,)).fetchone()
    if row is None:
        return {"code": code, "name": code, "native_name": code}
    return {"code": row["code"], "name": row["name"], "native_name": row["native_name"]}


def home_payload(conn, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    today = clock.local_date_for(now)
    settings = get_settings(conn)
    resolved = schedule.main_language_for_date(
        settings["schedule"], settings["active_languages"], today
    )
    main_lang = resolved["main_language"]
    lang = _language_name(conn, main_lang)
    last_row = conn.execute(
        "SELECT * FROM sessions WHERE status = 'completed' ORDER BY completed_at DESC, id DESC LIMIT 1"
    ).fetchone()
    today_row = conn.execute(
        "SELECT * FROM sessions WHERE kind = 'daily' AND date = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (today,),
    ).fetchone()
    return {
        "date": today,
        "weekday": resolved["weekday"],
        "scheduled_language": resolved["scheduled_language"],
        "main_language": main_lang,
        "language": lang,
        "fallback": resolved["fallback"],
        "active_languages": settings["active_languages"],
        "daily_minutes": settings["daily_minutes"],
        "streak": streak_info(conn, today),
        "minutes_today": minutes_on(conn, today),
        "due_count": srs.count_due(conn, now),
        "last_session": session_summary(conn, last_row),
        "today_session": session_summary(conn, today_row),
        "onboarded": settings["onboarded"],
    }


def language_progress_entry(conn, code: str, today: str, now: datetime) -> dict | None:
    lr = conn.execute("SELECT * FROM languages WHERE code = ?", (code,)).fetchone()
    if lr is None:
        return None
    due_iso = clock.to_iso(now)
    xp_row = conn.execute(
        "SELECT COALESCE(SUM(xp), 0) AS xp, COALESCE(SUM(minutes), 0) AS minutes FROM events WHERE language = ?",
        (code,),
    ).fetchone()
    cards_total = conn.execute(
        "SELECT COUNT(*) AS n FROM srs_cards WHERE language = ?", (code,)
    ).fetchone()["n"]
    words_learned = conn.execute(
        "SELECT COUNT(*) AS n FROM srs_cards WHERE language = ? AND reps >= 1", (code,)
    ).fetchone()["n"]
    cards_due = conn.execute(
        "SELECT COUNT(*) AS n FROM srs_cards WHERE language = ? AND suspended = 0 AND due_at <= ?",
        (code, due_iso),
    ).fetchone()["n"]
    reviews = conn.execute(
        "SELECT COUNT(*) AS n FROM srs_reviews WHERE language = ?", (code,)
    ).fetchone()["n"]
    items_total = conn.execute(
        "SELECT COUNT(*) AS n FROM items WHERE language = ?", (code,)
    ).fetchone()["n"]
    lessons_total = conn.execute(
        "SELECT COUNT(*) AS n FROM lessons WHERE language = ?", (code,)
    ).fetchone()["n"]
    lessons_completed = conn.execute(
        """
        SELECT COUNT(*) AS n FROM lesson_progress lp
        JOIN lessons l ON l.id = lp.lesson_id
        WHERE l.language = ? AND lp.status = 'completed'
        """,
        (code,),
    ).fetchone()["n"]
    sessions_completed = conn.execute(
        "SELECT COUNT(*) AS n FROM sessions WHERE language = ? AND status = 'completed'",
        (code,),
    ).fetchone()["n"]
    mastery = round(min(1.0, words_learned / items_total), 3) if items_total else 0.0
    return {
        "code": code,
        "name": lr["name"],
        "native_name": lr["native_name"],
        "xp": int(xp_row["xp"]),
        "minutes": round(float(xp_row["minutes"]), 2),
        "words_learned": int(words_learned),
        "items_total": int(items_total),
        "mastery": mastery,
        "cards_total": int(cards_total),
        "cards_due": int(cards_due),
        "reviews": int(reviews),
        "lessons_completed": int(lessons_completed),
        "lessons_total": int(lessons_total),
        "sessions_completed": int(sessions_completed),
    }


def progress_payload(conn, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    today = clock.local_date_for(now)
    settings = get_settings(conn)
    goal = settings["daily_minutes"]
    minutes_map = minutes_by_date(conn)

    languages = []
    lang_rows = conn.execute("SELECT * FROM languages ORDER BY sort_order, code").fetchall()
    for lr in lang_rows:
        languages.append(language_progress_entry(conn, lr["code"], today, now))

    daily_goal = []
    for d in clock.date_range(clock.date_add_days(today, -13), 14):
        minutes = minutes_map.get(d, 0.0)
        daily_goal.append({"date": d, "minutes": minutes, "goal": goal, "met": minutes >= goal})

    forecast_dates = clock.date_range(today, 7)
    buckets = {d: 0 for d in forecast_dates}
    rows = conn.execute("SELECT due_at FROM srs_cards WHERE suspended = 0").fetchall()
    for row in rows:
        local_day = clock.local_date_for(clock.parse_iso(row["due_at"]))
        if local_day <= today:
            buckets[today] += 1
        elif local_day in buckets:
            buckets[local_day] += 1
    review_forecast = [{"date": d, "count": buckets[d]} for d in forecast_dates]

    session_rows = conn.execute(
        "SELECT * FROM sessions WHERE status = 'completed' ORDER BY completed_at DESC, id DESC LIMIT 10"
    ).fetchall()
    recent_sessions = [session_summary(conn, r) for r in session_rows]

    return {
        "date": today,
        "streak": streak_info(conn, today),
        "languages": languages,
        "daily_goal": daily_goal,
        "review_forecast": review_forecast,
        "recent_sessions": recent_sessions,
    }


def export_payload(conn, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    settings = get_settings(conn)
    cards = dbmod.rows_to_dicts(conn.execute("SELECT * FROM srs_cards ORDER BY id").fetchall())
    reviews = dbmod.rows_to_dicts(conn.execute("SELECT * FROM srs_reviews ORDER BY id").fetchall())
    lesson_rows = dbmod.rows_to_dicts(conn.execute("SELECT * FROM lesson_progress ORDER BY lesson_id").fetchall())
    drill_rows = dbmod.rows_to_dicts(conn.execute("SELECT * FROM lesson_drill_stats ORDER BY lesson_id").fetchall())
    production_rows = dbmod.rows_to_dicts(
        conn.execute("SELECT * FROM lesson_production_stats ORDER BY lesson_id").fetchall()
    )
    word_mastery_rows = dbmod.rows_to_dicts(
        conn.execute("SELECT * FROM word_mastery ORDER BY item_kind, ref_id").fetchall()
    )
    sentence_word_rows = sentence_words.export_rows(conn)
    session_rows = dbmod.rows_to_dicts(conn.execute("SELECT * FROM sessions ORDER BY created_at, id").fetchall())
    sessions = []
    for s in session_rows:
        items = dbmod.rows_to_dicts(
            conn.execute("SELECT * FROM session_items WHERE session_id = ? ORDER BY seq", (s["id"],)).fetchall()
        )
        for item in items:
            item["payload"] = dbmod.loads(item["payload"], {})
            item["response"] = dbmod.loads(item["response"], {})
            item["result"] = dbmod.loads(item["result"], {})
        s["items"] = items
        sessions.append(s)
    events = dbmod.rows_to_dicts(conn.execute("SELECT * FROM events ORDER BY id").fetchall())
    for e in events:
        e["payload"] = dbmod.loads(e["payload"], {})
    threads = dbmod.rows_to_dicts(conn.execute("SELECT * FROM chat_threads ORDER BY created_at, id").fetchall())
    messages = dbmod.rows_to_dicts(conn.execute("SELECT * FROM chat_messages ORDER BY created_at, id").fetchall())
    tutor_memory = dbmod.rows_to_dicts(
        conn.execute(
            "SELECT id, lang, kind, text, source_thread_id, created_at "
            "FROM tutor_memory ORDER BY created_at DESC, id DESC"
        ).fetchall()
    )
    favourites = [
        r["id"] for r in conn.execute("SELECT id FROM items WHERE favourite = 1 ORDER BY id").fetchall()
    ]
    meta_rows = conn.execute("SELECT key, value FROM content_meta ORDER BY key").fetchall()
    return {
        "app": "poly-potion",
        "export_version": 1,
        "exported_at": clock.to_iso(now),
        "content_meta": {r["key"]: r["value"] for r in meta_rows},
        "settings": settings,
        "srs": {"cards": cards, "reviews": reviews},
        "progress": {
            "lesson_progress": lesson_rows,
            "lesson_drill_stats": drill_rows,
            "lesson_production_stats": production_rows,
            "word_mastery": word_mastery_rows,
            "sentence_word_stats": sentence_word_rows,
            "sessions": sessions,
            "events": events,
        },
        "phrasebook": {"favourites": favourites},
        "chat": {"threads": threads, "messages": messages},
        "tutor_memory": tutor_memory,
    }
