from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from backend import ai_engines
from backend import ai_prompt
from backend import chat as chat_mod
from backend import db as dbmod
from backend import schema


@pytest.fixture(autouse=True)
def _clear_probe_cache():
    ai_engines.clear_probe_cache()
    yield
    ai_engines.clear_probe_cache()


def _install_engine(monkeypatch, *results):
    calls = []

    def fake_generate(request, preferred="auto", config=None, availability=None):
        calls.append({"request": request, "preferred": preferred})
        if not results:
            raise AssertionError("unexpected AI engine call")
        item = results[min(len(calls) - 1, len(results) - 1)]
        if callable(item):
            return item(request, preferred)
        return item

    monkeypatch.setattr(ai_engines, "generate", fake_generate)
    return calls


def _ok(engine="opencode", text="Certo!", session_id="ses_1"):
    result = {
        "ok": True,
        "engine": engine,
        "text": text,
        "tried": [{"engine": engine, "ok": True}],
    }
    if session_id is not None:
        result["opencode_session_id"] = session_id
    return result


def _fail():
    return {
        "ok": False,
        "engine": None,
        "error": "ai_unavailable",
        "message": "friendly unavailable message",
        "tried": [{"engine": "opencode", "ok": False, "error": "timeout"}],
    }


def _insert_thread(db, thread_id, lang="it", scenario="Al bar", title="Al bar",
                   created_at="2026-12-18T10:00:00+00:00", updated_at="2026-12-18T10:00:00+00:00"):
    with db:
        db.execute(
            """
            INSERT INTO chat_threads
                (id, language, scenario, title, engine_pref, last_engine, created_at, updated_at, opencode_session_id)
            VALUES (?, ?, ?, ?, 'auto', NULL, ?, ?, NULL)
            """,
            (thread_id, lang, scenario, title, created_at, updated_at),
        )


def _insert_message(db, msg_id, thread_id, role, content, created_at):
    with db:
        db.execute(
            """
            INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at)
            VALUES (?, ?, ?, ?, NULL, ?)
            """,
            (msg_id, thread_id, role, content, created_at),
        )


def _utc(hour=10, minute=0, second=0):
    return datetime(2026, 12, 18, hour, minute, second, tzinfo=timezone.utc)


# --- tutor_autoplay setting -------------------------------------------------


def test_tutor_autoplay_setting_default_put_validation_and_export(client):
    data = client.get("/api/settings").get_json()
    assert data["tutor_autoplay"] is True

    resp = client.put("/api/settings", json={"tutor_autoplay": False})
    assert resp.status_code == 200
    assert resp.get_json()["tutor_autoplay"] is False
    assert client.get("/api/settings").get_json()["tutor_autoplay"] is False

    # Partial update keeps other values and the flag.
    resp = client.put("/api/settings", json={"daily_minutes": 25})
    assert resp.status_code == 200
    assert resp.get_json()["daily_minutes"] == 25
    assert resp.get_json()["tutor_autoplay"] is False

    resp = client.put("/api/settings", json={"tutor_autoplay": True, "tts_rate": 1.1})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["tutor_autoplay"] is True
    assert body["daily_minutes"] == 25
    assert body["tts_rate"] == 1.1

    for bad in ("true", "false", 1, 0, None, [], {}, 1.5):
        resp = client.put("/api/settings", json={"tutor_autoplay": bad})
        assert resp.status_code == 400, bad
        body = resp.get_json()
        assert body["error"] == "validation_error"
        assert any("tutor_autoplay" in message for message in body["messages"])
    assert client.get("/api/settings").get_json()["tutor_autoplay"] is True

    export = client.get("/api/export").get_json()
    assert export["settings"]["tutor_autoplay"] is True
    client.put("/api/settings", json={"tutor_autoplay": False})
    assert client.get("/api/export").get_json()["settings"]["tutor_autoplay"] is False


