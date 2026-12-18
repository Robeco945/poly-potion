"""Phrasebook search, favourites and add/remove SRS cards."""

from __future__ import annotations

from datetime import datetime

from . import clock
from . import db as dbmod
from . import srs
from .errors import ApiError


def _item_row(conn, item_id: str):
    row = conn.execute(
        """
        SELECT i.*, p.title AS pack_title, p.situation AS pack_situation
        FROM items i LEFT JOIN phrase_packs p ON p.id = i.pack_id
        WHERE i.id = ?
        """,
        (item_id,),
    ).fetchone()
    if row is None or row["pack_id"] is None:
        raise ApiError(404, "item_not_found", f"phrasebook item not found: {item_id}")
    return row


def _saved_card_ids(conn) -> set[str]:
    rows = conn.execute("SELECT ref_id FROM srs_cards WHERE ref_type = 'item'").fetchall()
    return {r["ref_id"] for r in rows}


def search(
    conn,
    lang: str | None = None,
    q: str | None = None,
    situation: str | None = None,
    fav: bool = False,
) -> dict:
    if lang:
        exists = conn.execute("SELECT 1 FROM languages WHERE code = ?", (lang,)).fetchone()
        if exists is None:
            raise ApiError(400, "unknown_language", f"unknown language: {lang}")

    sql = """
        SELECT i.*, p.title AS pack_title, p.situation AS pack_situation,
               p.sort_order AS pack_sort_order, l.sort_order AS language_sort_order
        FROM items i
        JOIN phrase_packs p ON p.id = i.pack_id
        JOIN languages l ON l.code = i.language
        WHERE 1 = 1
    """
    params: list = []
    if lang:
        sql += " AND i.language = ?"
        params.append(lang)
    if situation:
        sql += " AND p.situation = ?"
        params.append(situation)
    if fav:
        sql += " AND i.favourite = 1"
    sql += " ORDER BY l.sort_order, l.code, p.sort_order, p.id, i.sort_order, i.id"
    rows = conn.execute(sql, params).fetchall()
    saved = _saved_card_ids(conn)

    needle = (q or "").strip().casefold()
    items = []
    for r in rows:
        tags = dbmod.loads(r["tags"], [])
        if needle:
            haystack = " ".join(
                [
                    r["target"] or "",
                    r["translation"] or "",
                    r["romanization"] or "",
                    r["notes"] or "",
                    r["pack_title"] or "",
                    r["pack_situation"] or "",
                    " ".join(tags),
                ]
            ).casefold()
            if needle not in haystack:
                continue
        items.append(
            {
                "id": r["id"],
                "language": r["language"],
                "kind": r["kind"],
                "target": r["target"],
                "translation": r["translation"],
                "romanization": r["romanization"],
                "literal": r["literal"],
                "audio_text": r["audio_text"],
                "tags": tags,
                "notes": r["notes"],
                "pack_id": r["pack_id"],
                "pack_title": r["pack_title"],
                "situation": r["pack_situation"],
                "favourite": bool(r["favourite"]),
                "saved_to_srs": r["id"] in saved,
                "srs_card_id": f"srs:item:{r['id']}" if r["id"] in saved else None,
            }
        )

    # Situations across the phrasebook (filtered by language only).
    sit_params: list = []
    sit_sql = """
        SELECT p.situation AS situation, COUNT(*) AS count
        FROM items i JOIN phrase_packs p ON p.id = i.pack_id
        WHERE 1 = 1
    """
    if lang:
        sit_sql += " AND i.language = ?"
        sit_params.append(lang)
    sit_sql += " GROUP BY p.situation ORDER BY p.situation"
    situations = [
        {"situation": r["situation"], "count": int(r["count"])}
        for r in conn.execute(sit_sql, sit_params).fetchall()
    ]

    pack_params: list = []
    pack_sql = """
        SELECT p.id, p.language, p.title, p.description, p.situation, p.sort_order,
               (SELECT COUNT(*) FROM items i WHERE i.pack_id = p.id) AS item_count,
               l.sort_order AS language_sort_order
        FROM phrase_packs p JOIN languages l ON l.code = p.language
        WHERE 1 = 1
    """
    if lang:
        pack_sql += " AND p.language = ?"
        pack_params.append(lang)
    if situation:
        pack_sql += " AND p.situation = ?"
        pack_params.append(situation)
    pack_sql += " ORDER BY l.sort_order, p.sort_order, p.id"
    packs = [
        {
            "id": r["id"],
            "language": r["language"],
            "title": r["title"],
            "description": r["description"],
            "situation": r["situation"],
            "item_count": int(r["item_count"]),
        }
        for r in conn.execute(pack_sql, pack_params).fetchall()
    ]

    return {"items": items, "total": len(items), "situations": situations, "packs": packs}


def toggle_save(conn, item_id: str, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    row = _item_row(conn, item_id)
    existing = conn.execute(
        "SELECT * FROM srs_cards WHERE ref_type = 'item' AND ref_id = ?", (item_id,)
    ).fetchone()
    now_iso = clock.to_iso(now)
    if existing is not None:
        with conn:
            conn.execute("DELETE FROM srs_cards WHERE id = ?", (existing["id"],))
        saved = False
        card_id = None
    else:
        card_id = f"srs:item:{item_id}"
        with conn:
            conn.execute(
                """
                INSERT INTO srs_cards
                    (id, language, ref_type, ref_id, source, front, back, romanization, audio_text,
                     ease, interval_days, due_at, reps, lapses, state, suspended, created_at, updated_at)
                VALUES (?, ?, 'item', ?, 'phrasebook', ?, ?, ?, ?, 2.5, 0, ?, 0, 0, 'new', 0, ?, ?)
                """,
                (
                    card_id,
                    row["language"],
                    item_id,
                    row["target"],
                    row["translation"],
                    row["romanization"],
                    row["audio_text"],
                    now_iso,
                    now_iso,
                    now_iso,
                ),
            )
        saved = True
    return {
        "item_id": item_id,
        "saved": saved,
        "saved_to_srs": saved,
        "card_id": card_id,
        "due_count": srs.count_due(conn, now),
    }


def toggle_favourite(conn, item_id: str) -> dict:
    row = _item_row(conn, item_id)
    new_value = 0 if row["favourite"] else 1
    with conn:
        conn.execute(
            "UPDATE items SET favourite = ?, updated_at = ? WHERE id = ?",
            (new_value, dbmod.now_iso(), item_id),
        )
    return {"item_id": item_id, "favourite": bool(new_value)}
