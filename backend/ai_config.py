"""AI configuration loaded from an env file and process environment."""

from __future__ import annotations

import os
import re
from pathlib import Path

DEFAULT_ENV_FILE = Path.home() / ".config" / "poly-potion" / "env"
DEFAULT_OPENCODE_URL = "http://127.0.0.1:49374"
DEFAULT_OPENCODE_AGENT = "poly-potion-tutor"
DEFAULT_OPENCODE_MODEL = ""
DEFAULT_OPENCODE_BIN = "opencode"
DEFAULT_DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen3:8b"
DEFAULT_TIMEOUTS = {"opencode": 60.0, "deepseek": 30.0, "ollama": 60.0}
ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def parse_env_file(text: str) -> dict[str, str]:
    """Parse KEY=VALUE lines; ignore blank lines and comments; never log values."""
    values: dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or not ENV_KEY_RE.match(key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def read_env_file(path: str | Path) -> dict[str, str]:
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8")
    except OSError:
        return {}
    return parse_env_file(text)


def resolve_env_file(env_file: str | Path | None = None, environ: dict | None = None) -> Path:
    if env_file is not None:
        return Path(env_file).expanduser()
    env = os.environ if environ is None else environ
    override = env.get("POLY_POTION_ENV_FILE")
    if override:
        return Path(override).expanduser()
    return DEFAULT_ENV_FILE


def load_env_layers(
    env_file: str | Path | None = None, environ: dict | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    """Return (env-file values, merged values with process env overriding the file)."""
    env = dict(os.environ) if environ is None else dict(environ)
    path = resolve_env_file(env_file, env)
    file_values = read_env_file(path)
    values = dict(file_values)
    values.update(env)
    return file_values, values


def load_env(env_file: str | Path | None = None, environ: dict | None = None) -> dict[str, str]:
    """Return env-file values overridden by process environment variables."""
    return load_env_layers(env_file=env_file, environ=environ)[1]


def _get_value(env: dict[str, str], key: str, default: str) -> str:
    value = env.get(key)
    if value is None or value == "":
        return default
    return value


def get_config(env_file: str | Path | None = None, environ: dict | None = None) -> dict:
    file_values, env = load_env_layers(env_file=env_file, environ=environ)
    opencode_url = _get_value(env, "OPENCODE_URL", DEFAULT_OPENCODE_URL).strip().rstrip("/")
    ollama_url = _get_value(env, "OLLAMA_URL", DEFAULT_OLLAMA_URL).strip().rstrip("/")
    deepseek_model = _get_value(env, "DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL).strip()
    ollama_model = _get_value(env, "OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL).strip()
    return {
        "opencode_url": opencode_url or DEFAULT_OPENCODE_URL,
        "opencode_model": _get_value(env, "OPENCODE_MODEL", DEFAULT_OPENCODE_MODEL).strip(),
        "opencode_bin": _get_value(env, "OPENCODE_BIN", DEFAULT_OPENCODE_BIN).strip() or DEFAULT_OPENCODE_BIN,
        "opencode_agent": DEFAULT_OPENCODE_AGENT,
        "deepseek_api_key": _get_value(env, "DEEPSEEK_API_KEY", "").strip(),
        "deepseek_url": DEFAULT_DEEPSEEK_URL,
        "deepseek_model": deepseek_model or DEFAULT_DEEPSEEK_MODEL,
        "ollama_url": ollama_url or DEFAULT_OLLAMA_URL,
        "ollama_model": ollama_model or DEFAULT_OLLAMA_MODEL,
        "timeouts": dict(DEFAULT_TIMEOUTS),
        "env_file_values": dict(file_values),
    }


def deepseek_configured(config: dict | None = None) -> bool:
    cfg = get_config() if config is None else config
    return bool((cfg.get("deepseek_api_key") or "").strip())
