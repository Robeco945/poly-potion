"""SM-2-style spaced repetition scheduling."""

from __future__ import annotations

from datetime import datetime, timedelta

from . import clock

GRADES = ("again", "hard", "good", "easy")
MIN_EASE = 1.3
MAX_EASE = 3.5
AGAIN_MINUTES = 10
HARD_MINUTES = 30
EASY_BONUS = 1.3
HARD_FACTOR = 1.2
EASE_AGAIN = -0.20
EASE_HARD = -0.15
EASE_GOOD = 0.0
EASE_EASY = 0.15


def schedule_card(card: dict, grade: str, now: datetime) -> dict:
    """Compute the next SRS state for a card after grading.

    new -> again 10 min | hard 30 min | good 1 day | easy 4 days
    review -> again 10 min (relearning) | hard max(1, 1.2*I) | good I*ease
              (with SM-2 first steps 1, 6 days) | easy max(I+1, I*ease*1.3)
    """
    if grade not in GRADES:
        raise ValueError(f"invalid grade: {grade!r}")
    ease = float(card.get("ease", 2.5))
    interval = float(card.get("interval_days", 0.0))
    reps = int(card.get("reps", 0))
    lapses = int(card.get("lapses", 0))
    state = card.get("state", "new")

    in_learning = state in ("new", "learning", "relearning")

    if grade == "again":
        new_ease = max(MIN_EASE, ease + EASE_AGAIN)
        if state in ("review", "relearning"):
            lapses += 1
        reps = 0
        interval = AGAIN_MINUTES / 1440.0
        new_state = "learning" if state in ("new", "learning") else "relearning"
        due = now + timedelta(minutes=AGAIN_MINUTES)
    elif grade == "hard":
        new_ease = max(MIN_EASE, ease + EASE_HARD)
        if in_learning or reps == 0:
            interval = HARD_MINUTES / 1440.0
            new_state = "learning"
            due = now + timedelta(minutes=HARD_MINUTES)
        else:
            reps += 1
            interval = max(1.0, round(interval * HARD_FACTOR, 2))
            new_state = "review"
            due = now + timedelta(days=interval)
    elif grade == "good":
        new_ease = ease + EASE_GOOD
        if in_learning or reps == 0:
            reps = 1
            interval = 1.0
        elif reps == 1:
            reps = 2
            interval = 6.0
        else:
            reps += 1
            interval = round(interval * ease, 2)
        new_state = "review"
        due = now + timedelta(days=interval)
    else:  # easy
        new_ease = min(MAX_EASE, ease + EASE_EASY)
        if in_learning or reps == 0:
            reps = 1
            interval = 4.0
        else:
            reps += 1
            interval = max(interval + 1.0, round(interval * ease * EASY_BONUS, 2))
        new_state = "review"
        due = now + timedelta(days=interval)

    new_ease = round(new_ease, 4)
    return {
        "ease": new_ease,
        "interval_days": round(interval, 6),
        "due_at": clock.to_iso(due),
        "reps": reps,
        "lapses": lapses,
        "state": new_state,
    }


def card_to_dict(row, literal: str | None = None) -> dict:
    return {
        "id": row["id"],
        "language": row["language"],
        "ref_type": row["ref_type"],
        "ref_id": row["ref_id"],
        "source": row["source"],
        "front": row["front"],
        "back": row["back"],
        "romanization": row["romanization"],
        "literal": literal,
        "audio_text": row["audio_text"],
        "ease": row["ease"],
        "interval_days": row["interval_days"],
        "due_at": row["due_at"],
        "reps": row["reps"],
        "lapses": row["lapses"],
        "state": row["state"],
        "suspended": bool(row["suspended"]),
    }


def _card_literal(conn, row) -> str | None:
    ref_type = row["ref_type"]
    if not row["ref_id"]:
        return None
    if ref_type in ("item", "phrase"):
        item = conn.execute("SELECT literal FROM items WHERE id = ?", (row["ref_id"],)).fetchone()
        return item["literal"] if item is not None else None
    if ref_type == "core_word":
        word = conn.execute("SELECT literal FROM core_words WHERE id = ?", (row["ref_id"],)).fetchone()
        return word["literal"] if word is not None else None
    return None


def due_cards(conn, now: datetime, main_language: str | None = None, limit: int = 50, language: str | None = None) -> list[dict]:
    """Due cards, main language first, then earliest due."""
    now_iso = clock.to_iso(now)
    where = ["suspended = 0", "due_at <= ?"]
    params: list = [now_iso]
    if language:
        where.append("language = ?")
        params.append(language)
    rows = conn.execute(
        f"SELECT * FROM srs_cards WHERE {' AND '.join(where)}", params
    ).fetchall()
    cards = [card_to_dict(r, _card_literal(conn, r)) for r in rows]
    cards.sort(
        key=lambda c: (
            0 if main_language and c["language"] == main_language else 1,
            c["due_at"],
            c["id"],
        )
    )
    if limit is not None:
        cards = cards[:limit]
    return cards


def count_due(conn, now: datetime) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM srs_cards WHERE suspended = 0 AND due_at <= ?",
        (clock.to_iso(now),),
    ).fetchone()
    return int(row["n"])


def apply_grade(conn, card_id: str, grade: str, now: datetime | None = None) -> dict | None:
    """Grade a card, update it, insert a review row and an event. Returns None if unknown."""
    now = now or clock.now_utc()
    row = conn.execute("SELECT * FROM srs_cards WHERE id = ?", (card_id,)).fetchone()
    if row is None:
        return None
    if grade not in GRADES:
        raise ValueError(f"invalid grade: {grade!r}")
    card = card_to_dict(row)
    nxt = schedule_card(card, grade, now)
    now_iso = clock.to_iso(now)
    date = clock.local_date_for(now)
    from . import db as dbmod  # local import to avoid cycles

    with conn:
        conn.execute(
            """
            UPDATE srs_cards
            SET ease = ?, interval_days = ?, due_at = ?, reps = ?, lapses = ?, state = ?, updated_at = ?
            WHERE id = ?
            """,
            (nxt["ease"], nxt["interval_days"], nxt["due_at"], nxt["reps"], nxt["lapses"], nxt["state"], now_iso, card_id),
        )
        cur = conn.execute(
            """
            INSERT INTO srs_reviews
                (card_id, grade, reviewed_at, review_date, prev_ease, prev_interval_days, prev_due_at, prev_state,
                 new_ease, new_interval_days, new_due_at, new_state, language)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                card_id,
                grade,
                now_iso,
                date,
                card["ease"],
                card["interval_days"],
                card["due_at"],
                card["state"],
                nxt["ease"],
                nxt["interval_days"],
                nxt["due_at"],
                nxt["state"],
                card["language"],
            ),
        )
        review_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('srs_graded', ?, ?, ?, 'srs_card', ?, 0, 2, ?)
            """,
            (date, now_iso, card["language"], card_id, dbmod.dumps({"grade": grade, "review_id": review_id})),
        )
    updated_row = conn.execute("SELECT * FROM srs_cards WHERE id = ?", (card_id,)).fetchone()
    updated = card_to_dict(updated_row, _card_literal(conn, updated_row))
    updated["due_at_previous"] = card["due_at"]
    return {"card": updated, "review_id": review_id, "grade": grade}
