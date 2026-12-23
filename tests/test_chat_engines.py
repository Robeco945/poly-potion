from __future__ import annotations

import base64
import json
import subprocess
import urllib.error
from pathlib import Path

import pytest

from backend import ai_config
from backend import ai_engines
from backend import db as dbmod
from backend import schema
from opencode_testlib import FakeOpenCode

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


def _reply_request(**overrides):
    request = {
        "mode": "reply",
        "lang": "it",
        "scenario": "Al bar",
        "history": [],
        "user_text": "Ciao, come stai?",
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


def test_parse_env_file_comments_quotes_equals_and_export():
    text = """
# a comment
   # indented comment
OPENCODE_URL="http://127.0.0.1:9999"
DEEPSEEK_API_KEY=sk-test=value
export OLLAMA_MODEL='qwen3:14b'
EMPTY=
not a line
BAD-KEY=1
"""
    parsed = ai_config.parse_env_file(text)
    assert parsed == {
        "OPENCODE_URL": "http://127.0.0.1:9999",
        "DEEPSEEK_API_KEY": "sk-test=value",
        "OLLAMA_MODEL": "qwen3:14b",
        "EMPTY": "",
    }


def test_get_config_reads_env_file_and_env_overrides(tmp_path):
    env_file = tmp_path / "env"
    env_file.write_text(
        "OPENCODE_URL=http://127.0.0.1:49374/\n"
        "DEEPSEEK_API_KEY=file-key\n"
        "DEEPSEEK_MODEL=file-model\n"
        "OLLAMA_MODEL=qwen3:14b\n",
        encoding="utf-8",
    )
    cfg = ai_config.get_config(env_file=env_file, environ={"OLLAMA_MODEL": "qwen3:8b", "DEEPSEEK_API_KEY": "env-key"})
    assert cfg["opencode_url"] == "http://127.0.0.1:49374"
    assert cfg["deepseek_api_key"] == "env-key"
    assert cfg["deepseek_model"] == "file-model"
    assert cfg["ollama_model"] == "qwen3:8b"

    cfg_file = ai_config.get_config(env_file=env_file, environ={})
    assert cfg_file["deepseek_api_key"] == "file-key"
    assert cfg_file["ollama_model"] == "qwen3:14b"

    cfg_override = ai_config.get_config(
        environ={"POLY_POTION_ENV_FILE": str(env_file), "DEEPSEEK_MODEL": "override-model"}
    )
    assert cfg_override["deepseek_model"] == "override-model"
    assert cfg_override["deepseek_api_key"] == "file-key"


def test_get_config_defaults_without_env_file(tmp_path):
    cfg = ai_config.get_config(env_file=tmp_path / "missing.env", environ={})
    assert cfg["opencode_url"] == "http://127.0.0.1:49374"
    assert cfg["opencode_model"] == ""
    assert cfg["opencode_agent"] == "poly-potion-tutor"
    assert cfg["deepseek_api_key"] == ""
    assert cfg["deepseek_model"] == "deepseek-chat"
    assert cfg["ollama_url"] == "http://127.0.0.1:11434"
    assert cfg["ollama_model"] == "qwen3:8b"
    assert ai_config.deepseek_configured(cfg) is False


def test_opencode_probe_uses_authenticated_info_endpoint(monkeypatch):
    seen = []

    def fake_http(cfg, method, path, payload=None, timeout=10.0):
        seen.append((method, path, timeout))
        return 200, {"version": "test"}

    monkeypatch.setattr(ai_engines, "_opencode_http", fake_http)
    ok, detail = ai_engines.probe_opencode(_cfg(), timeout=1.0)
    assert (ok, detail) == (True, "reachable")
    assert seen == [("GET", "/api/info", 1.0)]


def test_probe_engines_caches_and_refresh_reprobes(monkeypatch):
    calls = {"oc": 0, "ol": 0}

    def fake_oc(config=None, timeout=1.0):
        calls["oc"] += 1
        return True, "reachable"

    def fake_ol(config=None, timeout=1.0):
        calls["ol"] += 1
        return True, "reachable"

    monkeypatch.setattr(ai_engines, "probe_opencode", fake_oc)
    monkeypatch.setattr(ai_engines, "probe_ollama", fake_ol)
    cfg = _cfg(deepseek_api_key="sk-secret-probe-key")
    first = ai_engines.probe_engines(cfg)
    assert first == {
        "opencode": {"available": True, "detail": "reachable"},
        "deepseek": {"available": True, "detail": "configured"},
        "ollama": {"available": True, "detail": "reachable"},
    }
    assert "sk-secret-probe-key" not in json.dumps(first)
    second = ai_engines.probe_engines(cfg)
    assert second == first
    assert calls == {"oc": 1, "ol": 1}
    third = ai_engines.probe_engines(cfg, refresh=True)
    assert third == first
    assert calls == {"oc": 2, "ol": 2}


def test_ordered_engine_ids_prefers_and_skips_unavailable():
    avail = {
        "opencode": {"available": True},
        "deepseek": {"available": False},
        "ollama": {"available": True},
    }
    assert ai_engines.ordered_engine_ids("auto", avail) == ["opencode", "ollama"]
    assert ai_engines.ordered_engine_ids("ollama", avail) == ["ollama", "opencode"]
    assert ai_engines.ordered_engine_ids("deepseek", avail) == ["opencode", "ollama"]

    all_avail = {engine: {"available": True} for engine in ai_engines.ENGINE_IDS}
    assert ai_engines.ordered_engine_ids("deepseek", all_avail) == ["deepseek", "opencode", "ollama"]


def test_deepseek_without_key_makes_no_network_call(monkeypatch):
    called = []
    monkeypatch.setattr(ai_engines, "_http_json", lambda *a, **k: called.append(1))
    result = ai_engines.run_deepseek(_reply_request(), _cfg(deepseek_api_key=""))
    assert result == {"ok": False, "error": "not_configured"}
    assert called == []


def test_deepseek_success_trims_history_and_never_leaks_key(monkeypatch, caplog):
    captured = {}

    def fake_http(url, payload=None, headers=None, timeout=30.0):
        captured.update(url=url, payload=payload, headers=headers, timeout=timeout)
        return 200, {"choices": [{"message": {"content": "  Ciao! Come stai?  "}}]}

    monkeypatch.setattr(ai_engines, "_http_json", fake_http)
    key = "sk-secret-deepseek-test"
    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"msg-{index}"}
        for index in range(20)
    ]
    result = ai_engines.run_deepseek(
        _reply_request(history=history, user_text="Nuovo messaggio"),
        _cfg(deepseek_api_key=key),
        timeout=30,
    )
    assert result == {"ok": True, "text": "Ciao! Come stai?", "session_id": None}
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["headers"]["Authorization"] == f"Bearer {key}"
    assert captured["payload"]["model"] == "deepseek-chat"
    assert captured["payload"]["stream"] is False
    assert captured["timeout"] == 30
    messages = captured["payload"]["messages"]
    assert messages[0]["role"] == "system"
    assert "Al bar" in messages[0]["content"]
    assert len(messages) == 1 + 12 + 1
    assert messages[1]["content"] == "msg-8"
    assert messages[-1] == {"role": "user", "content": "Nuovo messaggio"}
    assert key not in json.dumps(result)
    assert key not in caplog.text


