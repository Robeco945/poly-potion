"""JSON API blueprint for Poly Potion."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from . import __version__
from . import clock
from . import content as content_mod
from . import db as dbmod
from . import drills as drills_mod
from . import grading
from . import lessons as lessons_mod
from . import phrasebook as phrasebook_mod
from . import production as production_mod
from . import progress as progress_mod
from . import schedule as schedule_mod
from . import sessions as sessions_mod
from . import srs as srs_mod
from .errors import ApiError
from .settings import get_settings, update_settings

api = Blueprint("api", __name__)


def _json_body(required: bool = False) -> dict:
    data = request.get_json(silent=True)
    if data is None:
        if required:
            raise ApiError(400, "invalid_body", "a JSON object body is required")
        return {}
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    return data


def _query_bool(name: str) -> bool:
    value = (request.args.get(name) or "").strip().lower()
    return value in ("1", "true", "yes", "on")


@api.route("/healthz", methods=["GET"])
def healthz():
    conn = dbmod.get_db()
    seed_row = conn.execute("SELECT value FROM content_meta WHERE key = 'seed_version'").fetchone()
    return jsonify(
        {
            "status": "ok",
            "app": "poly-potion",
            "version": __version__,
            "seed_version": seed_row["value"] if seed_row else None,
            "date": clock.local_date(),
        }
    )


@api.route("/api/settings", methods=["GET"])
def settings_get():
    return jsonify(get_settings(dbmod.get_db()))


@api.route("/api/settings", methods=["PUT"])
def settings_put():
    body = _json_body(required=True)
    conn = dbmod.get_db()
    try:
        updated, errors = update_settings(conn, body)
    except Exception as exc:  # pragma: no cover - defensive
        raise ApiError(400, "validation_error", str(exc))
    if errors:
        return jsonify({"error": "validation_error", "messages": errors}), 400
    return jsonify(updated)


@api.route("/api/home", methods=["GET"])
def home():
    return jsonify(progress_mod.home_payload(dbmod.get_db()))


@api.route("/api/srs/due", methods=["GET"])
def srs_due():
    conn = dbmod.get_db()
    limit_raw = request.args.get("limit", "20")
    try:
        limit = int(limit_raw)
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_limit", "limit must be an integer between 1 and 200")
    if not 1 <= limit <= 200:
        raise ApiError(400, "invalid_limit", "limit must be an integer between 1 and 200")
    language = request.args.get("lang") or None
    if language:
        exists = conn.execute("SELECT 1 FROM languages WHERE code = ?", (language,)).fetchone()
        if exists is None:
            raise ApiError(400, "unknown_language", f"unknown language: {language}")
    settings = get_settings(conn)
    now = clock.now_utc()
    today = clock.local_date_for(now)
    resolved = schedule_mod.main_language_for_date(
        settings["schedule"], settings["active_languages"], today
    )
    main_language = resolved["main_language"]
    all_due = srs_mod.due_cards(conn, now, main_language=main_language, limit=None, language=language)
    cards = all_due[:limit]
    return jsonify(
        {
            "main_language": main_language,
            "now": clock.to_iso(now),
            "total_due": len(all_due),
            "returned": len(cards),
            "cards": cards,
        }
    )


@api.route("/api/srs/<card_id>/grade", methods=["POST"])
def srs_grade(card_id: str):
    body = _json_body(required=True)
    grade = body.get("grade")
    if grade not in srs_mod.GRADES:
        raise ApiError(400, "invalid_grade", "grade must be one of: again, hard, good, easy")
    conn = dbmod.get_db()
    result = srs_mod.apply_grade(conn, card_id, grade)
    if result is None:
        raise ApiError(404, "card_not_found", f"SRS card not found: {card_id}")
    return jsonify(result)


@api.route("/api/sessions/daily", methods=["POST"])
def sessions_daily():
    body = _json_body(required=False)
    conn = dbmod.get_db()
    payload = sessions_mod.start_or_resume_daily(conn, body.get("lang"))
    return jsonify(payload), 200


@api.route("/api/sessions/review", methods=["POST"])
def sessions_review():
    body = _json_body(required=True)
    conn = dbmod.get_db()
    payload = sessions_mod.start_or_resume_review(conn, body.get("lang"))
    return jsonify(payload), 200


@api.route("/api/sessions/<session_id>", methods=["GET"])
def sessions_get(session_id: str):
    return jsonify(sessions_mod.get_session(dbmod.get_db(), session_id))


@api.route("/api/sessions/<session_id>/item/<int:seq>/answer", methods=["POST"])
def sessions_answer(session_id: str, seq: int):
    body = _json_body(required=False)
    return jsonify(sessions_mod.answer_item(dbmod.get_db(), session_id, seq, body))


@api.route("/api/sessions/<session_id>/complete", methods=["POST"])
def sessions_complete(session_id: str):
    return jsonify(sessions_mod.complete_session(dbmod.get_db(), session_id))


@api.route("/api/lessons", methods=["GET"])
def lessons_list():
    lang = request.args.get("lang") or None
    return jsonify(lessons_mod.outline(dbmod.get_db(), lang))


@api.route("/api/lessons/<lesson_id>", methods=["GET"])
def lessons_detail(lesson_id: str):
    return jsonify(lessons_mod.get_lesson(dbmod.get_db(), lesson_id))


@api.route("/api/lessons/<lesson_id>/progress", methods=["POST"])
def lessons_progress(lesson_id: str):
    body = _json_body(required=True)
    return jsonify(lessons_mod.complete_lesson(dbmod.get_db(), lesson_id, body.get("action")))


@api.route("/api/lessons/<lesson_id>/drill", methods=["GET"])
def lesson_drill(lesson_id: str):
    return jsonify(
        drills_mod.drill_payload(
            dbmod.get_db(),
            lesson_id,
            seed_raw=request.args.get("seed"),
            count_raw=request.args.get("count"),
            mode_raw=request.args.get("mode"),
        )
    )


@api.route("/api/lessons/<lesson_id>/drill/check", methods=["POST"])
def lesson_drill_check(lesson_id: str):
    body = _json_body(required=True)
    return jsonify(drills_mod.check_drill(dbmod.get_db(), lesson_id, body))


@api.route("/api/lessons/<lesson_id>/drill/complete", methods=["POST"])
def lesson_drill_complete(lesson_id: str):
    body = _json_body(required=True)
    return jsonify(drills_mod.complete_drill(dbmod.get_db(), lesson_id, body))


@api.route("/api/lessons/<lesson_id>/production", methods=["GET"])
def lesson_production(lesson_id: str):
    return jsonify(
        production_mod.production_payload(
            dbmod.get_db(),
            lesson_id,
            seed_raw=request.args.get("seed"),
            count_raw=request.args.get("count"),
        )
    )


@api.route("/api/lessons/<lesson_id>/production/check", methods=["POST"])
def lesson_production_check(lesson_id: str):
    body = _json_body(required=True)
    return jsonify(production_mod.check_production(dbmod.get_db(), lesson_id, body))


@api.route("/api/lessons/<lesson_id>/production/complete", methods=["POST"])
def lesson_production_complete(lesson_id: str):
    body = _json_body(required=True)
    return jsonify(production_mod.complete_production(dbmod.get_db(), lesson_id, body))


@api.route("/api/exercises/<exercise_id>/check", methods=["POST"])
def exercise_check(exercise_id: str):
    body = _json_body(required=True)
    answer = body.get("answer")
    if not isinstance(answer, str):
        raise ApiError(400, "invalid_answer", "'answer' must be a string")
    conn = dbmod.get_db()
    row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    if row is None:
        raise ApiError(404, "exercise_not_found", f"exercise not found: {exercise_id}")
    exercise = dbmod.row_to_dict(row)
    exercise["payload"] = dbmod.loads(exercise["payload"], {})
    exercise["alternatives"] = dbmod.loads(exercise["alternatives"], [])
    result = grading.check_exercise(exercise, answer)
    expected_text = None
    if exercise["type"] == "multiple_choice":
        for choice in exercise["payload"].get("choices", []):
            if choice.get("key") == result["expected"]:
                expected_text = choice.get("text")
                break
    return jsonify(
        {
            "exercise_id": exercise_id,
            "type": exercise["type"],
            **result,
            "expected_text": expected_text,
        }
    )


@api.route("/api/phrasebook", methods=["GET"])
def phrasebook_list():
    lang = request.args.get("lang") or None
    q = request.args.get("q") or None
    situation = request.args.get("situation") or None
    fav = _query_bool("fav")
    return jsonify(phrasebook_mod.search(dbmod.get_db(), lang=lang, q=q, situation=situation, fav=fav))


@api.route("/api/phrasebook/<item_id>/save", methods=["POST"])
def phrasebook_save(item_id: str):
    return jsonify(phrasebook_mod.toggle_save(dbmod.get_db(), item_id))


@api.route("/api/phrasebook/<item_id>/favourite", methods=["POST"])
def phrasebook_favourite(item_id: str):
    return jsonify(phrasebook_mod.toggle_favourite(dbmod.get_db(), item_id))


@api.route("/api/progress", methods=["GET"])
def progress_get():
    return jsonify(progress_mod.progress_payload(dbmod.get_db()))


@api.route("/api/export", methods=["GET"])
def export_get():
    return jsonify(progress_mod.export_payload(dbmod.get_db()))


@api.route("/api/admin/reseed", methods=["POST"])
def admin_reseed():
    conn = dbmod.get_db()
    content_dir = current_app.config["CONTENT_DIR"]
    try:
        report = content_mod.load_content(content_dir, conn)
    except content_mod.ContentValidationError as exc:
        return jsonify({"error": "content_validation_failed", "errors": exc.errors}), 400
    return jsonify(report)
