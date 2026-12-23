"""AI tutor chat persistence and service logic."""

from __future__ import annotations

import logging
import uuid

from . import ai_engines
from . import ai_prompt
from . import db as dbmod
from .errors import ApiError
from .settings import get_settings

logger = logging.getLogger(__name__)

THREAD_SELECT = """
SELECT t.id, t.language, t.scenario, t.title, t.created_at, t.last_engine,
       (SELECT MAX(m.created_at) FROM chat_messages m WHERE m.thread_id = t.id) AS last_message_at,
       (SELECT COUNT(*) FROM chat_messages m WHERE m.thread_id = t.id) AS message_count,
       (SELECT m.content FROM chat_messages m WHERE m.thread_id = t.id
        ORDER BY m.created_at DESC, m.rowid DESC LIMIT 1) AS last_message_text
FROM chat_threads t
"""

MEMORY_SELECT = "SELECT id, lang, kind, text, source_thread_id, created_at"

THREAD_CREATE_WARNING = (
    "The thread was created, but the tutor could not start the conversation right now. "
    "Send a message when an AI engine is available."
)
MAX_SCENARIO_CHARS = 200
MAX_MESSAGE_CHARS = 4000
MAX_QUICK_TEXT_CHARS = 500
MAX_QUICK_QUESTION_CHARS = 1000
MAX_QUICK_SOURCE_CHARS = 120
QUICK_ASK_TITLE_CHARS = 60
AUTO_TITLE_CHARS = 60
PREVIEW_CHARS = 80
MEMORY_TEXT_CHARS = 240
MEMORY_MANUAL_TEXT_CHARS = 400
MEMORY_CAP = 200


def _collapse_ws(value) -> str:
    return " ".join(str(value or "").split())


def _truncate(text: str, max_chars: int, suffix: str = "…") -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - len(suffix)].rstrip() + suffix


def _thread_payload(row) -> dict:
    preview_text = _collapse_ws(row["last_message_text"]) if row["last_message_text"] is not None else ""
    return {
        "id": row["id"],
        "lang": row["language"],
        "scenario": row["scenario"],
        "title": row["title"],
        "created_at": row["created_at"],
        "last_message_at": row["last_message_at"],
        "last_engine": row["last_engine"],
        "message_count": int(row["message_count"] or 0),
        "last_message_preview": _truncate(preview_text, PREVIEW_CHARS) if preview_text else None,
    }


def _message_payload(row) -> dict:
    return {
        "id": row["id"],
        "role": row["role"],
        "text": row["content"],
        "engine": row["engine"],
        "created_at": row["created_at"],
        "translation": row["translation"],
        "translation_engine": row["translation_engine"],
    }


def list_threads(conn) -> list[dict]:
    rows = conn.execute(
        THREAD_SELECT
        + " ORDER BY (last_message_at IS NULL), last_message_at DESC, t.updated_at DESC, t.rowid DESC"
    ).fetchall()
    return [_thread_payload(row) for row in rows]


def get_thread(conn, thread_id: str) -> dict:
    row = conn.execute(THREAD_SELECT + " WHERE t.id = ?", (thread_id,)).fetchone()
    if row is None:
        raise ApiError(404, "thread_not_found", f"chat thread not found: {thread_id}")
    return _thread_payload(row)


def list_messages(conn, thread_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, role, content, engine, created_at, translation, translation_engine
        FROM chat_messages
        WHERE thread_id = ?
        ORDER BY created_at ASC, rowid ASC
        """,
        (thread_id,),
    ).fetchall()
    return [_message_payload(row) for row in rows]


def get_thread_detail(conn, thread_id: str) -> dict:
    thread = get_thread(conn, thread_id)
    return {"thread": thread, "messages": list_messages(conn, thread_id)}


def recent_history(conn, thread_id: str, limit: int = ai_prompt.HISTORY_LIMIT) -> list[dict]:
    rows = conn.execute(
        """
        SELECT role, content
        FROM chat_messages
        WHERE thread_id = ?
        ORDER BY created_at DESC, rowid DESC
        LIMIT ?
        """,
        (thread_id, limit),
    ).fetchall()
    history = [
        {"role": row["role"], "content": row["content"]}
        for row in reversed(rows)
        if row["role"] in ("user", "assistant")
    ]
    return ai_prompt.trim_history(history, limit=limit)


def _generate_safely(request: dict, preferred: str) -> dict:
    try:
        return ai_engines.generate(request, preferred=preferred)
    except Exception:
        return {
            "ok": False,
            "engine": None,
            "text": None,
            "error": "ai_unavailable",
            "message": ai_engines.AI_UNAVAILABLE_MESSAGE,
            "tried": [],
        }


def _record_user(conn, thread_id: str, text: str, title: str | None = None) -> dict:
    msg_id = uuid.uuid4().hex
    now = dbmod.now_iso()
    with conn:
        conn.execute(
            "INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at) VALUES (?, ?, 'user', ?, NULL, ?)",
            (msg_id, thread_id, text, now),
        )
        conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (now, thread_id))
        if title:
            conn.execute("UPDATE chat_threads SET title = ? WHERE id = ?", (title, thread_id))
    return {
        "id": msg_id,
        "role": "user",
        "text": text,
        "engine": None,
        "created_at": now,
        "translation": None,
        "translation_engine": None,
    }


def _record_assistant(
    conn,
    thread_id: str,
    text: str,
    engine: str,
    opencode_session_id: str | None = None,
) -> dict:
    msg_id = uuid.uuid4().hex
    now = dbmod.now_iso()
    with conn:
        conn.execute(
            "INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at) VALUES (?, ?, 'assistant', ?, ?, ?)",
            (msg_id, thread_id, text, engine, now),
        )
        conn.execute(
            "UPDATE chat_threads SET last_engine = ?, updated_at = ? WHERE id = ?",
            (engine, now, thread_id),
        )
        if engine == "opencode" and opencode_session_id:
            conn.execute(
                "UPDATE chat_threads SET opencode_session_id = ? WHERE id = ?",
                (opencode_session_id, thread_id),
            )
        elif engine != "opencode":
            conn.execute(
                "UPDATE chat_threads SET opencode_session_id = NULL WHERE id = ?",
                (thread_id,),
            )
    return {
        "id": msg_id,
        "role": "assistant",
        "text": text,
        "engine": engine,
        "created_at": now,
        "translation": None,
        "translation_engine": None,
    }


def _memory_payload(row) -> dict:
    return {
        "id": int(row["id"]),
        "lang": row["lang"],
        "kind": row["kind"],
        "text": row["text"],
        "source_thread_id": row["source_thread_id"],
        "created_at": row["created_at"],
    }


def list_memory(conn, limit: int | None = None) -> list[dict]:
    sql = MEMORY_SELECT + " FROM tutor_memory ORDER BY created_at DESC, id DESC"
    params: tuple = ()
    if limit is not None:
        sql += " LIMIT ?"
        params = (int(limit),)
    rows = conn.execute(sql, params).fetchall()
    return [_memory_payload(row) for row in rows]


def memory_payload(conn, limit: int | None = None) -> dict:
    items = list_memory(conn, limit=limit)
    return {"items": items, "count": len(items)}


def _memory_dedupe_key(lang, kind, text) -> tuple:
    return (lang, kind, _collapse_ws(text).casefold())


def capture_memory(
    conn,
    lang: str | None,
    kind: str,
    text: str,
    source_thread_id: str | None = None,
    max_chars: int = MEMORY_TEXT_CHARS,
) -> dict | None:
    normalized = _truncate(_collapse_ws(text), max_chars)
    if not normalized:
        return None
    kind_value = (kind or "").strip() or "note"
    lang_value = lang.strip() if isinstance(lang, str) and lang.strip() else None
    now = dbmod.now_iso()
    key = _memory_dedupe_key(lang_value, kind_value, normalized)
    rows = conn.execute(
        MEMORY_SELECT + " FROM tutor_memory ORDER BY created_at DESC, id DESC"
    ).fetchall()
    existing = None
    for row in rows:
        if _memory_dedupe_key(row["lang"], row["kind"], row["text"]) == key:
            existing = row
            break
    with conn:
        if existing is not None:
            conn.execute(
                "UPDATE tutor_memory SET created_at = ?, source_thread_id = ? WHERE id = ?",
                (now, source_thread_id, existing["id"]),
            )
            entry_id = existing["id"]
        else:
            cursor = conn.execute(
                """
                INSERT INTO tutor_memory (lang, kind, text, source_thread_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (lang_value, kind_value, normalized, source_thread_id, now),
            )
            entry_id = cursor.lastrowid
        conn.execute(
            """
            DELETE FROM tutor_memory WHERE id NOT IN (
                SELECT id FROM tutor_memory ORDER BY created_at DESC, id DESC LIMIT ?
            )
            """,
            (MEMORY_CAP,),
        )
        row = conn.execute(MEMORY_SELECT + " FROM tutor_memory WHERE id = ?", (entry_id,)).fetchone()
    return _memory_payload(row) if row is not None else None


def _capture_memory_safely(conn, lang, kind, text, source_thread_id) -> None:
    try:
        capture_memory(conn, lang, kind, text, source_thread_id)
    except Exception:
        logger.warning("tutor memory capture failed", exc_info=True)


def _memory_for_prompt(conn) -> list[dict]:
    try:
        return list_memory(conn, limit=ai_prompt.MEMORY_SCAN_LIMIT)
    except Exception:
        logger.warning("tutor memory load failed", exc_info=True)
        return []


def _utility_session_get(conn, scope: str) -> str | None:
    row = conn.execute(
        "SELECT session_id FROM tutor_utility_sessions WHERE scope = ?", (scope,)
    ).fetchone()
    if row is None:
        return None
    value = row["session_id"]
    return value if isinstance(value, str) and value.strip() else None


def _utility_session_set(conn, scope: str, session_id: str) -> None:
    if not session_id:
        return
    now = dbmod.now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO tutor_utility_sessions (scope, session_id, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(scope) DO UPDATE SET
                session_id = excluded.session_id,
                updated_at = excluded.updated_at
            """,
            (scope, session_id, now, now),
        )


def quick_ask_memory_text(text: str, question: str) -> str:
    excerpt = _collapse_ws(text)
    query = _collapse_ws(question)
    if excerpt and query:
        raw = f'"{excerpt}" — {query}'
    elif excerpt:
        raw = f'"{excerpt}"'
    else:
        raw = query
    return _truncate(_collapse_ws(raw), MEMORY_TEXT_CHARS)


def create_memory(conn, body: dict) -> tuple[dict, int]:
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(400, "invalid_text", "'text' must be a non-empty string")
    text = text.strip()
    if len(text) > MEMORY_MANUAL_TEXT_CHARS:
        raise ApiError(
            400,
            "invalid_text",
            f"text must be {MEMORY_MANUAL_TEXT_CHARS} characters or fewer",
        )
    lang = body.get("lang")
    if lang is not None:
        if not isinstance(lang, str):
            raise ApiError(400, "invalid_lang", "'lang' must be a language code or null")
        lang = lang.strip() or None
        if lang is not None:
            row = conn.execute("SELECT code FROM languages WHERE code = ?", (lang,)).fetchone()
            if row is None:
                raise ApiError(400, "unknown_language", f"unknown language: {lang}")
    kind_raw = body.get("kind", "note")
    if kind_raw is None:
        kind_raw = "note"
    if not isinstance(kind_raw, str):
        raise ApiError(400, "invalid_kind", "'kind' must be a string")
    kind = kind_raw.strip() or "note"
    if kind != "note":
        raise ApiError(400, "invalid_kind", "kind must be 'note'")
    item = capture_memory(
        conn, lang, kind, text, None, max_chars=MEMORY_MANUAL_TEXT_CHARS
    )
    return {"item": item}, 201


def delete_memory(conn, memory_id) -> dict:
    try:
        value = int(str(memory_id).strip())
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_memory_id", "memory id must be an integer")
    if value <= 0:
        raise ApiError(404, "memory_not_found", f"memory entry not found: {memory_id}")
    with conn:
        cursor = conn.execute("DELETE FROM tutor_memory WHERE id = ?", (value,))
        if cursor.rowcount == 0:
            raise ApiError(404, "memory_not_found", f"memory entry not found: {memory_id}")
    return {"deleted": True}


def clear_memory(conn) -> dict:
    with conn:
        cursor = conn.execute("DELETE FROM tutor_memory")
    return {"deleted": int(cursor.rowcount or 0)}


def auto_title(text: str) -> str:
    return _truncate(_collapse_ws(text), AUTO_TITLE_CHARS)


def _needs_auto_title(title, scenario) -> bool:
    current = (title or "").strip()
    if not current or current.casefold() == "new chat":
        return True
    if scenario and current == str(scenario).strip():
        return True
    return False


def scenarios_payload(lang: str | None) -> dict:
    if not lang:
        raise ApiError(400, "unknown_language", "lang query parameter is required")
    if lang not in ai_prompt.LANGUAGE_PROFILES:
        raise ApiError(400, "unknown_language", f"unknown language: {lang}")
    return ai_prompt.scenarios_payload(lang)


def engines_payload(conn) -> dict:
    preferred = get_settings(conn)["ai_engine"]
    availability = ai_engines.probe_engines()
    order = ai_engines.ordered_engine_ids(preferred, availability)
    engines = []
    for engine in ai_engines.ENGINE_IDS:
        info = availability.get(engine, {})
        engines.append(
            {
                "id": engine,
                "available": bool(info.get("available")),
                "detail": str(info.get("detail") or ""),
            }
        )
    return {"engines": engines, "order": order, "preferred": preferred}


def create_thread(conn, body: dict) -> dict:
    lang = body.get("lang")
    if not isinstance(lang, str) or not lang.strip():
        raise ApiError(400, "invalid_language", "lang is required")
    lang = lang.strip()
    lang_row = conn.execute("SELECT code FROM languages WHERE code = ?", (lang,)).fetchone()
    if lang_row is None:
        raise ApiError(400, "unknown_language", f"unknown language: {lang}")
    settings = get_settings(conn)
    if lang not in settings["active_languages"]:
        raise ApiError(400, "language_not_active", f"language is not active in settings: {lang}")

    scenario_raw = body.get("scenario", "")
    if scenario_raw is None:
        scenario_raw = ""
    if not isinstance(scenario_raw, str):
        raise ApiError(400, "invalid_scenario", "'scenario' must be a string")
    if len(scenario_raw.strip()) > MAX_SCENARIO_CHARS:
        raise ApiError(
            400,
            "invalid_scenario",
            f"scenario must be {MAX_SCENARIO_CHARS} characters or fewer",
        )
    scenario = ai_prompt.resolve_scenario(lang, scenario_raw)

    thread_id = uuid.uuid4().hex
    now = dbmod.now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO chat_threads
                (id, language, scenario, title, engine_pref, last_engine, created_at, updated_at, opencode_session_id)
            VALUES (?, ?, ?, ?, ?, NULL, ?, ?, NULL)
            """,
            (thread_id, lang, scenario, scenario, settings["ai_engine"], now, now),
        )

    request = {
        "mode": "open",
        "lang": lang,
        "scenario": scenario,
        "history": [],
        "user_text": None,
        "opencode_session_id": None,
        "memory": _memory_for_prompt(conn),
    }
    result = _generate_safely(request, settings["ai_engine"])
    payload = {
        "thread": None,
        "assistant_message": None,
        "engine": None,
        "tried": result.get("tried", []),
    }
    if result.get("ok") and result.get("text"):
        payload["assistant_message"] = _record_assistant(
            conn,
            thread_id,
            result["text"],
            result["engine"],
            result.get("opencode_session_id"),
        )
        payload["engine"] = result["engine"]
    else:
        payload["warning"] = THREAD_CREATE_WARNING
    payload["thread"] = get_thread(conn, thread_id)
    return payload


def _quick_optional_field(body: dict, field: str, code: str, max_chars: int, label: str) -> str:
    raw = body.get(field)
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ApiError(400, code, f"'{field}' must be a string")
    value = raw.strip()
    if len(value) > max_chars:
        raise ApiError(400, code, f"{label} must be {max_chars} characters or fewer")
    return value


def quick_ask_title(text: str, question: str) -> str:
    base = " ".join((text or question).split())
    if len(base) > QUICK_ASK_TITLE_CHARS:
        base = base[: QUICK_ASK_TITLE_CHARS - 3].rstrip() + "..."
    return base


def quick_ask_user_text(text: str, question: str, source: str) -> str:
    lines = []
    if text:
        lines.append(f'About: "{text}"')
    if source:
        lines.append(f"Source: {source}")
    lines.append(f"Question: {question or ai_prompt.DEFAULT_QUICK_ASK_QUESTION}")
    return "\n".join(lines)


def quick_ask(conn, body: dict) -> tuple[dict, int]:
    lang = body.get("lang")
    if not isinstance(lang, str) or not lang.strip():
        raise ApiError(400, "invalid_lang", "lang is required")
    lang = lang.strip()
    lang_row = conn.execute("SELECT code FROM languages WHERE code = ?", (lang,)).fetchone()
    if lang_row is None:
        raise ApiError(400, "unknown_language", f"unknown language: {lang}")
    settings = get_settings(conn)
    if lang not in settings["active_languages"]:
        raise ApiError(400, "language_not_active", f"language is not active in settings: {lang}")

    text = _quick_optional_field(body, "text", "invalid_text", MAX_QUICK_TEXT_CHARS, "text")
    question = _quick_optional_field(
        body, "question", "invalid_question", MAX_QUICK_QUESTION_CHARS, "question"
    )
    source = _quick_optional_field(body, "source", "invalid_source", MAX_QUICK_SOURCE_CHARS, "source")
    if not text and not question:
        raise ApiError(
            400,
            "empty_question",
            "Select some text or ask a question so the tutor has something to explain.",
        )

    thread_id = uuid.uuid4().hex
    now = dbmod.now_iso()
    scenario = ai_prompt.QUICK_ASK_SCENARIO
    title = quick_ask_title(text, question)
    with conn:
        conn.execute(
            """
            INSERT INTO chat_threads
                (id, language, scenario, title, engine_pref, last_engine, created_at, updated_at, opencode_session_id)
            VALUES (?, ?, ?, ?, ?, NULL, ?, ?, NULL)
            """,
            (thread_id, lang, scenario, title, settings["ai_engine"], now, now),
        )
    user_content = quick_ask_user_text(text, question, source)
    memory = _memory_for_prompt(conn)
    user_message = _record_user(conn, thread_id, user_content)
    _capture_memory_safely(conn, lang, "quick_ask", quick_ask_memory_text(text, question), thread_id)
    utility_scope = f"quick_ask:{lang}"
    request = {
        "mode": "explain",
        "lang": lang,
        "scenario": scenario,
        "history": [],
        "user_text": user_content,
        "text": text,
        "question": question,
        "source": source,
        "opencode_session_id": _utility_session_get(conn, utility_scope),
        "memory": memory,
    }
    result = _generate_safely(request, settings["ai_engine"])
    if result.get("ok") and result.get("text"):
        if result.get("engine") == "opencode" and result.get("opencode_session_id"):
            _utility_session_set(conn, utility_scope, result["opencode_session_id"])
        assistant_message = _record_assistant(
            conn,
            thread_id,
            result["text"],
            result["engine"],
            result.get("opencode_session_id"),
        )
        return (
            {
                "thread": get_thread(conn, thread_id),
                "user_message": user_message,
                "assistant_message": assistant_message,
                "engine": result["engine"],
                "tried": result.get("tried", []),
            },
            200,
        )
    return (
        {
            "error": "ai_unavailable",
            "message": result.get("message") or ai_engines.AI_UNAVAILABLE_MESSAGE,
            "thread": get_thread(conn, thread_id),
            "user_message": user_message,
            "assistant_message": None,
            "engine": None,
            "tried": result.get("tried", []),
        },
        503,
    )


def send_message(conn, thread_id: str, body: dict) -> tuple[dict, int]:
    thread_row = conn.execute("SELECT * FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
    if thread_row is None:
        raise ApiError(404, "thread_not_found", f"chat thread not found: {thread_id}")
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(400, "invalid_text", "'text' must be a non-empty string")
    text = text.strip()
    if len(text) > MAX_MESSAGE_CHARS:
        raise ApiError(
            400,
            "invalid_text",
            f"text must be {MAX_MESSAGE_CHARS} characters or fewer",
        )

    history = recent_history(conn, thread_id, limit=ai_prompt.HISTORY_LIMIT)
    prior_user_count = conn.execute(
        "SELECT COUNT(*) AS n FROM chat_messages WHERE thread_id = ? AND role = 'user'",
        (thread_id,),
    ).fetchone()["n"]
    new_title = None
    if prior_user_count == 0 and _needs_auto_title(thread_row["title"], thread_row["scenario"]):
        new_title = auto_title(text)
    memory = _memory_for_prompt(conn)
    user_message = _record_user(conn, thread_id, text, title=new_title)
    _capture_memory_safely(conn, thread_row["language"], "chat", text, thread_id)
    settings = get_settings(conn)
    is_quick_ask = thread_row["scenario"] == ai_prompt.QUICK_ASK_SCENARIO
    request = {
        "mode": "explain" if is_quick_ask else "reply",
        "lang": thread_row["language"],
        "scenario": thread_row["scenario"],
        "history": history,
        "user_text": text,
        "opencode_session_id": thread_row["opencode_session_id"],
        "memory": memory,
    }
    if is_quick_ask:
        request.update({"text": None, "question": None, "source": None})
    result = _generate_safely(request, settings["ai_engine"])
    if result.get("ok") and result.get("text"):
        if is_quick_ask and result.get("engine") == "opencode" and result.get("opencode_session_id"):
            _utility_session_set(
                conn, f"quick_ask:{thread_row['language']}", result["opencode_session_id"]
            )
        assistant_message = _record_assistant(
            conn,
            thread_id,
            result["text"],
            result["engine"],
            result.get("opencode_session_id"),
        )
        return (
            {
                "user_message": user_message,
                "assistant_message": assistant_message,
                "engine": result["engine"],
                "tried": result.get("tried", []),
            },
            200,
        )
    return (
        {
            "error": "ai_unavailable",
            "message": result.get("message") or ai_engines.AI_UNAVAILABLE_MESSAGE,
            "user_message": user_message,
            "assistant_message": None,
            "engine": None,
            "tried": result.get("tried", []),
        },
        503,
    )


def translate_message(conn, message_id: str) -> tuple[dict, int]:
    row = conn.execute(
        """
        SELECT m.id, m.content, m.translation, m.translation_engine,
               t.language, t.scenario
        FROM chat_messages m
        JOIN chat_threads t ON t.id = m.thread_id
        WHERE m.id = ?
        """,
        (message_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "message_not_found", f"chat message not found: {message_id}")
    if row["scenario"] == ai_prompt.QUICK_ASK_SCENARIO:
        raise ApiError(
            400,
            "translate_not_supported",
            "Quick ask answers are already in English.",
        )
    stored = row["translation"]
    if isinstance(stored, str) and stored.strip():
        return (
            {
                "message_id": row["id"],
                "translation": stored,
                "engine": row["translation_engine"],
                "cached": True,
                "tried": [],
            },
            200,
        )
    settings = get_settings(conn)
    utility_scope = "translate"
    request = {
        "mode": "translate",
        "lang": row["language"],
        "text": row["content"],
        "opencode_session_id": _utility_session_get(conn, utility_scope),
    }
    result = _generate_safely(request, settings["ai_engine"])
    raw_text = result.get("text")
    translation = raw_text.strip() if isinstance(raw_text, str) else ""
    if result.get("ok") and translation:
        engine = result["engine"]
        if engine == "opencode" and result.get("opencode_session_id"):
            _utility_session_set(conn, utility_scope, result["opencode_session_id"])
        with conn:
            conn.execute(
                "UPDATE chat_messages SET translation = ?, translation_engine = ? WHERE id = ?",
                (translation, engine, message_id),
            )
        return (
            {
                "message_id": message_id,
                "translation": translation,
                "engine": engine,
                "cached": False,
                "tried": result.get("tried", []),
            },
            200,
        )
    return (
        {
            "error": "ai_unavailable",
            "message": result.get("message") or ai_engines.AI_UNAVAILABLE_MESSAGE,
            "message_id": message_id,
            "translation": None,
            "engine": None,
            "cached": False,
            "tried": result.get("tried", []),
        },
        503,
    )


def delete_thread(conn, thread_id: str) -> dict:
    row = conn.execute("SELECT id FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
    if row is None:
        raise ApiError(404, "thread_not_found", f"chat thread not found: {thread_id}")
    with conn:
        conn.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
        conn.execute("DELETE FROM chat_threads WHERE id = ?", (thread_id,))
    return {"thread_id": thread_id, "deleted": True}


def ai_feedback(conn, exercise_id: str, body: dict) -> tuple[dict, int]:
    answer = body.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        raise ApiError(400, "invalid_answer", "'answer' must be a non-empty string")
    row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    if row is None:
        raise ApiError(404, "exercise_not_found", f"exercise not found: {exercise_id}")
    exercise = dbmod.row_to_dict(row)
    exercise["payload"] = dbmod.loads(exercise.get("payload"), {})
    exercise["alternatives"] = dbmod.loads(exercise.get("alternatives"), [])

    settings = get_settings(conn)
    utility_scope = "feedback"
    request = {
        "mode": "feedback",
        "lang": exercise["language"],
        "scenario": "",
        "history": [],
        "user_text": answer.strip(),
        "opencode_session_id": _utility_session_get(conn, utility_scope),
        "exercise": exercise,
        "memory": _memory_for_prompt(conn),
    }
    result = _generate_safely(request, settings["ai_engine"])
    if result.get("ok") and result.get("text"):
        if result.get("engine") == "opencode" and result.get("opencode_session_id"):
            _utility_session_set(conn, utility_scope, result["opencode_session_id"])
        return (
            {
                "feedback": result["text"],
                "engine": result["engine"],
                "tried": result.get("tried", []),
            },
            200,
        )
    return (
        {
            "error": "ai_unavailable",
            "message": result.get("message") or ai_engines.AI_UNAVAILABLE_MESSAGE,
            "feedback": None,
            "engine": None,
            "tried": result.get("tried", []),
        },
        503,
    )
