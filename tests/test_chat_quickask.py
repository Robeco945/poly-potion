from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend import ai_config
from backend import ai_engines
from backend import ai_prompt
from opencode_testlib import FakeOpenCode

ROOT = Path(__file__).resolve().parent.parent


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


def _ok(engine="opencode", text="Per favore means please.", session_id="ses_q"):
    result = {
        "ok": True,
        "engine": engine,
        "text": text,
        "tried": [{"engine": engine, "ok": True}],
    }
    if session_id is not None:
        result["opencode_session_id"] = session_id
    return result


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


def _explain_request(**overrides):
    request = {
        "mode": "explain",
        "lang": "it",
        "scenario": "Quick ask",
        "history": [],
        "user_text": 'About: "Un caffè, per favore."\nQuestion: Why?',
        "text": "Un caffè, per favore.",
        "question": "Why 'per favore' here?",
        "source": "Lesson: Un primo caffè",
        "opencode_session_id": None,
    }
    request.update(overrides)
    return request


def _text_event(text: str, session_id: str = "ses_test") -> str:
    return json.dumps(
        {
            "type": "text",
            "timestamp": 1,
            "sessionID": session_id,
            "part": {"type": "text", "text": text},
        }
    )


def test_quick_ask_text_and_question_happy_path_persists_and_lists(client, db, monkeypatch):
    calls = _install_engine(monkeypatch, _ok())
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
    data = resp.get_json()
    assert set(data.keys()) == {"thread", "user_message", "assistant_message", "engine", "tried"}
    assert data["engine"] == "opencode"
    assert data["tried"] == [{"engine": "opencode", "ok": True}]

    thread = data["thread"]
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
    assert thread["lang"] == "it"
    assert thread["scenario"] == "Quick ask"
    assert thread["title"] == "Un caffè, per favore."
    assert thread["created_at"] == "2026-12-18T10:00:00+00:00"
    assert thread["last_message_at"] == "2026-12-18T10:00:00+00:00"
    assert thread["last_engine"] == "opencode"

    user_message = data["user_message"]
    assert user_message["role"] == "user"
    assert user_message["engine"] is None
    assert user_message["text"] == (
        'About: "Un caffè, per favore."\n'
        "Source: Lesson: Un primo caffè\n"
        "Question: Why 'per favore' here?"
    )
    assistant = data["assistant_message"]
    assert assistant["role"] == "assistant"
    assert assistant["text"] == "Per favore means please."
    assert assistant["engine"] == "opencode"

    assert len(calls) == 1
    assert calls[0]["preferred"] == "auto"
    request = calls[0]["request"]
    assert request["mode"] == "explain"
    assert request["lang"] == "it"
    assert request["scenario"] == "Quick ask"
    assert request["text"] == "Un caffè, per favore."
    assert request["question"] == "Why 'per favore' here?"
    assert request["source"] == "Lesson: Un primo caffè"
    assert request["history"] == []
    assert request["opencode_session_id"] is None

    row = db.execute(
        "SELECT opencode_session_id, last_engine, scenario, title FROM chat_threads WHERE id = ?",
        (thread["id"],),
    ).fetchone()
    assert row["opencode_session_id"] == "ses_q"
    assert row["last_engine"] == "opencode"
    assert row["scenario"] == "Quick ask"
    assert row["title"] == "Un caffè, per favore."

    listed = client.get("/api/chat/threads").get_json()
    assert [t["id"] for t in listed["threads"]] == [thread["id"]]
    assert listed["threads"][0]["scenario"] == "Quick ask"

    detail = client.get(f"/api/chat/threads/{thread['id']}").get_json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][0]["text"] == user_message["text"]
    assert detail["messages"][1]["text"] == "Per favore means please."
    assert detail["messages"][1]["engine"] == "opencode"

    deleted = client.delete(f"/api/chat/threads/{thread['id']}")
    assert deleted.status_code == 200
    assert deleted.get_json() == {"thread_id": thread["id"], "deleted": True}
    assert client.get(f"/api/chat/threads/{thread['id']}").status_code == 404
    assert client.get("/api/chat/threads").get_json()["threads"] == []


