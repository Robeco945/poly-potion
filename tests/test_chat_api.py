from __future__ import annotations

import json

import pytest

from backend import ai_engines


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


def _opener_ok(engine="opencode", text="Ciao! Come ti chiami?", session_id="ses_abc"):
    result = {
        "ok": True,
        "engine": engine,
        "text": text,
        "tried": [{"engine": engine, "ok": True}],
    }
    if session_id is not None:
        result["opencode_session_id"] = session_id
    return result


def _insert_thread(db, thread_id="t1", lang="it", session_id=None):
    with db:
        db.execute(
            """
            INSERT INTO chat_threads
                (id, language, scenario, title, engine_pref, last_engine, created_at, updated_at, opencode_session_id)
            VALUES (?, ?, 'Al bar', 'Al bar', 'auto', NULL,
                    '2026-12-18T10:00:00+00:00', '2026-12-18T10:00:00+00:00', ?)
            """,
            (thread_id, lang, session_id),
        )


def test_create_thread_with_opener_persists_thread_message_and_session(client, db, monkeypatch):
    calls = _install_engine(monkeypatch, _opener_ok())
    resp = client.post("/api/chat/threads", json={"lang": "it", "scenario": "al-bar"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["engine"] == "opencode"
    assert data["tried"] == [{"engine": "opencode", "ok": True}]
    thread = data["thread"]
    assert thread["lang"] == "it"
    assert thread["scenario"] == "Al bar"
    assert thread["title"] == "Al bar"
    assert thread["created_at"] == "2026-12-18T10:00:00+00:00"
    assert thread["last_message_at"] == "2026-12-18T10:00:00+00:00"
    assert thread["last_engine"] == "opencode"
    assert set(thread.keys()) == {
        "id",
        "lang",
        "scenario",
        "title",
        "created_at",
        "last_message_at",
        "last_engine",
        "message_count",
        "last_message_preview",
    }
    message = data["assistant_message"]
    assert message["role"] == "assistant"
    assert message["text"] == "Ciao! Come ti chiami?"
    assert message["engine"] == "opencode"
    assert message["created_at"] == "2026-12-18T10:00:00+00:00"

    assert calls[0]["preferred"] == "auto"
    request = calls[0]["request"]
    assert request["mode"] == "open"
    assert request["lang"] == "it"
    assert request["scenario"] == "Al bar"
    assert request["history"] == []
    assert request["user_text"] is None

    row = db.execute(
        "SELECT opencode_session_id, last_engine FROM chat_threads WHERE id = ?",
        (thread["id"],),
    ).fetchone()
    assert row["opencode_session_id"] == "ses_abc"
    assert row["last_engine"] == "opencode"
    db_msg = db.execute(
        "SELECT role, content, engine FROM chat_messages WHERE thread_id = ?",
        (thread["id"],),
    ).fetchone()
    assert (db_msg["role"], db_msg["content"], db_msg["engine"]) == (
        "assistant",
        "Ciao! Come ti chiami?",
        "opencode",
    )

    detail = client.get(f"/api/chat/threads/{thread['id']}").get_json()
    assert detail["thread"]["id"] == thread["id"]
    assert [m["role"] for m in detail["messages"]] == ["assistant"]
    assert detail["messages"][0]["text"] == "Ciao! Come ti chiami?"

    listed = client.get("/api/chat/threads").get_json()
    assert [t["id"] for t in listed["threads"]] == [thread["id"]]


def test_create_thread_free_text_validation_and_active_language(client, monkeypatch):
    _install_engine(monkeypatch, _opener_ok(engine="ollama", session_id=None))
    resp = client.post(
        "/api/chat/threads",
        json={"lang": "it", "scenario": "  Chiacchierata libera  "},
    )
    assert resp.status_code == 200
    thread = resp.get_json()["thread"]
    assert thread["scenario"] == "Chiacchierata libera"
    assert thread["title"] == "Chiacchierata libera"

    bad = client.post("/api/chat/threads", json={"lang": "xx", "scenario": "Al bar"})
    assert bad.status_code == 400
    assert bad.get_json()["error"] == "unknown_language"

    bad = client.post("/api/chat/threads", json={"scenario": "Al bar"})
    assert bad.status_code == 400
    assert bad.get_json()["error"] == "invalid_language"

    bad = client.post("/api/chat/threads", json={"lang": "it", "scenario": 123})
    assert bad.status_code == 400
    assert bad.get_json()["error"] == "invalid_scenario"

    assert client.post("/api/chat/threads", data="oops", content_type="application/json").status_code == 400

    client.put("/api/settings", json={"active_languages": ["it"]})
    inactive = client.post("/api/chat/threads", json={"lang": "fi", "scenario": "Kaupassa"})
    assert inactive.status_code == 400
    assert inactive.get_json()["error"] == "language_not_active"


def test_create_thread_all_engines_fail_still_creates_with_warning(client, monkeypatch):
    fail = {
        "ok": False,
        "engine": None,
        "error": "ai_unavailable",
        "message": "friendly unavailable message",
        "tried": [{"engine": "opencode", "ok": False, "error": "timeout"}],
    }
    _install_engine(monkeypatch, fail)
    resp = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["thread"]["id"]
    assert data["engine"] is None
    assert data["assistant_message"] is None
    assert data["warning"]
    assert "thread was created" in data["warning"].lower()
    assert data["tried"] == fail["tried"]
    detail = client.get(f"/api/chat/threads/{data['thread']['id']}").get_json()
    assert detail["messages"] == []
    assert detail["thread"]["last_engine"] is None
    assert detail["thread"]["last_message_at"] is None


def test_send_message_persists_both_and_passes_history_and_session(client, db, monkeypatch):
    calls = _install_engine(
        monkeypatch,
        _opener_ok(session_id="ses_1"),
        {
            "ok": True,
            "engine": "opencode",
            "text": "Bene, grazie! E tu?",
            "opencode_session_id": "ses_1",
            "tried": [{"engine": "opencode", "ok": True}],
        },
    )
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id = created["thread"]["id"]

    resp = client.post(
        f"/api/chat/threads/{thread_id}/messages",
        json={"text": "  Come stai?  "},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["engine"] == "opencode"
    assert data["tried"] == [{"engine": "opencode", "ok": True}]
    user_message = data["user_message"]
    assert user_message["role"] == "user"
    assert user_message["text"] == "Come stai?"
    assert user_message["engine"] is None
    assistant = data["assistant_message"]
    assert assistant["role"] == "assistant"
    assert assistant["text"] == "Bene, grazie! E tu?"
    assert assistant["engine"] == "opencode"

    assert len(calls) == 2
    assert calls[1]["preferred"] == "auto"
    request = calls[1]["request"]
    assert request["mode"] == "reply"
    assert request["lang"] == "it"
    assert request["scenario"] == "Al bar"
    assert request["user_text"] == "Come stai?"
    assert request["opencode_session_id"] == "ses_1"
    assert request["history"] == [{"role": "assistant", "content": "Ciao! Come ti chiami?"}]

    detail = client.get(f"/api/chat/threads/{thread_id}").get_json()
    assert [m["role"] for m in detail["messages"]] == ["assistant", "user", "assistant"]
    assert detail["messages"][1]["text"] == "Come stai?"
    assert detail["messages"][2]["engine"] == "opencode"
    assert detail["thread"]["last_engine"] == "opencode"
    assert detail["thread"]["last_message_at"] == "2026-12-18T10:00:00+00:00"


def test_send_message_trims_history_to_last_12_before_calling_engine(client, db, monkeypatch):
    _insert_thread(db, "t1", "it", session_id="ses_old")
    with db:
        for index in range(16):
            db.execute(
                """
                INSERT INTO chat_messages (id, thread_id, role, content, engine, created_at)
                VALUES (?, 't1', ?, ?, NULL, '2026-12-18T10:00:00+00:00')
                """,
                (f"m{index}", "user" if index % 2 == 0 else "assistant", f"msg-{index}"),
            )
    calls = _install_engine(
        monkeypatch,
        {"ok": True, "engine": "ollama", "text": "ok", "tried": [{"engine": "ollama", "ok": True}]},
    )
    resp = client.post("/api/chat/threads/t1/messages", json={"text": "Nuovo messaggio"})
    assert resp.status_code == 200
    request = calls[0]["request"]
    assert request["opencode_session_id"] == "ses_old"
    history = request["history"]
    assert len(history) == 12
    assert history[0] == {"role": "user", "content": "msg-4"}
    assert history[-1] == {"role": "assistant", "content": "msg-15"}
    assert all("Nuovo messaggio" not in item["content"] for item in history)
    # Falling back to a non-opencode engine clears the stored opencode session.
    row = db.execute("SELECT opencode_session_id FROM chat_threads WHERE id = 't1'").fetchone()
    assert row["opencode_session_id"] is None


def test_send_message_all_engines_fail_503_and_keeps_user_message(client, db, monkeypatch):
    fail = {
        "ok": False,
        "engine": None,
        "error": "ai_unavailable",
        "message": "The tutor is resting; try again.",
        "tried": [
            {"engine": "opencode", "ok": False, "error": "timeout"},
            {"engine": "ollama", "ok": False, "error": "connection_error"},
        ],
    }
    _install_engine(monkeypatch, _opener_ok(engine="opencode", session_id="ses_old"), fail)
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id = created["thread"]["id"]
    resp = client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": "Ci sei?"})
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["error"] == "ai_unavailable"
    assert data["message"] == "The tutor is resting; try again."
    assert data["engine"] is None
    assert data["assistant_message"] is None
    assert data["tried"] == fail["tried"]
    assert data["user_message"]["role"] == "user"
    assert data["user_message"]["text"] == "Ci sei?"

    detail = client.get(f"/api/chat/threads/{thread_id}").get_json()
    assert [m["role"] for m in detail["messages"]] == ["assistant", "user"]
    assert detail["messages"][1]["text"] == "Ci sei?"
    assert detail["messages"][1]["engine"] is None
    assert detail["thread"]["last_engine"] == "opencode"
    rows = db.execute(
        "SELECT role, content FROM chat_messages WHERE thread_id = ? ORDER BY created_at, rowid",
        (thread_id,),
    ).fetchall()
    assert [(r["role"], r["content"]) for r in rows] == [
        ("assistant", "Ciao! Come ti chiami?"),
        ("user", "Ci sei?"),
    ]


def test_send_message_validation_and_unknown_thread(client, db):
    _insert_thread(db, "t1")
    assert client.post("/api/chat/threads/t1/messages", json={"text": "   "}).status_code == 400
    assert client.post("/api/chat/threads/t1/messages", json={"text": 12}).status_code == 400
    assert client.post("/api/chat/threads/t1/messages", json={}).status_code == 400
    resp = client.post("/api/chat/threads/t1/messages", data="nope", content_type="application/json")
    assert resp.status_code == 400
    resp = client.post("/api/chat/threads/unknown/messages", json={"text": "hi"})
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "thread_not_found"
    assert client.get("/api/chat/threads/unknown").status_code == 404
    assert client.delete("/api/chat/threads/unknown").status_code == 404


def test_delete_thread_removes_messages(client, db, monkeypatch):
    calls = _install_engine(
        monkeypatch,
        _opener_ok(session_id="ses_1"),
        {"ok": True, "engine": "opencode", "text": "Certo!", "opencode_session_id": "ses_1"},
    )
    created = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    thread_id = created["thread"]["id"]
    assert client.post(f"/api/chat/threads/{thread_id}/messages", json={"text": "Ciao"}).status_code == 200
    assert len(calls) == 2
    assert db.execute("SELECT COUNT(*) AS n FROM chat_messages WHERE thread_id = ?", (thread_id,)).fetchone()["n"] == 3

    resp = client.delete(f"/api/chat/threads/{thread_id}")
    assert resp.status_code == 200
    assert resp.get_json() == {"thread_id": thread_id, "deleted": True}
    assert client.get(f"/api/chat/threads/{thread_id}").status_code == 404
    assert db.execute("SELECT COUNT(*) AS n FROM chat_messages WHERE thread_id = ?", (thread_id,)).fetchone()["n"] == 0
    assert client.get("/api/chat/threads").get_json()["threads"] == []
    assert client.delete(f"/api/chat/threads/{thread_id}").status_code == 404


def test_engines_endpoint_reports_availability_and_preference(client, monkeypatch):
    def fake_probe():
        return {
            "opencode": {"available": True, "detail": "reachable"},
            "deepseek": {"available": False, "detail": "not configured"},
            "ollama": {"available": True, "detail": "reachable"},
        }

    monkeypatch.setattr(ai_engines, "probe_engines", fake_probe)
    resp = client.get("/api/chat/engines")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data == {
        "engines": [
            {"id": "opencode", "available": True, "detail": "reachable"},
            {"id": "deepseek", "available": False, "detail": "not configured"},
            {"id": "ollama", "available": True, "detail": "reachable"},
        ],
        "order": ["opencode", "ollama"],
        "preferred": "auto",
    }

    client.put("/api/settings", json={"ai_engine": "ollama"})
    data = client.get("/api/chat/engines").get_json()
    assert data["preferred"] == "ollama"
    assert data["order"] == ["ollama", "opencode"]

    def fake_probe_all():
        return {
            engine: {
                "available": True,
                "detail": "configured" if engine == "deepseek" else "reachable",
            }
            for engine in ai_engines.ENGINE_IDS
        }

    monkeypatch.setattr(ai_engines, "probe_engines", fake_probe_all)
    client.put("/api/settings", json={"ai_engine": "deepseek"})
    data = client.get("/api/chat/engines").get_json()
    assert data["preferred"] == "deepseek"
    assert data["order"] == ["deepseek", "opencode", "ollama"]


def test_engines_and_scenarios_never_leak_deepseek_key(client, monkeypatch, caplog):
    secret = "sk-super-secret-test-key-98765"
    monkeypatch.setenv("DEEPSEEK_API_KEY", secret)
    monkeypatch.setattr(ai_engines, "probe_opencode", lambda config=None, timeout=1.0: (True, "reachable"))
    monkeypatch.setattr(ai_engines, "probe_ollama", lambda config=None, timeout=1.0: (False, "unreachable"))
    ai_engines.clear_probe_cache()
    with caplog.at_level("DEBUG"):
        resp = client.get("/api/chat/engines")
    assert resp.status_code == 200
    assert secret not in resp.get_data(as_text=True)
    assert secret not in caplog.text
    data = resp.get_json()
    assert data["engines"][1] == {"id": "deepseek", "available": True, "detail": "configured"}
    assert data["order"] == ["opencode", "deepseek"]
    assert secret not in json.dumps(data)


@pytest.mark.parametrize(
    ("lang", "title"),
    [
        ("it", "Famiglia a Squinzano"),
        ("fi", "Kaupassa"),
        ("ru", "Знакомство"),
        ("uk", "У кав'ярні"),
        ("zh", "打招呼"),
    ],
)
def test_scenarios_endpoint(client, lang, title):
    resp = client.get(f"/api/chat/scenarios?lang={lang}")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["language"] == lang
    assert data["level_hint"]
    titles = [item["title"] for item in data["scenarios"]]
    assert title in titles
    assert all(item["id"] and item["title"] and item["level_hint"] for item in data["scenarios"])


def test_scenarios_endpoint_errors(client):
    assert client.get("/api/chat/scenarios").status_code == 400
    resp = client.get("/api/chat/scenarios?lang=xx")
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "unknown_language"


def test_ai_feedback_endpoint_uses_exercise_context(client, db, monkeypatch):
    row = db.execute("SELECT * FROM exercises WHERE type = 'write_short' LIMIT 1").fetchone()
    if row is None:
        row = db.execute("SELECT * FROM exercises LIMIT 1").fetchone()
    assert row is not None
    calls = _install_engine(
        monkeypatch,
        {
            "ok": True,
            "engine": "ollama",
            "text": "Good try! Remember: Ciao, come stai?",
            "tried": [{"engine": "ollama", "ok": True}],
        },
    )
    resp = client.post(
        f"/api/exercises/{row['id']}/ai-feedback",
        json={"answer": "ciaoo come stai"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data == {
        "feedback": "Good try! Remember: Ciao, come stai?",
        "engine": "ollama",
        "tried": [{"engine": "ollama", "ok": True}],
    }
    assert calls[0]["preferred"] == "auto"
    request = calls[0]["request"]
    assert request["mode"] == "feedback"
    assert request["lang"] == row["language"]
    assert request["user_text"] == "ciaoo come stai"
    exercise = request["exercise"]
    assert exercise["id"] == row["id"]
    assert exercise["prompt"] == row["prompt"]
    assert exercise["answer"] == row["answer"]
    assert exercise["explanation"] == row["explanation"]
    assert exercise["payload"] == json.loads(row["payload"])

    unknown = client.post("/api/exercises/nope/ai-feedback", json={"answer": "x"})
    assert unknown.status_code == 404
    assert unknown.get_json()["error"] == "exercise_not_found"
    assert client.post(f"/api/exercises/{row['id']}/ai-feedback", json={}).status_code == 400
    assert (
        client.post(f"/api/exercises/{row['id']}/ai-feedback", json={"answer": "   "}).status_code
        == 400
    )
    assert (
        client.post(f"/api/exercises/{row['id']}/ai-feedback", json={"answer": 7}).status_code
        == 400
    )


def test_ai_feedback_all_engines_fail_returns_503(client, db, monkeypatch):
    row = db.execute("SELECT id FROM exercises LIMIT 1").fetchone()
    assert row is not None
    _install_engine(
        monkeypatch,
        {
            "ok": False,
            "engine": None,
            "error": "ai_unavailable",
            "message": "Friendly feedback outage message.",
            "tried": [{"engine": "opencode", "ok": False, "error": "timeout"}],
        },
    )
    resp = client.post(
        f"/api/exercises/{row['id']}/ai-feedback",
        json={"answer": "my attempt"},
    )
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["error"] == "ai_unavailable"
    assert data["message"] == "Friendly feedback outage message."
    assert data["feedback"] is None
    assert data["engine"] is None
    assert data["tried"] == [{"engine": "opencode", "ok": False, "error": "timeout"}]


def test_chat_message_and_scenario_length_caps(client, db, monkeypatch):
    called = []
    monkeypatch.setattr(ai_engines, "generate", lambda *args, **kwargs: called.append(1))

    resp = client.post("/api/chat/threads", json={"lang": "it", "scenario": "x" * 201})
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["error"] == "invalid_scenario"
    assert "200" in body["message"]

    _insert_thread(db, "length-thread")
    resp = client.post(
        "/api/chat/threads/length-thread/messages",
        json={"text": "y" * 4001},
    )
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["error"] == "invalid_text"
    assert "4000" in body["message"]
    assert called == []
    assert (
        db.execute(
            "SELECT COUNT(*) AS n FROM chat_messages WHERE thread_id = 'length-thread'"
        ).fetchone()["n"]
        == 0
    )

    _install_engine(
        monkeypatch,
        _opener_ok(),
        {"ok": True, "engine": "ollama", "text": "ok", "tried": [{"engine": "ollama", "ok": True}]},
    )
    ok = client.post("/api/chat/threads", json={"lang": "it", "scenario": "y" * 200})
    assert ok.status_code == 200
    created = ok.get_json()
    assert len(created["thread"]["scenario"]) == 200
    thread_id = created["thread"]["id"]
    accepted = client.post(
        f"/api/chat/threads/{thread_id}/messages",
        json={"text": "z" * 4000},
    )
    assert accepted.status_code == 200
    assert len(accepted.get_json()["user_message"]["text"]) == 4000


def test_settings_ai_engine_validation(client):
    for engine in ("auto", "opencode", "deepseek", "ollama"):
        resp = client.put("/api/settings", json={"ai_engine": engine})
        assert resp.status_code == 200
        assert resp.get_json()["ai_engine"] == engine
    bad = client.put("/api/settings", json={"ai_engine": "gpt"})
    assert bad.status_code == 400
    assert bad.get_json()["error"] == "validation_error"
    assert client.get("/api/settings").get_json()["ai_engine"] == "ollama"
