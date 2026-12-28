"""JSON API blueprint for per-language endpoints (/api/languages)."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from . import db as dbmod
from . import vocab
from .errors import ApiError

languages_api = Blueprint("languages_api", __name__, url_prefix="/api/languages")


def _json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    return data


def _query_bool(name: str) -> bool:
    value = (request.args.get(name) or "").strip().lower()
    return value in ("1", "true", "yes", "on")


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
