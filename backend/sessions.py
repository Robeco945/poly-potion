"""Daily mixed session builder, per-item progress and completion."""

from __future__ import annotations

import math
import random
import uuid
from datetime import datetime

from . import clock
from . import db as dbmod
from . import quiz_history
from . import srs
from .errors import ApiError
from .grading import check_exercise
from .progress import streak_info
from .settings import get_settings

EST_SECONDS = {
    "srs": 15,
    "dialogue": 45,
    "grammar": 30,
    "script": 30,
    "quiz": 20,
    "speak": 20,
    "write": 35,
}
EXERCISE_KIND = {
    "multiple_choice": "quiz",
    "fill_blank": "quiz",
    "speak": "speak",
    "write_short": "write",
}
MAX_SRS_PER_SESSION = 30
MAX_EXTRA_EXERCISES = 30
REVIEW_SESSION_MAX_CARDS = 20
SESSION_BONUS_XP = 20
XP_CORRECT = 10
XP_INCORRECT = 3
XP_SPEAK = 5
XP_PASSIVE = 5
MAX_SESSION_MINUTES = 240

PUBLIC_PAYLOAD_KEYS = {
    "multiple_choice": ("choices", "literal"),
    "fill_blank": ("sentence", "translation", "hint", "literal"),
    "write_short": ("context", "translation", "hint", "literal"),
    "speak": ("target", "translation", "romanization", "audio_text", "hint", "literal"),
}
LESSON_REF_TABLES = {
    "dialogue": "dialogues",
    "grammar_point": "grammar_points",
    "script_module": "script_modules",
    "exercise": "exercises",
    "item": "items",
}


def _session_item_lesson_id(conn, item: dict) -> str | None:
    """Resolve the lesson owning a structural session item; None for SRS/unresolvable."""
    if item.get("kind") == "srs":
        return None
    ref_type = item.get("ref_type")
    ref_id = item.get("ref_id")
    if ref_type == "srs_card" or not ref_type or not ref_id:
        return None
    table = LESSON_REF_TABLES.get(ref_type)
    if table is None:
        return None
    row = conn.execute(f"SELECT lesson_id FROM {table} WHERE id = ?", (ref_id,)).fetchone()
    if row is None or not row["lesson_id"]:
        return None
    return row["lesson_id"]


def _lesson_row(conn, lesson_id: str) -> dict | None:
    row = conn.execute(
        """
        SELECT l.*, u.sort_order AS unit_sort_order, u.id AS unit_sort_key
        FROM lessons l JOIN units u ON u.id = l.unit_id
        WHERE l.id = ?
        """,
        (lesson_id,),
    ).fetchone()
    return dbmod.row_to_dict(row) if row is not None else None


