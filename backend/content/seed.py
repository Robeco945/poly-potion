"""Idempotent content seeding into SQLite."""

from __future__ import annotations

import sqlite3

from .. import db as dbmod
from .validator import SCHEMA_VERSION


def _upsert(
    conn: sqlite3.Connection,
    table: str,
    values: dict,
    conflict_update: list[str] | None = None,
    conflict_col: str = "id",
) -> None:
    columns = list(values.keys())
    placeholders = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
    if conflict_update:
        sets = ", ".join(f"{col} = excluded.{col}" for col in conflict_update)
        sql += f" ON CONFLICT({conflict_col}) DO UPDATE SET {sets}"
    conn.execute(sql, [values[col] for col in columns])


def _apply(conn: sqlite3.Connection, validator: _Validator) -> None:
    from .loader import content_hash

    now = dbmod.now_iso()
    for lang in validator.languages:
        _upsert(
            conn,
            "languages",
            {
                "code": lang["code"],
                "name": lang["name"],
                "native_name": lang["native_name"],
                "tts_lang": lang["tts_lang"],
                "has_writing": 1 if lang["has_writing"] else 0,
                "romanization_required": 1 if lang["romanization_required"] else 0,
                "sort_order": lang["sort_order"],
            },
            ["name", "native_name", "tts_lang", "has_writing", "romanization_required", "sort_order"],
            conflict_col="code",
        )

    for uid, unit in validator.entities["units"].items():
        _upsert(conn, "units", unit, ["language", "title", "description", "cefr", "theme", "sort_order"])

    for pid, pack in validator.entities["phrase_packs"].items():
        _upsert(conn, "phrase_packs", pack, ["language", "title", "description", "situation", "sort_order"])

    for lid, lesson in validator.entities["lessons"].items():
        _upsert(
            conn,
            "lessons",
            lesson,
            ["unit_id", "language", "title", "subtitle", "type", "cefr", "pack_id", "estimated_minutes", "sort_order"],
        )

    for iid, item in validator.entities["items"].items():
        values = {
            "id": item["id"],
            "language": item["language"],
            "kind": item["kind"],
            "target": item["target"],
            "translation": item["translation"],
            "romanization": item["romanization"],
            "literal": item["literal"],
            "audio_text": item["audio_text"],
            "tags": dbmod.dumps(item["tags"]),
            "notes": item["notes"],
            "lesson_id": item["lesson_id"],
            "pack_id": item["pack_id"],
            "situation": item["situation"],
            "sort_order": item["sort_order"],
            "created_at": now,
            "updated_at": now,
        }
        _upsert(
            conn,
            "items",
            values,
            [
                "language",
                "kind",
                "target",
                "translation",
                "romanization",
                "literal",
                "audio_text",
                "tags",
                "notes",
                "lesson_id",
                "pack_id",
                "situation",
                "sort_order",
                "updated_at",
            ],
        )

    for did, dialogue in validator.entities["dialogues"].items():
        _upsert(
            conn,
            "dialogues",
            dialogue,
            ["language", "lesson_id", "pack_id", "title", "description", "situation", "sort_order"],
        )
        conn.execute("DELETE FROM dialogue_lines WHERE dialogue_id = ?", (did,))
        for line in validator.lines.get(did, []):
            conn.execute(
                """
                INSERT INTO dialogue_lines
                    (id, dialogue_id, seq, speaker, target, translation, romanization, literal, audio_text, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"{did}:{line['seq']}",
                    did,
                    line["seq"],
                    line["speaker"],
                    line["target"],
                    line["translation"],
                    line["romanization"],
                    line["literal"],
                    line["audio_text"],
                    line["notes"],
                ),
            )

    for gid, grammar in validator.entities["grammar_points"].items():
        _upsert(
            conn,
            "grammar_points",
            {
                "id": grammar["id"],
                "language": grammar["language"],
                "lesson_id": grammar["lesson_id"],
                "title": grammar["title"],
                "explanation": grammar["explanation"],
                "examples": dbmod.dumps(grammar["examples"]),
                "sort_order": grammar["sort_order"],
            },
            ["language", "lesson_id", "title", "explanation", "examples", "sort_order"],
        )

    for sid, module in validator.entities["script_modules"].items():
        _upsert(
            conn,
            "script_modules",
            {
                "id": module["id"],
                "language": module["language"],
                "lesson_id": module["lesson_id"],
                "title": module["title"],
                "description": module["description"],
                "sections": dbmod.dumps(module["sections"]),
                "sort_order": module["sort_order"],
            },
            ["language", "lesson_id", "title", "description", "sections", "sort_order"],
        )

    for eid, exercise in validator.entities["exercises"].items():
        _upsert(
            conn,
            "exercises",
            {
                "id": exercise["id"],
                "language": exercise["language"],
                "lesson_id": exercise["lesson_id"],
                "item_id": exercise["item_id"],
                "type": exercise["type"],
                "prompt": exercise["prompt"],
                "payload": dbmod.dumps(exercise["payload"]),
                "answer": exercise["answer"],
                "alternatives": dbmod.dumps(exercise["alternatives"]),
                "explanation": exercise["explanation"],
                "sort_order": exercise["sort_order"],
            },
            [
                "language",
                "lesson_id",
                "item_id",
                "type",
                "prompt",
                "payload",
                "answer",
                "alternatives",
                "explanation",
                "sort_order",
            ],
        )

    for wid, word in validator.entities["core_words"].items():
        _upsert(
            conn,
            "core_words",
            {
                "id": word["id"],
                "lang": word["language"],
                "rank": word["rank"],
                "word": word["word"],
                "translation": word["translation"],
                "literal": word["literal"],
                "romanization": word["romanization"],
                "audio_text": word["audio_text"],
                "group_name": word["group"],
                "tags": dbmod.dumps(word["tags"]),
                "sort_order": word["sort_order"],
                "pos": word.get("pos"),
                "form_groups": dbmod.dumps(word.get("form_groups") or []),
                "examples": dbmod.dumps(word.get("examples") or []),
            },
            [
                "lang",
                "rank",
                "word",
                "translation",
                "literal",
                "romanization",
                "audio_text",
                "group_name",
                "tags",
                "sort_order",
                "pos",
                "form_groups",
                "examples",
            ],
        )

    for pid, pattern in validator.entities["sentence_patterns"].items():
        _upsert(
            conn,
            "sentence_patterns",
            {
                "id": pattern["id"],
                "lang": pattern["language"],
                "title": pattern["title"],
                "formula": pattern["formula"],
                "grammar_note": pattern["grammar_note"],
                "sort_order": pattern["sort_order"],
            },
            ["lang", "title", "formula", "grammar_note", "sort_order"],
        )

    for bid, builder in validator.entities["sentence_builders"].items():
        _upsert(
            conn,
            "sentence_builders",
            {
                "id": builder["id"],
                "lang": builder["language"],
                "pattern_id": builder["pattern_id"],
                "target": builder["target"],
                "translation": builder["translation"],
                "literal": builder["literal"],
                "romanization": builder["romanization"],
                "tokens": dbmod.dumps(builder["tokens"]),
                "gap_word": builder["gap_word"],
                "focus_word_id": builder["focus_word_id"],
                "sort_order": builder["sort_order"],
            },
            [
                "lang",
                "pattern_id",
                "target",
                "translation",
                "literal",
                "romanization",
                "tokens",
                "gap_word",
                "focus_word_id",
                "sort_order",
            ],
        )

    for code, alphabet_meta in validator.alphabet_meta.items():
        _upsert(
            conn,
            "alphabet_meta",
            {
                "lang": code,
                "title": alphabet_meta["title"],
                "note": alphabet_meta["note"],
                "special_notes": dbmod.dumps(alphabet_meta["special_notes"]),
            },
            ["title", "note", "special_notes"],
            conflict_col="lang",
        )

    for lid, letter in validator.alphabet_letters.items():
        _upsert(
            conn,
            "alphabet_letters",
            {
                "id": lid,
                "lang": letter["language"],
                "sort_order": letter["sort_order"],
                "upper": letter["upper"],
                "lower": letter["lower"],
                "name": letter["name"],
                "pronunciation": letter["pronunciation"],
                "latin": letter["latin"],
                "note": letter["note"],
                "words": dbmod.dumps(letter["words"]),
                "cases": dbmod.dumps(letter["cases"]),
            },
            [
                "lang",
                "sort_order",
                "upper",
                "lower",
                "name",
                "pronunciation",
                "latin",
                "note",
                "words",
                "cases",
            ],
        )

    meta = {
        "seed_version": validator.seed_version,
        "content_hash": content_hash(validator.root),
        "schema_version": str(SCHEMA_VERSION),
        "loaded_at": now,
    }
    for key, value in meta.items():
        conn.execute(
            """
            INSERT INTO content_meta (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )
