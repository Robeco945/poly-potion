"""Tolerant answer grading for exercises (no AI dependency)."""

from __future__ import annotations

import difflib
import re
import unicodedata

NEAR_MISS_THRESHOLD = 0.8
WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    """Case-, punctuation- and whitespace-insensitive form (accents preserved)."""
    text = unicodedata.normalize("NFC", value or "")
    text = text.casefold()
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    chars = []
    for ch in text:
        if ch.isspace():
            chars.append(" ")
        elif unicodedata.category(ch).startswith("P"):
            continue
        elif unicodedata.category(ch) in ("Sk", "So", "Cf"):
            continue
        else:
            chars.append(ch)
    text = "".join(chars)
    return WHITESPACE_RE.sub(" ", text).strip()


def strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def grade_text_answer(user_answer: str, answer: str, alternatives: list[str] | None = None) -> dict:
    """Tolerant text match: case/punctuation/whitespace insensitive, accents hinted."""
    accepted = [answer] + [alt for alt in (alternatives or []) if isinstance(alt, str) and alt.strip()]
    user_norm = normalize_text(user_answer)
    user_plain = strip_accents(user_norm)

    if not user_norm:
        return {"correct": False, "near_miss": False, "accent_hint": False, "matched": None}

    best_ratio = 0.0
    for candidate in accepted:
        cand_norm = normalize_text(candidate)
        if user_norm == cand_norm:
            return {"correct": True, "near_miss": False, "accent_hint": False, "matched": candidate}
        cand_plain = strip_accents(cand_norm)
        if user_plain == cand_plain:
            return {"correct": True, "near_miss": False, "accent_hint": True, "matched": candidate}
        ratio = _similarity(user_plain, cand_plain)
        if ratio > best_ratio:
            best_ratio = ratio

    near = best_ratio >= NEAR_MISS_THRESHOLD and len(user_plain) >= 3
    return {"correct": False, "near_miss": near, "accent_hint": False, "matched": None}


def check_exercise(exercise: dict, user_answer: str) -> dict:
    """Grade an exercise dict (as returned from DB) against a user answer."""
    etype = exercise["type"]
    answer = exercise.get("answer", "")
    alternatives = exercise.get("alternatives") or []
    explanation = exercise.get("explanation") or ""

    if etype == "multiple_choice":
        cleaned = (user_answer or "").strip()
        correct = cleaned == answer.strip()
        return {
            "correct": correct,
            "near_miss": False,
            "accent_hint": False,
            "expected": answer,
            "explanation": explanation,
        }

    if etype == "speak":
        result = grade_text_answer(user_answer, answer, alternatives)
        return {
            **result,
            "expected": answer,
            "explanation": explanation,
        }

    # fill_blank, write_short (and any future tolerant text type)
    result = grade_text_answer(user_answer, answer, alternatives)
    return {
        **result,
        "expected": answer,
        "explanation": explanation,
    }
