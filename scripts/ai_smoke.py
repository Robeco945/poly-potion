#!/usr/bin/env python3
"""Live AI tutor smoke test using a temporary database.

Usage:
    .venv/bin/python scripts/ai_smoke.py [--engine opencode|ollama|auto] [--feedback]
    .venv/bin/python scripts/ai_smoke.py --engine opencode --lang it \\
        --quick-ask "Un caffè, per favore." --question "Why 'per favore' here?" \\
        --source "Lesson: Un primo caffè"
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from backend import db as dbmod  # noqa: E402

SMOKE_LANGUAGES = [
    ("it", "Italian", "Italiano", "it-IT", 1, 0, 1),
    ("fi", "Finnish", "Suomi", "fi-FI", 1, 0, 2),
    ("ru", "Russian", "Русский", "ru-RU", 0, 1, 3),
    ("uk", "Ukrainian", "Українська", "uk-UA", 0, 1, 4),
    ("zh", "Chinese (Mandarin)", "中文", "zh-CN", 0, 1, 5),
]
SMOKE_FEEDBACK_EXERCISE_ID = "smoke.it.write"


def _seed_languages(db_path: Path) -> None:
    conn = dbmod.connect(db_path)
    try:
        with conn:
            for row in SMOKE_LANGUAGES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO languages
                        (code, name, native_name, tts_lang, has_writing, romanization_required, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )
    finally:
        conn.close()


def _seed_feedback_exercise(db_path: Path) -> None:
    conn = dbmod.connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO exercises
                    (id, language, lesson_id, item_id, type, prompt, payload, answer,
                     alternatives, explanation, sort_order)
                VALUES (?, 'it', NULL, NULL, 'write_short', ?, ?, ?, ?, ?, 1)
                """,
                (
                    SMOKE_FEEDBACK_EXERCISE_ID,
                    "Write 'Hi, how are you?' in Italian.",
                    json.dumps({"translation": "Hi, how are you?"}, ensure_ascii=False),
                    "Ciao, come stai?",
                    json.dumps(["Come stai?"], ensure_ascii=False),
                    "Use a comma after Ciao and a question mark at the end.",
                ),
            )
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live smoke test for the Poly Potion AI tutor chain")
    parser.add_argument("--engine", choices=["opencode", "ollama", "auto"], default="auto")
    parser.add_argument("--lang", default="it")
    parser.add_argument("--scenario", default="Al bar")
    parser.add_argument("--message", default="Ciao! Vorrei un caffè, per favore.")
    parser.add_argument(
        "--feedback",
        action="store_true",
        help="also exercise the AI writing-feedback endpoint (temp synthetic exercise)",
    )
    parser.add_argument(
        "--quick-ask",
        default=None,
        metavar="TEXT",
        help="exercise POST /api/chat/quick-ask with this selected excerpt instead of the chat flow",
    )
    parser.add_argument("--question", default="", help="quick-ask question (with --quick-ask)")
    parser.add_argument("--source", default="", help="quick-ask source label (with --quick-ask)")
    args = parser.parse_args(argv)
    errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="poly-potion-ai-smoke-") as tmp:
        tmp_path = Path(tmp)
        db_path = tmp_path / "smoke.sqlite3"
        app = create_app(db_path=db_path, content_dir=tmp_path / "no-content", seed=False)
        app.config["TESTING"] = True
        _seed_languages(db_path)
        if args.feedback:
            _seed_feedback_exercise(db_path)
        client = app.test_client()

        if args.engine != "auto":
            resp = client.put("/api/settings", json={"ai_engine": args.engine})
            if resp.status_code != 200:
                print(f"failed to set ai_engine: {resp.get_json()}", file=sys.stderr)
                return 1

        if args.quick_ask is not None:
            resp = client.post(
                "/api/chat/quick-ask",
                json={
                    "lang": args.lang,
                    "text": args.quick_ask,
                    "question": args.question,
                    "source": args.source,
                },
            )
            data = resp.get_json() or {}
            print(f"quick_ask_status: {resp.status_code}")
            thread = data.get("thread") or {}
            thread_id = thread.get("id")
            print(f"thread_id: {thread_id}")
            print(f"scenario: {thread.get('scenario')}")
            print(f"title: {thread.get('title')}")
            print(f"engine: {data.get('engine')}")
            assistant = data.get("assistant_message")
            if assistant:
                print(f"answer: {assistant.get('text')}")
            elif data.get("message"):
                print(f"message: {data.get('message')}")
            print("tried: " + json.dumps(data.get("tried", []), ensure_ascii=False))
            if not thread_id:
                errors.append("quick-ask thread was not created")
            if thread.get("scenario") != "Quick ask":
                errors.append("quick-ask thread scenario mismatch")
            if resp.status_code != 200 or not data.get("engine") or not assistant:
                errors.append("quick-ask failed")
            elif args.engine in ("opencode", "ollama") and data.get("engine") != args.engine:
                errors.append(
                    f"requested engine {args.engine} but quick-ask answer came from {data.get('engine')}"
                )
            if errors:
                for err in errors:
                    print(f"error: {err}", file=sys.stderr)
                return 1
            return 0

        resp = client.post(
            "/api/chat/threads",
            json={"lang": args.lang, "scenario": args.scenario},
        )
        data = resp.get_json() or {}
        print(f"create_status: {resp.status_code}")
        thread = data.get("thread") or {}
        thread_id = thread.get("id")
        print(f"thread_id: {thread_id}")
        opener_engine = data.get("engine")
        print(f"opener_engine: {opener_engine}")
        opener = data.get("assistant_message")
        if opener:
            print(f"opener: {opener.get('text')}")
        if data.get("warning"):
            print(f"warning: {data.get('warning')}")
        print("opener_tried: " + json.dumps(data.get("tried", []), ensure_ascii=False))
        if not thread_id:
            print("error: thread was not created", file=sys.stderr)
            return 1
        if not opener_engine:
            errors.append("opener failed: no engine available")
        elif args.engine in ("opencode", "ollama") and opener_engine != args.engine:
            errors.append(f"opener requested engine {args.engine} but got {opener_engine}")

        resp2 = client.post(
            f"/api/chat/threads/{thread_id}/messages",
            json={"text": args.message},
        )
        data2 = resp2.get_json() or {}
        print(f"message_status: {resp2.status_code}")
        print(f"engine: {data2.get('engine')}")
        assistant = data2.get("assistant_message")
        if assistant:
            print(f"reply: {assistant.get('text')}")
        elif data2.get("message"):
            print(f"message: {data2.get('message')}")
        print("tried: " + json.dumps(data2.get("tried", []), ensure_ascii=False))

        if resp2.status_code != 200 or not data2.get("engine"):
            errors.append("tutor reply failed")
        elif args.engine in ("opencode", "ollama") and data2.get("engine") != args.engine:
            errors.append(f"requested engine {args.engine} but reply came from {data2.get('engine')}")

        if args.feedback:
            resp3 = client.post(
                f"/api/exercises/{SMOKE_FEEDBACK_EXERCISE_ID}/ai-feedback",
                json={"answer": "Ciao come stai"},
            )
            data3 = resp3.get_json() or {}
            print(f"feedback_status: {resp3.status_code}")
            print(f"feedback_engine: {data3.get('engine')}")
            if data3.get("feedback"):
                print(f"feedback: {data3['feedback']}")
            elif data3.get("message"):
                print(f"feedback_message: {data3['message']}")
            print("feedback_tried: " + json.dumps(data3.get("tried", []), ensure_ascii=False))
            if resp3.status_code != 200 or not data3.get("feedback") or not data3.get("engine"):
                errors.append("AI feedback failed")
            elif args.engine in ("opencode", "ollama") and data3.get("engine") != args.engine:
                errors.append(
                    f"requested engine {args.engine} but feedback came from {data3.get('engine')}"
                )

        if errors:
            for err in errors:
                print(f"error: {err}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