def _language(conn, code: str) -> dict:
    row = conn.execute("SELECT * FROM languages WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise ApiError(404, "unknown_language", f"unknown language: {code}")
    return dbmod.row_to_dict(row)


def ordered_lessons(conn, language: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT l.*, u.sort_order AS unit_sort_order, u.id AS unit_sort_key
        FROM lessons l JOIN units u ON u.id = l.unit_id
        WHERE l.language = ?
        ORDER BY u.sort_order, u.id, l.sort_order, l.id
        """,
        (language,),
    ).fetchall()
    return dbmod.rows_to_dicts(rows)


def completed_lesson_ids(conn, language: str | None = None) -> set[str]:
    if language:
        rows = conn.execute(
            """
            SELECT lp.lesson_id FROM lesson_progress lp
            JOIN lessons l ON l.id = lp.lesson_id
            WHERE lp.status = 'completed' AND l.language = ?
            """,
            (language,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT lesson_id FROM lesson_progress WHERE status = 'completed'"
        ).fetchall()
    return {r["lesson_id"] for r in rows}


def current_lesson(conn, language: str) -> dict | None:
    lessons = ordered_lessons(conn, language)
    if not lessons:
        return None
    done = completed_lesson_ids(conn, language)
    for lesson in lessons:
        if lesson["id"] not in done:
            return lesson
    return lessons[-1]


def public_exercise_payload(exercise: dict) -> dict:
    raw = dbmod.loads(exercise.get("payload"), {}) or {}
    etype = exercise["type"]
    allowed = PUBLIC_PAYLOAD_KEYS.get(etype, ())
    return {key: raw[key] for key in allowed if key in raw}


def _exercise_spec(exercise: dict) -> dict:
    kind = EXERCISE_KIND.get(exercise["type"], "quiz")
    payload = {
        "exercise_id": exercise["id"],
        "exercise_type": exercise["type"],
        "prompt": exercise["prompt"],
    }
    payload.update(public_exercise_payload(exercise))
    return {
        "kind": kind,
        "ref_type": "exercise",
        "ref_id": exercise["id"],
        "language": exercise["language"],
        "payload": payload,
        "est": EST_SECONDS[kind],
    }


def _order_exercises(rows, scope: str, last_served: dict, rng: random.Random) -> list:
    return quiz_history.order_by_recency(
        rows, scope, lambda row: f"exercise:{row['id']}", last_served, rng
    )


def _find_exercise(
    conn,
    language: str,
    types: list[str],
    lesson_id: str | None = None,
    exclude: set[str] | None = None,
    *,
    scope: str | None = None,
    last_served: dict | None = None,
    rng: random.Random | None = None,
) -> dict | None:
    exclude = exclude or set()
    placeholders = ", ".join("?" for _ in types)
    rows = []
    if lesson_id:
        rows = conn.execute(
            f"SELECT * FROM exercises WHERE language = ? AND lesson_id = ? AND type IN ({placeholders}) ORDER BY sort_order, id",
            [language, lesson_id, *types],
        ).fetchall()
    if not rows:
        rows = conn.execute(
            f"SELECT * FROM exercises WHERE language = ? AND type IN ({placeholders}) ORDER BY sort_order, id",
            [language, *types],
        ).fetchall()
    if scope is not None and last_served is not None and rng is not None:
        rows = _order_exercises(rows, scope, last_served, rng)
    for row in rows:
        if row["id"] not in exclude:
            return dbmod.row_to_dict(row)
    return None


def _dialogue_spec(conn, language: str, lesson: dict | None) -> dict | None:
    row = None
    if lesson:
        row = conn.execute(
            "SELECT * FROM dialogues WHERE lesson_id = ? ORDER BY sort_order, id LIMIT 1", (lesson["id"],)
        ).fetchone()
        if row is None and lesson.get("pack_id"):
            row = conn.execute(
                "SELECT * FROM dialogues WHERE pack_id = ? ORDER BY sort_order, id LIMIT 1",
                (lesson["pack_id"],),
            ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM dialogues WHERE language = ? ORDER BY sort_order, id LIMIT 1", (language,)
        ).fetchone()
    if row is not None:
        dialogue = dbmod.row_to_dict(row)
        lines = dbmod.rows_to_dicts(
            conn.execute("SELECT * FROM dialogue_lines WHERE dialogue_id = ? ORDER BY seq", (dialogue["id"],)).fetchall()
        )
        payload = {
            "mode": "dialogue",
            "dialogue_id": dialogue["id"],
            "title": dialogue["title"],
            "description": dialogue["description"],
            "situation": dialogue["situation"],
            "lines": [
                {
                    "speaker": line["speaker"],
                    "target": line["target"],
                    "translation": line["translation"],
                    "romanization": line["romanization"],
                    "literal": line["literal"],
                    "audio_text": line["audio_text"],
                    "notes": line["notes"],
                }
                for line in lines
            ],
        }
        return {
            "kind": "dialogue",
            "ref_type": "dialogue",
            "ref_id": dialogue["id"],
            "language": language,
            "payload": payload,
            "est": EST_SECONDS["dialogue"],
        }
    item = conn.execute(
        """
        SELECT i.*, p.title AS pack_title FROM items i
        LEFT JOIN phrase_packs p ON p.id = i.pack_id
        WHERE i.language = ? AND i.pack_id IS NOT NULL
        ORDER BY i.sort_order, i.id LIMIT 1
        """,
        (language,),
    ).fetchone()
    if item is None:
        return None
    payload = {
        "mode": "phrase",
        "item_id": item["id"],
        "pack_id": item["pack_id"],
        "pack_title": item["pack_title"],
        "target": item["target"],
        "translation": item["translation"],
        "romanization": item["romanization"],
        "literal": item["literal"],
        "audio_text": item["audio_text"],
    }
    return {
        "kind": "dialogue",
        "ref_type": "item",
        "ref_id": item["id"],
        "language": language,
        "payload": payload,
        "est": EST_SECONDS["dialogue"],
    }


def _grammar_spec(conn, language: str, lesson: dict | None) -> dict | None:
    row = None
    if lesson:
        row = conn.execute(
            "SELECT * FROM grammar_points WHERE lesson_id = ? ORDER BY sort_order, id LIMIT 1",
            (lesson["id"],),
        ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM grammar_points WHERE language = ? ORDER BY sort_order, id LIMIT 1",
            (language,),
        ).fetchone()
    if row is None:
        return None
    grammar = dbmod.row_to_dict(row)
    payload = {
        "grammar_point_id": grammar["id"],
        "title": grammar["title"],
        "explanation": grammar["explanation"],
        "examples": dbmod.loads(grammar["examples"], []),
    }
    return {
        "kind": "grammar",
        "ref_type": "grammar_point",
        "ref_id": grammar["id"],
        "language": language,
        "payload": payload,
        "est": EST_SECONDS["grammar"],
    }


def _script_spec(conn, language: str, lesson: dict | None) -> dict | None:
    row = None
    if lesson:
        row = conn.execute(
            "SELECT * FROM script_modules WHERE lesson_id = ? ORDER BY sort_order, id LIMIT 1",
            (lesson["id"],),
        ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM script_modules WHERE language = ? ORDER BY sort_order, id LIMIT 1",
            (language,),
        ).fetchone()
    if row is None:
        return None
    module = dbmod.row_to_dict(row)
    payload = {
        "script_module_id": module["id"],
        "title": module["title"],
        "description": module["description"],
        "sections": dbmod.loads(module["sections"], []),
    }
    return {
        "kind": "script",
        "ref_type": "script_module",
        "ref_id": module["id"],
        "language": language,
        "payload": payload,
        "est": EST_SECONDS["script"],
    }


def _speak_fallback_spec(conn, language: str, lesson: dict | None) -> dict | None:
    pack_id = lesson.get("pack_id") if lesson else None
    row = None
    if pack_id:
        row = conn.execute(
            "SELECT * FROM items WHERE pack_id = ? ORDER BY sort_order, id LIMIT 1", (pack_id,)
        ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM items WHERE language = ? AND pack_id IS NOT NULL ORDER BY sort_order, id LIMIT 1",
            (language,),
        ).fetchone()
    if row is None:
        return None
    payload = {
        "phrase": True,
        "item_id": row["id"],
        "prompt": "Say it aloud",
        "target": row["target"],
        "translation": row["translation"],
        "romanization": row["romanization"],
        "literal": row["literal"],
        "audio_text": row["audio_text"],
    }
    return {
        "kind": "speak",
        "ref_type": "item",
        "ref_id": row["id"],
        "language": language,
        "payload": payload,
        "est": EST_SECONDS["speak"],
    }


def _tip_spec(conn, language: str, lesson: dict | None, lang: dict) -> dict | None:
    prefer_script = bool(lang["romanization_required"]) and not bool(lang["has_writing"])
    if prefer_script:
        if lesson:
            has_grammar = conn.execute(
                "SELECT 1 FROM grammar_points WHERE lesson_id = ? LIMIT 1", (lesson["id"],)
            ).fetchone()
            if has_grammar is not None:
                return _grammar_spec(conn, language, lesson)
        return _script_spec(conn, language, lesson) or _grammar_spec(conn, language, lesson)
    return _grammar_spec(conn, language, lesson) or _script_spec(conn, language, lesson)


def _srs_spec(card: dict) -> dict:
    return {
        "kind": "srs",
        "ref_type": "srs_card",
        "ref_id": card["id"],
        "language": card["language"],
        "payload": {
            "card_id": card["id"],
            "language": card["language"],
            "front": card["front"],
            "back": card["back"],
            "romanization": card["romanization"],
            "literal": card.get("literal"),
            "audio_text": card["audio_text"],
            "state": card["state"],
            "source": card["source"],
            "ref_type": card["ref_type"],
            "ref_id": card["ref_id"],
        },
        "est": EST_SECONDS["srs"],
    }


def build_specs(conn, language: str, daily_minutes: int, now: datetime) -> list[dict]:
    lang = _language(conn, language)
    lesson = current_lesson(conn, language)
    lesson_id = lesson["id"] if lesson else None
    budget = daily_minutes * 60
    used_exercise_ids: set[str] = set()
    scope = f"daily:{language}"
    last_served = quiz_history.fetch_last_served(conn, {scope})
    rng = random.Random()

    base: list[dict] = []
    dialogue = _dialogue_spec(conn, language, lesson)
    tip = _tip_spec(conn, language, lesson, lang)
    quiz_ex = _find_exercise(
        conn,
        language,
        ["multiple_choice", "fill_blank"],
        lesson_id,
        scope=scope,
        last_served=last_served,
        rng=rng,
    )
    quiz = _exercise_spec(quiz_ex) if quiz_ex else None
    if quiz_ex:
        used_exercise_ids.add(quiz_ex["id"])
    speak_ex = _find_exercise(
        conn,
        language,
        ["speak"],
        lesson_id,
        exclude=used_exercise_ids,
        scope=scope,
        last_served=last_served,
        rng=rng,
    )
    speak = _exercise_spec(speak_ex) if speak_ex else None
    if speak_ex:
        used_exercise_ids.add(speak_ex["id"])
    else:
        speak = _speak_fallback_spec(conn, language, lesson)
    write = None
    if lang["has_writing"]:
        write_ex = _find_exercise(
            conn,
            language,
            ["write_short"],
            lesson_id,
            exclude=used_exercise_ids,
            scope=scope,
            last_served=last_served,
            rng=rng,
        )
        write = _exercise_spec(write_ex) if write_ex else None
        if write_ex:
            used_exercise_ids.add(write_ex["id"])

    used_seconds = 0
    for cand in (dialogue, tip, quiz, speak, write):
        if cand is None:
            continue
        if used_seconds + cand["est"] <= budget:
            base.append(cand)
            used_seconds += cand["est"]

    remaining = budget - used_seconds
    max_srs = min(remaining // EST_SECONDS["srs"], MAX_SRS_PER_SESSION)
    cards = (
        srs.due_cards(conn, now, language=language, limit=max(0, max_srs))
        if max_srs > 0
        else []
    )
    srs_specs = [_srs_spec(card) for card in cards]
    used_seconds += len(srs_specs) * EST_SECONDS["srs"]

    extras: list[dict] = []
    remaining = budget - used_seconds
    allowed_types = ["multiple_choice", "fill_blank", "speak"]
    if lang["has_writing"]:
        allowed_types.append("write_short")
    placeholders = ", ".join("?" for _ in allowed_types)
    pool = conn.execute(
        f"""
        SELECT e.* FROM exercises e
        LEFT JOIN lessons l ON l.id = e.lesson_id
        LEFT JOIN units u ON u.id = l.unit_id
        WHERE e.language = ? AND e.type IN ({placeholders})
        ORDER BY COALESCE(u.sort_order, 9999), COALESCE(l.sort_order, 9999), e.sort_order, e.id
        """,
        [language, *allowed_types],
    ).fetchall()
    ordered_pool = _order_exercises(pool, scope, last_served, rng)
    for row in ordered_pool:
        if len(extras) >= MAX_EXTRA_EXERCISES:
            break
        if row["id"] in used_exercise_ids:
            continue
        spec = _exercise_spec(dbmod.row_to_dict(row))
        if spec["est"] <= remaining:
            extras.append(spec)
            used_exercise_ids.add(row["id"])
            remaining -= spec["est"]

    specs = srs_specs + base + extras
    served = [
        (scope, f"exercise:{spec['ref_id']}")
        for spec in specs
        if spec.get("ref_type") == "exercise"
    ]
    quiz_history.record_served(conn, served, clock.to_iso(now))
    return specs


def _item_to_dict(row) -> dict:
    return {
        "id": row["id"],
        "seq": row["seq"],
        "kind": row["kind"],
        "ref_type": row["ref_type"],
        "ref_id": row["ref_id"],
        "language": row["language"],
        "payload": dbmod.loads(row["payload"], {}),
        "status": row["status"],
        "response": dbmod.loads(row["response"], {}),
        "result": dbmod.loads(row["result"], {}),
        "completed_at": row["completed_at"],
    }


def session_payload(conn, session_row) -> dict:
    session = dbmod.row_to_dict(session_row)
    items_rows = conn.execute(
        "SELECT * FROM session_items WHERE session_id = ? ORDER BY seq", (session["id"],)
    ).fetchall()
    items = [_item_to_dict(r) for r in items_rows]
    done = sum(1 for i in items if i["status"] == "done")
    skipped = sum(1 for i in items if i["status"] == "skipped")
    next_pending = next((i["seq"] for i in items if i["status"] == "pending"), None)
    return {
        "id": session["id"],
        "kind": session["kind"],
        "language": session["language"],
        "date": session["date"],
        "status": session["status"],
        "daily_minutes": session["daily_minutes"],
        "xp": session["xp"],
        "minutes": round(float(session["minutes"]), 2),
        "started_at": session["started_at"],
        "completed_at": session["completed_at"],
        "items_total": len(items),
        "items_done": done,
        "items_skipped": skipped,
        "next_seq": next_pending,
        "current_index": next_pending or 0,
        "items": items,
    }


def _resolve_lang(conn, value, *, required: bool) -> str | None:
    if value is None:
        if required:
            raise ApiError(400, "invalid_lang", "'lang' is required")
        return None
    if not isinstance(value, str) or value.strip() == "":
        raise ApiError(400, "invalid_lang", "'lang' must be a non-empty language code")
    row = conn.execute("SELECT 1 FROM languages WHERE code = ?", (value,)).fetchone()
    if row is None:
        raise ApiError(400, "unknown_language", f"unknown language: {value}")
    return value


def start_or_resume_daily(conn, lang=None, now: datetime | None = None) -> dict:
    lang_code = _resolve_lang(conn, lang, required=False)
    now = now or clock.now_utc()
    today = clock.local_date_for(now)
    if lang_code is None:
        existing = conn.execute(
            "SELECT * FROM sessions WHERE kind = 'daily' AND date = ? "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (today,),
        ).fetchone()
    else:
        existing = conn.execute(
            "SELECT * FROM sessions WHERE kind = 'daily' AND date = ? AND language = ? "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (today, lang_code),
        ).fetchone()
    if existing is not None:
        return session_payload(conn, existing)

    settings = get_settings(conn)
    if lang_code is None:
        from . import schedule

        resolved = schedule.main_language_for_date(
            settings["schedule"], settings["active_languages"], today
        )
        language = resolved["main_language"]
    else:
        language = lang_code
    _language(conn, language)
    specs = build_specs(conn, language, settings["daily_minutes"], now)
    session_id = uuid.uuid4().hex
    now_iso = clock.to_iso(now)
    with conn:
        conn.execute(
            """
            INSERT INTO sessions
                (id, kind, language, date, status, daily_minutes, xp, minutes, started_at, created_at)
            VALUES (?, 'daily', ?, ?, 'in_progress', ?, 0, 0, ?, ?)
            """,
            (session_id, language, today, settings["daily_minutes"], now_iso, now_iso),
        )
        for seq, spec in enumerate(specs, start=1):
            conn.execute(
                """
                INSERT INTO session_items
                    (session_id, seq, kind, ref_type, ref_id, language, payload, status, response, result)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', '{}', '{}')
                """,
                (
                    session_id,
                    seq,
                    spec["kind"],
                    spec["ref_type"],
                    spec["ref_id"],
                    spec["language"],
                    dbmod.dumps(spec["payload"]),
                ),
            )
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return session_payload(conn, row)


def start_or_resume_review(conn, lang, now: datetime | None = None) -> dict:
    lang_code = _resolve_lang(conn, lang, required=True)
    now = now or clock.now_utc()
    today = clock.local_date_for(now)
    existing = conn.execute(
        "SELECT * FROM sessions WHERE status = 'in_progress' AND kind = 'review' "
        "AND date = ? AND language = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (today, lang_code),
    ).fetchone()
    if existing is not None:
        return session_payload(conn, existing)

    due = srs.due_cards(conn, now, language=lang_code, limit=None)
    if not due:
        raise ApiError(409, "no_due_cards", f"no due cards for {lang_code}")
    chosen = due[: min(REVIEW_SESSION_MAX_CARDS, len(due))]
    settings = get_settings(conn)
    session_id = uuid.uuid4().hex
    now_iso = clock.to_iso(now)
    with conn:
        conn.execute(
            """
            INSERT INTO sessions
                (id, kind, language, date, status, daily_minutes, xp, minutes, started_at, created_at)
            VALUES (?, 'review', ?, ?, 'in_progress', ?, 0, 0, ?, ?)
            """,
            (session_id, lang_code, today, settings["daily_minutes"], now_iso, now_iso),
        )
        for seq, card in enumerate(chosen, start=1):
            spec = _srs_spec(card)
            conn.execute(
                """
                INSERT INTO session_items
                    (session_id, seq, kind, ref_type, ref_id, language, payload, status, response, result)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', '{}', '{}')
                """,
                (
                    session_id,
                    seq,
                    spec["kind"],
                    spec["ref_type"],
                    spec["ref_id"],
                    spec["language"],
                    dbmod.dumps(spec["payload"]),
                ),
            )
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return session_payload(conn, row)


def get_session_row(conn, session_id: str):
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise ApiError(404, "session_not_found", f"session not found: {session_id}")
    return row


def get_session(conn, session_id: str) -> dict:
    return session_payload(conn, get_session_row(conn, session_id))


def _xp_event(conn, event_type: str, date: str, now_iso: str, language: str, ref_type: str, ref_id: str, xp: int, payload: dict) -> None:
    conn.execute(
        """
        INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (event_type, date, now_iso, language, ref_type, ref_id, xp, dbmod.dumps(payload)),
    )


def _exercise_by_id(conn, exercise_id: str) -> dict:
    row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    if row is None:
        raise ApiError(404, "exercise_not_found", f"exercise not found: {exercise_id}")
    ex = dbmod.row_to_dict(row)
    ex["payload"] = dbmod.loads(ex["payload"], {})
    ex["alternatives"] = dbmod.loads(ex["alternatives"], [])
    return ex


def answer_item(conn, session_id: str, seq: int, body, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    session = get_session_row(conn, session_id)
    if session["status"] == "completed":
        raise ApiError(409, "session_completed", "session is already completed")
    item_row = conn.execute(
        "SELECT * FROM session_items WHERE session_id = ? AND seq = ?", (session_id, seq)
    ).fetchone()
    if item_row is None:
        raise ApiError(404, "item_not_found", f"session item {seq} not found")
    if item_row["status"] != "pending":
        raise ApiError(409, "item_already_done", f"session item {seq} is already {item_row['status']}")
    if body is None:
        body = {}
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")

    item = _item_to_dict(item_row)
    kind = item["kind"]
    payload = item["payload"]
    lesson_id = _session_item_lesson_id(conn, item)
    now_iso = clock.to_iso(now)
    date = clock.local_date_for(now)
    xp_gain = 0
    result: dict = {}

    if kind == "srs":
        grade = body.get("grade")
        if grade not in srs.GRADES:
            raise ApiError(400, "invalid_grade", "grade must be one of: again, hard, good, easy")
        card_id = payload.get("card_id")
        graded = srs.apply_grade(conn, card_id, grade, now)
        if graded is None:
            raise ApiError(404, "card_not_found", f"SRS card not found: {card_id}")
        card = graded["card"]
        result = {
            "grade": grade,
            "ease": card["ease"],
            "interval_days": card["interval_days"],
            "due_at": card["due_at"],
            "reps": card["reps"],
            "lapses": card["lapses"],
            "state": card["state"],
        }
        xp_gain = 2
    elif kind in ("quiz", "write"):
        exercise = _exercise_by_id(conn, payload.get("exercise_id") or item["ref_id"])
        answer = body.get("answer", "")
        if not isinstance(answer, str):
            answer = str(answer)
        grade_result = check_exercise(exercise, answer)
        result = {
            "correct": grade_result["correct"],
            "near_miss": grade_result["near_miss"],
            "accent_hint": grade_result["accent_hint"],
            "expected": grade_result["expected"],
            "explanation": grade_result["explanation"],
        }
        xp_gain = XP_CORRECT if grade_result["correct"] else XP_INCORRECT
        with conn:
            _xp_event(
                conn,
                "item_answered",
                date,
                now_iso,
                item["language"],
                "exercise",
                exercise["id"],
                xp_gain,
                {"session_id": session_id, "seq": seq, "correct": grade_result["correct"]},
            )
    elif kind == "speak":
        score = body.get("score")
        self_rating = body.get("self_rating")
        transcript = body.get("transcript")
        if score is not None:
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= float(score) <= 100:
                raise ApiError(400, "invalid_score", "score must be a number between 0 and 100")
            score = round(float(score), 1)
        if self_rating is not None:
            if isinstance(self_rating, bool) or not isinstance(self_rating, int) or not 1 <= self_rating <= 3:
                raise ApiError(400, "invalid_self_rating", "self_rating must be an integer 1..3")
        if transcript is not None and not isinstance(transcript, str):
            raise ApiError(400, "invalid_transcript", "transcript must be a string")
        result = {
            "score": score,
            "passed": (score >= 60) if score is not None else None,
            "self_rating": self_rating,
            "transcript": transcript,
        }
        xp_gain = XP_SPEAK
        with conn:
            _xp_event(
                conn,
                "item_answered",
                date,
                now_iso,
                item["language"],
                item["ref_type"] or "item",
                item["ref_id"] or "",
                xp_gain,
                {"session_id": session_id, "seq": seq, "self_rating": self_rating, "score": score},
            )
    else:
        # dialogue / grammar / script: acknowledgement only
        result = {"seen": True}
        xp_gain = XP_PASSIVE
        with conn:
            _xp_event(
                conn,
                "item_answered",
                date,
                now_iso,
                item["language"],
                item["ref_type"] or "session",
                item["ref_id"] or "",
                xp_gain,
                {"session_id": session_id, "seq": seq},
            )

    with conn:
        conn.execute(
            """
            UPDATE session_items
            SET status = 'done', response = ?, result = ?, completed_at = ?
            WHERE session_id = ? AND seq = ?
            """,
            (dbmod.dumps(body), dbmod.dumps(result), now_iso, session_id, seq),
        )
        conn.execute("UPDATE sessions SET xp = xp + ? WHERE id = ?", (xp_gain, session_id))
        if lesson_id:
            from . import lessons as lessons_mod

            lessons_mod.mark_lesson_in_progress_tx(conn, lesson_id, now_iso)

    updated_session = get_session_row(conn, session_id)
    updated_item = conn.execute(
        "SELECT * FROM session_items WHERE session_id = ? AND seq = ?", (session_id, seq)
    ).fetchone()
    return {
        "item": _item_to_dict(updated_item),
        "result": result,
        "session": session_payload(conn, updated_session),
    }


def _sync_session_lessons_tx(conn, items: list[dict], now: datetime) -> list[str]:
    """Sync lesson_progress from a completed session inside the caller's transaction."""
    groups: dict[str, dict[str, int]] = {}
    for item in items:
        lesson_id = _session_item_lesson_id(conn, item)
        if lesson_id is None:
            continue
        group = groups.setdefault(lesson_id, {"done": 0, "skipped": 0})
        if item.get("status") == "done":
            group["done"] += 1
        else:
            group["skipped"] += 1

    from . import lessons as lessons_mod

    now_iso = clock.to_iso(now)
    for lesson_id, group in groups.items():
        if group["done"] > 0 and group["skipped"] > 0:
            lessons_mod.mark_lesson_in_progress_tx(conn, lesson_id, now_iso)

    candidates: dict[str, dict[str, dict]] = {}
    for lesson_id, group in groups.items():
        if group["done"] <= 0 or group["skipped"] > 0:
            continue
        lesson = _lesson_row(conn, lesson_id)
        if lesson is not None:
            candidates.setdefault(lesson["language"], {})[lesson_id] = lesson

    lessons_completed: list[str] = []
    if not candidates:
        return lessons_completed
    lang_rows = conn.execute("SELECT code FROM languages ORDER BY sort_order, code").fetchall()
    lang_order = [row["code"] for row in lang_rows]
    extra_langs = sorted(set(candidates) - set(lang_order))
    for language in [*[code for code in lang_order if code in candidates], *extra_langs]:
        by_id = candidates[language]
        for lesson in ordered_lessons(conn, language):
            target = by_id.get(lesson["id"])
            if target is None:
                continue
            state = lessons_mod._state_for(conn, target)
            if state["completed"]:
                continue
            if state["locked"]:
                lessons_mod.mark_lesson_in_progress_tx(conn, target["id"], now_iso)
                continue
            if lessons_mod.complete_lesson_tx(conn, target, now):
                lessons_completed.append(target["id"])
    return lessons_completed


def complete_session(conn, session_id: str, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    session = get_session_row(conn, session_id)
    if session["status"] == "completed":
        payload = session_payload(conn, session)
        payload["already_completed"] = True
        payload["streak"] = streak_info(conn, clock.local_date_for(now))
        payload["lessons_completed"] = []
        return payload

    items = dbmod.rows_to_dicts(
        conn.execute("SELECT * FROM session_items WHERE session_id = ? ORDER BY seq", (session_id,)).fetchall()
    )
    done_items = [i for i in items if i["status"] == "done"]
    est_seconds = sum(EST_SECONDS.get(i["kind"], 15) for i in done_items)
    est_minutes = max(1, math.ceil(est_seconds / 60)) if done_items else 0
    started = clock.parse_iso(session["started_at"])
    elapsed_minutes = max(0, int((now - started).total_seconds() // 60))
    minutes = min(max(est_minutes, elapsed_minutes), MAX_SESSION_MINUTES)
    now_iso = clock.to_iso(now)
    date = clock.local_date_for(now)

    with conn:
        conn.execute(
            "UPDATE session_items SET status = 'skipped' WHERE session_id = ? AND status = 'pending'",
            (session_id,),
        )
        conn.execute(
            """
            UPDATE sessions
            SET status = 'completed', completed_at = ?, minutes = ?, xp = xp + ?
            WHERE id = ?
            """,
            (now_iso, minutes, SESSION_BONUS_XP, session_id),
        )
        conn.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('session_completed', ?, ?, ?, 'session', ?, ?, ?, ?)
            """,
            (
                date,
                now_iso,
                session["language"],
                session_id,
                minutes,
                SESSION_BONUS_XP,
                dbmod.dumps({"items_done": len(done_items), "items_total": len(items)}),
            ),
        )
        lessons_completed = _sync_session_lessons_tx(conn, items, now)

    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    payload = session_payload(conn, row)
    payload["already_completed"] = False
    payload["streak"] = streak_info(conn, date)
    payload["lessons_completed"] = lessons_completed
    return payload
