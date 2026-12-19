from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from backend import ai_config
from backend import ai_engines
from backend import ai_prompt
from backend import db as dbmod
from backend import schema

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _clear_probe_cache():
    ai_engines.clear_probe_cache()
    yield
    ai_engines.clear_probe_cache()


def _cfg(**overrides):
    cfg = {
        "opencode_url": ai_config.DEFAULT_OPENCODE_URL,
        "opencode_model": "",
        "opencode_bin": "opencode",
        "opencode_agent": ai_config.DEFAULT_OPENCODE_AGENT,
        "deepseek_api_key": "",
        "deepseek_url": ai_config.DEFAULT_DEEPSEEK_URL,
        "deepseek_model": ai_config.DEFAULT_DEEPSEEK_MODEL,
        "ollama_url": ai_config.DEFAULT_OLLAMA_URL,
        "ollama_model": ai_config.DEFAULT_OLLAMA_MODEL,
        "timeouts": dict(ai_config.DEFAULT_TIMEOUTS),
    }
    cfg.update(overrides)
    return cfg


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


def _ok(engine="opencode", text="How are you?", tried=None, session_id="ses_new"):
    result = {
        "ok": True,
        "engine": engine,
        "text": text,
        "tried": tried if tried is not None else [{"engine": engine, "ok": True}],
    }
    if session_id is not None:
        result["opencode_session_id"] = session_id
    return result


def _insert_thread(
    db,
    thread_id="t1",
    lang="it",
    scenario="Al bar",
    title="Al bar",
    session_id=None,
):
    with db:
        db.execute(
            """
            INSERT INTO chat_threads
                (id, language, scenario, title, engine_pref, last_engine, created_at, updated_at, opencode_session_id)
            VALUES (?, ?, ?, ?, 'auto', NULL,
                    '2026-12-18T10:00:00+00:00', '2026-12-18T10:00:00+00:00', ?)
            """,
            (thread_id, lang, scenario, title, session_id),
        )


