"""Cross-run serve recency helpers backed by the question_history table."""

from __future__ import annotations

import random
from typing import Callable, Iterable

from . import clock


def fetch_last_served(conn, scopes: Iterable[str]) -> dict[tuple[str, str], str]:
    scope_list = sorted(set(scopes))
    if not scope_list:
        return {}
    placeholders = ",".join("?" for _ in scope_list)
    rows = conn.execute(
        f"SELECT scope, ref_id, last_served_at FROM question_history WHERE scope IN ({placeholders})",
        scope_list,
    ).fetchall()
    return {(row[0], row[1]): row[2] for row in rows}


def order_by_recency(
    candidates: list,
    scope: str,
    key_fn: Callable,
    last_served: dict[tuple[str, str], str],
    rng: random.Random,
) -> list:
    ordered = list(candidates)
    rng.shuffle(ordered)

    def _rank(item):
        ts = last_served.get((scope, key_fn(item)))
        return (ts is not None, ts or "")

    ordered.sort(key=_rank)
    return ordered


def record_served(conn, entries: Iterable[tuple[str, str]], now_iso: str | None = None) -> None:
    pairs = sorted({(scope, ref_id) for scope, ref_id in entries if scope and ref_id})
    if not pairs:
        return
    now_iso = now_iso or clock.to_iso(clock.now_utc())
    with conn:
        conn.executemany(
            """
            INSERT INTO question_history (scope, ref_id, last_served_at, seen_count)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(scope, ref_id) DO UPDATE SET
                last_served_at = excluded.last_served_at,
                seen_count = seen_count + 1
            """,
            [(scope, ref_id, now_iso) for scope, ref_id in pairs],
        )