def test_quick_ask_text_only_uses_default_question(client, monkeypatch):
    calls = _install_engine(monkeypatch, _ok(engine="ollama", session_id=None))
    resp = client.post("/api/chat/quick-ask", json={"lang": "fi", "text": "  Kaupassa  "})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["thread"]["title"] == "Kaupassa"
    assert data["user_message"]["text"] == (
        'About: "Kaupassa"\nQuestion: Explain what this means and the grammar behind it.'
    )
    request = calls[0]["request"]
    assert request["mode"] == "explain"
    assert request["text"] == "Kaupassa"
    assert request["question"] == ""
    assert request["source"] == ""


def test_quick_ask_question_only_derives_title_and_respects_preference(client, monkeypatch):
    client.put("/api/settings", json={"ai_engine": "ollama"})
    calls = _install_engine(monkeypatch, _ok(engine="ollama", session_id=None))
    resp = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "question": "  Why is it 'un caffè'?  "},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["thread"]["title"] == "Why is it 'un caffè'?"
    assert data["thread"]["lang"] == "it"
    assert data["user_message"]["text"] == "Question: Why is it 'un caffè'?"
    assert calls[0]["preferred"] == "ollama"
    request = calls[0]["request"]
    assert request["mode"] == "explain"
    assert request["text"] == ""
    assert request["question"] == "Why is it 'un caffè'?"
    assert request["source"] == ""


def test_quick_ask_title_truncation_and_whitespace_collapse(client, monkeypatch):
    _install_engine(monkeypatch, _ok(), _ok())
    long_text = "parola " * 71
    assert len(long_text.strip()) <= 500
    resp = client.post("/api/chat/quick-ask", json={"lang": "it", "text": long_text})
    assert resp.status_code == 200
    title = resp.get_json()["thread"]["title"]
    assert len(title) == 60
    assert title.endswith("...")
    assert title == " ".join(long_text.split())[:57].rstrip() + "..."

    resp = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "text": "  Ciao \n  come   stai  "},
    )
    assert resp.status_code == 200
    assert resp.get_json()["thread"]["title"] == "Ciao come stai"


def test_quick_ask_empty_inputs_rejected(client, db, monkeypatch):
    calls = _install_engine(monkeypatch)
    for body in (
        {"lang": "it"},
        {"lang": "it", "text": "", "question": ""},
        {"lang": "it", "text": "   ", "question": " \n "},
        {"lang": "it", "source": "Lesson: Un primo caffè"},
        {"lang": "it", "text": None, "question": None, "source": "Lesson"},
    ):
        resp = client.post("/api/chat/quick-ask", json=body)
        assert resp.status_code == 400
        payload = resp.get_json()
        assert payload["error"] == "empty_question"
        assert payload["message"]
        assert "tutor" in payload["message"].lower()

    bad_body = client.post("/api/chat/quick-ask", data="oops", content_type="application/json")
    assert bad_body.status_code == 400
    assert bad_body.get_json()["error"] == "invalid_body"

    assert calls == []
    assert db.execute("SELECT COUNT(*) AS n FROM chat_threads").fetchone()["n"] == 0


def test_quick_ask_validation_rejections(client, db, monkeypatch):
    calls = _install_engine(monkeypatch)
    cases = [
        ({"text": "x"}, "invalid_lang"),
        ({"lang": 5, "text": "x"}, "invalid_lang"),
        ({"lang": "   ", "text": "x"}, "invalid_lang"),
        ({"lang": "xx", "text": "x"}, "unknown_language"),
        ({"lang": "it", "text": 123}, "invalid_text"),
        ({"lang": "it", "text": "x" * 501}, "invalid_text"),
        ({"lang": "it", "question": 123}, "invalid_question"),
        ({"lang": "it", "question": "q" * 1001}, "invalid_question"),
        ({"lang": "it", "source": 123}, "invalid_source"),
        ({"lang": "it", "text": "x", "source": "s" * 121}, "invalid_source"),
    ]
    for body, error in cases:
        resp = client.post("/api/chat/quick-ask", json=body)
        assert resp.status_code == 400, body
        payload = resp.get_json()
        assert payload["error"] == error
        assert payload["message"]
    assert "500" in client.post("/api/chat/quick-ask", json={"lang": "it", "text": "x" * 501}).get_json()["message"]
    assert "1000" in client.post("/api/chat/quick-ask", json={"lang": "it", "question": "q" * 1001}).get_json()["message"]
    assert "120" in client.post("/api/chat/quick-ask", json={"lang": "it", "source": "s" * 121}).get_json()["message"]

    client.put("/api/settings", json={"active_languages": ["it"]})
    inactive = client.post("/api/chat/quick-ask", json={"lang": "fi", "text": "Kaupassa"})
    assert inactive.status_code == 400
    assert inactive.get_json()["error"] == "language_not_active"

    assert calls == []
    assert db.execute("SELECT COUNT(*) AS n FROM chat_threads").fetchone()["n"] == 0


