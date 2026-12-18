"""JSON API blueprint for the AI tutor chat and AI exercise feedback."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from . import chat as chat_mod
from . import db as dbmod
from .errors import ApiError

chat_api = Blueprint("chat_api", __name__)


def _json_body(required: bool = False) -> dict:
    data = request.get_json(silent=True)
    if data is None:
        if required:
            raise ApiError(400, "invalid_body", "a JSON object body is required")
        return {}
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    return data


@chat_api.route("/api/chat/engines", methods=["GET"])
def chat_engines():
    return jsonify(chat_mod.engines_payload(dbmod.get_db()))


@chat_api.route("/api/chat/scenarios", methods=["GET"])
def chat_scenarios():
    lang = request.args.get("lang") or None
    return jsonify(chat_mod.scenarios_payload(lang))


@chat_api.route("/api/chat/threads", methods=["GET"])
def chat_threads_list():
    return jsonify({"threads": chat_mod.list_threads(dbmod.get_db())})


@chat_api.route("/api/chat/threads", methods=["POST"])
def chat_threads_create():
    body = _json_body(required=True)
    return jsonify(chat_mod.create_thread(dbmod.get_db(), body))


@chat_api.route("/api/chat/quick-ask", methods=["POST"])
def chat_quick_ask():
    body = _json_body(required=True)
    payload, status = chat_mod.quick_ask(dbmod.get_db(), body)
    return jsonify(payload), status


@chat_api.route("/api/chat/threads/<thread_id>", methods=["GET"])
def chat_thread_get(thread_id: str):
    return jsonify(chat_mod.get_thread_detail(dbmod.get_db(), thread_id))


@chat_api.route("/api/chat/threads/<thread_id>/messages", methods=["POST"])
def chat_messages_create(thread_id: str):
    body = _json_body(required=True)
    payload, status = chat_mod.send_message(dbmod.get_db(), thread_id, body)
    return jsonify(payload), status


@chat_api.route("/api/chat/messages/<message_id>/translate", methods=["POST"])
def chat_message_translate(message_id: str):
    payload, status = chat_mod.translate_message(dbmod.get_db(), message_id)
    return jsonify(payload), status


@chat_api.route("/api/chat/threads/<thread_id>", methods=["DELETE"])
def chat_thread_delete(thread_id: str):
    return jsonify(chat_mod.delete_thread(dbmod.get_db(), thread_id))


@chat_api.route("/api/chat/memory", methods=["GET"])
def chat_memory_list():
    return jsonify(chat_mod.memory_payload(dbmod.get_db()))


@chat_api.route("/api/chat/memory", methods=["POST"])
def chat_memory_create():
    body = _json_body(required=True)
    payload, status = chat_mod.create_memory(dbmod.get_db(), body)
    return jsonify(payload), status


@chat_api.route("/api/chat/memory", methods=["DELETE"])
def chat_memory_clear():
    return jsonify(chat_mod.clear_memory(dbmod.get_db()))


@chat_api.route("/api/chat/memory/<memory_id>", methods=["DELETE"])
def chat_memory_delete(memory_id: str):
    return jsonify(chat_mod.delete_memory(dbmod.get_db(), memory_id))


@chat_api.route("/api/exercises/<exercise_id>/ai-feedback", methods=["POST"])
def exercise_ai_feedback(exercise_id: str):
    body = _json_body(required=True)
    payload, status = chat_mod.ai_feedback(dbmod.get_db(), exercise_id, body)
    return jsonify(payload), status