def test_schema_tutor_memory_and_autoplay_migration_idempotent(tmp_path):
    db_path = tmp_path / "legacy.sqlite3"
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        assert "tutor_memory" in tables
        columns = [row[1] for row in conn.execute("PRAGMA table_info(tutor_memory)").fetchall()]
        assert columns == ["id", "lang", "kind", "text", "source_thread_id", "created_at"]
        settings_cols = [row[1] for row in conn.execute("PRAGMA table_info(settings)").fetchall()]
        assert "tutor_autoplay" in settings_cols

        # Simulate a pre-T16 database that already had schema version 1.
        with conn:
            conn.execute("DROP TABLE tutor_memory")
            conn.execute("ALTER TABLE settings DROP COLUMN tutor_autoplay")
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'tutor_memory'"
        ).fetchone() is None
    finally:
        conn.close()

    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'tutor_memory'"
        ).fetchone() is not None
        settings_cols = [row[1] for row in conn.execute("PRAGMA table_info(settings)").fetchall()]
        assert "tutor_autoplay" in settings_cols
        row = conn.execute("SELECT tutor_autoplay FROM settings WHERE id = 1").fetchone()
        assert row["tutor_autoplay"] == 1
        versions = [
            r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        assert versions == [1]
        indexes = [
            r["name"] for r in conn.execute("PRAGMA index_list(tutor_memory)").fetchall()
        ]
        assert "idx_tutor_memory_created" in indexes
    finally:
        conn.close()


# --- auto-capture -----------------------------------------------------------


def test_quick_ask_captures_memory_on_success(client, db, monkeypatch):
    _install_engine(monkeypatch, _ok())
    resp = client.post(
        "/api/chat/quick-ask",
        json={
            "lang": "it",
            "text": "Un caffè, per favore.",
            "question": "Why 'per favore' here?",
            "source": "Lesson: Un primo caffè",
        },
    )
    assert resp.status_code == 200
    thread_id = resp.get_json()["thread"]["id"]

    listed = client.get("/api/chat/memory")
    assert listed.status_code == 200
    data = listed.get_json()
    assert data["count"] == 1
    assert len(data["items"]) == 1
    item = data["items"][0]
    assert set(item.keys()) == {"id", "lang", "kind", "text", "source_thread_id", "created_at"}
    assert item["lang"] == "it"
    assert item["kind"] == "quick_ask"
    assert item["text"] == '"Un caffè, per favore." — Why \'per favore\' here?'
    assert item["source_thread_id"] == thread_id
    assert item["created_at"] == "2026-12-18T10:00:00+00:00"
    row = db.execute("SELECT COUNT(*) AS n FROM tutor_memory").fetchone()
    assert row["n"] == 1


def test_quick_ask_captures_memory_on_503_and_capture_failure_never_breaks(client, monkeypatch, caplog):
    _install_engine(monkeypatch, _fail())
    resp = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "text": "Un caffè, per favore.", "question": "Why?"},
    )
    assert resp.status_code == 503
    thread_id = resp.get_json()["thread"]["id"]
    items = client.get("/api/chat/memory").get_json()["items"]
    assert len(items) == 1
    assert items[0]["kind"] == "quick_ask"
    assert items[0]["text"] == '"Un caffè, per favore." — Why?'
    assert items[0]["source_thread_id"] == thread_id

    def boom(*args, **kwargs):
        raise RuntimeError("memory unavailable")

    monkeypatch.setattr(chat_mod, "capture_memory", boom)
    _install_engine(monkeypatch, _ok(), _ok())
    with caplog.at_level("WARNING"):
        ok = client.post("/api/chat/quick-ask", json={"lang": "fi", "text": "Kaupassa"})
        assert ok.status_code == 200
        created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"})
        assert created.status_code == 200
        thread_id2 = created.get_json()["thread"]["id"]
        msg = client.post(f"/api/chat/threads/{thread_id2}/messages", json={"text": "Come stai?"})
        assert msg.status_code == 200
    assert "tutor memory capture failed" in caplog.text


def test_quick_ask_memory_text_variants_and_truncation():
    assert chat_mod.quick_ask_memory_text("Un caffè, per favore.", "Why 'per favore' here?") == (
        '"Un caffè, per favore." — Why \'per favore\' here?'
    )
    assert chat_mod.quick_ask_memory_text("  Un   caffè\nper favore ", "") == '"Un caffè per favore"'
    assert chat_mod.quick_ask_memory_text("", "  Why   is it\nso? ") == "Why is it so?"
    joined = chat_mod.quick_ask_memory_text("x" * 500, "y" * 100)
    assert len(joined) == 240
    assert joined.endswith("…")
    quoted = chat_mod.quick_ask_memory_text("a" * 238, "")
    assert quoted == '"' + "a" * 238 + '"'
    assert len(chat_mod.quick_ask_memory_text("a" * 240, "")) == 240
    assert chat_mod.quick_ask_memory_text("a" * 240, "").endswith("…")


def test_quick_ask_memory_captured_for_text_only_and_question_only(client, monkeypatch):
    _install_engine(monkeypatch, _ok(), _ok())
    assert client.post("/api/chat/quick-ask", json={"lang": "it", "text": " Ciao   come stai "}).status_code == 200
    assert client.post(
        "/api/chat/quick-ask",
        json={"lang": "fi", "question": " Why   'kaupassa'? "},
    ).status_code == 200
    items = client.get("/api/chat/memory").get_json()["items"]
    assert [item["text"] for item in items] == ["Why 'kaupassa'?", '"Ciao come stai"']


def test_normal_chat_captures_memory_success_and_503(client, db, monkeypatch, set_now):
    set_now(_utc(10, 0))
    calls = _install_engine(
        monkeypatch,
        _ok(text="Ciao! Come ti chiami?"),
        _ok(text="Bene, grazie!"),
        _ok(text="Certo!"),
        _fail(),
    )
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id = created["thread"]["id"]

    set_now(_utc(10, 1))
    resp = client.post(
        f"/api/chat/threads/{thread_id}/messages",
        json={"text": "  Come   stai?  "},
    )
    assert resp.status_code == 200
    assert len(calls) == 2

    set_now(_utc(10, 2))
    long_text = "Vorrei " + ("parlare " * 60)
    resp = client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": long_text})
    assert resp.status_code == 200

    set_now(_utc(10, 3))
    failed = client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": "Ci sei?"})
    assert failed.status_code == 503

    items = client.get("/api/chat/memory").get_json()["items"]
    assert [item["kind"] for item in items] == ["chat", "chat", "chat"]
    assert items[0]["text"] == "Ci sei?"
    assert items[0]["lang"] == "it"
    assert items[0]["source_thread_id"] == thread_id
    assert items[0]["created_at"] == "2026-12-18T10:03:00+00:00"
    assert 200 <= len(items[1]["text"]) <= 240
    assert items[1]["text"].endswith("…")
    assert items[2]["text"] == "Come stai?"
    assert items[2]["created_at"] == "2026-12-18T10:01:00+00:00"


