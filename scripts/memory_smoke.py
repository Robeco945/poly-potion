#!/usr/bin/env python3
"""Live smoke test for tutor memory, continuity and reply echo (temp DB).

Usage:
    .venv/bin/python scripts/memory_smoke.py [--engine opencode|ollama|auto]

Uses an isolated temporary database and the Flask test client, so it never
touches the app DB or the live service on port 5004.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unicodedata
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


def _ascii_fold(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(ch)
    ).casefold()


def _print_memory(client) -> list[dict]:
    resp = client.get("/api/chat/memory")
    data = resp.get_json() or {}
    print(f"memory_status: {resp.status_code} count={data.get('count')}")
    print("memory: " + json.dumps(data.get("items", []), ensure_ascii=False))
    return data.get("items", [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live smoke test for tutor memory and echo (temp DB)")
    parser.add_argument("--engine", choices=["opencode", "ollama", "auto"], default="opencode")
    args = parser.parse_args(argv)
    errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="poly-potion-memory-smoke-") as tmp:
        tmp_path = Path(tmp)
        db_path = tmp_path / "smoke.sqlite3"
        app = create_app(db_path=db_path, content_dir=tmp_path / "no-content", seed=False)
        app.config["TESTING"] = True
        _seed_languages(db_path)
        client = app.test_client()

        settings = client.get("/api/settings").get_json() or {}
        print(f"tutor_autoplay_default: {settings.get('tutor_autoplay')}")
        if settings.get("tutor_autoplay") is not True:
            errors.append("tutor_autoplay default is not true")

        if args.engine != "auto":
            resp = client.put("/api/settings", json={"ai_engine": args.engine})
            if resp.status_code != 200:
                print(f"failed to set ai_engine: {resp.get_json()}", file=sys.stderr)
                return 1

        # A) Quick ask creates memory entry.
        resp = client.post(
            "/api/chat/quick-ask",
            json={
                "lang": "it",
                "text": "Un caffè, per favore.",
                "question": "Why 'per favore' here?",
                "source": "Lesson: Un primo caffè",
            },
        )
        qa = resp.get_json() or {}
        print(f"\n[quick ask] status={resp.status_code} engine={qa.get('engine')}")
        print(f"thread_id: {(qa.get('thread') or {}).get('id')}")
        answer = (qa.get("assistant_message") or {}).get("text")
        if answer:
            print(f"answer: {answer}")
        print("tried: " + json.dumps(qa.get("tried", []), ensure_ascii=False))
        if resp.status_code != 200 or not answer:
            errors.append(f"quick ask failed: status={resp.status_code} payload={qa}")
        elif args.engine in ("opencode", "ollama") and qa.get("engine") != args.engine:
            errors.append(f"quick ask requested {args.engine} but got {qa.get('engine')}")
        items = _print_memory(client)
        if not any(
            item.get("kind") == "quick_ask"
            and item.get("lang") == "it"
            and "Un caffè, per favore." in item.get("text", "")
            and "Why 'per favore' here?" in item.get("text", "")
            for item in items
        ):
            errors.append("quick-ask memory entry was not captured")

        # B) New normal chat thread remembers the earlier quick-ask question.
        created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"})
        created_data = created.get_json() or {}
        thread = created_data.get("thread") or {}
        thread_id = thread.get("id")
        print(f"\n[new thread] create_status={created.status_code} thread_id={thread_id} engine={created_data.get('engine')}")
        opener = (created_data.get("assistant_message") or {}).get("text")
        if opener:
            print(f"opener: {opener}")
        sent = client.post(
            f"/api/chat/threads/{thread_id}/messages",
            json={"text": "What did I ask you about earlier?"},
        )
        sent_data = sent.get_json() or {}
        reply = (sent_data.get("assistant_message") or {}).get("text")
        print(f"memory_question_status: {sent.status_code} engine={sent_data.get('engine')}")
        print(f"memory_question_reply: {reply}")
        print("tried: " + json.dumps(sent_data.get("tried", []), ensure_ascii=False))
        if sent.status_code != 200 or not reply:
            errors.append(f"new-thread memory question failed: status={sent.status_code} payload={sent_data}")
        else:
            folded = _ascii_fold(reply)
            if "caffe" not in folded or "per favore" not in folded:
                errors.append("new-thread reply did not reference the earlier caffè/per favore question")
        detail = client.get(f"/api/chat/threads/{thread_id}").get_json() or {}
        print(
            "thread_after: message_count=%s title=%r preview=%r"
            % (
                (detail.get("thread") or {}).get("message_count"),
                (detail.get("thread") or {}).get("title"),
                (detail.get("thread") or {}).get("last_message_preview"),
            )
        )

        # C) AC35: Russian normal thread echoes romanized/English learner input in Russian.
        ru_created = client.post("/api/chat/threads", json={"lang": "ru", "scenario": "Знакомство"})
        ru_created_data = ru_created.get_json() or {}
        ru_thread = ru_created_data.get("thread") or {}
        ru_thread_id = ru_thread.get("id")
        print(
            f"\n[echo ru] create_status={ru_created.status_code} thread_id={ru_thread_id} engine={ru_created_data.get('engine')}"
        )
        ru_opener = (ru_created_data.get("assistant_message") or {}).get("text")
        if ru_opener:
            print(f"ru_opener: {ru_opener}")
        if not ru_thread_id:
            errors.append("ru echo thread was not created")
        else:
            first = client.post(
                f"/api/chat/threads/{ru_thread_id}/messages",
                json={"text": "privet kak dela"},
            )
            first_data = first.get_json() or {}
            first_reply = (first_data.get("assistant_message") or {}).get("text") or ""
            print(f"ru_romanized_status: {first.status_code} engine={first_data.get('engine')}")
            print(f"ru_romanized_reply: {first_reply}")
            print("tried: " + json.dumps(first_data.get("tried", []), ensure_ascii=False))
            if first.status_code != 200 or not first_reply:
                errors.append(f"ru romanized echo request failed: status={first.status_code}")
            else:
                folded = first_reply.casefold()
                if "привет" not in folded or "как дела" not in folded:
                    errors.append("ru reply did not echo natural Russian form for 'privet kak dela'")
                if "romanization" not in folded:
                    errors.append("ru reply missing Romanization line")

            second = client.post(
                f"/api/chat/threads/{ru_thread_id}/messages",
                json={"text": "I want coffee"},
            )
            second_data = second.get_json() or {}
            second_reply = (second_data.get("assistant_message") or {}).get("text") or ""
            print(f"ru_english_status: {second.status_code} engine={second_data.get('engine')}")
            print(f"ru_english_reply: {second_reply}")
            if second.status_code != 200 or not second_reply:
                errors.append(f"ru english echo request failed: status={second.status_code}")
            else:
                folded = second_reply.casefold()
                if "кофе" not in folded or "хочу" not in folded:
                    errors.append("ru reply did not echo natural Russian form for 'I want coffee'")
                if "romanization" not in folded:
                    errors.append("ru reply missing Romanization line")

        if errors:
            print("", file=sys.stderr)
            for err in errors:
                print(f"error: {err}", file=sys.stderr)
            return 1
        print("\nmemory_smoke: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
