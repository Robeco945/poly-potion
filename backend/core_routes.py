"""JSON API blueprint for Core 100 and Mix & Match quiz."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from . import core
from . import db as dbmod
from .errors import ApiError

core_api = Blueprint("core_api", __name__, url_prefix="/api")


def _json_body() -> dict:
    data = request.get_json(silent=True)
    if data is None:
        raise ApiError(400, "invalid_body", "a JSON object body is required")
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    return data


@core_api.route("/core", methods=["GET"])
def core_get():
    return jsonify(core.core_payload(dbmod.get_db(), request.args.get("lang")))


@core_api.route("/core/quiz", methods=["GET"])
def core_quiz():
    return jsonify(
        core.quiz_payload(
            dbmod.get_db(),
            request.args.get("lang"),
            count_raw=request.args.get("count"),
            mode_raw=request.args.get("mode"),
            seed_raw=request.args.get("seed"),
        )
    )


@core_api.route("/core/check", methods=["POST"])
def core_check():
    return jsonify(core.check_answer(dbmod.get_db(), _json_body()))


@core_api.route("/core/quiz/complete", methods=["POST"])
def core_quiz_complete():
    return jsonify(core.complete_quiz(dbmod.get_db(), _json_body()))


@core_api.route("/core/words/<word_id>/save", methods=["POST"])
def core_word_save(word_id: str):
    return jsonify(core.toggle_save(dbmod.get_db(), word_id))
