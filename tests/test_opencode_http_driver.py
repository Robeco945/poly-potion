from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path

import pytest

from backend import ai_config
from backend import ai_engines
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
        "opencode_password": "",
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


def _fake_cfg(fake: FakeOpenCode, **overrides):
    return _cfg(
        opencode_url=fake.url,
        opencode_password=fake.password or "",
        **overrides,
    )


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


def _auth_header(password: str) -> str:
    token = base64.b64encode(f"opencode:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def _forbid_subprocess(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("subprocess must not be used by the opencode driver")

    monkeypatch.setattr(subprocess, "run", fail)
    monkeypatch.setattr(subprocess, "Popen", fail)


def _use_fake_opencode(monkeypatch, fake: FakeOpenCode):
    monkeypatch.setenv("POLY_POTION_ENV_FILE", "/nonexistent/poly-potion-test-env")
    monkeypatch.setenv("OPENCODE_URL", fake.url)
    monkeypatch.setenv("OPENCODE_PASSWORD", fake.password or "")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(
        ai_engines,
        "probe_engines",
        lambda config=None, refresh=False: {
            "opencode": {"available": True, "detail": "reachable"},
            "deepseek": {"available": False, "detail": "not configured"},
            "ollama": {"available": False, "detail": "unreachable"},
        },
    )


def test_driver_creates_session_with_auth_agent_model_location_and_no_subprocess(
    monkeypatch, caplog
):
    _forbid_subprocess(monkeypatch)
    password = "secret-driver-test-pw"
    with FakeOpenCode(password=password) as fake:
        fake.reply_fn = lambda text, session_id, session: "  Ciao! Come stai?  "
        cfg = _fake_cfg(
            fake,
            opencode_model="opencode-go/deepseek-v4.1-flash#high",
            opencode_agent="poly-potion-tutor",
        )
        result = ai_engines.run_opencode(_reply_request(), cfg, timeout=5)

    assert result == {"ok": True, "text": "Ciao! Come stai?", "session_id": "ses_1"}
    assert len(fake.created) == 1
    created = fake.created[0]
    assert created["title"] == "Poly Potion — Al bar (it)"
    assert created["agent"] == "poly-potion-tutor"
    assert created["model"] == {
        "id": "deepseek-v4.1-flash",
        "providerID": "opencode-go",
        "variant": "high",
    }
    assert created["location"] == {"directory": str(ai_engines.REPO_ROOT)}
    assert fake.auth_headers
    assert all(header == _auth_header(password) for header in fake.auth_headers)
    assert len(fake.prompts) == 1
    prompt = fake.prompts[0]["text"]
    assert fake.prompts[0]["session_id"] == "ses_1"
    assert "target_language: Italian (it)" in prompt
    assert "scenario: Al bar" in prompt
    assert "Learner's message:" in prompt
    assert "Ciao, come stai?" in prompt
    assert password not in json.dumps(result)
    assert password not in caplog.text


def test_driver_omits_model_by_default_and_parses_model_override():
    assert ai_engines._opencode_model_payload("") is None
    assert ai_engines._opencode_model_payload("no-slash") is None
    assert ai_engines._opencode_model_payload("opencode-go/deepseek-v4.1-flash") == {
        "id": "deepseek-v4.1-flash",
        "providerID": "opencode-go",
    }
    assert ai_engines._opencode_model_payload("opencode-go/deepseek-v4.1-flash#max") == {
        "id": "deepseek-v4.1-flash",
        "providerID": "opencode-go",
        "variant": "max",
    }
    with FakeOpenCode(password="pw") as fake:
        cfg = _fake_cfg(fake)
        result = ai_engines.run_opencode(_reply_request(), cfg, timeout=5)
    assert result["ok"] is True
    assert "model" not in fake.created[0]["payload"]


def test_driver_discovers_service_file_and_respects_env_override(tmp_path, monkeypatch):
    service_file = tmp_path / "service.json"
    with FakeOpenCode(password="service-pw") as service_fake:
        service_file.write_text(
            json.dumps(
                {
                    "url": service_fake.url,
                    "password": "service-pw",
                    "pid": 1,
                    "version": "test",
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(ai_engines, "OPENCODE_SERVICE_FILE", service_file)
        cfg = ai_config.get_config(env_file=tmp_path / "missing.env", environ={})
        assert cfg["opencode_url"] == ai_config.DEFAULT_OPENCODE_URL
        assert cfg["opencode_password"] == ""
        assert ai_engines.probe_opencode(cfg, timeout=1.0) == (True, "reachable")
        result = ai_engines.run_opencode(_reply_request(), cfg, timeout=5)
        assert result["ok"] is True
        assert result["session_id"] == "ses_1"
        assert service_fake.auth_headers
        assert all(header == _auth_header("service-pw") for header in service_fake.auth_headers)
        assert len(service_fake.created) == 1

    with FakeOpenCode(password="env-pw") as env_fake:
        env_file = tmp_path / "env"
        env_file.write_text(
            f"OPENCODE_URL={env_fake.url}\nOPENCODE_PASSWORD=env-pw\n",
            encoding="utf-8",
        )
        cfg_env = ai_config.get_config(env_file=env_file, environ={})
        assert cfg_env["opencode_url"] == env_fake.url
        assert cfg_env["opencode_password"] == "env-pw"
        result = ai_engines.run_opencode(_reply_request(), cfg_env, timeout=5)
        assert result["ok"] is True
        assert result["session_id"] == "ses_1"
        assert env_fake.auth_headers
        assert all(header == _auth_header("env-pw") for header in env_fake.auth_headers)
        assert len(env_fake.created) == 1
        assert len(service_fake.created) == 1


def test_driver_freshness_guard_never_returns_previous_turn_reply():
    with FakeOpenCode(password="pw") as fake:
        fake.stale_once = True
        fake.reply_fn = (
            lambda text, session_id, session: "reply-one" if "ping-one" in text else "reply-two"
        )
        cfg = _fake_cfg(fake)
        first = ai_engines.run_opencode(
            _reply_request(user_text="ping-one"), cfg, timeout=5
        )
        assert first == {"ok": True, "text": "reply-one", "session_id": "ses_1"}
        second = ai_engines.run_opencode(
            _reply_request(user_text="ping-two", opencode_session_id="ses_1"),
            cfg,
            timeout=5,
        )
        assert second == {"ok": True, "text": "reply-two", "session_id": "ses_1"}
        assert second["text"] != first["text"]
        assert len(fake.created) == 1
        assert [prompt["session_id"] for prompt in fake.prompts] == ["ses_1", "ses_1"]
        assert len(fake.sessions["ses_1"]["messages"]) == 4


def test_driver_recovers_deleted_session_and_uses_fresh_prompt_history():
    with FakeOpenCode(password="pw") as fake:
        fake.reply_fn = (
            lambda text, session_id, session: "prima" if "first turn" in text else "seconda"
        )
        cfg = _fake_cfg(fake)
        first = ai_engines.run_opencode(
            _reply_request(user_text="first turn"), cfg, timeout=5
        )
        assert first == {"ok": True, "text": "prima", "session_id": "ses_1"}
        fake.delete_session("ses_1")
        history = [
            {"role": "user", "content": "Ciao"},
            {"role": "assistant", "content": "Buongiorno!"},
        ]
        second = ai_engines.run_opencode(
            _reply_request(
                user_text="second turn",
                history=history,
                opencode_session_id="ses_1",
            ),
            cfg,
            timeout=5,
        )
        assert second == {"ok": True, "text": "seconda", "session_id": "ses_2"}
        assert len(fake.created) == 2
        retry_prompt = fake.prompts[1]["text"]
        assert fake.prompts[1]["session_id"] == "ses_2"
        assert "Recent conversation so far" in retry_prompt
        assert "Buongiorno!" in retry_prompt


def test_chat_thread_reuses_session_and_recovers_deleted_session(client, db, monkeypatch):
    _forbid_subprocess(monkeypatch)
    with FakeOpenCode(password="pw") as fake:
        fake.reply_fn = lambda text, session_id, session: f"reply-{session_id}"
        _use_fake_opencode(monkeypatch, fake)

        created = client.post(
            "/api/chat/threads", json={"lang": "it", "scenario": "Al bar"}
        )
        assert created.status_code == 200
        payload = created.get_json()
        thread_id = payload["thread"]["id"]
        assert payload["engine"] == "opencode"
        assert payload["assistant_message"]["text"] == "reply-ses_1"
        assert len(fake.created) == 1
        assert fake.created[0]["title"] == "Poly Potion — Al bar (it)"
        row = db.execute(
            "SELECT opencode_session_id FROM chat_threads WHERE id = ?", (thread_id,)
        ).fetchone()
        assert row["opencode_session_id"] == "ses_1"

        second = client.post(
            f"/api/chat/threads/{thread_id}/messages", json={"text": "Come stai?"}
        )
        assert second.status_code == 200
        assert second.get_json()["assistant_message"]["text"] == "reply-ses_1"
        assert len(fake.created) == 1
        assert [prompt["session_id"] for prompt in fake.prompts] == ["ses_1", "ses_1"]

        fake.delete_session("ses_1")
        third = client.post(
            f"/api/chat/threads/{thread_id}/messages", json={"text": "E tu?"}
        )
        assert third.status_code == 200
        data = third.get_json()
        assert data["engine"] == "opencode"
        assert data["assistant_message"]["text"] == "reply-ses_2"
        assert len(fake.created) == 2
        row = db.execute(
            "SELECT opencode_session_id FROM chat_threads WHERE id = ?", (thread_id,)
        ).fetchone()
        assert row["opencode_session_id"] == "ses_2"
        assert fake.prompts[-1]["session_id"] == "ses_2"
        assert "Recent conversation so far" in fake.prompts[-1]["text"]


def test_quick_ask_reuses_one_session_per_language(client, db, monkeypatch):
    _forbid_subprocess(monkeypatch)
    with FakeOpenCode(password="pw") as fake:
        fake.reply_fn = lambda text, session_id, session: f"answer from {session_id}"
        _use_fake_opencode(monkeypatch, fake)

        first_it = client.post(
            "/api/chat/quick-ask",
            json={"lang": "it", "text": "Caffè", "question": "Why?"},
        )
        second_it = client.post(
            "/api/chat/quick-ask",
            json={"lang": "it", "text": "Grazie", "question": "Why?"},
        )
        first_fi = client.post(
            "/api/chat/quick-ask",
            json={"lang": "fi", "text": "Kiitos", "question": "Why?"},
        )
        for resp in (first_it, second_it, first_fi):
            assert resp.status_code == 200
            assert resp.get_json()["engine"] == "opencode"
        assert first_it.get_json()["assistant_message"]["text"] == "answer from ses_1"
        assert second_it.get_json()["assistant_message"]["text"] == "answer from ses_1"
        assert first_fi.get_json()["assistant_message"]["text"] == "answer from ses_2"
        assert len(fake.created) == 2
        assert [item["title"] for item in fake.created] == [
            "Poly Potion — quick ask (it)",
            "Poly Potion — quick ask (fi)",
        ]
        assert [prompt["session_id"] for prompt in fake.prompts] == [
            "ses_1",
            "ses_1",
            "ses_2",
        ]
        rows = db.execute(
            "SELECT scope, session_id FROM tutor_utility_sessions ORDER BY scope"
        ).fetchall()
        assert {row["scope"]: row["session_id"] for row in rows} == {
            "quick_ask:fi": "ses_2",
            "quick_ask:it": "ses_1",
        }

        fake.delete_session("ses_1")
        after_delete = client.post(
            "/api/chat/quick-ask",
            json={"lang": "it", "text": "Buongiorno", "question": "Why?"},
        )
        assert after_delete.status_code == 200
        assert after_delete.get_json()["assistant_message"]["text"] == "answer from ses_3"
        assert len(fake.created) == 3
        row = db.execute(
            "SELECT session_id FROM tutor_utility_sessions WHERE scope = 'quick_ask:it'"
        ).fetchone()
        assert row["session_id"] == "ses_3"
        assert fake.prompts[-1]["session_id"] == "ses_3"


def test_translate_and_feedback_reuse_shared_sessions(client, db, monkeypatch):
    with FakeOpenCode(password="pw") as fake:
        fake.reply_fn = lambda text, session_id, session: "English answer"
        _use_fake_opencode(monkeypatch, fake)

        with db:
            db.execute(
                """
                INSERT INTO chat_threads
                    (id, language, scenario, title, engine_pref, last_engine,
                     created_at, updated_at, opencode_session_id)
                VALUES ('t1', 'it', 'Al bar', 'Al bar', 'auto', NULL,
                        '2026-12-18T10:00:00+00:00', '2026-12-18T10:00:00+00:00', NULL)
                """
            )
            db.execute(
                """
                INSERT INTO chat_messages
                    (id, thread_id, role, content, engine, created_at)
                VALUES
                    ('m1', 't1', 'user', 'Come stai?', NULL, '2026-12-18T10:00:00+00:00'),
                    ('m2', 't1', 'assistant', 'Bene, grazie!', 'opencode',
                     '2026-12-18T10:00:05+00:00')
                """
            )
            db.execute(
                """
                INSERT INTO exercises
                    (id, language, lesson_id, item_id, type, prompt, payload, answer,
                     alternatives, explanation, sort_order)
                VALUES ('ex1', 'it', NULL, NULL, 'write_short', 'Say hi', '{}', 'Ciao',
                        '[]', '', 1)
                """
            )

        for message_id in ("m1", "m2"):
            resp = client.post(f"/api/chat/messages/{message_id}/translate")
            assert resp.status_code == 200
            assert resp.get_json()["engine"] == "opencode"
            assert resp.get_json()["translation"] == "English answer"

        for answer in ("ciao", "bongiorno"):
            resp = client.post(
                "/api/exercises/ex1/ai-feedback", json={"answer": answer}
            )
            assert resp.status_code == 200
            assert resp.get_json()["engine"] == "opencode"
            assert resp.get_json()["feedback"] == "English answer"

        assert len(fake.created) == 2
        assert [item["title"] for item in fake.created] == [
            "Poly Potion — translate",
            "Poly Potion — feedback",
        ]
        assert [prompt["session_id"] for prompt in fake.prompts] == [
            "ses_1",
            "ses_1",
            "ses_2",
            "ses_2",
        ]
        rows = db.execute(
            "SELECT scope, session_id FROM tutor_utility_sessions ORDER BY scope"
        ).fetchall()
        assert {row["scope"]: row["session_id"] for row in rows} == {
            "feedback": "ses_2",
            "translate": "ses_1",
        }


def test_probe_failure_and_fallback_to_ollama(monkeypatch):
    with FakeOpenCode(password="right-pw") as fake:
        fake.fail_info = True
        assert ai_engines.probe_opencode(_fake_cfg(fake), timeout=1.0) == (
            False,
            "unreachable",
        )
    with FakeOpenCode(password="right-pw") as fake:
        wrong = _cfg(opencode_url=fake.url, opencode_password="wrong-pw")
        assert ai_engines.probe_opencode(wrong, timeout=1.0) == (False, "unreachable")

    availability = {
        "opencode": {"available": False, "detail": "unreachable"},
        "deepseek": {"available": False, "detail": "not configured"},
        "ollama": {"available": True, "detail": "reachable"},
    }
    calls = []
    monkeypatch.setattr(
        ai_engines,
        "run_opencode",
        lambda request, cfg: calls.append("opencode")
        or {"ok": False, "error": "connection_error"},
    )
    monkeypatch.setattr(
        ai_engines,
        "run_deepseek",
        lambda request, cfg: calls.append("deepseek") or {"ok": False, "error": "not_configured"},
    )
    monkeypatch.setattr(
        ai_engines,
        "run_ollama",
        lambda request, cfg: calls.append("ollama")
        or {"ok": True, "text": "Ciao!", "session_id": None},
    )
    result = ai_engines.generate(
        _reply_request(),
        preferred="auto",
        config=_cfg(),
        availability=availability,
    )
    assert result["ok"] is True
    assert result["engine"] == "ollama"
    assert calls == ["ollama"]
    assert result["tried"] == [{"engine": "ollama", "ok": True}]