def test_quick_ask_validation_boundaries_accept_trimmed_max_lengths(client, monkeypatch):
    calls = _install_engine(monkeypatch, _ok(), _ok(), _ok(), _ok())
    text_500 = "a" * 500
    question_1000 = "q" * 1000
    source_120 = "s" * 120

    resp = client.post(
        "/api/chat/quick-ask",
        json={
            "lang": "it",
            "text": f"  {text_500}  ",
            "question": f" {question_1000} ",
            "source": f" {source_120} ",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert len(data["thread"]["title"]) == 60
    assert data["thread"]["title"].endswith("...")
    request = calls[0]["request"]
    assert request["text"] == text_500
    assert request["question"] == question_1000
    assert request["source"] == source_120

    # Each boundary value is also valid on its own.
    assert client.post("/api/chat/quick-ask", json={"lang": "it", "text": text_500}).status_code == 200
    assert client.post("/api/chat/quick-ask", json={"lang": "it", "question": question_1000}).status_code == 200
    assert (
        client.post(
            "/api/chat/quick-ask",
            json={"lang": "it", "question": "Why?", "source": source_120},
        ).status_code
        == 200
    )
    assert len(calls) == 4
    assert calls[1]["request"]["text"] == text_500
    assert calls[2]["request"]["question"] == question_1000
    assert calls[3]["request"]["source"] == source_120


def test_quick_ask_engine_fallback_order_and_tried(client, db, monkeypatch):
    availability = {
        "opencode": {"available": True, "detail": "reachable"},
        "deepseek": {"available": True, "detail": "configured"},
        "ollama": {"available": True, "detail": "reachable"},
    }
    monkeypatch.setattr(ai_engines, "probe_engines", lambda config=None, refresh=False: availability)
    seen_requests = []

    def fail_opencode(request, cfg):
        seen_requests.append(request)
        return {"ok": False, "error": "timeout"}

    def fail_deepseek(request, cfg):
        seen_requests.append(request)
        return {"ok": False, "error": "http_500"}

    def ok_ollama(request, cfg):
        seen_requests.append(request)
        return {"ok": True, "text": "Per favore is a polite please.", "session_id": None}

    monkeypatch.setattr(ai_engines, "run_opencode", fail_opencode)
    monkeypatch.setattr(ai_engines, "run_deepseek", fail_deepseek)
    monkeypatch.setattr(ai_engines, "run_ollama", ok_ollama)
    monkeypatch.setenv("POLY_POTION_ENV_FILE", "/nonexistent/poly-potion-test-env")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    resp = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "text": "Un caffè, per favore.", "question": "Why?"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["engine"] == "ollama"
    assert data["tried"] == [
        {"engine": "opencode", "ok": False, "error": "timeout"},
        {"engine": "deepseek", "ok": False, "error": "http_500"},
        {"engine": "ollama", "ok": True},
    ]
    assert data["assistant_message"]["engine"] == "ollama"
    assert data["assistant_message"]["text"] == "Per favore is a polite please."
    assert data["thread"]["last_engine"] == "ollama"
    assert [r["mode"] for r in seen_requests] == ["explain", "explain", "explain"]
    assert all(r["text"] == "Un caffè, per favore." and r["question"] == "Why?" for r in seen_requests)
    row = db.execute(
        "SELECT opencode_session_id, last_engine FROM chat_threads WHERE id = ?",
        (data["thread"]["id"],),
    ).fetchone()
    assert row["opencode_session_id"] is None
    assert row["last_engine"] == "ollama"


def test_quick_ask_all_engines_fail_503_persists_thread_and_user_message(client, db, monkeypatch):
    fail = {
        "ok": False,
        "engine": None,
        "error": "ai_unavailable",
        "message": "The tutor is taking a short break — no AI engine is available right now.",
        "tried": [
            {"engine": "opencode", "ok": False, "error": "timeout"},
            {"engine": "ollama", "ok": False, "error": "connection_error"},
        ],
    }
    _install_engine(monkeypatch, fail)
    resp = client.post(
        "/api/chat/quick-ask",
        json={
            "lang": "it",
            "text": "Un caffè, per favore.",
            "question": "Why 'per favore' here?",
            "source": "Lesson: Un primo caffè",
        },
    )
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["error"] == "ai_unavailable"
    assert data["message"] == fail["message"]
    assert data["engine"] is None
    assert data["assistant_message"] is None
    assert data["tried"] == fail["tried"]
    thread = data["thread"]
    assert thread["scenario"] == "Quick ask"
    assert thread["title"] == "Un caffè, per favore."
    assert thread["last_engine"] is None
    assert thread["last_message_at"] == thread["created_at"]
    assert data["user_message"]["role"] == "user"
    assert data["user_message"]["engine"] is None
    assert data["user_message"]["text"] == (
        'About: "Un caffè, per favore."\n'
        "Source: Lesson: Un primo caffè\n"
        "Question: Why 'per favore' here?"
    )

    detail = client.get(f"/api/chat/threads/{thread['id']}").get_json()
    assert detail["thread"]["id"] == thread["id"]
    assert [m["role"] for m in detail["messages"]] == ["user"]
    assert detail["messages"][0]["text"] == data["user_message"]["text"]
    assert detail["thread"]["last_engine"] is None

    listed = client.get("/api/chat/threads").get_json()
    assert [t["id"] for t in listed["threads"]] == [thread["id"]]

    rows = db.execute(
        "SELECT role, content, engine FROM chat_messages WHERE thread_id = ?",
        (thread["id"],),
    ).fetchall()
    assert [(r["role"], r["content"], r["engine"]) for r in rows] == [
        ("user", data["user_message"]["text"], None)
    ]
    assert db.execute("SELECT COUNT(*) AS n FROM chat_threads").fetchone()["n"] == 1


def test_quick_ask_followup_uses_explain_mode_while_normal_thread_keeps_reply(client, db, monkeypatch):
    calls = _install_engine(
        monkeypatch,
        _ok(engine="opencode", text="Per favore means please.", session_id="ses_q"),
        _ok(engine="opencode", text="Ciao! Come ti chiami?", session_id="ses_n"),
        {
            "ok": True,
            "engine": "opencode",
            "text": "Bene, grazie!",
            "opencode_session_id": "ses_n",
            "tried": [{"engine": "opencode", "ok": True}],
        },
        {
            "ok": True,
            "engine": "opencode",
            "text": "Because 'per favore' is a polite please.",
            "opencode_session_id": "ses_q",
            "tried": [{"engine": "opencode", "ok": True}],
        },
    )

    quick = client.post(
        "/api/chat/quick-ask",
        json={"lang": "it", "text": "Un caffè, per favore.", "question": "Why 'per favore'?"},
    ).get_json()
    quick_id = quick["thread"]["id"]

    normal = client.post("/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}).get_json()
    normal_id = normal["thread"]["id"]

    normal_resp = client.post(f"/api/chat/threads/{normal_id}/messages", json={"text": "Come stai?"})
    assert normal_resp.status_code == 200

    follow_resp = client.post(
        f"/api/chat/threads/{quick_id}/messages",
        json={"text": "Can you give an example?"},
    )
    assert follow_resp.status_code == 200
    follow = follow_resp.get_json()
    assert follow["assistant_message"]["text"] == "Because 'per favore' is a polite please."
    assert follow["engine"] == "opencode"

    assert calls[0]["request"]["mode"] == "explain"
    assert calls[1]["request"]["mode"] == "open"
    assert calls[2]["request"]["mode"] == "reply"
    assert calls[2]["request"]["scenario"] == "Al bar"
    assert calls[2]["request"]["user_text"] == "Come stai?"

    follow_request = calls[3]["request"]
    assert follow_request["mode"] == "explain"
    assert follow_request["scenario"] == "Quick ask"
    assert follow_request["lang"] == "it"
    assert follow_request["user_text"] == "Can you give an example?"
    assert follow_request["opencode_session_id"] == "ses_q"
    assert follow_request["text"] is None
    assert follow_request["question"] is None
    assert follow_request["source"] is None
    history = follow_request["history"]
    assert history[0]["role"] == "user"
    assert history[0]["content"] == (
        'About: "Un caffè, per favore."\nQuestion: Why \'per favore\'?'
    )
    assert history[1] == {"role": "assistant", "content": "Per favore means please."}

    detail = client.get(f"/api/chat/threads/{quick_id}").get_json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][2]["text"] == "Can you give an example?"


def test_opencode_explain_prompt_content_and_defaults():
    prompt = ai_prompt.build_opencode_explain_prompt(
        "it",
        text="Un caffè, per favore.",
        question="Why 'per favore' here?",
        source="Lesson: Un primo caffè",
    )
    assert prompt.startswith("[EXPLAIN]\n\n")
    assert "[Poly Potion tutor context]" in prompt
    assert "target_language: Italian (it)" in prompt
    assert "learner_level: A1 → conversational B1" in prompt
    assert "scenario: Quick ask" in prompt
    assert "mode: explain" in prompt
    assert 'Selected text: "Un caffè, per favore."' in prompt
    assert "Source: Lesson: Un primo caffè" in prompt
    assert "Question: Why 'per favore' here?" in prompt
    assert "English (the app's UI language)" in prompt
    assert "friendly tutor" in prompt
    assert "3-8 sentences" in prompt
    assert "180 words" in prompt
    assert "2-3 short Italian examples" in prompt
    assert "Do not switch the whole reply" in prompt
    assert "No romanization is needed for this language." in prompt

    defaults = ai_prompt.build_opencode_explain_prompt("fi", text="", question="", source="")
    assert defaults.startswith("[EXPLAIN]\n\n")
    assert "Selected text: (no text selected)" in defaults
    assert f"Question: {ai_prompt.DEFAULT_QUICK_ASK_QUESTION}" in defaults
    assert "Source:" not in defaults
    assert "learner_level: A2–B1 everyday" in defaults

    no_romanization_zh = ai_prompt.build_opencode_explain_prompt("zh", text="你好", question="")
    assert "romanization_required: yes" in no_romanization_zh
    assert "learner_level: A0 speaking-focused" in no_romanization_zh
    assert "Pinyin:" in no_romanization_zh
    assert "tone marks" in no_romanization_zh
    assert "simplified hanzi" in no_romanization_zh

    for lang in ("ru", "uk"):
        prompt_cyr = ai_prompt.build_opencode_explain_prompt(lang, text="Сколько стоит?", question="")
        assert prompt_cyr.startswith("[EXPLAIN]\n\n")
        assert "romanization_required: yes" in prompt_cyr
        assert "learner_level: A0 speaking-focused" in prompt_cyr
        assert "Romanization:" in prompt_cyr
        assert "Cyrillic" in prompt_cyr
        assert "2-3 short" in prompt_cyr


def test_opencode_explain_followup_prompt_with_history_and_fresh():
    history = [
        {
            "role": "user",
            "content": 'About: "Un caffè, per favore."\nQuestion: Why?',
        },
        {"role": "assistant", "content": "Per favore means please."},
    ]
    fresh = ai_prompt.build_opencode_explain_prompt(
        "it", history=history, user_text="And 'un'?", fresh=True
    )
    assert fresh.startswith("[EXPLAIN]\n\n")
    assert "Recent conversation so far" in fresh
    assert 'About: "Un caffè, per favore."' in fresh
    assert "assistant: Per favore means please." in fresh
    assert "Learner's follow-up question:\nAnd 'un'?" in fresh
    assert "Answer the learner's follow-up in English (the app's UI language)" in fresh
    assert "Selected text:" not in fresh

    continued = ai_prompt.build_opencode_explain_prompt(
        "it", history=history, user_text="And 'un'?", fresh=False
    )
    assert continued.startswith("[EXPLAIN]\n\n")
    assert "Recent conversation so far" not in continued
    assert "Learner's follow-up question:\nAnd 'un'?" in continued
    assert "Answer the learner's follow-up in English (the app's UI language)" in continued

    normal = ai_prompt.build_opencode_prompt("it", "Al bar", [], "Ciao", mode="reply", fresh=True)
    assert not normal.startswith("[EXPLAIN]")
    assert "mode: reply" in normal
    assert "Reply now as the Poly Potion tutor" in normal
    assert "Reply ONLY in Italian" in ai_prompt.build_system_prompt("it", "Al bar")


def test_explain_messages_for_deepseek_ollama_and_history_trim():
    messages = ai_prompt.build_explain_messages(
        "it",
        text="Un caffè, per favore.",
        question="Why 'per favore' here?",
        source="Lesson: Un primo caffè",
    )
    assert [m["role"] for m in messages] == ["system", "user"]
    system = messages[0]["content"]
    assert "English (the app's UI language)" in system
    assert "friendly tutor" in system
    assert "Italian (it)" in system
    assert "A1 → conversational B1" in system
    assert "2-3 short Italian examples" in system
    assert "180 words" in system
    assert "No romanization is needed for this language." in system
    user = messages[1]["content"]
    assert 'Selected text: "Un caffè, per favore."' in user
    assert "Source: Lesson: Un primo caffè" in user
    assert "Question: Why 'per favore' here?" in user

    defaults = ai_prompt.build_explain_messages("fi", text="", question="")
    assert "Selected text: (no text selected)" in defaults[1]["content"]
    assert ai_prompt.DEFAULT_QUICK_ASK_QUESTION in defaults[1]["content"]
    assert "Source:" not in defaults[1]["content"]

    ru = ai_prompt.build_explain_messages("ru", text="Сколько стоит?", question="")
    assert '"Romanization:"' in ru[0]["content"]
    assert "Cyrillic" in ru[0]["content"]
    uk = ai_prompt.build_explain_messages("uk", text="Скільки коштує?", question="")
    assert '"Romanization:"' in uk[0]["content"]
    zh = ai_prompt.build_explain_messages("zh", text="多少钱？", question="")
    assert '"Pinyin:"' in zh[0]["content"]
    assert "tone marks" in zh[0]["content"]
    assert "simplified hanzi" in zh[0]["content"]

    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"m-{index}"}
        for index in range(20)
    ]
    follow = ai_prompt.build_explain_messages("it", history=history, user_text="And 'un'?")
    assert len(follow) == 1 + 12 + 1
    assert follow[1] == {"role": "user", "content": "m-8"}
    assert follow[-1] == {"role": "user", "content": "And 'un'?"}
    assert "Selected text:" not in follow[-1]["content"]
    assert "English (the app's UI language)" in follow[0]["content"]
    assert "friendly tutor" in follow[0]["content"]