def test_deepseek_failure_modes(monkeypatch):
    def raising(exc):
        def fake(*args, **kwargs):
            raise exc
        return fake

    monkeypatch.setattr(ai_engines, "_http_json", raising(TimeoutError()))
    res = ai_engines.run_deepseek(_reply_request(), _cfg(deepseek_api_key="sk-x"))
    assert res == {"ok": False, "error": "timeout"}

    monkeypatch.setattr(
        ai_engines, "_http_json", raising(urllib.error.HTTPError("https://api.deepseek.com", 401, "no", {}, None))
    )
    res = ai_engines.run_deepseek(_reply_request(), _cfg(deepseek_api_key="sk-x"))
    assert res == {"ok": False, "error": "http_401"}

    monkeypatch.setattr(ai_engines, "_http_json", lambda *a, **k: (200, {"choices": [{"message": {"content": "  "}}]}))
    res = ai_engines.run_deepseek(_reply_request(), _cfg(deepseek_api_key="sk-x"))
    assert res == {"ok": False, "error": "empty_reply"}


def test_ollama_success_builds_payload_with_think_false(monkeypatch):
    captured = {}

    def fake_http(url, payload=None, headers=None, timeout=30.0):
        captured.update(url=url, payload=payload, timeout=timeout)
        return 200, {"message": {"role": "assistant", "content": " Ciao! Vuoi un caffè? "}}

    monkeypatch.setattr(ai_engines, "_http_json", fake_http)
    result = ai_engines.run_ollama(_reply_request(), _cfg(), timeout=60)
    assert result == {"ok": True, "text": "Ciao! Vuoi un caffè?", "session_id": None}
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["timeout"] == 60
    payload = captured["payload"]
    assert payload["model"] == "qwen3:8b"
    assert payload["stream"] is False
    assert payload["think"] is False
    assert payload["options"]["num_predict"] <= 350
    assert payload["messages"][-1] == {"role": "user", "content": "Ciao, come stai?"}


