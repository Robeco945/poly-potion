"""AI engine probes, drivers and the opencode -> DeepSeek -> Ollama fallback chain."""

from __future__ import annotations

import base64
import json
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import ai_config
from . import ai_prompt

ENGINE_IDS = ("opencode", "deepseek", "ollama")
AI_UNAVAILABLE_MESSAGE = (
    "The tutor is taking a short break — no AI engine is available right now. "
    "Please try again in a moment."
)
PROBE_TTL = 10.0
REPO_ROOT = Path(__file__).resolve().parent.parent
OPENCODE_SERVICE_FILE = Path.home() / ".local" / "state" / "opencode" / "service.json"
OPENCODE_AUTH_USER = "opencode"
OPENCODE_POLL_INTERVAL = 0.2
_PROBE_CACHE: dict = {"key": None, "at": 0.0, "value": None}
_ERROR_TYPE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


def clear_probe_cache() -> None:
    _PROBE_CACHE.update({"key": None, "at": 0.0, "value": None})


def _error_code(exc: Exception) -> str:
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "timeout"
    if isinstance(exc, urllib.error.HTTPError):
        return f"http_{exc.code}"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return "timeout"
        return "connection_error"
    if isinstance(exc, ValueError):
        return "invalid_response"
    return "request_error"


def _http_json(url: str, payload: dict | None = None, headers: dict | None = None, timeout: float = 30.0) -> tuple[int, dict]:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(
        url,
        data=data,
        headers=req_headers,
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", 200)
        body = resp.read()
    if not body:
        return int(status), {}
    return int(status), json.loads(body.decode("utf-8"))


def _probe_http(url: str, timeout: float = 1.0) -> bool:
    try:
        status, data = _http_json(url, timeout=timeout)
    except Exception:
        return False
    return 200 <= int(status) < 300 and isinstance(data, dict)


def _read_opencode_service() -> dict:
    try:
        data = json.loads(Path(OPENCODE_SERVICE_FILE).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _opencode_connection(cfg: dict) -> tuple[str, str]:
    url = str(cfg.get("opencode_url") or ai_config.DEFAULT_OPENCODE_URL).rstrip("/")
    password = str(cfg.get("opencode_password") or "").strip()
    if url == ai_config.DEFAULT_OPENCODE_URL and not password:
        service = _read_opencode_service()
        service_url = service.get("url")
        if isinstance(service_url, str) and service_url.strip():
            url = service_url.strip().rstrip("/")
        service_password = service.get("password")
        if isinstance(service_password, str):
            password = service_password
    return url, password


def _opencode_http(
    cfg: dict,
    method: str,
    path: str,
    payload: dict | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict]:
    url, password = _opencode_connection(cfg)
    token = base64.b64encode(f"{OPENCODE_AUTH_USER}:{password}".encode("utf-8")).decode("ascii")
    headers = {
        "Accept": "application/json",
        "Authorization": f"Basic {token}",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif method in ("POST", "PUT", "PATCH"):
        data = b""
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=max(0.05, float(timeout))) as resp:
        status = getattr(resp, "status", 200)
        body = resp.read()
    if not body:
        return int(status), {}
    return int(status), json.loads(body.decode("utf-8"))


def probe_opencode(config: dict | None = None, timeout: float = 1.0) -> tuple[bool, str]:
    cfg = ai_config.get_config() if config is None else config
    try:
        status, data = _opencode_http(cfg, "GET", "/api/info", timeout=timeout)
    except Exception:
        return False, "unreachable"
    ok = 200 <= int(status) < 300 and isinstance(data, dict)
    return ok, "reachable" if ok else "unreachable"


def probe_deepseek(config: dict | None = None) -> tuple[bool, str]:
    cfg = ai_config.get_config() if config is None else config
    ok = ai_config.deepseek_configured(cfg)
    return ok, "configured" if ok else "not configured"


def probe_ollama(config: dict | None = None, timeout: float = 1.0) -> tuple[bool, str]:
    cfg = ai_config.get_config() if config is None else config
    ok = _probe_http(f"{cfg.get('ollama_url', ai_config.DEFAULT_OLLAMA_URL)}/api/version", timeout=timeout)
    return ok, "reachable" if ok else "unreachable"


def probe_engines(config: dict | None = None, refresh: bool = False) -> dict:
    cfg = ai_config.get_config() if config is None else config
    key = (
        cfg.get("opencode_url"),
        cfg.get("ollama_url"),
        bool(ai_config.deepseek_configured(cfg)),
    )
    now = time.monotonic()
    if (
        not refresh
        and _PROBE_CACHE["key"] == key
        and _PROBE_CACHE["value"] is not None
        and (now - _PROBE_CACHE["at"]) < PROBE_TTL
    ):
        return {engine: dict(info) for engine, info in _PROBE_CACHE["value"].items()}

    oc_ok, oc_detail = probe_opencode(cfg)
    ds_ok, ds_detail = probe_deepseek(cfg)
    ol_ok, ol_detail = probe_ollama(cfg)
    value = {
        "opencode": {"available": bool(oc_ok), "detail": oc_detail},
        "deepseek": {"available": bool(ds_ok), "detail": ds_detail},
        "ollama": {"available": bool(ol_ok), "detail": ol_detail},
    }
    _PROBE_CACHE.update({"key": key, "at": now, "value": value})
    return {engine: dict(info) for engine, info in value.items()}


def ordered_engine_ids(preferred: str = "auto", availability: dict | None = None, config: dict | None = None) -> list[str]:
    if availability is None:
        availability = probe_engines(config)
    order = list(ENGINE_IDS)
    if preferred in order:
        order = [preferred] + [engine for engine in order if engine != preferred]
    return [engine for engine in order if availability.get(engine, {}).get("available")]


def _messages_for_request(request: dict) -> list[dict]:
    lang = request.get("lang")
    memory = request.get("memory")
    if request.get("mode") == "translate":
        source = request.get("text")
        if source is None:
            source = request.get("user_text")
        return ai_prompt.build_translate_messages(lang, source or "")
    if request.get("mode") == "feedback":
        return ai_prompt.build_feedback_messages(
            lang,
            request.get("exercise") or {},
            request.get("user_text") or "",
            memory=memory,
        )
    if request.get("mode") == "explain":
        return ai_prompt.build_explain_messages(
            lang,
            history=request.get("history"),
            user_text=request.get("user_text"),
            text=request.get("text"),
            question=request.get("question"),
            source=request.get("source"),
            memory=memory,
        )
    return ai_prompt.build_messages(
        lang,
        request.get("scenario") or ai_prompt.DEFAULT_SCENARIO,
        history=request.get("history"),
        user_text=request.get("user_text"),
        mode=request.get("mode") or "reply",
        memory=memory,
    )


def _extract_openai_text(data: dict) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "\n".join(p.strip() for p in parts if p.strip()).strip()
    return ""


def run_deepseek(request: dict, config: dict | None = None, timeout: float | None = None) -> dict:
    cfg = ai_config.get_config() if config is None else config
    key = (cfg.get("deepseek_api_key") or "").strip()
    if not key:
        return {"ok": False, "error": "not_configured"}
    if timeout is None:
        timeout = cfg.get("timeouts", {}).get("deepseek", ai_config.DEFAULT_TIMEOUTS["deepseek"])
    messages = _messages_for_request(request)
    mode = request.get("mode")
    payload = {
        "model": cfg.get("deepseek_model") or ai_config.DEFAULT_DEEPSEEK_MODEL,
        "messages": messages,
        "stream": False,
        "temperature": 0.7,
        "max_tokens": 300 if mode == "feedback" else 450 if mode == "explain" else 400,
    }
    headers = {"Authorization": f"Bearer {key}"}
    try:
        status, data = _http_json(
            cfg.get("deepseek_url") or ai_config.DEFAULT_DEEPSEEK_URL,
            payload=payload,
            headers=headers,
            timeout=timeout,
        )
    except Exception as exc:
        return {"ok": False, "error": _error_code(exc)}
    if not 200 <= int(status) < 300:
        return {"ok": False, "error": f"http_{status}"}
    text = _extract_openai_text(data if isinstance(data, dict) else {})
    if not text:
        return {"ok": False, "error": "empty_reply"}
    return {"ok": True, "text": text, "session_id": None}


def run_ollama(request: dict, config: dict | None = None, timeout: float | None = None) -> dict:
    cfg = ai_config.get_config() if config is None else config
    if timeout is None:
        timeout = cfg.get("timeouts", {}).get("ollama", ai_config.DEFAULT_TIMEOUTS["ollama"])
    messages = _messages_for_request(request)
    mode = request.get("mode")
    payload = {
        "model": cfg.get("ollama_model") or ai_config.DEFAULT_OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {"num_predict": 250 if mode == "feedback" else 400 if mode == "explain" else 350},
    }
    url = f"{cfg.get('ollama_url') or ai_config.DEFAULT_OLLAMA_URL}/api/chat"
    try:
        status, data = _http_json(url, payload=payload, timeout=timeout)
    except Exception as exc:
        return {"ok": False, "error": _error_code(exc)}
    if not 200 <= int(status) < 300:
        return {"ok": False, "error": f"http_{status}"}
    message = data.get("message") if isinstance(data, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    text = content.strip() if isinstance(content, str) else ""
    if not text:
        return {"ok": False, "error": "empty_reply"}
    return {"ok": True, "text": text, "session_id": None}


def _opencode_prompt(request: dict, session_id: str | None) -> str:
    lang = request.get("lang")
    memory = request.get("memory")
    if request.get("mode") == "translate":
        source = request.get("text")
        if source is None:
            source = request.get("user_text")
        return ai_prompt.build_opencode_translate_prompt(lang, source or "")
    if request.get("mode") == "feedback":
        return ai_prompt.build_opencode_feedback_prompt(
            lang,
            request.get("exercise") or {},
            request.get("user_text") or "",
            memory=memory,
        )
    if request.get("mode") == "explain":
        return ai_prompt.build_opencode_explain_prompt(
            lang,
            history=request.get("history"),
            user_text=request.get("user_text"),
            text=request.get("text"),
            question=request.get("question"),
            source=request.get("source"),
            fresh=session_id is None,
            memory=memory,
        )
    return ai_prompt.build_opencode_prompt(
        lang,
        request.get("scenario") or ai_prompt.DEFAULT_SCENARIO,
        history=request.get("history"),
        user_text=request.get("user_text"),
        mode=request.get("mode") or "reply",
        fresh=session_id is None,
        memory=memory,
    )


def _opencode_model_payload(raw: str | None) -> dict | None:
    value = (raw or "").strip()
    if not value or "/" not in value:
        return None
    provider, rest = value.split("/", 1)
    variant = None
    if "#" in rest:
        rest, variant = rest.split("#", 1)
    if not provider or not rest:
        return None
    payload = {"id": rest, "providerID": provider}
    if variant:
        payload["variant"] = variant
    return payload


def _opencode_session_title(request: dict) -> str:
    mode = request.get("mode")
    lang = str(request.get("lang") or "").strip()
    if mode == "translate":
        return "Poly Potion — translate"
    if mode == "feedback":
        return "Poly Potion — feedback"
    if mode == "explain":
        return f"Poly Potion — quick ask ({lang})" if lang else "Poly Potion — quick ask"
    scenario = str(request.get("scenario") or "").strip()
    if scenario:
        return f"Poly Potion — {scenario} ({lang})" if lang else f"Poly Potion — {scenario}"
    return f"Poly Potion — chat ({lang})" if lang else "Poly Potion — chat"


def _opencode_create_session(cfg: dict, request: dict, timeout: float) -> str:
    payload = {
        "title": _opencode_session_title(request),
        "agent": cfg.get("opencode_agent") or ai_config.DEFAULT_OPENCODE_AGENT,
        "location": {"directory": str(REPO_ROOT)},
    }
    model = _opencode_model_payload(cfg.get("opencode_model"))
    if model:
        payload["model"] = model
    _, data = _opencode_http(cfg, "POST", "/api/session", payload=payload, timeout=timeout)
    info = data.get("data") if isinstance(data, dict) else None
    session_id = info.get("id") if isinstance(info, dict) else None
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("missing session id")
    return session_id


def _opencode_messages(cfg: dict, session_id: str, timeout: float) -> list[dict]:
    _, data = _opencode_http(
        cfg, "GET", f"/api/session/{session_id}/message?order=asc", timeout=timeout
    )
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError("invalid message list")
    return [item for item in items if isinstance(item, dict)]


def _extract_assistant_text(message: dict) -> str:
    texts: list[str] = []
    content = message.get("content")
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                text = part.get("text")
                if isinstance(text, str) and text.strip():
                    texts.append(text.strip())
    elif isinstance(content, str) and content.strip():
        texts.append(content.strip())
    if not texts:
        text = message.get("text")
        if isinstance(text, str) and text.strip():
            texts.append(text.strip())
    return "\n".join(texts).strip()


def _assistant_error_code(message: dict) -> str | None:
    err = message.get("error")
    if not isinstance(err, dict):
        return None
    err_type = err.get("type")
    if isinstance(err_type, str) and _ERROR_TYPE_RE.match(err_type):
        return f"opencode_{err_type}"
    return "opencode_error"


def _opencode_session_not_found(session_id: str) -> dict:
    return {"ok": False, "error": "session_not_found", "session_id": session_id}


def _invoke_opencode_http(
    request: dict,
    cfg: dict,
    session_id: str,
    timeout: float,
    fresh_session: bool,
) -> dict:
    prompt = _opencode_prompt(request, None if fresh_session else session_id)
    deadline = time.monotonic() + max(0.05, float(timeout))

    def remaining() -> float:
        return deadline - time.monotonic()

    if remaining() <= 0:
        return {"ok": False, "error": "timeout", "session_id": session_id}
    try:
        pre_messages = _opencode_messages(cfg, session_id, remaining())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return _opencode_session_not_found(session_id)
        return {"ok": False, "error": f"http_{exc.code}", "session_id": session_id}
    except Exception as exc:
        return {"ok": False, "error": _error_code(exc), "session_id": session_id}
    previous_ids = {m.get("id") for m in pre_messages if m.get("id")}

    if remaining() <= 0:
        return {"ok": False, "error": "timeout", "session_id": session_id}
    try:
        _opencode_http(
            cfg,
            "POST",
            f"/api/session/{session_id}/prompt",
            payload={"text": prompt},
            timeout=remaining(),
        )
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return _opencode_session_not_found(session_id)
        return {"ok": False, "error": f"http_{exc.code}", "session_id": session_id}
    except Exception as exc:
        return {"ok": False, "error": _error_code(exc), "session_id": session_id}

    if remaining() <= 0:
        return {"ok": False, "error": "timeout", "session_id": session_id}
    try:
        _opencode_http(
            cfg,
            "POST",
            f"/api/experimental/session/{session_id}/wait",
            payload={},
            timeout=remaining(),
        )
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return _opencode_session_not_found(session_id)
    except Exception as exc:
        code = _error_code(exc)
        if code == "timeout":
            return {"ok": False, "error": "timeout", "session_id": session_id}
        return {"ok": False, "error": code, "session_id": session_id}

    saw_new_assistant = False
    while True:
        if remaining() <= 0:
            error = "empty_reply" if saw_new_assistant else "timeout"
            return {"ok": False, "error": error, "session_id": session_id}
        try:
            messages = _opencode_messages(cfg, session_id, min(remaining(), 10.0))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return _opencode_session_not_found(session_id)
            return {"ok": False, "error": f"http_{exc.code}", "session_id": session_id}
        except Exception as exc:
            return {"ok": False, "error": _error_code(exc), "session_id": session_id}

        new_assistant = [
            message
            for message in messages
            if message.get("type") == "assistant" and message.get("id") not in previous_ids
        ]
        if new_assistant:
            saw_new_assistant = True
            texts = [_extract_assistant_text(message) for message in new_assistant]
            non_empty = [text for text in texts if text]
            if non_empty:
                return {"ok": True, "text": non_empty[-1], "session_id": session_id}
            for message in reversed(new_assistant):
                error_code = _assistant_error_code(message)
                if error_code:
                    return {"ok": False, "error": error_code, "session_id": session_id}
            if any(message.get("finish") for message in new_assistant):
                return {"ok": False, "error": "empty_reply", "session_id": session_id}
        time.sleep(min(OPENCODE_POLL_INTERVAL, max(0.01, remaining())))


def run_opencode(request: dict, config: dict | None = None, timeout: float | None = None) -> dict:
    cfg = ai_config.get_config() if config is None else config
    if timeout is None:
        timeout = cfg.get("timeouts", {}).get("opencode", ai_config.DEFAULT_TIMEOUTS["opencode"])
    deadline = time.monotonic() + max(0.05, float(timeout))

    def remaining() -> float:
        return max(0.05, deadline - time.monotonic())

    stored_session_id = request.get("opencode_session_id") or None
    session_id = stored_session_id
    fresh_session = session_id is None
    if session_id is None:
        try:
            session_id = _opencode_create_session(cfg, request, timeout=remaining())
        except urllib.error.HTTPError as exc:
            return {"ok": False, "error": f"http_{exc.code}", "session_id": None}
        except Exception as exc:
            return {"ok": False, "error": _error_code(exc), "session_id": None}

    result = _invoke_opencode_http(request, cfg, session_id, remaining(), fresh_session)
    if result.get("error") == "session_not_found" and stored_session_id:
        try:
            fresh_id = _opencode_create_session(cfg, request, timeout=remaining())
        except urllib.error.HTTPError as exc:
            return {"ok": False, "error": f"http_{exc.code}", "session_id": None}
        except Exception as exc:
            return {"ok": False, "error": _error_code(exc), "session_id": None}
        return _invoke_opencode_http(request, cfg, fresh_id, remaining(), True)
    return result


def generate(
    request: dict,
    preferred: str = "auto",
    config: dict | None = None,
    availability: dict | None = None,
) -> dict:
    cfg = ai_config.get_config() if config is None else config
    if availability is None:
        availability = probe_engines(cfg)
    order = ordered_engine_ids(preferred, availability)
    tried: list[dict] = []
    for engine in order:
        try:
            if engine == "opencode":
                result = run_opencode(request, cfg)
            elif engine == "deepseek":
                result = run_deepseek(request, cfg)
            else:
                result = run_ollama(request, cfg)
        except Exception:
            result = {"ok": False, "error": "driver_error"}
        if result.get("ok") and result.get("text"):
            tried.append({"engine": engine, "ok": True})
            payload = {
                "ok": True,
                "engine": engine,
                "text": result["text"],
                "tried": tried,
            }
            if result.get("session_id"):
                payload["opencode_session_id"] = result["session_id"]
            return payload
        tried.append(
            {
                "engine": engine,
                "ok": False,
                "error": result.get("error") or "failed",
            }
        )
    return {
        "ok": False,
        "engine": None,
        "text": None,
        "error": "ai_unavailable",
        "message": AI_UNAVAILABLE_MESSAGE,
        "tried": tried,
    }