def test_explain_mode_routes_through_opencode_deepseek_and_ollama_drivers(monkeypatch):
    request = _explain_request()
    raw_cfg = _cfg(deepseek_api_key="sk-deepseek-test-key", opencode_bin="/bin/sh")

    # opencode: initial explain prompt -> [EXPLAIN] tag + structured context.
    with FakeOpenCode(password="pw") as fake:
        fake.reply_fn = lambda text, session_id, session: "Because it is polite."
        opencode_cfg = _cfg(
            opencode_url=fake.url,
            opencode_password="pw",
            deepseek_api_key="sk-deepseek-test-key",
        )
        oc = ai_engines.run_opencode(request, opencode_cfg, timeout=5)
        assert oc == {"ok": True, "text": "Because it is polite.", "session_id": "ses_1"}
        assert len(fake.created) == 1
        prompt = fake.prompts[0]["text"]
        assert prompt.startswith("[EXPLAIN]\n\n")
        assert 'Selected text: "Un caffè, per favore."' in prompt
        assert "Source: Lesson: Un primo caffè" in prompt
        assert "Question: Why 'per favore' here?" in prompt
        assert "English (the app's UI language)" in prompt
        assert request["opencode_session_id"] is None

        # opencode follow-up without a stored session: [EXPLAIN] + history transcript.
        follow_request = _explain_request(
            history=[
                {"role": "user", "content": 'About: "Un caffè, per favore."\nQuestion: Why?'},
                {"role": "assistant", "content": "Per favore means please."},
            ],
            user_text="And 'un'?",
            text=None,
            question=None,
            source=None,
        )
        oc_follow = ai_engines.run_opencode(follow_request, opencode_cfg, timeout=5)
        assert oc_follow["ok"] is True
        follow_prompt = fake.prompts[1]["text"]
        assert follow_prompt.startswith("[EXPLAIN]\n\n")
        assert "Recent conversation so far" in follow_prompt
        assert "Learner's follow-up question:\nAnd 'un'?" in follow_prompt
        assert "English (the app's UI language)" in follow_prompt

    raw_cfg = _cfg(deepseek_api_key="sk-deepseek-test-key")

    # DeepSeek: explain system + user prompt, max_tokens bumped for explanations.
    captured = {}

    def fake_deepseek_http(url, payload=None, headers=None, timeout=30.0):
        captured["deepseek"] = {"url": url, "payload": payload, "headers": headers, "timeout": timeout}
        return 200, {"choices": [{"message": {"content": " DeepSeek explanation. "}}]}

    monkeypatch.setattr(ai_engines, "_http_json", fake_deepseek_http)
    ds = ai_engines.run_deepseek(request, raw_cfg, timeout=30)
    assert ds == {"ok": True, "text": "DeepSeek explanation.", "session_id": None}
    ds_payload = captured["deepseek"]["payload"]
    assert ds_payload["max_tokens"] == 450
    assert captured["deepseek"]["headers"]["Authorization"] == "Bearer sk-deepseek-test-key"
    assert ds_payload["messages"][0]["role"] == "system"
    assert "English (the app's UI language)" in ds_payload["messages"][0]["content"]
    assert "friendly tutor" in ds_payload["messages"][0]["content"]
    assert "Un caffè, per favore." in ds_payload["messages"][-1]["content"]
    assert "Why 'per favore' here?" in ds_payload["messages"][-1]["content"]
    assert "sk-deepseek-test-key" not in json.dumps(ds)

    # Ollama: same explain messages, num_predict bumped for explanations.
    captured_ollama = {}

    def fake_ollama_http(url, payload=None, headers=None, timeout=30.0):
        captured_ollama.update(url=url, payload=payload, timeout=timeout)
        return 200, {"message": {"role": "assistant", "content": " Ollama explanation. "}}

    monkeypatch.setattr(ai_engines, "_http_json", fake_ollama_http)
    ol = ai_engines.run_ollama(request, _cfg(), timeout=60)
    assert ol == {"ok": True, "text": "Ollama explanation.", "session_id": None}
    ol_payload = captured_ollama["payload"]
    assert ol_payload["options"]["num_predict"] == 400
    assert "English (the app's UI language)" in ol_payload["messages"][0]["content"]
    assert "Un caffè, per favore." in ol_payload["messages"][-1]["content"]
    assert "Why 'per favore' here?" in ol_payload["messages"][-1]["content"]


