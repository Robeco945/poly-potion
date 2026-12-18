"""AI engine probes, drivers and the opencode -> DeepSeek -> Ollama fallback chain."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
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


def _probe_reachable(url: str, timeout: float = 1.0) -> bool:
    try:
        req = urllib.request.Request(url, headers={"Accept": "*/*"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def probe_opencode(config: dict | None = None, timeout: float = 1.0) -> tuple[bool, str]:
    cfg = ai_config.get_config() if config is None else config
    base = cfg.get("opencode_url", ai_config.DEFAULT_OPENCODE_URL)
    ok = _probe_reachable(f"{base}/", timeout=timeout)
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


def _resolve_opencode_bin(cfg: dict) -> str | None:
    raw = str(cfg.get("opencode_bin") or ai_config.DEFAULT_OPENCODE_BIN)
    expanded = os.path.expanduser(raw)
    if os.path.isabs(expanded):
        return expanded if os.path.exists(expanded) else None
    found = shutil.which(expanded)
    if found:
        return found
    candidate = REPO_ROOT / expanded
    return str(candidate) if candidate.is_file() else None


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


def _parse_opencode_output(stdout: str) -> dict:
    texts: list[str] = []
    session_id = None
    error_code = None
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        event_session = event.get("sessionID")
        if isinstance(event_session, str) and event_session and session_id is None:
            session_id = event_session
        event_type = event.get("type")
        if event_type == "error":
            err = event.get("error")
            if isinstance(err, dict):
                err_type = err.get("type")
                if isinstance(err_type, str) and _ERROR_TYPE_RE.match(err_type):
                    error_code = f"opencode_{err_type}"
            error_code = error_code or "opencode_error"
        elif event_type == "text":
            part = event.get("part")
            if isinstance(part, dict) and part.get("type") == "text":
                text = part.get("text")
                if isinstance(text, str) and text.strip():
                    texts.append(text.strip())
    if error_code and not texts:
        return {"text": "", "session_id": session_id, "error": error_code}
    return {"text": "\n".join(texts).strip(), "session_id": session_id, "error": None}


def _invoke_opencode(
    request: dict,
    cfg: dict,
    bin_path: str,
    session_id: str | None,
    timeout: float,
) -> dict:
    prompt = _opencode_prompt(request, session_id)
    agent = cfg.get("opencode_agent") or ai_config.DEFAULT_OPENCODE_AGENT
    args = [bin_path]
    url = cfg.get("opencode_url") or ai_config.DEFAULT_OPENCODE_URL
    if url != ai_config.DEFAULT_OPENCODE_URL:
        args += ["--server", url]
    args += ["run", "--format", "json", "--agent", agent]
    model = (cfg.get("opencode_model") or "").strip()
    if model:
        args += ["--model", model]
    if session_id:
        args += ["--session", session_id]
    args.append(prompt)
    proc_env = dict(cfg.get("env_file_values") or {})
    proc_env.update(os.environ)
    try:
        proc = subprocess.run(
            args,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
            env=proc_env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "session_id": session_id}
    except FileNotFoundError:
        return {"ok": False, "error": "opencode_missing", "session_id": session_id}
    except OSError:
        return {"ok": False, "error": "opencode_error", "session_id": session_id}
    if proc.returncode != 0:
        return {"ok": False, "error": f"exit_{proc.returncode}", "session_id": session_id}
    parsed = _parse_opencode_output(proc.stdout or "")
    if parsed.get("error"):
        return {
            "ok": False,
            "error": parsed["error"],
            "session_id": parsed.get("session_id") or session_id,
        }
    if not parsed.get("text"):
        return {
            "ok": False,
            "error": "empty_reply",
            "session_id": parsed.get("session_id") or session_id,
        }
    return {
        "ok": True,
        "text": parsed["text"],
        "session_id": parsed.get("session_id") or session_id,
    }


def run_opencode(request: dict, config: dict | None = None, timeout: float | None = None) -> dict:
    cfg = ai_config.get_config() if config is None else config
    bin_path = _resolve_opencode_bin(cfg)
    if not bin_path:
        return {"ok": False, "error": "opencode_missing", "session_id": None}
    if timeout is None:
        timeout = cfg.get("timeouts", {}).get("opencode", ai_config.DEFAULT_TIMEOUTS["opencode"])
    session_id = request.get("opencode_session_id") or None
    result = _invoke_opencode(request, cfg, bin_path, session_id, timeout)
    if not result.get("ok") and session_id and result.get("error") not in ("timeout", "opencode_missing"):
        fresh = _invoke_opencode(request, cfg, bin_path, None, timeout)
        return fresh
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