def test_memory_dedupe_bumps_recency_and_source_thread(db, set_now):
    conn = db
    set_now(_utc(10, 0))
    first = chat_mod.capture_memory(conn, "it", "chat", "  Hello   World  ", "t1")
    assert first["text"] == "Hello World"
    assert first["created_at"] == "2026-12-18T10:00:00+00:00"

    set_now(_utc(10, 5))
    second = chat_mod.capture_memory(conn, "it", "chat", "hello world", "t2")
    assert second["id"] == first["id"]
    assert second["text"] == "Hello World"
    assert second["source_thread_id"] == "t2"
    assert second["created_at"] == "2026-12-18T10:05:00+00:00"
    assert len(chat_mod.list_memory(conn)) == 1

    # Different kind or language is not deduped against the existing entry.
    other_kind = chat_mod.capture_memory(conn, "it", "quick_ask", "hello world", "t3")
    assert other_kind["id"] != first["id"]
    other_lang = chat_mod.capture_memory(conn, "fi", "chat", "hello world", "t4")
    assert other_lang["id"] not in (first["id"], other_kind["id"])
    note = chat_mod.capture_memory(conn, "it", "note", "hello world", None)
    assert len(chat_mod.list_memory(conn)) == 4
    assert note["id"] not in (first["id"], other_kind["id"], other_lang["id"])

    # Bumping recency moves the entry to the top of newest-first order.
    set_now(_utc(10, 10))
    bumped = chat_mod.capture_memory(conn, "it", "chat", "HELLO world", "t5")
    assert bumped["id"] == first["id"]
    assert chat_mod.list_memory(conn)[0]["id"] == first["id"]
    assert chat_mod.list_memory(conn)[0]["created_at"] == "2026-12-18T10:10:00+00:00"


def test_memory_dedupe_via_endpoints(client, monkeypatch, set_now):
    _install_engine(monkeypatch, _ok(), _ok())
    set_now(_utc(10, 0))
    assert client.post("/api/chat/quick-ask", json={"lang": "it", "text": "Ciao"}).status_code == 200
    set_now(_utc(10, 1))
    assert client.post("/api/chat/quick-ask", json={"lang": "it", "text": "  ciao  "}).status_code == 200
    items = client.get("/api/chat/memory").get_json()["items"]
    assert len(items) == 1
    assert items[0]["text"] == '"Ciao"'
    assert items[0]["created_at"] == "2026-12-18T10:01:00+00:00"


def test_memory_cap_keeps_newest_200(db):
    conn = db
    for index in range(205):
        chat_mod.capture_memory(conn, "it", "chat", f"memory entry {index}", f"t{index}")
    items = chat_mod.list_memory(conn)
    assert len(items) == 200
    texts = {item["text"] for item in items}
    for index in range(5):
        assert f"memory entry {index}" not in texts
    assert "memory entry 204" in texts
    assert "memory entry 5" in texts
    assert items[0]["text"] == "memory entry 204"


def test_manual_memory_post_validation_dedupe_and_listing(client, db, set_now, caplog, monkeypatch):
    secret = "sk-memory-secret-key-98765"
    monkeypatch.setenv("DEEPSEEK_API_KEY", secret)
    with caplog.at_level("DEBUG"):
        set_now(_utc(10, 0))
        resp = client.post("/api/chat/memory", json={"text": " Remember that I live in Finland "})
        assert resp.status_code == 201
        data = resp.get_json()
        item = data["item"]
        assert set(data.keys()) == {"item"}
        assert set(item.keys()) == {"id", "lang", "kind", "text", "source_thread_id", "created_at"}
        assert item["text"] == "Remember that I live in Finland"
        assert item["lang"] is None
        assert item["kind"] == "note"
        assert item["source_thread_id"] is None
        assert item["created_at"] == "2026-12-18T10:00:00+00:00"

        set_now(_utc(10, 1))
        dup = client.post(
            "/api/chat/memory",
            json={"text": "remember that I   live in finland"},
        )
        assert dup.status_code == 201
        assert dup.get_json()["item"]["id"] == item["id"]
        assert client.get("/api/chat/memory").get_json()["count"] == 1

        set_now(_utc(10, 2))
        with_lang = client.post(
            "/api/chat/memory",
            json={"text": "Remember that I live in Finland", "lang": "it", "kind": "note"},
        )
        assert with_lang.status_code == 201
        assert with_lang.get_json()["item"]["lang"] == "it"
        assert with_lang.get_json()["item"]["id"] != item["id"]

        null_lang = client.post(
            "/api/chat/memory",
            json={"text": "General note", "lang": None, "kind": None},
        )
        assert null_lang.status_code == 201
        assert null_lang.get_json()["item"]["kind"] == "note"
        assert null_lang.get_json()["item"]["lang"] is None

        boundary = client.post("/api/chat/memory", json={"text": "n" * 400})
        assert boundary.status_code == 201
        assert len(boundary.get_json()["item"]["text"]) == 400

    bad_cases = [
        ({"text": ""}, "invalid_text"),
        ({"text": "   "}, "invalid_text"),
        ({"text": None}, "invalid_text"),
        ({"text": 123}, "invalid_text"),
        ({"text": "n" * 401}, "invalid_text"),
        ({}, "invalid_text"),
        ({"text": "ok", "lang": "xx"}, "unknown_language"),
        ({"text": "ok", "lang": 5}, "invalid_lang"),
        ({"text": "ok", "kind": 5}, "invalid_kind"),
        ({"text": "ok", "kind": "chat"}, "invalid_kind"),
    ]
    for body, code in bad_cases:
        resp = client.post("/api/chat/memory", json=body)
        assert resp.status_code == 400, body
        payload = resp.get_json()
        assert payload["error"] == code
        assert payload["message"]
    assert "400" in client.post("/api/chat/memory", json={"text": "n" * 401}).get_json()["message"]
    bad_body = client.post("/api/chat/memory", data="oops", content_type="application/json")
    assert bad_body.status_code == 400
    assert bad_body.get_json()["error"] == "invalid_body"

    listed = client.get("/api/chat/memory").get_json()
    assert listed["count"] == len(listed["items"]) == 4
    assert [item["created_at"] for item in listed["items"]] == sorted(
        [item["created_at"] for item in listed["items"]], reverse=True
    )
    assert secret not in json.dumps(listed)
    assert secret not in caplog.text
    assert "DEEPSEEK" not in json.dumps(listed)


