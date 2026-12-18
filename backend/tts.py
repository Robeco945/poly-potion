"""Server-side neural TTS via Piper with an on-disk audio cache."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOICES_DIR = Path.home() / ".local/share/poly-potion/voices"
DEFAULT_CACHE_DIR = REPO_ROOT / "data" / "tts-cache"
DEFAULT_FFMPEG_BIN = "/usr/bin/ffmpeg"

LANGUAGE_VOICES = {
    "it": "it_IT-paola-medium",
    "fi": "fi_FI-harri-medium",
    "ru": "ru_RU-irina-medium",
    "uk": "uk_UA-ukrainian_tts-medium",
    "zh": "zh_CN-huayan-medium",
}
LANGUAGES = tuple(LANGUAGE_VOICES)

MAX_TEXT_LENGTH = 400
NORMAL_LENGTH_SCALE = 1.0
SLOW_LENGTH_SCALE = 1.25
SYNTH_TIMEOUT = 30.0
OPUS_BITRATE = "40k"
CACHE_CONTROL = "private, max-age=3600"
UNAVAILABLE_MESSAGE = (
    "Neural audio is not available right now. Please try again in a moment."
)

MIMETYPES = {"ogg": "audio/ogg", "wav": "audio/wav"}

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


class TtsValidationError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


class TtsUnavailable(RuntimeError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def voices_dir() -> Path:
    raw = (os.environ.get("POLY_POTION_VOICES_DIR") or "").strip()
    if raw:
        return Path(os.path.expanduser(raw))
    return DEFAULT_VOICES_DIR


def cache_dir() -> Path:
    raw = (os.environ.get("POLY_POTION_TTS_CACHE") or "").strip()
    if not raw:
        return DEFAULT_CACHE_DIR
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = REPO_ROOT / path
    return path


def _resolve_executable(raw: str) -> str | None:
    expanded = os.path.expanduser(raw.strip())
    if os.path.isabs(expanded):
        return expanded if os.path.isfile(expanded) and os.access(expanded, os.X_OK) else None
    found = shutil.which(expanded)
    if found:
        return found
    candidate = REPO_ROOT / expanded
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def piper_bin() -> str | None:
    raw = (os.environ.get("POLY_POTION_PIPER_BIN") or "").strip()
    if raw:
        return _resolve_executable(raw)
    candidate = Path(sys.executable).parent / "piper"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which("piper")


def ffmpeg_bin() -> str | None:
    raw = (os.environ.get("POLY_POTION_FFMPEG_BIN") or "").strip()
    if raw:
        return _resolve_executable(raw)
    found = shutil.which("ffmpeg")
    if found:
        return found
    if os.path.isfile(DEFAULT_FFMPEG_BIN) and os.access(DEFAULT_FFMPEG_BIN, os.X_OK):
        return DEFAULT_FFMPEG_BIN
    return None


def _model_paths(lang: str) -> tuple[Path, Path]:
    base = voices_dir() / LANGUAGE_VOICES[lang]
    return Path(f"{base}.onnx"), Path(f"{base}.onnx.json")


def engine_available(lang: str) -> bool:
    if lang not in LANGUAGE_VOICES:
        return False
    if not piper_bin():
        return False
    model, model_config = _model_paths(lang)
    return model.is_file() and model_config.is_file()


def status() -> dict:
    piper_ok = bool(piper_bin())
    ffmpeg_ok = bool(ffmpeg_bin())
    engines: dict[str, dict] = {}
    for lang, voice in LANGUAGE_VOICES.items():
        available = bool(piper_ok and engine_available(lang))
        engines[lang] = {
            "available": available,
            "voice": voice,
            "slow_available": available,
        }
    return {
        "available": bool(piper_ok and all(item["available"] for item in engines.values())),
        "piper": piper_ok,
        "ffmpeg": ffmpeg_ok,
        "engines": engines,
    }


def validate_lang(lang) -> str:
    if not isinstance(lang, str) or not lang.strip():
        raise TtsValidationError("invalid_lang", "lang is required")
    value = lang.strip()
    if value not in LANGUAGE_VOICES:
        raise TtsValidationError("invalid_lang", "lang must be one of: " + ", ".join(LANGUAGES))
    return value


def validate_text(text) -> str:
    if not isinstance(text, str):
        raise TtsValidationError(
            "invalid_text", f"text is required (1-{MAX_TEXT_LENGTH} characters)"
        )
    value = text.strip()
    if not value:
        raise TtsValidationError("invalid_text", "text must not be empty")
    if len(value) > MAX_TEXT_LENGTH:
        raise TtsValidationError(
            "invalid_text", f"text must be at most {MAX_TEXT_LENGTH} characters"
        )
    return value


def parse_slow(raw) -> bool:
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    if not isinstance(raw, str):
        raise TtsValidationError("invalid_slow", "slow must be 0 or 1")
    value = raw.strip().lower()
    if value in ("", "0", "false", "no"):
        return False
    if value in ("1", "true", "yes"):
        return True
    raise TtsValidationError("invalid_slow", "slow must be 0 or 1")


def cache_key(lang: str, text: str, slow: bool = False) -> str:
    payload = f"{lang}|{1 if slow else 0}|{text}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def cache_path(lang: str, text: str, slow: bool = False, ext: str = "ogg") -> Path:
    if lang not in LANGUAGE_VOICES:
        raise TtsValidationError("invalid_lang", "lang must be one of: " + ", ".join(LANGUAGES))
    return cache_dir() / lang / f"{cache_key(lang, text, slow)}.{ext}"


def cached_path(lang: str, text: str, slow: bool = False) -> Path | None:
    for ext in ("ogg", "wav"):
        candidate = cache_path(lang, text, slow, ext)
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            continue
    return None


def _key_lock(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


def _piper_argv(piper: str, model: Path, out_wav: Path, slow: bool) -> list[str]:
    scale = SLOW_LENGTH_SCALE if slow else NORMAL_LENGTH_SCALE
    return [
        piper,
        "-m",
        str(model),
        "-f",
        str(out_wav),
        "--length-scale",
        f"{scale:g}",
    ]


def _ffmpeg_argv(ffmpeg: str, wav_path: Path, ogg_path: Path) -> list[str]:
    return [
        ffmpeg,
        "-v",
        "error",
        "-y",
        "-i",
        str(wav_path),
        "-c:a",
        "libopus",
        "-b:a",
        OPUS_BITRATE,
        "-application",
        "audio",
        str(ogg_path),
    ]


def _run_piper(argv: list[str], text: str, timeout: float = SYNTH_TIMEOUT) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        input=text.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def _run_ffmpeg(argv: list[str], timeout: float = SYNTH_TIMEOUT) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def _stderr_snippet(proc) -> str:
    raw = getattr(proc, "stderr", b"") or b""
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = str(raw)
    return " ".join(text.split())[:300]


def synthesize(lang: str, text: str, slow: bool = False) -> tuple[Path, str, str]:
    lang = validate_lang(lang)
    text = validate_text(text)
    slow = bool(slow)

    existing = cached_path(lang, text, slow)
    if existing is not None:
        ext = existing.suffix.lstrip(".")
        return existing, MIMETYPES[ext], ext

    piper = piper_bin()
    if not piper:
        raise TtsUnavailable("piper binary not found")
    model, model_config = _model_paths(lang)
    if not model.is_file() or not model_config.is_file():
        raise TtsUnavailable(f"voice model missing for {lang}")

    key = cache_key(lang, text, slow)
    lock = _key_lock(key)
    with lock:
        existing = cached_path(lang, text, slow)
        if existing is not None:
            ext = existing.suffix.lstrip(".")
            return existing, MIMETYPES[ext], ext

        lang_dir = cache_dir() / lang
        try:
            lang_dir.mkdir(parents=True, exist_ok=True)
            work_dir = Path(tempfile.mkdtemp(prefix=".tmp-", dir=lang_dir))
        except OSError as exc:
            raise TtsUnavailable(f"cache dir not writable: {exc}") from exc

        try:
            wav_path = work_dir / "speech.wav"
            argv = _piper_argv(piper, model, wav_path, slow)
            try:
                proc = _run_piper(argv, text)
            except subprocess.TimeoutExpired as exc:
                raise TtsUnavailable("piper timed out") from exc
            except OSError as exc:
                raise TtsUnavailable(f"piper failed to start: {exc}") from exc
            if proc.returncode != 0:
                snippet = _stderr_snippet(proc)
                if snippet:
                    logger.warning("tts: piper exited %s: %s", proc.returncode, snippet)
                raise TtsUnavailable(f"piper exited {proc.returncode}")
            try:
                wav_size = wav_path.stat().st_size
            except OSError:
                wav_size = 0
            if wav_size <= 44:
                raise TtsUnavailable("piper produced no audio")

            ogg_path = work_dir / "speech.ogg"
            ext = "ogg"
            source = ogg_path
            ffmpeg = ffmpeg_bin()
            ogg_ok = False
            if ffmpeg:
                try:
                    ff_proc = _run_ffmpeg(_ffmpeg_argv(ffmpeg, wav_path, ogg_path))
                except subprocess.TimeoutExpired:
                    logger.warning("tts: ffmpeg timed out; falling back to wav")
                except OSError as exc:
                    logger.warning("tts: ffmpeg failed to start (%s); falling back to wav", type(exc).__name__)
                else:
                    if ff_proc.returncode == 0:
                        try:
                            ogg_ok = ogg_path.is_file() and ogg_path.stat().st_size > 0
                        except OSError:
                            ogg_ok = False
                        if not ogg_ok:
                            logger.warning("tts: ffmpeg produced no audio; falling back to wav")
                    else:
                        snippet = _stderr_snippet(ff_proc)
                        if snippet:
                            logger.warning("tts: ffmpeg exited %s: %s; falling back to wav", ff_proc.returncode, snippet)
                        else:
                            logger.warning("tts: ffmpeg exited %s; falling back to wav", ff_proc.returncode)
            else:
                logger.info("tts: ffmpeg not available; falling back to wav")
            if not ogg_ok:
                ext = "wav"
                source = wav_path

            final_path = cache_path(lang, text, slow, ext)
            os.replace(source, final_path)
            return final_path, MIMETYPES[ext], ext
        except OSError as exc:
            raise TtsUnavailable(f"failed to write cache: {exc}") from exc
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
