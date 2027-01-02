"""Sentence-level token diff and per-word gap tracking for full-sentence recall.

Every full-sentence check in Build from scratch produces word-level evidence:
matched tokens are right, omitted expected tokens are missed/forgotten, and
expected tokens rewritten as another token are substitutions ("swapped").
The evidence is stored in ``sentence_word_stats`` and feeds a slipping-words
tracker plus weak-first ordering of future sentence practice.
"""

from __future__ import annotations

import difflib
import re

from . import clock
from . import db as dbmod
from . import grading
from .errors import ApiError

TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
DEFAULT_LIST_LIMIT = 50
MAX_LIST_LIMIT = 200


def tokenize(text) -> list[str]:
    if not isinstance(text, str) or not text:
        return []
    return [m.group(0) for m in TOKEN_RE.finditer(text)]


def token_key(token: str) -> str:
    return grading.normalize_text(token)


def _same_token(expected: str, given: str) -> bool:
    exp_key = token_key(expected)
    got_key = token_key(given)
    if not exp_key or not got_key:
        return False
    return exp_key == got_key or grading.strip_accents(exp_key) == grading.strip_accents(got_key)


def _substitution_cost(expected: str, given: str) -> float:
    """Cost of pairing two different tokens in the alignment.

    Missed + extra each cost 1.0 (2.0 together), so pairing is only preferred
    when the words plausibly correspond: short function words (к/в, с/в),
    spelling near misses, or inflected forms sharing most of the stem.
    Unrelated long words stay a separate missing + extra rather than a fake
    substitution.
    """
    exp_key = token_key(expected)
    got_key = token_key(given)
    if len(exp_key) <= 2 and len(got_key) <= 2:
        return 1.4
    ratio = difflib.SequenceMatcher(None, exp_key, got_key).ratio()
    if ratio >= 0.34:
        return 2.0 - 0.9 * ratio
    return 2.2