def test_delete_memory_one_404_nonint_clear_and_thread_delete_keeps_memory(
    client, db, monkeypatch
):
    for text in ("one", "two", "three"):
        assert client.post("/api/chat/memory", json={"text": text}).status_code == 201
    items = client.get("/api/chat/memory").get_json()["items"]
    target = items[1]
    resp = client.delete(f"/api/chat/memory/{target['id']}")
    assert resp.status_code == 200
    assert resp.get_json() == {"deleted": True}
    remaining = client.get("/api/chat/memory").get_json()
    assert remaining["count"] == 2
    assert target["id"] not in [item["id"] for item in remaining["items"]]

    missing = client.delete(f"/api/chat/memory/{target['id']}")
    assert missing.status_code == 404
    assert missing.get_json()["error"] == "memory_not_found"
    assert missing.is_json
    assert client.delete("/api/chat/memory/0").status_code == 404
    nonint = client.delete("/api/chat/memory/not-a-number")
    assert nonint.status_code == 400
    assert nonint.is_json
    assert nonint.get_json()["error"] == "invalid_memory_id"

    cleared = client.delete("/api/chat/memory")
    assert cleared.status_code == 200
    assert cleared.get_json() == {"deleted": 2}
    assert client.get("/api/chat/memory").get_json() == {"items": [], "count": 0}
    assert client.delete("/api/chat/memory").get_json() == {"deleted": 0}

    # Deleting a chat thread keeps tutor memory entries.
    _install_engine(monkeypatch, _ok())
    quick = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "text": "Un caffè, per favore.", "question": "Why?"},
    ).get_json()
    thread_id = quick["thread"]["id"]
    assert client.delete(f"/api/chat/threads/{thread_id}").status_code == 200
    kept = client.get("/api/chat/memory").get_json()
    assert kept["count"] == 1
    assert kept["items"][0]["source_thread_id"] == thread_id


def test_export_includes_tutor_memory_newest_first(client, set_now):
    set_now(_utc(10, 0))
    first = client.post("/api/chat/memory", json={"text": "first", "lang": "it"}).get_json()["item"]
    set_now(_utc(10, 1))
    second = client.post(
        "/api/chat/memory",
        json={"text": "second", "lang": "ru", "kind": "note"},
    ).get_json()["item"]
    export = client.get("/api/export").get_json()
    assert "tutor_memory" in export
    assert [entry["id"] for entry in export["tutor_memory"]] == [second["id"], first["id"]]
    assert export["tutor_memory"][0] == {
        "id": second["id"],
        "lang": "ru",
        "kind": "note",
        "text": "second",
        "source_thread_id": None,
        "created_at": "2026-12-18T10:01:00+00:00",
    }
    assert set(export["tutor_memory"][0].keys()) == {
        "id",
        "lang",
        "kind",
        "text",
        "source_thread_id",
        "created_at",
    }


# --- prompt injection -------------------------------------------------------