def test_ollama_failure_modes(monkeypatch):
    def raising(exc):
        def fake(*args, **kwargs):
            raise exc
        return fake

    monkeypatch.setattr(ai_engines, "_http_json", raising(ConnectionError("refused")))
    res = ai_engines.run_ollama(_reply_request(), _cfg())
    assert res == {"ok": False, "error": "request_error"}

    monkeypatch.setattr(ai_engines, "_http_json", lambda *a, **k: (200, {"message": {"content": ""}}))
    res = ai_engines.run_ollama(_reply_request(), _cfg())
    assert res == {"ok": False, "error": "empty_reply"}


def test_generate_fallback_order_opencode_deepseek_ollama(monkeypatch):
    availability = {engine: {"available": True} for engine in ai_engines.ENGINE_IDS}
    calls = []

    def fail_opencode(request, cfg):
        calls.append("opencode")
        return {"ok": False, "error": "timeout"}

    def fail_deepseek(request, cfg):
        calls.append("deepseek")
        return {"ok": False, "error": "http_500"}

    def ok_ollama(request, cfg):
        calls.append("ollama")
        return {"ok": True, "text": "Ciao! Vuoi un caffè?", "session_id": None}

    monkeypatch.setattr(ai_engines, "run_opencode", fail_opencode)
    monkeypatch.setattr(ai_engines, "run_deepseek", fail_deepseek)
    monkeypatch.setattr(ai_engines, "run_ollama", ok_ollama)
    result = ai_engines.generate(_reply_request(), preferred="auto", config=_cfg(), availability=availability)
    assert calls == ["opencode", "deepseek", "ollama"]
    assert result["ok"] is True
    assert result["engine"] == "ollama"
    assert result["text"] == "Ciao! Vuoi un caffè?"
    assert result["tried"] == [
        {"engine": "opencode", "ok": False, "error": "timeout"},
        {"engine": "deepseek", "ok": False, "error": "http_500"},
        {"engine": "ollama", "ok": True},
    ]


def test_generate_skips_deepseek_when_not_configured(monkeypatch):
    availability = {
        "opencode": {"available": True},
        "deepseek": {"available": False, "detail": "not configured"},
        "ollama": {"available": True},
    }
    deepseek_calls = []
    monkeypatch.setattr(
        ai_engines, "run_opencode", lambda request, cfg: {"ok": False, "error": "timeout"}
    )
    monkeypatch.setattr(
        ai_engines,
        "run_deepseek",
        lambda request, cfg: deepseek_calls.append("deepseek") or {"ok": True, "text": "bad"},
    )
    monkeypatch.setattr(
        ai_engines, "run_ollama", lambda request, cfg: {"ok": True, "text": "Ciao!", "session_id": None}
    )
    result = ai_engines.generate(_reply_request(), preferred="auto", config=_cfg(), availability=availability)
    assert deepseek_calls == []
    assert result["engine"] == "ollama"
    assert [entry["engine"] for entry in result["tried"]] == ["opencode", "ollama"]


