from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import tts

ROOT = Path(__file__).resolve().parent.parent
HEX_KEY_RE = re.compile(r"^[0-9a-f]{64}$")
WAV_BYTES = b"RIFF" + b"\x00" * 4 + b"WAVEfmt " + b"\x00" * 64
OGG_BYTES = b"OggS" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _reset_locks():
    tts._LOCKS.clear()
    yield
    tts._LOCKS.clear()


@pytest.fixture
def tts_env(tmp_path, monkeypatch):
    voices = tmp_path / "voices"
    voices.mkdir()
    for voice in tts.LANGUAGE_VOICES.values():
        (voices / f"{voice}.onnx").write_bytes(b"onnx")
        (voices / f"{voice}.onnx.json").write_text("{}", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    piper = bin_dir / "piper"
    ffmpeg = bin_dir / "ffmpeg"
    piper.write_text("#!/bin/sh\n", encoding="utf-8")
    piper.chmod(0o755)
    ffmpeg.write_text("#!/bin/sh\n", encoding="utf-8")
    ffmpeg.chmod(0o755)
    cache = tmp_path / "cache"
    monkeypatch.setenv("POLY_POTION_VOICES_DIR", str(voices))
    monkeypatch.setenv("POLY_POTION_PIPER_BIN", str(piper))
    monkeypatch.setenv("POLY_POTION_FFMPEG_BIN", str(ffmpeg))
    monkeypatch.setenv("POLY_POTION_TTS_CACHE", str(cache))
    return SimpleNamespace(voices=voices, piper=piper, ffmpeg=ffmpeg, cache=cache)


class FakeRunners:
    def __init__(self):
        self.piper_calls: list[dict] = []
        self.ffmpeg_calls: list[dict] = []
        self.piper_mode = "ok"
        self.ffmpeg_mode = "ok"
        self.delay = 0.0
        self.lock = threading.Lock()

    def run_piper(self, argv, text, timeout=tts.SYNTH_TIMEOUT):
        with self.lock:
            self.piper_calls.append({"argv": list(argv), "text": text, "timeout": timeout})
        if self.delay:
            time.sleep(self.delay)
        if self.piper_mode == "timeout":
            raise subprocess.TimeoutExpired(argv, timeout)
        if self.piper_mode == "fail":
            return subprocess.CompletedProcess(argv, 1, b"", b"piper error: secret=/tmp/model.onnx")
        if self.piper_mode == "missing_wav":
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        Path(argv[argv.index("-f") + 1]).write_bytes(WAV_BYTES)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    def run_ffmpeg(self, argv, timeout=tts.SYNTH_TIMEOUT):
        with self.lock:
            self.ffmpeg_calls.append({"argv": list(argv), "timeout": timeout})
        if self.ffmpeg_mode == "timeout":
            raise subprocess.TimeoutExpired(argv, timeout)
        if self.ffmpeg_mode == "fail":
            return subprocess.CompletedProcess(argv, 1, b"", b"ffmpeg error")
        if self.ffmpeg_mode == "empty":
            Path(argv[-1]).write_bytes(b"")
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        Path(argv[-1]).write_bytes(OGG_BYTES)
        return subprocess.CompletedProcess(argv, 0, b"", b"")


@pytest.fixture
def fake_runners(monkeypatch):
    fake = FakeRunners()
    monkeypatch.setattr(tts, "_run_piper", fake.run_piper)
    monkeypatch.setattr(tts, "_run_ffmpeg", fake.run_ffmpeg)
    return fake


def _load_prewarm_module():
    spec = importlib.util.spec_from_file_location("tts_prewarm_test", ROOT / "scripts" / "tts_prewarm.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


# --- validation -----------------------------------------------------------


def test_validate_lang_rejects_missing_empty_and_unknown():
    for bad in (None, "", "   ", "de", "IT", "italian", 3):
        with pytest.raises(tts.TtsValidationError) as excinfo:
            tts.validate_lang(bad)
        assert excinfo.value.code == "invalid_lang"


def test_validate_lang_accepts_all_five():
    for lang in ("it", "fi", "ru", "uk", "zh"):
        assert tts.validate_lang(lang) == lang
    assert tts.validate_lang(" it ") == "it"


def test_validate_text_rules():
    for bad in (None, "", "   ", "\n\t ", "a" * 401):
        with pytest.raises(tts.TtsValidationError) as excinfo:
            tts.validate_text(bad)
        assert excinfo.value.code == "invalid_text"
    assert tts.validate_text("a" * 400) == "a" * 400
    assert tts.validate_text("  " + "b" * 400 + "  ") == "b" * 400
    assert tts.validate_text("  Buongiorno  ") == "Buongiorno"
    assert tts.validate_text("你好 Привет") == "你好 Привет"


def test_parse_slow_variants():
    for raw in (None, "", "  ", "0", "false", "FALSE", "no", "No"):
        assert tts.parse_slow(raw) is False
    for raw in ("1", "true", "TRUE", "yes", "Yes", True):
        assert tts.parse_slow(raw) is True
    for bad in ("2", "maybe", "on", "off"):
        with pytest.raises(tts.TtsValidationError) as excinfo:
            tts.parse_slow(bad)
        assert excinfo.value.code == "invalid_slow"


def test_status_shape_with_voices_and_piper(tts_env):
    payload = tts.status()
    assert payload["available"] is True
    assert payload["piper"] is True
    assert payload["ffmpeg"] is True
    assert set(payload["engines"]) == set(tts.LANGUAGES)
    for lang, voice in tts.LANGUAGE_VOICES.items():
        engine = payload["engines"][lang]
        assert engine == {"available": True, "voice": voice, "slow_available": True}
    assert str(tts_env.voices) not in json.dumps(payload)


def test_status_reports_missing_models_and_piper(tts_env, monkeypatch):
    (tts_env.voices / f"{tts.LANGUAGE_VOICES['it']}.onnx").unlink()
    payload = tts.status()
    assert payload["available"] is False
    assert payload["engines"]["it"]["available"] is False
    assert payload["engines"]["it"]["slow_available"] is False
    assert payload["engines"]["fi"]["available"] is True
    assert payload["ffmpeg"] is True

    for model in tts_env.voices.glob("*.onnx*"):
        model.unlink()
    payload = tts.status()
    assert payload["available"] is False
    assert all(not item["available"] for item in payload["engines"].values())

    monkeypatch.setenv("POLY_POTION_PIPER_BIN", str(tts_env.cache / "missing-piper"))
    payload = tts.status()
    assert payload["piper"] is False
    assert payload["available"] is False
    assert all(not item["available"] for item in payload["engines"].values())


def test_status_ffmpeg_missing_keeps_tts_available(tts_env, monkeypatch):
    monkeypatch.setenv("POLY_POTION_FFMPEG_BIN", str(tts_env.cache / "missing-ffmpeg"))
    payload = tts.status()
    assert payload["available"] is True
    assert payload["ffmpeg"] is False
    assert payload["piper"] is True


# --- synthesis & cache ----------------------------------------------------


def test_synthesis_cache_hit_and_key_separation(tts_env, fake_runners):
    path, mimetype, ext = tts.synthesize("it", "Buongiorno")
    assert ext == "ogg"
    assert mimetype == "audio/ogg"
    assert path == tts_env.cache / "it" / path.name
    assert HEX_KEY_RE.match(path.stem)
    assert path.read_bytes() == OGG_BYTES
    assert len(fake_runners.piper_calls) == 1
    assert len(fake_runners.ffmpeg_calls) == 1

    path2, mimetype2, ext2 = tts.synthesize("it", "Buongiorno")
    assert (path2, mimetype2, ext2) == (path, mimetype, ext)
    assert len(fake_runners.piper_calls) == 1
    assert len(fake_runners.ffmpeg_calls) == 1

    slow_path, _, slow_ext = tts.synthesize("it", "Buongiorno", slow=True)
    assert slow_ext == "ogg"
    assert slow_path != path
    assert len(fake_runners.piper_calls) == 2
    assert "--length-scale" in fake_runners.piper_calls[1]["argv"]
    scale = fake_runners.piper_calls[1]["argv"][fake_runners.piper_calls[1]["argv"].index("--length-scale") + 1]
    assert scale == "1.25"
    assert fake_runners.piper_calls[0]["argv"][fake_runners.piper_calls[0]["argv"].index("--length-scale") + 1] == "1"

    other_text, _, _ = tts.synthesize("it", "Arrivederci")
    other_lang, _, _ = tts.synthesize("fi", "Hei")
    assert len({path, slow_path, other_text, other_lang}) == 4
    assert len(fake_runners.piper_calls) == 4
    for lang in ("it", "fi"):
        assert (tts_env.cache / lang).is_dir()
    for cached in tts_env.cache.rglob("*"):
        if cached.is_file():
            assert HEX_KEY_RE.match(cached.stem)
            assert cached.suffix in {".ogg", ".wav"}
    assert not list(tts_env.cache.rglob(".tmp-*"))


def test_cache_key_is_hex_and_sensitive_to_inputs():
    key = tts.cache_key("it", "Ciao", False)
    assert HEX_KEY_RE.match(key)
    assert key == tts.cache_key("it", "Ciao", False)
    assert key != tts.cache_key("it", "Ciao", True)
    assert key != tts.cache_key("it", "Ciao!", False)
    assert key != tts.cache_key("fi", "Ciao", False)
    assert key != tts.cache_key("it", "Ciaò", False)


def test_concurrent_same_key_synthesizes_once(tts_env, fake_runners):
    fake_runners.delay = 0.15
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(tts.synthesize, "it", "Buongiorno") for _ in range(2)]
        results = [future.result(timeout=5) for future in futures]
    assert len(fake_runners.piper_calls) == 1
    assert len(fake_runners.ffmpeg_calls) == 1
    assert results[0] == results[1]
    assert results[0][0].read_bytes() == OGG_BYTES


def test_ffmpeg_failure_falls_back_to_wav(tts_env, fake_runners):
    fake_runners.ffmpeg_mode = "fail"
    path, mimetype, ext = tts.synthesize("it", "Buongiorno")
    assert ext == "wav"
    assert mimetype == "audio/wav"
    assert path.suffix == ".wav"
    assert path.read_bytes() == WAV_BYTES
    assert len(fake_runners.piper_calls) == 1

    path2, mimetype2, ext2 = tts.synthesize("it", "Buongiorno")
    assert (path2, mimetype2, ext2) == (path, mimetype, ext)
    assert len(fake_runners.piper_calls) == 1


def test_ffmpeg_empty_output_and_timeout_fall_back_to_wav(tts_env, fake_runners):
    fake_runners.ffmpeg_mode = "empty"
    path, mimetype, ext = tts.synthesize("it", "Ciao")
    assert (ext, mimetype) == ("wav", "audio/wav")
    assert path.read_bytes() == WAV_BYTES

    fake_runners.ffmpeg_mode = "timeout"
    path2, mimetype2, ext2 = tts.synthesize("it", "Arrivederci")
    assert (ext2, mimetype2) == ("wav", "audio/wav")
    assert path2.read_bytes() == WAV_BYTES


def test_missing_ffmpeg_falls_back_to_wav(tts_env, fake_runners, monkeypatch):
    monkeypatch.setenv("POLY_POTION_FFMPEG_BIN", str(tts_env.cache / "missing-ffmpeg"))
    path, mimetype, ext = tts.synthesize("fi", "Hei")
    assert (ext, mimetype) == ("wav", "audio/wav")
    assert path.read_bytes() == WAV_BYTES
    assert fake_runners.ffmpeg_calls == []


@pytest.mark.parametrize("mode", ["fail", "timeout", "missing_wav"])
def test_piper_failure_raises_unavailable_without_cache_poison(tts_env, fake_runners, mode):
    fake_runners.piper_mode = mode
    with pytest.raises(tts.TtsUnavailable):
        tts.synthesize("it", "Buongiorno")
    lang_dir = tts_env.cache / "it"
    if lang_dir.exists():
        assert list(lang_dir.glob("*.ogg")) == []
        assert list(lang_dir.glob("*.wav")) == []
        assert list(lang_dir.glob(".tmp-*")) == []


def test_missing_model_and_missing_piper_raise_unavailable(tts_env, monkeypatch):
    (tts_env.voices / f"{tts.LANGUAGE_VOICES['ru']}.onnx").unlink()
    with pytest.raises(tts.TtsUnavailable) as excinfo:
        tts.synthesize("ru", "Привет")
    assert "voice model" in excinfo.value.reason
    assert not (tts_env.cache / "ru").exists() or not list((tts_env.cache / "ru").glob("*"))

    monkeypatch.setenv("POLY_POTION_PIPER_BIN", str(tts_env.cache / "missing-piper"))
    with pytest.raises(tts.TtsUnavailable) as excinfo:
        tts.synthesize("it", "Buongiorno")
    assert "piper" in excinfo.value.reason
    assert not (tts_env.cache / "it").exists()


# --- injection safety -----------------------------------------------------


TRICKY_TEXT = '"; rm -rf /; $(id)\n`whoami` \'quoted\' 你好 Привет'


def test_runner_uses_argv_list_and_utf8_stdin_no_shell(tts_env, monkeypatch):
    calls = []

    def fake_subprocess_run(argv, **kwargs):
        calls.append((argv, kwargs))
        if isinstance(argv, list) and "-m" in argv:
            out = Path(argv[argv.index("-f") + 1])
            out.write_bytes(WAV_BYTES)
        else:
            Path(argv[-1]).write_bytes(OGG_BYTES)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(tts.subprocess, "run", fake_subprocess_run)
    path, mimetype, ext = tts.synthesize("it", TRICKY_TEXT)
    assert (mimetype, ext) == ("audio/ogg", "ogg")
    assert len(calls) == 2

    piper_argv, piper_kwargs = calls[0]
    assert isinstance(piper_argv, list)
    assert all(isinstance(part, str) for part in piper_argv)
    assert piper_kwargs.get("shell") in (None, False)
    assert piper_kwargs["input"] == TRICKY_TEXT.encode("utf-8")
    assert not any(TRICKY_TEXT in part for part in piper_argv)
    assert "rm -rf" not in " ".join(piper_argv)
    assert piper_argv[0] == str(tts_env.piper)
    assert piper_kwargs["timeout"] == tts.SYNTH_TIMEOUT

    ffmpeg_argv, ffmpeg_kwargs = calls[1]
    assert isinstance(ffmpeg_argv, list)
    assert ffmpeg_kwargs.get("shell") in (None, False)
    assert "input" not in ffmpeg_kwargs
    assert ffmpeg_argv[0] == str(tts_env.ffmpeg)

    assert HEX_KEY_RE.match(path.stem)
    assert path.parent == tts_env.cache / "it"
    assert TRICKY_TEXT not in str(path)


def test_synthesis_passes_text_to_runner_not_argv(tts_env, fake_runners):
    tts.synthesize("zh", "你好，世界！", slow=True)
    call = fake_runners.piper_calls[0]
    assert call["text"] == "你好，世界！"
    assert all("你好" not in part for part in call["argv"])
    assert call["argv"][call["argv"].index("--length-scale") + 1] == "1.25"


# --- HTTP routes ----------------------------------------------------------


def test_route_tts_happy_path_and_head(client, tts_env, fake_runners):
    resp = client.get("/api/tts", query_string={"lang": "it", "text": "Buongiorno", "slow": "0"})
    assert resp.status_code == 200
    assert resp.mimetype == "audio/ogg"
    assert resp.data == OGG_BYTES
    assert resp.headers["Cache-Control"] == "private, max-age=3600"
    assert resp.headers["Content-Length"] == str(len(OGG_BYTES))
    assert len(fake_runners.piper_calls) == 1

    second = client.get("/api/tts", query_string={"lang": "it", "text": "Buongiorno"})
    assert second.status_code == 200
    assert second.data == OGG_BYTES
    assert len(fake_runners.piper_calls) == 1

    head = client.head("/api/tts", query_string={"lang": "it", "text": "Buongiorno"})
    assert head.status_code == 200
    assert head.data == b""
    assert head.mimetype == "audio/ogg"
    assert head.headers["Cache-Control"] == "private, max-age=3600"
    assert head.headers["Content-Length"] == str(len(OGG_BYTES))


def test_route_tts_slow_variant_uses_length_scale(client, tts_env, fake_runners):
    normal = client.get("/api/tts", query_string={"lang": "it", "text": "Ciao"})
    slow = client.get("/api/tts", query_string={"lang": "it", "text": "Ciao", "slow": "true"})
    assert normal.status_code == slow.status_code == 200
    assert len(fake_runners.piper_calls) == 2
    assert fake_runners.piper_calls[0]["text"] == "Ciao"
    assert fake_runners.piper_calls[1]["argv"][fake_runners.piper_calls[1]["argv"].index("--length-scale") + 1] == "1.25"


@pytest.mark.parametrize(
    "query, code",
    [
        ({"text": "Ciao"}, "invalid_lang"),
        ({"lang": "", "text": "Ciao"}, "invalid_lang"),
        ({"lang": "de", "text": "Ciao"}, "invalid_lang"),
        ({"lang": "it"}, "invalid_text"),
        ({"lang": "it", "text": "   "}, "invalid_text"),
        ({"lang": "it", "text": "a" * 401}, "invalid_text"),
        ({"lang": "it", "text": "Ciao", "slow": "2"}, "invalid_slow"),
    ],
)
def test_route_tts_validation_errors(client, tts_env, fake_runners, query, code):
    resp = client.get("/api/tts", query_string=query)
    assert resp.status_code == 400
    assert resp.mimetype == "application/json"
    body = resp.get_json()
    assert body["error"] == code
    assert isinstance(body["message"], str) and body["message"]
    assert fake_runners.piper_calls == []


def test_route_tts_400_char_text_ok_and_401_rejected(client, tts_env, fake_runners):
    ok = client.get("/api/tts", query_string={"lang": "it", "text": "a" * 400})
    assert ok.status_code == 200
    bad = client.get("/api/tts", query_string={"lang": "it", "text": "a" * 401})
    assert bad.status_code == 400
    assert bad.get_json()["error"] == "invalid_text"


def test_route_tts_503_when_unavailable_generic_message(client, tts_env, fake_runners, caplog):
    fake_runners.piper_mode = "fail"
    resp = client.get("/api/tts", query_string={"lang": "it", "text": "Buongiorno"})
    assert resp.status_code == 503
    body = resp.get_json()
    assert body["error"] == "tts_unavailable"
    assert body["message"] == tts.UNAVAILABLE_MESSAGE
    assert "/tmp" not in resp.get_data(as_text=True)
    assert str(tts_env.voices) not in resp.get_data(as_text=True)
    assert "secret" not in resp.get_data(as_text=True)
    assert "tts unavailable" in caplog.text
    assert not list(tts_env.cache.rglob("*.ogg"))
    assert not list(tts_env.cache.rglob("*.wav"))


def test_route_tts_503_when_voices_missing(client, tts_env, monkeypatch):
    monkeypatch.setenv("POLY_POTION_VOICES_DIR", str(tts_env.cache / "empty-voices"))
    resp = client.get("/api/tts", query_string={"lang": "it", "text": "Buongiorno"})
    assert resp.status_code == 503
    assert resp.get_json()["error"] == "tts_unavailable"


def test_route_status(client, tts_env, monkeypatch):
    resp = client.get("/api/tts/status")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["available"] is True
    assert payload["piper"] is True
    assert payload["ffmpeg"] is True
    assert set(payload["engines"]) == {"it", "fi", "ru", "uk", "zh"}
    raw = resp.get_data(as_text=True)
    assert str(tts_env.voices) not in raw
    assert str(tts_env.cache) not in raw

    monkeypatch.setenv("POLY_POTION_VOICES_DIR", str(tts_env.cache / "empty-voices"))
    missing = client.get("/api/tts/status")
    assert missing.status_code == 200
    body = missing.get_json()
    assert body["available"] is False
    assert body["engines"]["it"]["available"] is False
    assert body["engines"]["it"]["voice"] == tts.LANGUAGE_VOICES["it"]


# --- prewarm script -------------------------------------------------------


def test_prewarm_dry_run_and_resumable(tmp_path, tts_env, fake_runners, capsys):
    prewarm = _load_prewarm_module()
    content_dir = ROOT / "tests" / "fixtures" / "content"
    db_path = tmp_path / "prewarm.sqlite3"

    code = prewarm.main(
        ["--content", str(content_dir), "--db", str(db_path), "--lang", "it", "--dry-run"]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "it: texts=" in out
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["dry_run"] is True
    assert summary["synthesized"] == 0
    assert summary["languages"]["it"]["texts"] >= 5
    assert summary["languages"]["it"]["planned"] == summary["languages"]["it"]["pending"]
    assert db_path.is_file()
    assert fake_runners.piper_calls == []

    code = prewarm.main(
        ["--content", str(content_dir), "--db", str(db_path), "--lang", "it", "--limit", "2"]
    )
    assert code == 0
    out = capsys.readouterr().out
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["languages"]["it"]["synthesized"] == 2
    assert summary["languages"]["it"]["failed"] == 0
    assert len(fake_runners.piper_calls) == 2
    cached_files = list((tts_env.cache / "it").glob("*.ogg"))
    assert len(cached_files) == 2

    code = prewarm.main(
        ["--content", str(content_dir), "--db", str(db_path), "--lang", "it", "--limit", "2"]
    )
    assert code == 0
    out = capsys.readouterr().out
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["languages"]["it"]["cached"] == 2
    assert summary["languages"]["it"]["synthesized"] == 2
    assert len(fake_runners.piper_calls) == 4

    code = prewarm.main(["--content", str(content_dir), "--db", str(db_path), "--lang", "it"])
    assert code == 0
    out = capsys.readouterr().out
    summary = json.loads(out.strip().splitlines()[-1])
    total_texts = summary["languages"]["it"]["texts"]
    assert summary["languages"]["it"]["cached"] == 4
    assert summary["languages"]["it"]["synthesized"] == total_texts - 4
    assert len(fake_runners.piper_calls) == total_texts

    code = prewarm.main(["--content", str(content_dir), "--db", str(db_path), "--lang", "it"])
    assert code == 0
    out = capsys.readouterr().out
    summary = json.loads(out.strip().splitlines()[-1])
    assert summary["languages"]["it"]["synthesized"] == 0
    assert summary["languages"]["it"]["cached"] == total_texts
    assert len(fake_runners.piper_calls) == total_texts