def test_memory_block_format_selection_bounds_and_absence():
    assert ai_prompt.build_memory_block("it", None) == ""
    assert ai_prompt.build_memory_block("it", []) == ""
    assert ai_prompt.build_memory_block("it", [{"text": "   "}, {"foo": "bar"}]) == ""

    qa_memory = [
        {
            "lang": "it",
            "kind": "quick_ask",
            "text": '"Un caffè, per favore." — Why \'per favore\' here?',
            "created_at": "2026-12-18T10:00:00+00:00",
        },
        {
            "lang": "ru",
            "kind": "chat",
            "text": '"Сколько стоит?"',
            "created_at": "2026-12-18T09:59:00+00:00",
        },
    ]
    block = ai_prompt.build_memory_block("it", qa_memory)
    assert block.startswith("[Poly Potion tutor memory]\n")
    assert "use naturally if relevant, do not recite" in block
    assert '- (it) [quick_ask] "Un caffè, per favore." — Why \'per favore\' here?' in block
    assert '- (ru) [chat] "Сколько стоит?"' in block
    assert ai_prompt.build_memory_block("it", qa_memory).split("\n")[2].startswith("- (it)")

    # Same-language entries first (preserving recency within the group), then others.
    many = [
        {
            "lang": "fi" if index in (0, 10, 20) else "it",
            "kind": "chat",
            "text": f"entry-{index}",
        }
        for index in range(70)
    ]
    selected_block = ai_prompt.build_memory_block("fi", many)
    lines = selected_block.split("\n")[2:]
    assert len(lines) == ai_prompt.MEMORY_MAX_ENTRIES == 12
    assert all("(fi)" in line for line in lines[:3])
    assert all("(it)" in line for line in lines[3:])
    assert lines[0].endswith("entry-0")
    assert lines[1].endswith("entry-10")
    assert lines[2].endswith("entry-20")
    assert lines[3].endswith("entry-1")
    assert "entry-65" not in selected_block
    assert all(len(line) <= ai_prompt.MEMORY_ENTRY_CHARS for line in lines)
    assert len(selected_block) <= ai_prompt.MEMORY_BLOCK_CHARS

    long_entries = [
        {"lang": "it", "kind": "chat", "text": f"{index} " + "word " * 100}
        for index in range(20)
    ]
    bounded = ai_prompt.build_memory_block("it", long_entries)
    assert len(bounded) <= ai_prompt.MEMORY_BLOCK_CHARS == 1400
    bounded_lines = bounded.split("\n")[2:]
    assert 1 <= len(bounded_lines) <= ai_prompt.MEMORY_MAX_ENTRIES
    assert all(len(line) <= ai_prompt.MEMORY_ENTRY_CHARS for line in bounded_lines)
    assert any(line.endswith("…") for line in bounded_lines)


def test_memory_block_injected_in_all_opencode_prompts_and_messages_all_modes(monkeypatch):
    memory = [
        {
            "lang": "it",
            "kind": "quick_ask",
            "text": '"Un caffè, per favore." — Why \'per favore\' here?',
            "created_at": "2026-12-18T10:00:00+00:00",
        }
    ]
    marker = "[Poly Potion tutor memory]"
    snippet = 'Un caffè, per favore.'

    normal_reply = ai_prompt.build_opencode_prompt(
        "it", "Al bar", [], "Ciao", mode="reply", fresh=True, memory=memory
    )
    normal_open = ai_prompt.build_opencode_prompt(
        "it", "Al bar", [], None, mode="open", fresh=True, memory=memory
    )
    explain = ai_prompt.build_opencode_explain_prompt(
        "it", text="Caffè", question="Why?", memory=memory
    )
    feedback = ai_prompt.build_opencode_feedback_prompt(
        "it",
        {"type": "write_short", "prompt": "Say hi", "answer": "Ciao", "payload": {}},
        "Ciao",
        memory=memory,
    )
    for prompt in (normal_reply, normal_open, explain, feedback):
        assert marker in prompt
        assert snippet in prompt
    assert explain.startswith("[EXPLAIN]\n\n")
    assert feedback.startswith("[FEEDBACK]\n\n")

    for prompt in (
        ai_prompt.build_opencode_prompt("it", "Al bar", [], "Ciao", mode="reply"),
        ai_prompt.build_opencode_prompt("it", "Al bar", [], "Ciao", mode="reply", memory=[]),
        ai_prompt.build_opencode_explain_prompt("it", text="Caffè", question="Why?"),
        ai_prompt.build_opencode_feedback_prompt(
            "it", {"type": "write_short", "prompt": "Say hi", "answer": "Ciao", "payload": {}}, "Ciao"
        ),
    ):
        assert marker not in prompt

    normal_messages = ai_prompt.build_messages("it", "Al bar", [], "Ciao", mode="reply", memory=memory)
    explain_messages = ai_prompt.build_explain_messages(
        "it", text="Caffè", question="Why?", memory=memory
    )
    feedback_messages = ai_prompt.build_feedback_messages(
        "it",
        {"type": "write_short", "prompt": "Say hi", "answer": "Ciao", "payload": {}},
        "Ciao",
        memory=memory,
    )
    for messages in (normal_messages, explain_messages, feedback_messages):
        assert messages[0]["role"] == "system"
        assert marker in messages[0]["content"]
        assert snippet in messages[0]["content"]
    assert marker not in ai_prompt.build_messages("it", "Al bar", [], "Ciao")[0]["content"]
    assert marker not in ai_prompt.build_messages("it", "Al bar", [], "Ciao", memory=[])[0]["content"]
    assert marker not in ai_prompt.build_explain_system_prompt("it")
    assert marker not in ai_prompt.build_feedback_system_prompt("it")