def test_quick_ask_never_leaks_deepseek_key(client, db, monkeypatch, caplog):
    secret = "sk-quickask-super-secret-key-12345"
    monkeypatch.setenv("DEEPSEEK_API_KEY", secret)
    monkeypatch.setenv("POLY_POTION_ENV_FILE", "/nonexistent/poly-potion-test-env")
    monkeypatch.setattr(
        ai_engines,
        "probe_engines",
        lambda config=None, refresh=False: {
            "opencode": {"available": False, "detail": "unreachable"},
            "deepseek": {"available": True, "detail": "configured"},
            "ollama": {"available": False, "detail": "unreachable"},
        },
    )

    def raising(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(ai_engines, "_http_json", raising)
    with caplog.at_level("DEBUG"):
        resp = client.post(
            "/api/chat/quick-ask",
            json={
                "lang": "it",
                "text": "Un caffè, per favore.",
                "question": "Why 'per favore'?",
                "source": "Lesson: Un primo caffè",
            },
        )
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["error"] == "ai_unavailable"
    assert data["tried"] == [{"engine": "deepseek", "ok": False, "error": "timeout"}]
    assert secret not in resp.get_data(as_text=True)
    assert secret not in caplog.text
    assert secret not in json.dumps(data)
    assert data["thread"]["scenario"] == "Quick ask"
    assert db.execute("SELECT COUNT(*) AS n FROM chat_threads").fetchone()["n"] == 1
    assert (
        db.execute("SELECT COUNT(*) AS n FROM chat_messages").fetchone()["n"] == 1
    )


def test_tutor_agent_has_explain_mode_exception_and_denies_tools():
    agent_file = ROOT / ".opencode" / "agents" / "poly-potion-tutor.md"
    text = agent_file.read_text(encoding="utf-8")
    assert "mode: primary" in text
    assert 'action: "*"' in text
    assert "effect: deny" in text
    assert "[FEEDBACK]" in text
    assert "[EXPLAIN]" in text
    assert "Respond in English" in text
    assert "English (the app's UI language)" in text
    assert "3-8 sentences" in text
    assert "romanization" in text.lower()
    assert "pinyin" in text.lower()
    assert "[EXPLAIN]` modes above" in text
