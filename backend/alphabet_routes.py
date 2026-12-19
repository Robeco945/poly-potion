"""JSON API blueprint for Cyrillic alphabet drills."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from . import alphabet
from . import db as dbmod
from .errors import ApiError

alphabet_api = Blueprint("alphabet_api", __name__, url_prefix="/api")


def _json_body() -> dict:
    data = request.get_json(silent=True)
    if data is None:
        raise ApiError(400, "invalid_body", "a JSON object body is required")
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    return data


@alphabet_api.route("/alphabet", methods=["GET"])
def alphabet_get():
    return jsonify(alphabet.alphabet_payload(dbmod.get_db(), request.args.get("lang")))


@alphabet_api.route("/alphabet/quiz", methods=["GET"])
def alphabet_quiz():
    return jsonify(
        alphabet.quiz_payload(
            dbmod.get_db(),
            request.args.get("lang"),
            count_raw=request.args.get("count"),
            mode_raw=request.args.get("mode"),
            seed_raw=request.args.get("seed"),
        )
    )


@alphabet_api.route("/alphabet/check", methods=["POST"])
def alphabet_check():
    return jsonify(alphabet.check_answer(dbmod.get_db(), _json_body()))


@alphabet_api.route("/alphabet/quiz/complete", methods=["POST"])
def alphabet_quiz_complete():
    return jsonify(alphabet.complete_quiz(dbmod.get_db(), _json_body()))