def test_generate_all_fail_returns_ai_unavailable(monkeypatch):
    availability = {engine: {"available": True} for engine in ai_engines.ENGINE_IDS}
    monkeypatch.setattr(ai_engines, "run_opencode", lambda request, cfg: {"ok": False, "error": "timeout"})
    monkeypatch.setattr(ai_engines, "run_deepseek", lambda request, cfg: {"ok": False, "error": "connection_error"})
    monkeypatch.setattr(ai_engines, "run_ollama", lambda request, cfg: {"ok": False, "error": "connection_error"})
    result = ai_engines.generate(_reply_request(), preferred="auto", config=_cfg(), availability=availability)
    assert result["ok"] is False
    assert result["engine"] is None
    assert result["error"] == "ai_unavailable"
    assert result["message"] == ai_engines.AI_UNAVAILABLE_MESSAGE
    assert "none of the AI engines" in result["message"] or "no AI engine" in result["message"]
    assert [entry["engine"] for entry in result["tried"]] == ["opencode", "deepseek", "ollama"]


def test_opencode_driver_success_reuses_stored_session_and_prompt_context():
    with FakeOpenCode(password="pw") as fake:
        fake.add_session("ses_old")
        fake.reply_fn = lambda text, session_id, session: "  Ciao! Come stai?  "
        cfg = _cfg(opencode_url=fake.url, opencode_password="pw")
        result = ai_engines.run_opencode(
            _reply_request(opencode_session_id="ses_old"),
            cfg,
            timeout=5,
        )
        assert result == {"ok": True, "text": "Ciao! Come stai?", "session_id": "ses_old"}
        assert len(fake.created) == 0
        assert len(fake.prompts) == 1
        assert fake.prompts[0]["session_id"] == "ses_old"
        prompt = fake.prompts[0]["text"]
        assert "target_language: Italian (it)" in prompt
        assert "scenario: Al bar" in prompt
        assert "Ciao, come stai?" in prompt
        assert "Learner's message:" in prompt


def test_opencode_driver_failure_retries_fresh_session_with_history():
    with FakeOpenCode(password="pw") as fake:
        fake.reply_fn = lambda text, session_id, session: "Risposta nuova"
        cfg = _cfg(opencode_url=fake.url, opencode_password="pw")
        history = [
            {"role": "user", "content": "Ciao"},
            {"role": "assistant", "content": "Buongiorno!"},
        ]
        result = ai_engines.run_opencode(
            _reply_request(opencode_session_id="ses_old", history=history),
            cfg,
            timeout=5,
        )
        assert result == {"ok": True, "text": "Risposta nuova", "session_id": "ses_1"}
        assert len(fake.created) == 1
        assert len(fake.prompts) == 1
        assert fake.prompts[0]["session_id"] == "ses_1"
        prompt = fake.prompts[0]["text"]
        assert "Recent conversation so far" in prompt
        assert "Buongiorno!" in prompt


def test_opencode_driver_http_errors_and_timeout():
    with FakeOpenCode(password="pw") as fake:
        fake.add_session("ses_old")
        fake.fail_prompt_status = 500
        cfg = _cfg(opencode_url=fake.url, opencode_password="pw")
        res = ai_engines.run_opencode(
            _reply_request(opencode_session_id="ses_old"), cfg, timeout=5
        )
        assert res == {"ok": False, "error": "http_500", "session_id": "ses_old"}

    with FakeOpenCode(password="pw") as fake:
        fake.add_session("ses_old")
        fake.wait_delay = 0.5
        cfg = _cfg(opencode_url=fake.url, opencode_password="pw")
        res = ai_engines.run_opencode(
            _reply_request(opencode_session_id="ses_old"), cfg, timeout=0.2
        )
        assert res == {"ok": False, "error": "timeout", "session_id": "ses_old"}
        assert len(fake.prompts) == 1


