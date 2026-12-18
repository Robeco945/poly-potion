#!/usr/bin/env python3
"""Pre-render neural TTS audio for all content texts into the TTS cache.

Usage:
    .venv/bin/python scripts/tts_prewarm.py [--content DIR] [--db PATH]
        [--lang LANG]... [--slow] [--dry-run] [--limit N]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import content as content_mod  # noqa: E402
from backend import db as dbmod  # noqa: E402
from backend import tts  # noqa: E402


def _speak_text(payload_raw) -> str:
    payload = dbmod.loads(payload_raw, {}) or {}
    if not isinstance(payload, dict):
        return ""
    value = payload.get("audio_text") or payload.get("target") or ""
    return value if isinstance(value, str) else ""


def collect_texts(db_path: str | Path, langs: list[str]) -> dict[str, list[str]]:
    conn = dbmod.connect(db_path)
    try:
        texts: dict[str, list[str]] = {lang: [] for lang in langs}
        seen: dict[str, set[str]] = {lang: set() for lang in langs}

        def add(lang: str, raw) -> None:
            if lang not in seen or not isinstance(raw, str):
                return
            value = raw.strip()
            if not value or len(value) > tts.MAX_TEXT_LENGTH:
                return
            if value not in seen[lang]:
                seen[lang].add(value)
                texts[lang].append(value)

        placeholders = ",".join("?" for _ in langs)
        for row in conn.execute(
            f"SELECT language, audio_text FROM items WHERE language IN ({placeholders}) ORDER BY language, id",
            langs,
        ):
            add(row["language"], row["audio_text"])
        for row in conn.execute(
            f"SELECT d.language AS language, dl.audio_text AS audio_text "
            f"FROM dialogue_lines dl JOIN dialogues d ON d.id = dl.dialogue_id "
            f"WHERE d.language IN ({placeholders}) ORDER BY d.language, dl.id",
            langs,
        ):
            add(row["language"], row["audio_text"])
        for row in conn.execute(
            f"SELECT language, payload FROM exercises WHERE type = 'speak' AND language IN ({placeholders}) "
            f"ORDER BY language, id",
            langs,
        ):
            add(row["language"], _speak_text(row["payload"]))
        return texts
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-render content audio into the Poly Potion TTS cache")
    parser.add_argument("--content", default=str(dbmod.DEFAULT_CONTENT_DIR), help="content directory")
    parser.add_argument(
        "--db",
        default=os.environ.get("POLY_POTION_DB", str(dbmod.DEFAULT_DB_PATH)),
        help="SQLite DB path",
    )
    parser.add_argument(
        "--lang",
        action="append",
        dest="langs",
        choices=list(tts.LANGUAGES),
        help="language to prewarm (repeatable; default all)",
    )
    parser.add_argument("--slow", action="store_true", help="prewarm slow (length-scale) variants")
    parser.add_argument("--dry-run", action="store_true", help="count texts without synthesizing")
    parser.add_argument("--limit", type=int, default=None, help="max new syntheses per language")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be >= 0")
    langs = list(dict.fromkeys(args.langs)) if args.langs else list(tts.LANGUAGES)

    started = time.monotonic()
    try:
        content_mod.load_content(args.content, args.db)
    except content_mod.ContentValidationError as exc:
        print("Content validation failed:", file=sys.stderr)
        for err in exc.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    texts_by_lang = collect_texts(args.db, langs)
    summary: dict = {"dry_run": bool(args.dry_run), "slow": bool(args.slow), "languages": {}}
    total_cached = total_planned = total_synthesized = total_failed = 0
    for lang in langs:
        texts = texts_by_lang.get(lang, [])
        pending: list[str] = []
        cached = 0
        for text in texts:
            if tts.cached_path(lang, text, slow=args.slow) is not None:
                cached += 1
            else:
                pending.append(text)
        to_run = pending if args.limit is None else pending[: args.limit]
        synthesized = 0
        failed = 0
        if not args.dry_run and to_run:
            if not tts.engine_available(lang):
                failed = len(to_run)
                print(f"[{lang}] TTS engine unavailable (piper or voice model missing)", file=sys.stderr)
            else:
                for text in to_run:
                    try:
                        tts.synthesize(lang, text, slow=args.slow)
                        synthesized += 1
                    except tts.TtsUnavailable as exc:
                        failed += 1
                        print(f"[{lang}] failed: {exc.reason}", file=sys.stderr)
        summary["languages"][lang] = {
            "texts": len(texts),
            "cached": cached,
            "pending": len(pending),
            "planned": len(to_run),
            "synthesized": synthesized,
            "failed": failed,
        }
        total_cached += cached
        total_planned += len(to_run)
        total_synthesized += synthesized
        total_failed += failed
        print(
            f"{lang}: texts={len(texts)} cached={cached} pending={len(pending)} "
            f"planned={len(to_run)} synthesized={synthesized} failed={failed}"
        )
    elapsed = time.monotonic() - started
    summary.update(
        {
            "cached": total_cached,
            "planned": total_planned,
            "synthesized": total_synthesized,
            "failed": total_failed,
            "elapsed_s": round(elapsed, 2),
        }
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if total_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