def _insert_message(
    db,
    msg_id,
    thread_id,
    role,
    content,
    engine=None,
    created_at="2026-12-18T10:00:00+00:00",
):
    with db:
        db.execute(
            """
            INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (msg_id, thread_id, role, content, engine, created_at),
        )


@pytest.mark.parametrize(
    ("lang", "name"),
    [
        ("it", "Italian"),
        ("fi", "Finnish"),
        ("ru", "Russian"),
        ("uk", "Ukrainian"),
        ("zh", "Mandarin Chinese"),
    ],
)
def test_translate_prompts_are_english_only_without_reply_or_explain_wording(lang, name):
    text = "Ciao, come stai?"
    messages = ai_prompt.build_translate_messages(lang, text)
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[1]["content"] == text
    system = messages[0]["content"]
    assert f"{name} ({lang})" in system
    assert "English" in system
    assert "ONLY the English translation" in system
    assert "no commentary" in system
    assert "no markdown" in system
    assert "names" in system and "tone" in system
    assert "romanization" in system.lower() and "pinyin" in system.lower()

    prompt = ai_prompt.build_opencode_translate_prompt(lang, text)
    assert prompt.startswith("[TRANSLATE]\n\n")
    assert f"target_language: {name} ({lang})" in prompt
    assert "mode: translate" in prompt
    assert text in prompt
    assert "ONLY the English translation" in prompt
    assert "no commentary" in prompt
    assert "no markdown" in prompt
    for blob in (system, prompt):
        assert "restating their message" not in blob
        assert "echo_learner_input" not in blob
        assert "3-8 sentences" not in blob
        assert "Explain this in English" not in blob
        assert "[Poly Potion tutor memory]" not in blob


def test_tutor_agent_has_translate_exception_and_keeps_existing_modes():
    agent_file = ROOT / ".opencode" / "agents" / "poly-potion-tutor.md"
    text = agent_file.read_text(encoding="utf-8")
    assert "[TRANSLATE]" in text
    assert "ONLY the English translation" in text
    assert "no markdown" in text
    assert "[EXPLAIN]" in text
    assert "[FEEDBACK]" in text
    assert "Respond in English" in text
    assert "[EXPLAIN]` modes above" in text


def test_translate_mode_prompt_builders_in_engines_skip_memory_and_echo():
    memory = [{"lang": "it", "kind": "chat", "text": "secret memory snippet"}]
    request = {"mode": "translate", "lang": "it", "text": "Come stai?", "memory": memory}
    messages = ai_engines._messages_for_request(request)
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == ai_prompt.build_translate_system_prompt("it")
    assert messages[1] == {"role": "user", "content": "Come stai?"}
    combined = json.dumps(messages)
    assert "secret memory snippet" not in combined
    assert "[Poly Potion tutor memory]" not in combined
    assert "echo_learner_input" not in combined
    assert "restating their message" not in combined

    prompt = ai_engines._opencode_prompt(request, session_id="ses_existing")
    assert prompt.startswith("[TRANSLATE]\n\n")
    assert "Come stai?" in prompt
    assert "secret memory snippet" not in prompt
    assert "[Poly Potion tutor memory]" not in prompt
    assert "echo_learner_input" not in prompt
    assert "restating their message" not in prompt

    fallback = ai_engines._messages_for_request(
        {"mode": "translate", "lang": "fi", "user_text": "Kiitos"}
    )
    assert fallback[-1]["content"] == "Kiitos"


def test_translate_drivers_route_prompts_and_skip_opencode_session(monkeypatch):
    request = {
        "mode": "translate",
        "lang": "it",
        "text": "Ciao!",
        "opencode_session_id": None,
    }
    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        stdout = json.dumps(
            {
                "type": "text",
                "sessionID": "ses_returned",
                "part": {"type": "text", "text": "Hi!"},
            }
        )
        return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(ai_engines.subprocess, "run", fake_run)
    result = ai_engines.run_opencode(request, _cfg(opencode_bin="/bin/sh"), timeout=5)
    assert result == {"ok": True, "text": "Hi!", "session_id": "ses_returned"}
    args = captured["args"]
    assert "--session" not in args
    assert args[-1].startswith("[TRANSLATE]\n\n")
    assert "Ciao!" in args[-1]
    assert "echo_learner_input" not in args[-1]

    http_calls = []

    def fake_http(url, payload=None, headers=None, timeout=30.0):
        http_calls.append((url, payload))
        if "deepseek" in url:
            return 200, {"choices": [{"message": {"content": " Hi! "}}]}
        return 200, {"message": {"role": "assistant", "content": " Hi! "}}

    monkeypatch.setattr(ai_engines, "_http_json", fake_http)
    deepseek = ai_engines.run_deepseek(request, _cfg(deepseek_api_key="sk-x"), timeout=30)
    assert deepseek == {"ok": True, "text": "Hi!", "session_id": None}
    ollama = ai_engines.run_ollama(request, _cfg(), timeout=60)
    assert ollama == {"ok": True, "text": "Hi!", "session_id": None}

    by_url = {url: payload for url, payload in http_calls}
    ds_payload = by_url[f"{ai_config.DEFAULT_DEEPSEEK_URL}"]
    assert ds_payload["max_tokens"] == 400
    assert ds_payload["messages"][0]["content"] == ai_prompt.build_translate_system_prompt("it")
    assert ds_payload["messages"][-1] == {"role": "user", "content": "Ciao!"}
    assert "echo_learner_input" not in json.dumps(ds_payload["messages"])
    assert "[Poly Potion tutor memory]" not in json.dumps(ds_payload["messages"])
    ol_payload = by_url[f"{ai_config.DEFAULT_OLLAMA_URL}/api/chat"]
    assert ol_payload["options"]["num_predict"] == 350
    assert ol_payload["messages"][0]["content"] == ai_prompt.build_translate_system_prompt("it")
    assert ol_payload["messages"][-1] == {"role": "user", "content": "Ciao!"}
    assert "echo_learner_input" not in json.dumps(ol_payload["messages"])
    assert "[Poly Potion tutor memory]" not in json.dumps(ol_payload["messages"])


def test_init_db_adds_translation_columns_to_legacy_chat_messages_idempotently(tmp_path):
    db_path = tmp_path / "legacy.sqlite3"
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()]
        assert "translation" in cols
        assert "translation_engine" in cols
        with conn:
            conn.execute(
                "INSERT INTO languages (code, name, native_name) VALUES ('it', 'Italian', 'Italiano')"
            )
            conn.execute(
                """
                INSERT INTO chat_threads
                    (id, language, scenario, title, engine_pref, created_at, updated_at)
                VALUES ('t1', 'it', 'Al bar', 'Al bar', 'auto',
                        '2026-12-18T10:00:00+00:00', '2026-12-18T10:00:00+00:00')
                """
            )
            conn.execute(
                """
                INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at)
                VALUES ('m1', 't1', 'user', 'Ciao', NULL, '2026-12-18T10:00:00+00:00')
                """
            )
        with conn:
            conn.execute("ALTER TABLE chat_messages DROP COLUMN translation")
            conn.execute("ALTER TABLE chat_messages DROP COLUMN translation_engine")
        cols = [row[1] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()]
        assert "translation" not in cols
        assert "translation_engine" not in cols
    finally:
        conn.close()

    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()]
        assert "translation" in cols
        assert "translation_engine" in cols
        row = conn.execute(
            """
            SELECT id, content, engine, translation, translation_engine
            FROM chat_messages WHERE id = 'm1'
            """
        ).fetchone()
        assert (
            row["id"],
            row["content"],
            row["engine"],
            row["translation"],
            row["translation_engine"],
        ) == ("m1", "Ciao", None, None, None)
        versions = [
            row["version"]
            for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        assert versions == [1]
    finally:
        conn.close()


def test_translate_message_validation_404_and_quick_ask_400(client, db, monkeypatch):
    calls = _install_engine(monkeypatch, _ok())
    resp = client.post("/api/chat/messages/missing/translate")
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "message_not_found"
    assert calls == []

    _insert_thread(
        db,
        "q1",
        scenario=ai_prompt.QUICK_ASK_SCENARIO,
        title="Ciao",
    )
    _insert_message(db, "qu", "q1", "user", 'About: "Ciao"\nQuestion: Why?')
    _insert_message(db, "qa", "q1", "assistant", "Ciao means hello.", engine="opencode")
    for mid in ("qu", "qa"):
        resp = client.post(f"/api/chat/messages/{mid}/translate")
        assert resp.status_code == 400
        body = resp.get_json()
        assert body["error"] == "translate_not_supported"
        assert "English" in body["message"]
    assert calls == []


def test_translate_message_success_persists_caches_and_keeps_side_effects_clean(
    client, db, monkeypatch
):
    _insert_thread(db, "t1", lang="it", scenario="Al bar", session_id="ses_existing")
    _insert_message(db, "u1", "t1", "user", "Come stai?", created_at="2026-12-18T10:00:00+00:00")
    _insert_message(
        db,
        "a1",
        "t1",
        "assistant",
        "Bene, grazie!",
        engine="opencode",
        created_at="2026-12-18T10:00:05+00:00",
    )
    before_thread = dict(db.execute("SELECT * FROM chat_threads WHERE id = 't1'").fetchone())
    before_messages = [
        dict(r) for r in db.execute("SELECT * FROM chat_messages ORDER BY rowid").fetchall()
    ]
    before_memory = db.execute("SELECT COUNT(*) AS n FROM tutor_memory").fetchone()["n"]
    before_detail = client.get("/api/chat/threads/t1").get_json()
    before_list = client.get("/api/chat/threads").get_json()

    calls = _install_engine(
        monkeypatch,
        _ok(engine="opencode", text="  How are you?  ", session_id="ses_returned"),
    )
    resp = client.post("/api/chat/messages/u1/translate")
    assert resp.status_code == 200
    assert resp.get_json() == {
        "message_id": "u1",
        "translation": "How are you?",
        "engine": "opencode",
        "cached": False,
        "tried": [{"engine": "opencode", "ok": True}],
    }
    assert len(calls) == 1
    assert calls[0]["preferred"] == "auto"
    assert calls[0]["request"] == {
        "mode": "translate",
        "lang": "it",
        "text": "Come stai?",
        "opencode_session_id": None,
    }

    after_thread = dict(db.execute("SELECT * FROM chat_threads WHERE id = 't1'").fetchone())
    assert after_thread == before_thread
    assert after_thread["updated_at"] == "2026-12-18T10:00:00+00:00"
    assert after_thread["opencode_session_id"] == "ses_existing"
    assert after_thread["last_engine"] is None
    after_messages = [
        dict(r) for r in db.execute("SELECT * FROM chat_messages ORDER BY rowid").fetchall()
    ]
    assert len(after_messages) == len(before_messages) == 2
    for before, after in zip(before_messages, after_messages):
        if after["id"] == "u1":
            assert after["translation"] == "How are you?"
            assert after["translation_engine"] == "opencode"
            restored = dict(
                after,
                translation=before["translation"],
                translation_engine=before["translation_engine"],
            )
            assert restored == before
        else:
            assert after == before
    assert db.execute("SELECT COUNT(*) AS n FROM tutor_memory").fetchone()["n"] == before_memory

    after_detail = client.get("/api/chat/threads/t1").get_json()
    assert after_detail["thread"] == before_detail["thread"]
    assert after_detail["thread"]["last_message_at"] == "2026-12-18T10:00:05+00:00"
    assert after_detail["messages"][0] == dict(
        before_detail["messages"][0],
        translation="How are you?",
        translation_engine="opencode",
    )
    assert after_detail["messages"][1] == before_detail["messages"][1]
    assert client.get("/api/chat/threads").get_json() == before_list

    cached = client.post("/api/chat/messages/u1/translate", json={"ignored": True})
    assert cached.status_code == 200
    assert cached.get_json() == {
        "message_id": "u1",
        "translation": "How are you?",
        "engine": "opencode",
        "cached": True,
        "tried": [],
    }
    assert len(calls) == 1


def test_translate_assistant_message_uses_setting_preference_and_payload_fields(
    client, db, monkeypatch
):
    _insert_thread(db, "t1", lang="fi", scenario="Kaupassa")
    _insert_message(db, "a1", "t1", "assistant", "Kiitos!", engine="ollama")
    with db:
        db.execute("UPDATE settings SET ai_engine = 'ollama' WHERE id = 1")
    calls = _install_engine(
        monkeypatch,
        _ok(engine="ollama", text="Thank you!", tried=[{"engine": "ollama", "ok": True}], session_id=None),
    )
    resp = client.post(
        "/api/chat/messages/a1/translate",
        data="not json",
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert resp.get_json() == {
        "message_id": "a1",
        "translation": "Thank you!",
        "engine": "ollama",
        "cached": False,
        "tried": [{"engine": "ollama", "ok": True}],
    }
    assert calls[0]["preferred"] == "ollama"
    assert calls[0]["request"] == {
        "mode": "translate",
        "lang": "fi",
        "text": "Kiitos!",
        "opencode_session_id": None,
    }
    detail = client.get("/api/chat/threads/t1").get_json()
    msg = detail["messages"][0]
    assert msg["role"] == "assistant"
    assert msg["translation"] == "Thank you!"
    assert msg["translation_engine"] == "ollama"


def test_new_messages_payload_has_null_translation_fields_and_export_includes_them(
    client, db, monkeypatch
):
    _install_engine(
        monkeypatch,
        _ok(engine="opencode", text="Ciao! Come ti chiami?", session_id="ses_1"),
        _ok(engine="opencode", text="Bene, grazie!", session_id="ses_1"),
    )
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id = created["thread"]["id"]
    assert created["assistant_message"]["translation"] is None
    assert created["assistant_message"]["translation_engine"] is None
    sent = client.post(
        f"/api/chat/threads/{thread_id}/messages", json={"text": "Come stai?"}
    ).get_json()
    assert sent["user_message"]["translation"] is None
    assert sent["user_message"]["translation_engine"] is None
    assert sent["assistant_message"]["translation"] is None
    assert sent["assistant_message"]["translation_engine"] is None
    detail = client.get(f"/api/chat/threads/{thread_id}").get_json()
    assert all(
        m["translation"] is None and m["translation_engine"] is None
        for m in detail["messages"]
    )

    _install_engine(
        monkeypatch,
        _ok(
            engine="deepseek",
            text="I'm fine, thanks!",
            tried=[{"engine": "deepseek", "ok": True}],
            session_id=None,
        ),
    )
    target = detail["messages"][-1]["id"]
    resp = client.post(f"/api/chat/messages/{target}/translate")
    assert resp.status_code == 200
    assert resp.get_json()["engine"] == "deepseek"
    detail2 = client.get(f"/api/chat/threads/{thread_id}").get_json()
    assert detail2["messages"][-1]["translation"] == "I'm fine, thanks!"
    assert detail2["messages"][-1]["translation_engine"] == "deepseek"
    assert detail2["messages"][0]["translation"] is None
    assert detail2["messages"][0]["translation_engine"] is None

    export = client.get("/api/export").get_json()
    exported = {m["id"]: m for m in export["chat"]["messages"]}
    assert exported[target]["translation"] == "I'm fine, thanks!"
    assert exported[target]["translation_engine"] == "deepseek"
    user_id = sent["user_message"]["id"]
    assert exported[user_id]["translation"] is None
    assert exported[user_id]["translation_engine"] is None


def test_translate_endpoint_fallback_order_and_tried(client, db, monkeypatch):
    _insert_thread(db, "t1", lang="ru", scenario="Знакомство")
    _insert_message(db, "m1", "t1", "assistant", "Привет! Как дела?", engine="opencode")
    availability = {engine: {"available": True} for engine in ai_engines.ENGINE_IDS}
    monkeypatch.setattr(
        ai_engines, "probe_engines", lambda config=None, refresh=False: availability
    )
    seen = []

    def fail_opencode(request, cfg):
        seen.append(("opencode", request))
        return {"ok": False, "error": "timeout"}

    def fail_deepseek(request, cfg):
        seen.append(("deepseek", request))
        return {"ok": False, "error": "http_500"}

    def ok_ollama(request, cfg):
        seen.append(("ollama", request))
        return {"ok": True, "text": "Hi! How are you?", "session_id": None}

    monkeypatch.setattr(ai_engines, "run_opencode", fail_opencode)
    monkeypatch.setattr(ai_engines, "run_deepseek", fail_deepseek)
    monkeypatch.setattr(ai_engines, "run_ollama", ok_ollama)
    resp = client.post("/api/chat/messages/m1/translate")
    assert resp.status_code == 200
    assert resp.get_json() == {
        "message_id": "m1",
        "translation": "Hi! How are you?",
        "engine": "ollama",
        "cached": False,
        "tried": [
            {"engine": "opencode", "ok": False, "error": "timeout"},
            {"engine": "deepseek", "ok": False, "error": "http_500"},
            {"engine": "ollama", "ok": True},
        ],
    }
    assert [engine for engine, _ in seen] == ["opencode", "deepseek", "ollama"]
    for _, request in seen:
        assert request["mode"] == "translate"
        assert request["lang"] == "ru"
        assert request["text"] == "Привет! Как дела?"
        assert request["opencode_session_id"] is None
        assert "memory" not in request


def test_translate_endpoint_all_fail_503_saves_nothing_and_retry_succeeds(
    client, db, monkeypatch
):
    _insert_thread(db, "t1", lang="it", scenario="Al bar", session_id="ses_existing")
    _insert_message(db, "m1", "t1", "user", "Come stai?")
    before_thread = dict(db.execute("SELECT * FROM chat_threads WHERE id = 't1'").fetchone())
    before_memory = db.execute("SELECT COUNT(*) AS n FROM tutor_memory").fetchone()["n"]
    fail = {
        "ok": False,
        "engine": None,
        "error": "ai_unavailable",
        "message": "The tutor is taking a short break — try again.",
        "tried": [
            {"engine": "opencode", "ok": False, "error": "timeout"},
            {"engine": "ollama", "ok": False, "error": "connection_error"},
        ],
    }
    calls = _install_engine(
        monkeypatch,
        fail,
        _ok(
            engine="ollama",
            text="How are you?",
            tried=[{"engine": "ollama", "ok": True}],
            session_id=None,
        ),
    )
    resp = client.post("/api/chat/messages/m1/translate")
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["error"] == "ai_unavailable"
    assert data["message"] == "The tutor is taking a short break — try again."
    assert data["message_id"] == "m1"
    assert data["translation"] is None
    assert data["engine"] is None
    assert data["cached"] is False
    assert data["tried"] == fail["tried"]
    row = db.execute(
        "SELECT translation, translation_engine FROM chat_messages WHERE id = 'm1'"
    ).fetchone()
    assert row["translation"] is None and row["translation_engine"] is None
    assert dict(db.execute("SELECT * FROM chat_threads WHERE id = 't1'").fetchone()) == before_thread
    assert db.execute("SELECT COUNT(*) AS n FROM chat_messages").fetchone()["n"] == 1
    assert db.execute("SELECT COUNT(*) AS n FROM tutor_memory").fetchone()["n"] == before_memory
    assert len(calls) == 1

    retry = client.post("/api/chat/messages/m1/translate")
    assert retry.status_code == 200
    assert retry.get_json() == {
        "message_id": "m1",
        "translation": "How are you?",
        "engine": "ollama",
        "cached": False,
        "tried": [{"engine": "ollama", "ok": True}],
    }
    row = db.execute(
        "SELECT translation, translation_engine FROM chat_messages WHERE id = 'm1'"
    ).fetchone()
    assert row["translation"] == "How are you?"
    assert row["translation_engine"] == "ollama"
    assert len(calls) == 2

    cached = client.post("/api/chat/messages/m1/translate")
    assert cached.status_code == 200
    assert cached.get_json() == {
        "message_id": "m1",
        "translation": "How are you?",
        "engine": "ollama",
        "cached": True,
        "tried": [],
    }
    assert len(calls) == 2


def test_translate_endpoint_engine_exception_returns_503_default_message(
    client, db, monkeypatch
):
    _insert_thread(db, "t1")
    _insert_message(db, "m1", "t1", "user", "Ciao")

    def boom(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(ai_engines, "generate", boom)
    resp = client.post("/api/chat/messages/m1/translate")
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["error"] == "ai_unavailable"
    assert data["message"] == ai_engines.AI_UNAVAILABLE_MESSAGE
    assert data["message_id"] == "m1"
    assert data["translation"] is None
    assert data["engine"] is None
    assert data["cached"] is False
    assert data["tried"] == []
    row = db.execute(
        "SELECT translation, translation_engine FROM chat_messages WHERE id = 'm1'"
    ).fetchone()
    assert row["translation"] is None and row["translation_engine"] is None