def test_memory_block_reaches_drivers_and_request_carries_memory(client, db, monkeypatch):
    memory = [
        {
            "lang": "it",
            "kind": "quick_ask",
            "text": '"Un caffè, per favore." — Why \'per favore\' here?',
            "created_at": "2026-12-18T10:00:00+00:00",
        }
    ]
    marker = "[Poly Potion tutor memory]"

    reply_request = {
        "mode": "reply",
        "lang": "it",
        "scenario": "Al bar",
        "history": [],
        "user_text": "Ciao",
        "memory": memory,
    }
    explain_request = {
        "mode": "explain",
        "lang": "it",
        "scenario": "Quick ask",
        "history": [],
        "user_text": "Why?",
        "text": "Caffè",
        "question": "Why?",
        "source": "",
        "memory": memory,
    }
    feedback_request = {
        "mode": "feedback",
        "lang": "it",
        "scenario": "",
        "history": [],
        "user_text": "Ciao",
        "exercise": {"type": "write_short", "prompt": "Say hi", "answer": "Ciao", "payload": {}},
        "memory": memory,
    }
    for request in (reply_request, explain_request, feedback_request):
        messages = ai_engines._messages_for_request(request)
        assert marker in messages[0]["content"]
        assert "Un caffè, per favore." in messages[0]["content"]
        prompt = ai_engines._opencode_prompt(request, None)
        assert marker in prompt
        assert "Un caffè, per favore." in prompt
    assert ai_engines._opencode_prompt(explain_request, None).startswith("[EXPLAIN]\n\n")
    assert ai_engines._opencode_prompt(feedback_request, None).startswith("[FEEDBACK]\n\n")

    captured = {}

    def fake_http(url, payload=None, headers=None, timeout=30.0):
        captured.setdefault("calls", []).append(payload)
        if "deepseek" in url:
            return 200, {"choices": [{"message": {"content": "ok"}}]}
        return 200, {"message": {"role": "assistant", "content": "ok"}}

    monkeypatch.setattr(ai_engines, "_http_json", fake_http)
    cfg = {
        "opencode_url": ai_engines.ai_config.DEFAULT_OPENCODE_URL,
        "opencode_model": "",
        "opencode_bin": "opencode",
        "opencode_agent": "poly-potion-tutor",
        "deepseek_api_key": "sk-test-key",
        "deepseek_url": ai_engines.ai_config.DEFAULT_DEEPSEEK_URL,
        "deepseek_model": "deepseek-chat",
        "ollama_url": ai_engines.ai_config.DEFAULT_OLLAMA_URL,
        "ollama_model": "qwen3:8b",
        "timeouts": dict(ai_engines.ai_config.DEFAULT_TIMEOUTS),
    }
    assert ai_engines.run_deepseek(reply_request, cfg, timeout=5)["ok"] is True
    assert ai_engines.run_ollama(reply_request, cfg, timeout=5)["ok"] is True
    assert marker in captured["calls"][0]["messages"][0]["content"]
    assert marker in captured["calls"][1]["messages"][0]["content"]

    # Chat service puts the stored memory on the request object for every mode.
    _install_engine(monkeypatch, _ok(), _ok(), _ok())
    client.post("/api/chat/memory", json={"text": "Un caffè, per favore.", "lang": "it"})
    # Use a quick ask memory-shaped entry: manual note is enough to be injected.
    calls = _install_engine(monkeypatch, _ok(text="answer"), _ok(text="Ciao!"), _ok(text="Bene"))
    qa = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "text": "Caffè", "question": "Why?"},
    )
    assert qa.status_code == 200
    assert any("Un caffè, per favore." in m["text"] for m in calls[0]["request"]["memory"])
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"})
    assert created.status_code == 200
    assert "memory" in calls[1]["request"]
    assert any("Un caffè, per favore." in m["text"] for m in calls[1]["request"]["memory"])
    thread_id = created.get_json()["thread"]["id"]
    msg = client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": "Come stai?"})
    assert msg.status_code == 200
    assert any("Un caffè, per favore." in m["text"] for m in calls[2]["request"]["memory"])
    row = db.execute("SELECT * FROM exercises LIMIT 1").fetchone()
    calls = _install_engine(monkeypatch, _ok(text="feedback"))
    fb = client.post(f"/api/exercises/{row['id']}/ai-feedback", json={"answer": "ciao"})
    assert fb.status_code == 200
    assert any("Un caffè, per favore." in m["text"] for m in calls[0]["request"]["memory"])


def test_prompts_never_leak_deepseek_key_with_memory(monkeypatch, caplog):
    secret = "sk-prompt-secret-key-777"
    monkeypatch.setenv("DEEPSEEK_API_KEY", secret)
    memory = [{"lang": "it", "kind": "chat", "text": "Come stai?"}]
    with caplog.at_level("DEBUG"):
        prompt = ai_prompt.build_opencode_prompt("it", "Al bar", [], "Ciao", memory=memory)
        messages = ai_prompt.build_messages("it", "Al bar", [], "Ciao", memory=memory)
        explain = ai_prompt.build_explain_messages("it", text="Ciao", question="Why?", memory=memory)
        feedback = ai_prompt.build_feedback_messages(
            "it", {"type": "write_short", "prompt": "Say hi", "answer": "Ciao", "payload": {}}, "Ciao", memory=memory
        )
    combined = prompt + json.dumps(messages) + json.dumps(explain) + json.dumps(feedback)
    assert secret not in combined
    assert secret not in caplog.text


# --- AC35 echo/restatement instruction -------------------------------------


