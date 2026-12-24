"""Lesson path: outline with sequential unlock, lesson detail, completion."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from . import clock
from . import db as dbmod
from . import drills as drills_mod
from . import production as production_mod
from .errors import ApiError
from .sessions import ordered_lessons, public_exercise_payload

LESSON_XP = 50


def _progress_map(conn) -> dict[str, dict]:
    rows = conn.execute("SELECT * FROM lesson_progress").fetchall()
    return {r["lesson_id"]: dbmod.row_to_dict(r) for r in rows}


def _progress_view(record: dict | None, locked: bool) -> dict:
    if record is None:
        return {
            "status": "not_started",
            "completed": False,
            "locked": locked,
            "attempts": 0,
            "started_at": None,
            "completed_at": None,
        }
    return {
        "status": record["status"],
        "completed": record["status"] == "completed",
        "locked": locked,
        "attempts": record["attempts"],
        "started_at": record["started_at"],
        "completed_at": record["completed_at"],
    }


def _lesson_states(conn, language: str) -> list[dict]:
    lessons = ordered_lessons(conn, language)
    progress = _progress_map(conn)
    states = []
    prev_completed = True  # first lesson always unlocked
    for lesson in lessons:
        record = progress.get(lesson["id"])
        completed = bool(record and record["status"] == "completed")
        locked = not prev_completed
        states.append({**lesson, "record": record, "completed": completed, "locked": locked})
        prev_completed = completed
    return states


def _language_meta(conn, code: str) -> dict:
    row = conn.execute("SELECT * FROM languages WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise ApiError(404, "unknown_language", f"unknown language: {code}")
    return dbmod.row_to_dict(row)


def _units_for_language(conn, language: str) -> list[dict]:
    states = _lesson_states(conn, language)
    by_unit: dict[str, list[dict]] = {}
    for s in states:
        by_unit.setdefault(s["unit_id"], []).append(s)
    unit_rows = conn.execute(
        "SELECT * FROM units WHERE language = ? ORDER BY sort_order, id", (language,)
    ).fetchall()
    units = []
    for u in unit_rows:
        unit = dbmod.row_to_dict(u)
        lessons = []
        for s in by_unit.get(u["id"], []):
            lessons.append(
                {
                    "id": s["id"],
                    "unit_id": s["unit_id"],
                    "language": s["language"],
                    "title": s["title"],
                    "subtitle": s["subtitle"],
                    "type": s["type"],
                    "cefr": s["cefr"],
                    "estimated_minutes": s["estimated_minutes"],
                    "sort_order": s["sort_order"],
                    "locked": s["locked"],
                    "completed": s["completed"],
                    "progress": _progress_view(s["record"], s["locked"]),
                }
            )
        lessons.sort(key=lambda x: (x["sort_order"], x["id"]))
        unit["lessons"] = lessons
        units.append(unit)
    # Lessons whose unit id is missing shouldn't happen (validated), ignore.
    return units


def outline(conn, language: str | None = None) -> dict:
    if language:
        meta = _language_meta(conn, language)
        return {
            "code": meta["code"],
            "name": meta["name"],
            "native_name": meta["native_name"],
            "units": _units_for_language(conn, language),
        }
    rows = conn.execute("SELECT code, name, native_name FROM languages ORDER BY sort_order, code").fetchall()
    return {
        "languages": [
            {
                "code": r["code"],
                "name": r["name"],
                "native_name": r["native_name"],
                "units": _units_for_language(conn, r["code"]),
            }
            for r in rows
        ]
    }


def _lesson_or_404(conn, lesson_id: str) -> dict:
    row = conn.execute(
        """
        SELECT l.*, u.title AS unit_title, u.sort_order AS unit_sort_order
        FROM lessons l JOIN units u ON u.id = l.unit_id
        WHERE l.id = ?
        """,
        (lesson_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "lesson_not_found", f"lesson not found: {lesson_id}")
    return dbmod.row_to_dict(row)


def _state_for(conn, lesson: dict) -> dict:
    for state in _lesson_states(conn, lesson["language"]):
        if state["id"] == lesson["id"]:
            return state
    raise ApiError(404, "lesson_not_found", f"lesson not found: {lesson['id']}")


def _lesson_items(conn, lesson: dict) -> list[dict]:
    """Lesson item rows, including the pack_id fallback (lesson_id is primary)."""
    lesson_id = lesson["id"]
    items = dbmod.rows_to_dicts(
        conn.execute(
            "SELECT * FROM items WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)
        ).fetchall()
    )
    if lesson.get("pack_id"):
        pack_items = dbmod.rows_to_dicts(
            conn.execute(
                "SELECT * FROM items WHERE pack_id = ? AND (lesson_id IS NULL OR lesson_id != ?) ORDER BY sort_order, id",
                (lesson["pack_id"], lesson_id),
            ).fetchall()
        )
        if pack_items:
            items = sorted([*items, *pack_items], key=lambda item: (item["sort_order"], item["id"]))
    return items


def _lesson_exercise_rows(conn, lesson: dict) -> list[dict]:
    """Lesson exercise rows, including the pack fallback via the item's pack_id."""
    lesson_id = lesson["id"]
    exercise_rows = dbmod.rows_to_dicts(
        conn.execute(
            "SELECT * FROM exercises WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)
        ).fetchall()
    )
    if lesson.get("pack_id"):
        pack_exercises = dbmod.rows_to_dicts(
            conn.execute(
                """
                SELECT e.* FROM exercises e JOIN items i ON i.id = e.item_id
                WHERE i.pack_id = ? AND (e.lesson_id IS NULL OR e.lesson_id != ?)
                ORDER BY e.sort_order, e.id
                """,
                (lesson["pack_id"], lesson_id),
            ).fetchall()
        )
        if pack_exercises:
            exercise_rows = sorted(
                [*exercise_rows, *pack_exercises], key=lambda ex: (ex["sort_order"], ex["id"])
            )
    return exercise_rows


