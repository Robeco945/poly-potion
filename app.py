"""Poly Potion Flask application factory."""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from backend import __version__
from backend import content as content_mod
from backend import db as dbmod
from backend import schema
from backend.alphabet_routes import alphabet_api
from backend.chat_routes import chat_api
from backend.core_routes import core_api
from backend.errors import ApiError
from backend.languages_api import languages_api
from backend.routes import api
from backend.tts_routes import tts_api

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


def _reseed_if_needed(app: Flask, conn, content_dir: Path) -> None:
    if not content_dir.is_dir():
        return
    try:
        seed_meta = content_mod.read_seed_meta(content_dir)
    except (OSError, ValueError) as exc:
        app.logger.warning("content manifest unreadable: %s", exc)
        return
    row = conn.execute("SELECT value FROM content_meta WHERE key = 'content_hash'").fetchone()
    current_hash = row["value"] if row else None
    if current_hash == seed_meta.get("content_hash"):
        return
    try:
        content_mod.load_content(content_dir, conn)
    except content_mod.ContentValidationError as exc:
        app.logger.warning("content seed skipped due to validation errors: %s", exc)


def create_app(db_path: str | Path | None = None, content_dir: str | Path | None = None, seed: bool = True) -> Flask:
    db_path = Path(
        db_path
        or os.environ.get("POLY_POTION_DB")
        or dbmod.DEFAULT_DB_PATH
    )
    content_dir = Path(
        content_dir
        or os.environ.get("POLY_POTION_CONTENT")
        or dbmod.DEFAULT_CONTENT_DIR
    )
    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
    app.config["DB_PATH"] = str(db_path)
    app.config["CONTENT_DIR"] = str(content_dir)
    app.json.ensure_ascii = False

    conn = dbmod.connect(db_path)
    try:
        schema.init_db(conn)
        if seed:
            _reseed_if_needed(app, conn, content_dir)
    finally:
        conn.close()

    app.teardown_appcontext(dbmod.close_db)
    app.register_blueprint(api)
    app.register_blueprint(chat_api)
    app.register_blueprint(tts_api)
    app.register_blueprint(core_api)
    app.register_blueprint(alphabet_api)
    app.register_blueprint(languages_api)

    @app.errorhandler(ApiError)
    def handle_api_error(exc: ApiError):
        return jsonify({"error": exc.code, "message": exc.message}), exc.status

    def _wants_json() -> bool:
        return request.path.startswith("/api") or request.path == "/healthz"

    @app.errorhandler(404)
    def handle_404(exc):
        if _wants_json():
            return jsonify({"error": "not_found", "message": "endpoint not found"}), 404
        if (STATIC_DIR / "index.html").is_file():
            return send_from_directory(STATIC_DIR, "index.html")
        return jsonify({"error": "not_found"}), 404

    @app.errorhandler(405)
    def handle_405(exc):
        if _wants_json():
            return jsonify({"error": "method_not_allowed", "message": "method not allowed"}), 405
        return jsonify({"error": "method_not_allowed"}), 405

    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def serve_spa(path: str):
        if path == "api" or path.startswith("api/") or path == "healthz":
            return jsonify({"error": "not_found", "message": "endpoint not found"}), 404
        if path:
            candidate = (STATIC_DIR / path).resolve()
            try:
                candidate.relative_to(STATIC_DIR.resolve())
            except ValueError:
                return jsonify({"error": "not_found"}), 404
            if candidate.is_file():
                return send_from_directory(STATIC_DIR, path)
        if (STATIC_DIR / "index.html").is_file():
            return send_from_directory(STATIC_DIR, "index.html")
        return jsonify({"error": "not_found"}), 404

    app.config["APP_VERSION"] = __version__
    return app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5004"))
    application = create_app()
    application.run(host="127.0.0.1", port=port, debug=False)
