"""HTTP API blueprint for server-side neural TTS audio."""

from __future__ import annotations

from flask import Blueprint, Response, current_app, jsonify, request

from . import tts as tts_mod
from .errors import ApiError

tts_api = Blueprint("tts_api", __name__)


@tts_api.route("/api/tts/status", methods=["GET"])
def tts_status():
    return jsonify(tts_mod.status())


@tts_api.route("/api/tts", methods=["GET"])
def tts_audio():
    try:
        lang = tts_mod.validate_lang(request.args.get("lang"))
        text = tts_mod.validate_text(request.args.get("text"))
        slow = tts_mod.parse_slow(request.args.get("slow"))
    except tts_mod.TtsValidationError as exc:
        raise ApiError(400, exc.code, exc.message) from exc

    try:
        path, mimetype, _ext = tts_mod.synthesize(lang, text, slow=slow)
    except tts_mod.TtsUnavailable as exc:
        current_app.logger.warning("tts unavailable: %s", exc.reason)
        raise ApiError(503, "tts_unavailable", tts_mod.UNAVAILABLE_MESSAGE) from exc

    try:
        data = path.read_bytes()
    except OSError as exc:
        current_app.logger.warning("tts cache read failed: %s", type(exc).__name__)
        raise ApiError(503, "tts_unavailable", tts_mod.UNAVAILABLE_MESSAGE) from exc

    headers = {
        "Cache-Control": tts_mod.CACHE_CONTROL,
        "Content-Length": str(len(data)),
    }
    if request.method == "HEAD":
        return Response(status=200, mimetype=mimetype, headers=headers)
    return Response(data, status=200, mimetype=mimetype, headers=headers)