def test_opencode_driver_empty_reply_and_assistant_error():
    with FakeOpenCode(password="pw") as fake:
        fake.add_session("ses_1")
        fake.empty_reply = True
        cfg = _cfg(opencode_url=fake.url, opencode_password="pw")
        res = ai_engines.run_opencode(
            _reply_request(opencode_session_id="ses_1"), cfg, timeout=5
        )
        assert res == {"ok": False, "error": "empty_reply", "session_id": "ses_1"}

    with FakeOpenCode(password="pw") as fake:
        fake.add_session("ses_1")
        fake.error_reply = {"type": "unknown", "message": "password required"}
        cfg = _cfg(opencode_url=fake.url, opencode_password="pw")
        res = ai_engines.run_opencode(
            _reply_request(opencode_session_id="ses_1"), cfg, timeout=5
        )
        assert res == {"ok": False, "error": "opencode_unknown", "session_id": "ses_1"}


def test_opencode_driver_unreachable_service_does_not_spawn(monkeypatch):
    called = []

    def fail(*args, **kwargs):
        called.append(1)
        raise AssertionError("subprocess must not run")

    monkeypatch.setattr(subprocess, "run", fail)
    with FakeOpenCode(password="pw") as fake:
        url = fake.url
    res = ai_engines.run_opencode(
        _reply_request(),
        _cfg(opencode_url=url, opencode_password="pw"),
        timeout=2,
    )
    assert res == {"ok": False, "error": "connection_error", "session_id": None}
    assert called == []


def test_opencode_driver_uses_env_file_password_and_process_env_precedence(tmp_path):
    with FakeOpenCode(password="file-password") as fake:
        env_file = tmp_path / "env"
        env_file.write_text(
            f"OPENCODE_URL={fake.url}\nOPENCODE_PASSWORD=file-password\n",
            encoding="utf-8",
        )
        cfg = ai_config.get_config(env_file=env_file, environ={})
        request = {"mode": "open", "lang": "it", "scenario": "Al bar", "history": []}
        assert ai_engines.run_opencode(request, cfg, timeout=5)["ok"] is True
        expected_file = "Basic " + base64.b64encode(b"opencode:file-password").decode("ascii")
        assert fake.auth_headers[0] == expected_file

        cfg_proc = ai_config.get_config(
            env_file=env_file,
            environ={"OPENCODE_PASSWORD": "process-password"},
        )
        assert cfg_proc["opencode_password"] == "process-password"
        res = ai_engines.run_opencode(request, cfg_proc, timeout=5)
        assert res == {"ok": False, "error": "http_401", "session_id": None}
        expected_proc = "Basic " + base64.b64encode(b"opencode:process-password").decode("ascii")
        assert fake.auth_headers[-1] == expected_proc


def test_tutor_agent_file_is_project_primary_deny_all():
    agent_file = ROOT / ".opencode" / "agents" / "poly-potion-tutor.md"
    assert agent_file.is_file()
    text = agent_file.read_text(encoding="utf-8")
    assert "description:" in text
    assert "mode: primary" in text
    assert 'action: "*"' in text
    assert "effect: deny" in text
    assert "Poly Potion language tutor" in text
    assert "[FEEDBACK]" in text
    assert "Respond in English" in text


def test_init_db_adds_missing_chat_column_idempotently(tmp_path):
    db_path = tmp_path / "legacy.sqlite3"
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(chat_threads)").fetchall()]
        assert "opencode_session_id" in cols
        with conn:
            conn.execute("ALTER TABLE chat_threads DROP COLUMN opencode_session_id")
        cols = [row[1] for row in conn.execute("PRAGMA table_info(chat_threads)").fetchall()]
        assert "opencode_session_id" not in cols
    finally:
        conn.close()

    schema.init_db(db_path)
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(chat_threads)").fetchall()]
        assert "opencode_session_id" in cols
        versions = [row["version"] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == [1]
    finally:
        conn.close()