@pytest.mark.parametrize("lang", ["it", "fi", "ru", "uk", "zh"])
def test_echo_instruction_in_normal_reply_prompts_only(lang):
    marker = "restating their message"
    opencode_reply = ai_prompt.build_opencode_prompt(lang, "Al bar", [], "Ciao", mode="reply")
    opencode_open = ai_prompt.build_opencode_prompt(lang, "Al bar", [], None, mode="open")
    assert marker in opencode_reply
    assert marker in opencode_open
    assert "echo_learner_input:" in opencode_reply
    assert "echo_learner_input:" in opencode_open

    system = ai_prompt.build_system_prompt(lang, "Al bar")
    messages = ai_prompt.build_messages(lang, "Al bar", [], "Ciao", mode="reply")
    assert marker in system
    assert marker in messages[0]["content"]
    assert marker in ai_prompt.build_opencode_prompt(lang, "Al bar", [], "Ciao", mode="reply")

    explain_prompt = ai_prompt.build_opencode_explain_prompt(lang, text="Ciao", question="Why?")
    feedback_prompt = ai_prompt.build_opencode_feedback_prompt(
        lang, {"type": "write_short", "prompt": "Say hi", "answer": "Ciao", "payload": {}}, "Ciao"
    )
    explain_system = ai_prompt.build_explain_system_prompt(lang)
    feedback_system = ai_prompt.build_feedback_system_prompt(lang)
    for text in (explain_prompt, feedback_prompt, explain_system, feedback_system):
        assert marker not in text
        assert "echo_learner_input:" not in text

    quick_followup = ai_prompt.build_opencode_explain_prompt(
        lang, history=[], user_text="And?", fresh=True
    )
    assert marker not in quick_followup

    if lang in ("ru", "uk"):
        assert "Romanization: line for your reply covers this restatement" in opencode_reply
        assert "Romanization: line for your reply covers this restatement" in system
    elif lang == "zh":
        assert "Pinyin: line for your reply covers this restatement" in opencode_reply
        assert "Pinyin: line for your reply covers this restatement" in system
    else:
        assert "line for your reply covers this restatement" not in opencode_reply


def test_echo_instruction_reaches_all_three_engines_via_drivers(monkeypatch):
    marker = "restating their message"
    request = {
        "mode": "reply",
        "lang": "ru",
        "scenario": "Знакомство",
        "history": [],
        "user_text": "privet kak dela",
    }
    opencode_prompt = ai_engines._opencode_prompt(request, "ses_existing")
    assert marker in opencode_prompt
    assert "Romanization: line for your reply covers this restatement" in opencode_prompt
    deepseek_messages = ai_engines._messages_for_request(request)
    assert marker in deepseek_messages[0]["content"]
    ollama_messages = ai_engines._messages_for_request(request)
    assert marker in ollama_messages[0]["content"]
    # Explain/feedback driver requests do not get the echo instruction.
    explain_request = {
        "mode": "explain",
        "lang": "ru",
        "scenario": "Quick ask",
        "history": [],
        "user_text": "Why?",
        "text": "Привет",
        "question": "Why?",
        "source": "",
    }
    feedback_request = {
        "mode": "feedback",
        "lang": "ru",
        "scenario": "",
        "history": [],
        "user_text": "privet",
        "exercise": {"type": "write_short", "prompt": "Say hi", "answer": "Привет", "payload": {}},
    }
    assert marker not in ai_engines._opencode_prompt(explain_request, None)
    assert marker not in ai_engines._opencode_prompt(feedback_request, None)
    assert marker not in ai_engines._messages_for_request(explain_request)[0]["content"]
    assert marker not in ai_engines._messages_for_request(feedback_request)[0]["content"]


# --- continuity / thread list polish ---------------------------------------


def test_thread_list_message_count_preview_ordering_and_reopen(client, db):
    _insert_thread(db, "t_old", created_at="2026-12-18T09:00:00+00:00", updated_at="2026-12-18T09:00:00+00:00")
    _insert_message(db, "m1", "t_old", "user", "  Ciao   come stai?  ", "2026-12-18T09:00:00+00:00")
    _insert_message(db, "m2", "t_old", "assistant", "Bene, grazie!", "2026-12-18T09:01:00+00:00")

    _insert_thread(db, "t_empty", created_at="2026-12-18T12:00:00+00:00", updated_at="2026-12-18T12:00:00+00:00")
    _insert_thread(db, "t_new", created_at="2026-12-18T08:00:00+00:00", updated_at="2026-12-18T08:00:00+00:00")
    long_text = "parola " * 30
    _insert_message(db, "m3", "t_new", "user", long_text, "2026-12-18T11:00:00+00:00")

    listed = client.get("/api/chat/threads").get_json()["threads"]
    assert [t["id"] for t in listed] == ["t_new", "t_old", "t_empty"]
    by_id = {t["id"]: t for t in listed}
    assert by_id["t_empty"]["message_count"] == 0
    assert by_id["t_empty"]["last_message_preview"] is None
    assert by_id["t_empty"]["last_message_at"] is None
    assert by_id["t_old"]["message_count"] == 2
    assert by_id["t_old"]["last_message_preview"] == "Bene, grazie!"
    assert by_id["t_old"]["last_message_at"] == "2026-12-18T09:01:00+00:00"
    preview = by_id["t_new"]["last_message_preview"]
    assert len(preview) == 80
    assert preview.endswith("…")
    assert "  " not in preview

    detail = client.get("/api/chat/threads/t_old").get_json()
    assert detail["thread"]["message_count"] == 2
    assert detail["thread"]["last_message_preview"] == "Bene, grazie!"
    assert [m["id"] for m in detail["messages"]] == ["m1", "m2"]


