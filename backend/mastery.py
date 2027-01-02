"""Per-word recall mastery tiers, weak-first ordering and persistence."""

from __future__ import annotations

from typing import Callable, Iterable

from . import clock
from . import db as dbmod
from .errors import ApiError

TIERS = ("struggling", "untested", "learning", "solid")
TIER_RANKS = {"struggling": 0, "untested": 1, "learning": 2, "solid": 3}
ALL_ITEM_KINDS = ("item", "core_word")


def tier_info(row_or_none) -> tuple[int, str]:
    if row_or_none is not None and int(row_or_none["known_override"] or 0) == 1:
        return 3, "solid"
    if row_or_none is None or int(row_or_none["attempts"] or 0) == 0:
        return 1, "untested"
    last_correct = row_or_none["last_correct"]
    if last_correct is not None and int(last_correct) == 0:
        return 0, "struggling"
    if int(row_or_none["streak_correct"] or 0) >= 3:
        return 3, "solid"
    return 2, "learning"


def tier_for_row(row_or_none) -> str:
    return tier_info(row_or_none)[1]


def tier_rank(row_or_none) -> int:
    return tier_info(row_or_none)[0]


def fetch_map(conn, language: str, item_kinds=ALL_ITEM_KINDS) -> dict[tuple[str, str], dict]:
    rows = conn.execute(
        "SELECT * FROM word_mastery WHERE language = ?", (language,)
    ).fetchall()
    allowed = set(item_kinds) if item_kinds is not None else None
    out: dict[tuple[str, str], dict] = {}
    for row in rows:
        if allowed is None or row["item_kind"] in allowed:
            out[(row["item_kind"], row["ref_id"])] = dbmod.row_to_dict(row)
    return out


def last_activity(row) -> str:
    if row is None:
        return ""
    return max(row["last_tested_at"] or "", row["last_served_at"] or "")


def order_candidates(
    candidates: list,
    mastery_map: dict,
    rng,
    key_fn: Callable | None = None,
) -> list:
    key_fn = key_fn or (lambda c: (c["kind"], c["ref_id"]))
    shuffled = list(candidates)
    rng.shuffle(shuffled)

    def _sort_key(c):
        row = mastery_map.get(key_fn(c))
        return (tier_rank(row), last_activity(row))

    shuffled.sort(key=_sort_key)
    return shuffled


def record_served(conn, entries: Iterable[tuple[str, str, str]], now_iso: str | None = None) -> None:
    """Upsert last_served_at only; caller owns the surrounding transaction."""
    deduped: dict[tuple[str, str], str] = {}
    for item_kind, ref_id, language in entries:
        if item_kind and ref_id and language:
            deduped[(item_kind, ref_id)] = language
    if not deduped:
        return
    now_iso = now_iso or clock.to_iso(clock.now_utc())
    params = [
        (kind, ref_id, language, now_iso, now_iso)
        for (kind, ref_id), language in sorted(deduped.items())
    ]
    conn.executemany(
        """
        INSERT INTO word_mastery (
            item_kind, ref_id, language, attempts, correct_count, wrong_count,
            streak_correct, last_correct, last_served_at, last_tested_at,
            known_override, updated_at
        ) VALUES (?, ?, ?, 0, 0, 0, 0, NULL, ?, NULL, 0, ?)
        ON CONFLICT(item_kind, ref_id) DO UPDATE SET
            last_served_at = excluded.last_served_at,
            updated_at = excluded.updated_at
        """,
        params,
    )


def record_results(
    conn, results: Iterable[tuple[str, str, bool]], language: str, now_iso: str | None = None
) -> None:
    """Upsert attempt outcomes preserving known_override and last_served_at; caller owns transaction."""
    result_list = list(results)
    if not result_list:
        return
    now_iso = now_iso or clock.to_iso(clock.now_utc())
    params = []
    for item_kind, ref_id, correct in result_list:
        lc = 1 if correct else 0
        params.append((item_kind, ref_id, language, lc, 1 - lc, lc, lc, now_iso, now_iso))
    conn.executemany(
        """
        INSERT INTO word_mastery (
            item_kind, ref_id, language, attempts, correct_count, wrong_count,
            streak_correct, last_correct, last_served_at, last_tested_at,
            known_override, updated_at
        ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, NULL, ?, 0, ?)
        ON CONFLICT(item_kind, ref_id) DO UPDATE SET
            language = excluded.language,
            attempts = word_mastery.attempts + 1,
            correct_count = word_mastery.correct_count + (CASE WHEN excluded.last_correct = 1 THEN 1 ELSE 0 END),
            wrong_count = word_mastery.wrong_count + (CASE WHEN excluded.last_correct = 0 THEN 1 ELSE 0 END),
            streak_correct = (CASE WHEN excluded.last_correct = 1 THEN word_mastery.streak_correct + 1 ELSE 0 END),
            last_correct = excluded.last_correct,
            last_tested_at = excluded.last_tested_at,
            updated_at = excluded.updated_at
        """,
        params,
    )


def _invalid(message: str) -> ApiError:
    return ApiError(400, "invalid_results", message)


def _existing_ids(conn, table: str, lang_col: str, lang: str, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT id FROM {table} WHERE {lang_col} = ? AND id IN ({placeholders})",
        [lang, *ids],
    ).fetchall()
    return {row[0] for row in rows}


def validate_results(
    conn, results, total: int, lang: str, allowed_kinds, max_results: int = 50
) -> list[tuple[str, str, bool]]:
    if not isinstance(results, list):
        raise _invalid("'results' must be a list")
    if len(results) > total or len(results) > max_results:
        raise _invalid(f"'results' must have at most min(total, {max_results}) entries")

    allowed = set(allowed_kinds)
    normalized: list[tuple[str, str, bool]] = []
    seen_keys: set[tuple[str, str]] = set()
    for entry in results:
        if not isinstance(entry, dict):
            raise _invalid("each result entry must be an object")
        kind = entry.get("kind")
        if not isinstance(kind, str) or kind not in ALL_ITEM_KINDS or kind not in allowed:
            raise _invalid("'kind' is not allowed for this completion")
        ref_id = entry.get("ref_id")
        if not isinstance(ref_id, str) or ref_id.strip() == "":
            raise _invalid("'ref_id' must be a non-empty string")
        correct = entry.get("correct")
        if type(correct) is not bool:
            raise _invalid("'correct' must be a boolean")
        key = (kind, ref_id)
        if key in seen_keys:
            raise _invalid("duplicate (kind, ref_id) in 'results'")
        seen_keys.add(key)
        normalized.append((kind, ref_id, correct))

    item_ids = sorted({ref_id for kind, ref_id, _ in normalized if kind == "item"})
    core_ids = sorted({ref_id for kind, ref_id, _ in normalized if kind == "core_word"})
    found_items = _existing_ids(conn, "items", "language", lang, item_ids)
    if len(found_items) != len(item_ids):
        raise _invalid("one or more 'item' ref_ids do not exist for this language")
    found_core = _existing_ids(conn, "core_words", "lang", lang, core_ids)
    if len(found_core) != len(core_ids):
        raise _invalid("one or more 'core_word' ref_ids do not exist for this language")
    return normalized
