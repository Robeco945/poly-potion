"""JSON API blueprint for per-language endpoints (/api/languages)."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from . import clock
from . import db as dbmod
from . import progress
from . import schedule as schedule_mod
from . import sentence_words
from . import sessions as sessions_mod
from . import srs
from . import vocab
from .errors import ApiError
from .settings import get_settings

languages_api = Blueprint("languages_api", __name__, url_prefix="/api/languages")


def _json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    return data


def _query_bool(name: str) -> bool:
    value = (request.args.get(name) or "").strip().lower()
    return value in ("1", "true", "yes", "on")


@languages_api.route("/overview", methods=["GET"])
def languages_overview():
    conn = dbmod.get_db()
    now = clock.now_utc()
    today = clock.local_date_for(now)
    settings = get_settings(conn)
    resolved = schedule_mod.main_language_for_date(
        settings["schedule"], settings["active_languages"], today
    )
    suggested = resolved["main_language"]
    due_iso = clock.to_iso(now)
    active_languages = settings["active_languages"]
    languages = []
    for lr in conn.execute("SELECT * FROM languages ORDER BY sort_order, code").fetchall():
        code = lr["code"]
        due_count = conn.execute(
            "SELECT COUNT(*) AS n FROM srs_cards WHERE language = ? AND suspended = 0 AND due_at <= ?",
            (code, due_iso),
        ).fetchone()["n"]
        xp_total = conn.execute(
            "SELECT COALESCE(SUM(xp), 0) AS xp FROM events WHERE language = ?", (code,)
        ).fetchone()["xp"]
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
        next_lesson = None
        done_ids = sessions_mod.completed_lesson_ids(conn, code)
        for lesson in sessions_mod.ordered_lessons(conn, code):
            if lesson["id"] not in done_ids:
                next_lesson = {"id": lesson["id"], "title": lesson["title"]}
                break
        learned_words_total = len(
            vocab.learned_pool(
                conn, code, include_started=False, include_phrases=False
            )
        )
        today_row = conn.execute(
            "SELECT * FROM sessions WHERE kind = 'daily' AND date = ? AND language = ? "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (today, code),
        ).fetchone()
        today_session = None
        if today_row is not None:
            summary = progress.session_summary(conn, today_row)
            today_session = {
                "id": summary["id"],
                "language": summary["language"],
                "status": summary["status"],
                "xp": summary["xp"],
                "minutes": summary["minutes"],
                "items_done": summary["items_done"],
                "items_total": summary["items_total"],
            }
        languages.append(
            {
                "code": code,
                "name": lr["name"],
                "native_name": lr["native_name"],
                "active": code in active_languages,
                "suggested_today": code == suggested,
                "due_count": int(due_count),
                "xp_total": int(xp_total),
                "xp_today": progress.xp_for_language_on(conn, code, today),
                "minutes_today": progress.minutes_for_language_on(conn, code, today),
                "lessons_completed": int(lessons_completed),
                "lessons_total": int(lessons_total),
                "next_lesson": next_lesson,
                "learned_words_total": int(learned_words_total),
                "today_session": today_session,
            }
        )
    return jsonify(
        {
            "date": today,
            "weekday": resolved["weekday"],
            "suggested_language": suggested,
            "fallback": resolved["fallback"],
            "global": {
                "minutes_today": progress.minutes_on(conn, today),
                "daily_minutes": settings["daily_minutes"],
                "streak": progress.streak_info(conn, today),
                "due_count_total": srs.count_due(conn, now),
            },
            "languages": languages,
        }
    )


@languages_api.route("/<code>/progress", methods=["GET"])
def language_progress(code: str):
    conn = dbmod.get_db()
    vocab.require_lang(conn, code)
    now = clock.now_utc()
    today = clock.local_date_for(now)
    entry = progress.language_progress_entry(conn, code, today, now)
    rows = conn.execute(
        "SELECT * FROM sessions WHERE status = 'completed' AND language = ? "
        "ORDER BY completed_at DESC, id DESC LIMIT 10",
        (code,),
    ).fetchall()
    recent_sessions = []
    for row in rows:
        summary = progress.session_summary(conn, row)
        recent_sessions.append(
            {
                "id": summary["id"],
                "kind": summary["kind"],
                "language": summary["language"],
                "date": summary["date"],
                "status": summary["status"],
                "xp": summary["xp"],
                "minutes": summary["minutes"],
                "items_done": summary["items_done"],
                "items_total": summary["items_total"],
            }
        )
    return jsonify(
        {
            "code": code,
            "language": entry,
            "minutes_today": progress.minutes_for_language_on(conn, code, today),
            "xp_today": progress.xp_for_language_on(conn, code, today),
            "recent_sessions": recent_sessions,
        }
    )


@languages_api.route("/<code>/sentence-words", methods=["GET"])
def sentence_words_list(code: str):
    conn = dbmod.get_db()
    vocab.require_lang(conn, code)
    return jsonify(
        sentence_words.stats_payload(
            conn,
            code,
            limit_raw=request.args.get("limit"),
            only_mistakes=_query_bool("only_mistakes"),
        )
    )


@languages_api.route("/<code>/words", methods=["GET"])
def words_list(code: str):
    conn = dbmod.get_db()
    vocab.require_lang(conn, code)
    return jsonify(
        vocab.words_list_payload(
            conn, code, _query_bool("include_started"), _query_bool("include_phrases")
        )
    )


@languages_api.route("/<code>/words/quiz", methods=["GET"])
def words_quiz(code: str):
    conn = dbmod.get_db()
    vocab.require_lang(conn, code)
    return jsonify(
        vocab.words_quiz_payload(
            conn,
            code,
            count_raw=request.args.get("count"),
            style_raw=request.args.get("style"),
            include_started=_query_bool("include_started"),
            include_phrases=_query_bool("include_phrases"),
            seed_raw=request.args.get("seed"),
            direction_raw=request.args.get("direction"),
        )
    )


@languages_api.route("/<code>/words/quiz/check", methods=["POST"])
def words_quiz_check(code: str):
    conn = dbmod.get_db()
    vocab.require_lang(conn, code)
    return jsonify(vocab.words_check(conn, code, _json_body()))


@languages_api.route("/<code>/words/quiz/complete", methods=["POST"])
def words_quiz_complete(code: str):
    conn = dbmod.get_db()
    vocab.require_lang(conn, code)
    return jsonify(vocab.words_complete(conn, code, _json_body()))


@languages_api.route("/<code>/words/known", methods=["POST"])
def words_known(code: str):
    conn = dbmod.get_db()
    vocab.require_lang(conn, code)
    return jsonify(vocab.words_set_known(conn, code, _json_body()))