def test_thread_preview_exactly_80_chars_not_truncated(client, db):
    text = "x" * 80
    _insert_thread(db, "t80")
    _insert_message(db, "m80", "t80", "user", text, "2026-12-18T10:00:00+00:00")
    thread = client.get("/api/chat/threads").get_json()["threads"][0]
    assert thread["last_message_preview"] == text


def test_auto_title_normal_chat_first_user_message_and_limits(client, db, monkeypatch):
    long_first = (
        "  Vorrei   imparare l'italiano per parlare con la mia famiglia "
        "a Squinzano ogni domenica pomeriggio  "
    )
    _install_engine(
        monkeypatch,
        _ok(text="Ciao! Come ti chiami?"),
        _ok(text="Molto bene!"),
        _ok(text="Certo!"),
    )
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id = created["thread"]["id"]
    assert created["thread"]["title"] == "Al bar"

    resp = client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": long_first})
    assert resp.status_code == 200
    detail = client.get(f"/api/chat/threads/{thread_id}").get_json()
    title = detail["thread"]["title"]
    assert title != "Al bar"
    assert len(title) <= 60
    assert title.endswith("…")
    assert "  " not in title
    assert title == " ".join(long_first.split())[:59].rstrip() + "…"

    second = client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": "E tu?"})
    assert second.status_code == 200
    assert client.get(f"/api/chat/threads/{thread_id}").get_json()["thread"]["title"] == title

    # Short first message becomes the exact title, including on the 503 path.
    _install_engine(monkeypatch, _ok(text="Ciao!"), _fail())
    created2 = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id2 = created2["thread"]["id"]
    failed = client.post(f"/api/chat/threads/{thread_id2}/messages", json={"text": "  Ciao   bella  "})
    assert failed.status_code == 503
    assert client.get(f"/api/chat/threads/{thread_id2}").get_json()["thread"]["title"] == "Ciao bella"


def test_auto_title_keeps_explicit_and_quick_ask_titles(client, db, monkeypatch):
    _install_engine(monkeypatch, _ok(text="ok"), _ok(text="Certo!"), _ok(text="Ciao!"))
    _insert_thread(
        db,
        "custom",
        scenario="Al bar",
        title="My custom title",
    )
    assert client.post("/api/chat/threads/custom/messages", json={"text": "Ciao"}).status_code == 200
    assert client.get("/api/chat/threads/custom").get_json()["thread"]["title"] == "My custom title"

    # Empty / "New chat" titles are auto-titled from the first user message.
    _insert_thread(db, "empty-title", scenario="Free conversation", title="")
    assert (
        client.post("/api/chat/threads/empty-title/messages", json={"text": "Prima domanda"}).status_code
        == 200
    )
    assert client.get("/api/chat/threads/empty-title").get_json()["thread"]["title"] == "Prima domanda"

    _insert_thread(db, "new-chat-title", scenario="Al bar", title="New chat")
    assert (
        client.post("/api/chat/threads/new-chat-title/messages", json={"text": "Seconda"}).status_code
        == 200
    )
    assert client.get("/api/chat/threads/new-chat-title").get_json()["thread"]["title"] == "Seconda"

    # Quick ask title logic is kept and follow-ups never overwrite it.
    quick = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "text": "Un caffè, per favore.", "question": "Why 'per favore'?"},
    ).get_json()
    quick_id = quick["thread"]["id"]
    assert quick["thread"]["title"] == "Un caffè, per favore."
    assert (
        client.post(f"/api/chat/threads/{quick_id}/messages", json={"text": "And 'un'?"}).status_code
        == 200
    )
    assert client.get(f"/api/chat/threads/{quick_id}").get_json()["thread"]["title"] == "Un caffè, per favore."
    assert client.get("/api/chat/threads").get_json()["threads"][0]["last_message_preview"] == "Ciao!"


def test_thread_reopen_full_history_and_followup_continue(client, monkeypatch):
    calls = _install_engine(
        monkeypatch,
        _ok(text="Ciao! Come ti chiami?", session_id="ses_1"),
        _ok(text="Bene, grazie! E tu?", session_id="ses_1"),
        _ok(text="Che bello!", session_id="ses_1"),
    )
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id = created["thread"]["id"]
    assert client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": "Come stai?"}).status_code == 200

    reopened = client.get(f"/api/chat/threads/{thread_id}").get_json()
    assert [m["role"] for m in reopened["messages"]] == ["assistant", "user", "assistant"]
    assert reopened["thread"]["message_count"] == 3
    assert reopened["thread"]["title"] == "Come stai?"

    follow = client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": "E tu?"})
    assert follow.status_code == 200
    request = calls[2]["request"]
    assert request["mode"] == "reply"
    assert request["lang"] == "it"
    assert request["opencode_session_id"] == "ses_1"
    assert [m["content"] for m in request["history"]] == [
        "Ciao! Come ti chiami?",
        "Come stai?",
        "Bene, grazie! E tu?",
    ]
    assert client.get(f"/api/chat/threads/{thread_id}").get_json()["thread"]["message_count"] == 5