def get_lesson(conn, lesson_id: str) -> dict:
    lesson = _lesson_or_404(conn, lesson_id)
    state = _state_for(conn, lesson)
    if state["locked"]:
        raise ApiError(403, "lesson_locked", "complete the previous lesson to unlock this one")

    dialogue_rows = conn.execute(
        "SELECT * FROM dialogues WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)
    ).fetchall()
    if not dialogue_rows and lesson.get("pack_id"):
        dialogue_rows = conn.execute(
            "SELECT * FROM dialogues WHERE pack_id = ? ORDER BY sort_order, id", (lesson["pack_id"],)
        ).fetchall()
    dialogues = []
    for d in dialogue_rows:
        lines = dbmod.rows_to_dicts(
            conn.execute("SELECT * FROM dialogue_lines WHERE dialogue_id = ? ORDER BY seq", (d["id"],)).fetchall()
        )
        dialogues.append(
            {
                "id": d["id"],
                "title": d["title"],
                "description": d["description"],
                "situation": d["situation"],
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
        )

    items = _lesson_items(conn, lesson)
    for item in items:
        item["tags"] = dbmod.loads(item["tags"], [])
        item["favourite"] = bool(item["favourite"])
        for drop in ("created_at", "updated_at"):
            item.pop(drop, None)

    grammar_rows = dbmod.rows_to_dicts(
        conn.execute(
            "SELECT * FROM grammar_points WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)
        ).fetchall()
    )
    for g in grammar_rows:
        g["examples"] = dbmod.loads(g["examples"], [])

    script_rows = dbmod.rows_to_dicts(
        conn.execute(
            "SELECT * FROM script_modules WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)
        ).fetchall()
    )
    for s in script_rows:
        s["sections"] = dbmod.loads(s["sections"], [])

    pack = None
    if lesson.get("pack_id"):
        pack_row = conn.execute("SELECT * FROM phrase_packs WHERE id = ?", (lesson["pack_id"],)).fetchone()
        if pack_row is not None:
            pack = dbmod.row_to_dict(pack_row)

    exercise_rows = _lesson_exercise_rows(conn, lesson)
    exercises = [
        {
            "id": ex["id"],
            "type": ex["type"],
            "prompt": ex["prompt"],
            "payload": public_exercise_payload(ex),
            "sort_order": ex["sort_order"],
        }
        for ex in exercise_rows
    ]

    out = {
        "id": lesson["id"],
        "unit_id": lesson["unit_id"],
        "unit_title": lesson["unit_title"],
        "language": lesson["language"],
        "title": lesson["title"],
        "subtitle": lesson["subtitle"],
        "type": lesson["type"],
        "cefr": lesson["cefr"],
        "estimated_minutes": lesson["estimated_minutes"],
        "sort_order": lesson["sort_order"],
        "pack_id": lesson["pack_id"],
        "locked": False,
        "completed": state["completed"],
        "progress": _progress_view(state["record"], False),
        "phrase_pack": pack,
        "dialogues": dialogues,
        "items": items,
        "grammar_points": grammar_rows,
        "script_modules": script_rows,
        "exercises": exercises,
        "drill": drills_mod.drill_stats(conn, lesson_id),
        "production": production_mod.production_stats(conn, lesson_id),
    }
    return {"lesson": out}


def mark_lesson_in_progress_tx(conn, lesson_id: str, now_iso: str) -> None:
    """Create/touch an in-progress lesson_progress row inside the caller's transaction."""
    row = conn.execute(
        "SELECT status FROM lesson_progress WHERE lesson_id = ?", (lesson_id,)
    ).fetchone()
    if row is None:
        conn.execute(
            """
            INSERT INTO lesson_progress (lesson_id, status, attempts, started_at, completed_at, updated_at)
            VALUES (?, 'in_progress', 0, ?, NULL, ?)
            """,
            (lesson_id, now_iso, now_iso),
        )
    elif row["status"] != "completed":
        conn.execute(
            "UPDATE lesson_progress SET updated_at = ? WHERE lesson_id = ?",
            (now_iso, lesson_id),
        )


def complete_lesson_tx(conn, lesson: dict, now: datetime) -> bool:
    """Mark a lesson completed and emit one lesson_completed event inside the caller's transaction.

    The caller is responsible for lock/already-completed checks. Returns True if
    the lesson row was changed (False if it was already completed).
    """
    now_iso = clock.to_iso(now)
    date = clock.local_date_for(now)
    row = conn.execute(
        "SELECT status FROM lesson_progress WHERE lesson_id = ?", (lesson["id"],)
    ).fetchone()
    if row is not None and row["status"] == "completed":
        return False
    if row is None:
        conn.execute(
            """
            INSERT INTO lesson_progress (lesson_id, status, attempts, started_at, completed_at, updated_at)
            VALUES (?, 'completed', 1, ?, ?, ?)
            """,
            (lesson["id"], now_iso, now_iso, now_iso),
        )
    else:
        conn.execute(
            """
            UPDATE lesson_progress
            SET status = 'completed', attempts = attempts + 1, completed_at = ?, updated_at = ?
            WHERE lesson_id = ?
            """,
            (now_iso, now_iso, lesson["id"]),
        )
    conn.execute(
        """
        INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
        VALUES ('lesson_completed', ?, ?, ?, 'lesson', ?, 0, ?, '{}')
        """,
        (date, now_iso, lesson["language"], lesson["id"], LESSON_XP),
    )
    return True


def complete_lesson(conn, lesson_id: str, action, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    if action != "complete":
        raise ApiError(400, "invalid_action", "action must be 'complete'")
    lesson = _lesson_or_404(conn, lesson_id)
    state = _state_for(conn, lesson)
    if state["locked"]:
        raise ApiError(403, "lesson_locked", "complete the previous lesson to unlock this one")
    already = bool(state["record"] and state["record"]["status"] == "completed")
    xp_gained = 0
    if not already:
        with conn:
            if complete_lesson_tx(conn, lesson, now):
                xp_gained = LESSON_XP

    ordered = ordered_lessons(conn, lesson["language"])
    ids = [l["id"] for l in ordered]
    next_lesson_id = None
    if lesson_id in ids:
        idx = ids.index(lesson_id)
        if idx + 1 < len(ids):
            next_lesson_id = ids[idx + 1]
    return {
        "lesson_id": lesson_id,
        "completed": True,
        "already_completed": already,
        "xp_gained": xp_gained,
        "next_lesson_id": next_lesson_id,
    }