def _align(expected: list[str], given: list[str]):
    m, n = len(expected), len(given)
    dp = [[0.0] * (n + 1) for _ in range(m + 1)]
    back = [[None] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        dp[i][0] = float(i)
        back[i][0] = "missing"
    for j in range(1, n + 1):
        dp[0][j] = float(j)
        back[0][j] = "extra"
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            e, u = expected[i - 1], given[j - 1]
            if _same_token(e, u):
                diag = dp[i - 1][j - 1]
                op = "correct"
            else:
                diag = dp[i - 1][j - 1] + _substitution_cost(e, u)
                op = "substituted"
            up = dp[i - 1][j] + 1.0
            left = dp[i][j - 1] + 1.0
            if diag <= up and diag <= left:
                dp[i][j] = diag
                back[i][j] = op
            elif up <= left:
                dp[i][j] = up
                back[i][j] = "missing"
            else:
                dp[i][j] = left
                back[i][j] = "extra"
    ops = []
    i, j = m, n
    while i > 0 or j > 0:
        op = back[i][j]
        if op in ("correct", "substituted"):
            ops.append((op, expected[i - 1], given[j - 1]))
            i -= 1
            j -= 1
        elif op == "missing":
            ops.append((op, expected[i - 1], None))
            i -= 1
        else:
            ops.append((op, None, given[j - 1]))
            j -= 1
    ops.reverse()
    return ops


def diff_sentence(target: str, answer: str, *, correct: bool = False) -> dict:
    """Return a token-level diff between the expected target and user answer."""
    expected = tokenize(target)
    given = tokenize(answer)
    if not expected:
        return {
            "expected_tokens": [],
            "user_tokens": given,
            "tokens": [],
            "missing": [],
            "substituted": [],
            "extra": given,
        }
    if correct:
        return {
            "expected_tokens": expected,
            "user_tokens": given,
            "tokens": [{"word": word, "status": "correct"} for word in expected],
            "missing": [],
            "substituted": [],
            "extra": [],
        }
    ops = _align(expected, given)
    tokens = []
    missing: list[str] = []
    substituted: list[dict] = []
    extra: list[str] = []
    for op, exp_word, got_word in ops:
        if op == "correct":
            tokens.append({"word": exp_word, "status": "correct"})
        elif op == "missing":
            tokens.append({"word": exp_word, "status": "missing"})
            missing.append(exp_word)
        elif op == "substituted":
            tokens.append({"word": exp_word, "status": "substituted", "got": got_word})
            substituted.append({"expected": exp_word, "got": got_word})
        else:
            extra.append(got_word)
    return {
        "expected_tokens": expected,
        "user_tokens": given,
        "tokens": tokens,
        "missing": missing,
        "substituted": substituted,
        "extra": extra,
    }


def record_attempt(
    conn,
    language: str,
    target: str,
    translation: str | None,
    answer: str,
    *,
    correct: bool,
    lesson_id: str | None = None,
    now_iso: str | None = None,
) -> dict:
    """Record word-level sentence evidence and return the token diff.

    Blank answers do not record evidence (the UI never submits them); the
    returned diff still explains the expected tokens.
    """
    diff = diff_sentence(target, answer, correct=correct)
    if not isinstance(answer, str) or not answer.strip():
        return diff
    outcomes = diff["tokens"]
    if not outcomes:
        return diff
    now_iso = now_iso or clock.to_iso(clock.now_utc())
    params = []
    for entry in outcomes:
        key = token_key(entry["word"])
        if not key:
            continue
        outcome = entry["status"]
        params.append(
            (
                language,
                key,
                entry["word"],
                1 if outcome == "correct" else 0,
                1 if outcome == "missing" else 0,
                1 if outcome == "substituted" else 0,
                outcome,
                entry.get("got") if outcome == "substituted" else None,
                target,
                translation or "",
                lesson_id or "",
                now_iso,
                now_iso,
            )
        )
    if not params:
        return diff
    with conn:
        conn.executemany(
            """
            INSERT INTO sentence_word_stats (
                language, word_key, display, correct_count, missed_count,
                substituted_count, last_outcome, last_got, last_target,
                last_translation, last_lesson_id, last_seen_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(language, word_key) DO UPDATE SET
                display = excluded.display,
                correct_count = sentence_word_stats.correct_count + excluded.correct_count,
                missed_count = sentence_word_stats.missed_count + excluded.missed_count,
                substituted_count = sentence_word_stats.substituted_count + excluded.substituted_count,
                last_outcome = excluded.last_outcome,
                last_got = excluded.last_got,
                last_target = excluded.last_target,
                last_translation = excluded.last_translation,
                last_lesson_id = excluded.last_lesson_id,
                last_seen_at = excluded.last_seen_at,
                updated_at = excluded.updated_at
            """,
            params,
        )
    return diff


def gap_counts(conn, language: str) -> dict[str, int]:
    """Map normalized word key -> wrong sentence occurrences for gap ordering."""
    rows = conn.execute(
        """
        SELECT word_key, missed_count + substituted_count AS wrong
        FROM sentence_word_stats
        WHERE language = ? AND (missed_count + substituted_count) > 0
        """,
        (language,),
    ).fetchall()
    return {row["word_key"]: int(row["wrong"] or 0) for row in rows}


def gap_score(target: str, gaps: dict[str, int]) -> int:
    if not gaps:
        return 0
    score = 0
    for word in tokenize(target):
        score += gaps.get(token_key(word), 0)
    return score


def _parse_limit(limit_raw) -> int:
    if limit_raw is None:
        return DEFAULT_LIST_LIMIT
    try:
        limit = int(limit_raw)
    except (TypeError, ValueError):
        raise ApiError(
            400, "invalid_limit", f"'limit' must be an integer between 1 and {MAX_LIST_LIMIT}"
        )
    if not 1 <= limit <= MAX_LIST_LIMIT:
        raise ApiError(
            400, "invalid_limit", f"'limit' must be an integer between 1 and {MAX_LIST_LIMIT}"
        )
    return limit


def stats_payload(conn, language: str, *, limit_raw=None, only_mistakes: bool = False) -> dict:
    limit = _parse_limit(limit_raw)
    totals = conn.execute(
        """
        SELECT COUNT(*) AS tracked,
               COALESCE(SUM(CASE WHEN missed_count + substituted_count > 0 THEN 1 ELSE 0 END), 0) AS slipping
        FROM sentence_word_stats WHERE language = ?
        """,
        (language,),
    ).fetchone()
    where = "WHERE language = ?"
    params: list = [language]
    if only_mistakes:
        where += " AND (missed_count + substituted_count) > 0"
    rows = conn.execute(
        f"""
        SELECT * FROM sentence_word_stats {where}
        ORDER BY (missed_count + substituted_count) DESC,
                 CASE WHEN (correct_count + missed_count + substituted_count) > 0
                      THEN CAST(correct_count AS REAL) / (correct_count + missed_count + substituted_count)
                      ELSE 1.0 END ASC,
                 last_seen_at DESC,
                 word_key ASC
        LIMIT ?
        """,
        (*params, limit),
    ).fetchall()
    words = []
    for row in rows:
        correct = int(row["correct_count"] or 0)
        missed = int(row["missed_count"] or 0)
        substituted = int(row["substituted_count"] or 0)
        attempts = correct + missed + substituted
        words.append(
            {
                "word": row["word_key"],
                "display": row["display"],
                "correct": correct,
                "missed": missed,
                "substituted": substituted,
                "wrong": missed + substituted,
                "attempts": attempts,
                "accuracy": round(correct / attempts, 3) if attempts else 0.0,
                "last_outcome": row["last_outcome"],
                "last_got": row["last_got"],
                "last_target": row["last_target"],
                "last_translation": row["last_translation"],
                "last_lesson_id": row["last_lesson_id"],
                "last_seen_at": row["last_seen_at"],
            }
        )
    return {
        "language": language,
        "total": int(totals["tracked"] or 0),
        "slipping": int(totals["slipping"] or 0),
        "limit": limit,
        "only_mistakes": bool(only_mistakes),
        "words": words,
    }


def export_rows(conn) -> list[dict]:
    return dbmod.rows_to_dicts(
        conn.execute(
            "SELECT * FROM sentence_word_stats ORDER BY language, word_key"
        ).fetchall()
    )
