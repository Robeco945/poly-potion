"""Cyrillic alphabet drills, grading and XP/minutes completion."""

from __future__ import annotations

import math
import random
from datetime import datetime

from . import clock
from . import db as dbmod
from . import grading
from . import progress
from .errors import ApiError
from .settings import get_settings

QUIZ_TYPES = ("letter_latin", "latin_letter", "word_letter", "case_sound")
QUIZ_MODES = ("mixed", "letters", "cases")
MODE_TYPE_ORDER = {
    "mixed": ["letter_latin", "latin_letter", "word_letter", "case_sound"],
    "letters": ["letter_latin", "latin_letter", "word_letter"],
    "cases": ["case_sound"],
}
XP_PER_CORRECT = 3
MINUTE_PER_QUESTION = 0.2
MIN_CREDITED_MINUTES = 1.0
MAX_CREDITED_MINUTES = 60.0


def _require_lang(conn, lang) -> str:
    if not isinstance(lang, str) or lang == "":
        raise ApiError(400, "invalid_lang", "'lang' is required")
    row = conn.execute("SELECT code FROM languages WHERE code = ?", (lang,)).fetchone()
    if row is None:
        raise ApiError(400, "unknown_language", f"unknown language: {lang}")
    return lang


def _parse_int(raw, code: str, message: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        raise ApiError(400, code, message)
    if isinstance(raw, int):
        return raw
    try:
        return int(raw.strip())
    except (TypeError, ValueError):
        raise ApiError(400, code, message)


def _json_list(value) -> list:
    parsed = dbmod.loads(value, [])
    return parsed if isinstance(parsed, list) else []


def _letter_from_row(row) -> dict:
    return {
        "id": row["id"],
        "language": row["lang"],
        "lang": row["lang"],
        "sort_order": row["sort_order"],
        "upper": row["upper"],
        "lower": row["lower"],
        "name": row["name"],
        "pronunciation": row["pronunciation"],
        "latin": row["latin"],
        "note": row["note"] if row["note"] else None,
        "words": _json_list(row["words"]),
        "cases": _json_list(row["cases"]),
    }


def _load_letters(conn, lang: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM alphabet_letters WHERE lang = ? ORDER BY sort_order, id", (lang,)
    ).fetchall()
    return [_letter_from_row(row) for row in rows]


def _letter_public(letter: dict) -> dict:
    return {
        "id": letter["id"],
        "sort_order": letter["sort_order"],
        "upper": letter["upper"],
        "lower": letter["lower"],
        "name": letter["name"],
        "pronunciation": letter["pronunciation"],
        "latin": letter["latin"],
        "note": letter["note"],
        "words": letter["words"],
        "cases": letter["cases"],
    }


def _display(letter: dict) -> str:
    return f"{letter.get('upper', '')}{letter.get('lower', '')}"


def alphabet_payload(conn, lang) -> dict:
    lang = _require_lang(conn, lang)
    letters = _load_letters(conn, lang)
    available = bool(letters)
    title = ""
    note = ""
    special_notes: list = []
    if available:
        meta_row = conn.execute(
            "SELECT * FROM alphabet_meta WHERE lang = ?", (lang,)
        ).fetchone()
        if meta_row is not None:
            title = meta_row["title"] or ""
            note = meta_row["note"] or ""
            special_notes = _json_list(meta_row["special_notes"])
    return {
        "lang": lang,
        "available": available,
        "title": title,
        "note": note,
        "special_notes": special_notes,
        "letters": [_letter_public(letter) for letter in letters],
        "counts": {
            "letters": len(letters),
            "words": sum(len(letter["words"]) for letter in letters),
            "cases": sum(len(letter["cases"]) for letter in letters),
        },
    }


def _allocate(mode: str, count: int) -> dict[str, int]:
    order = MODE_TYPE_ORDER[mode]
    base, remainder = divmod(count, len(order))
    return {qtype: base + (1 if idx < remainder else 0) for idx, qtype in enumerate(order)}


def _pick_distinct(correct: str, candidates: list[str], need: int = 3) -> list[str]:
    seen = {grading.normalize_text(correct)}
    chosen: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        norm = grading.normalize_text(candidate)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        chosen.append(candidate)
        if len(chosen) >= need:
            break
    return chosen


def _options(correct: str, distractors: list[str], rng: random.Random) -> dict[str, str]:
    values = [correct] + distractors
    rng.shuffle(values)
    return {"a": values[0], "b": values[1], "c": values[2], "d": values[3]}


def _pool_error(lang: str, detail: str) -> ApiError:
    return ApiError(
        409, "alphabet_pool_too_small", f"alphabet quiz pool too small for {lang}: {detail}"
    )


def _build_letter_latin(lang: str, letters: list[dict], letter: dict, rng: random.Random) -> dict:
    others = [item for item in letters if item["id"] != letter["id"]]
    rng.shuffle(others)
    distractors = _pick_distinct(letter["latin"], [item["latin"] for item in others], 3)
    if len(distractors) < 3:
        raise _pool_error(lang, "need 4 distinct letters with distinct latin values")
    return {
        "qid": f"letter_latin:{letter['id']}",
        "ref_id": letter["id"],
        "type": "letter_latin",
        "prompt": {"letter": _display(letter), "name": letter["name"]},
        "options": _options(letter["latin"], distractors, rng),
    }


def _build_latin_letter(lang: str, letters: list[dict], letter: dict, rng: random.Random) -> dict:
    display = _display(letter)
    others = [item for item in letters if item["id"] != letter["id"]]
    rng.shuffle(others)
    distractors = _pick_distinct(display, [_display(item) for item in others], 3)
    if len(distractors) < 3:
        raise _pool_error(lang, "need 4 distinct letters with distinct displays")
    return {
        "qid": f"latin_letter:{letter['id']}",
        "ref_id": letter["id"],
        "type": "latin_letter",
        "prompt": {"latin": letter["latin"]},
        "options": _options(display, distractors, rng),
    }


def _build_word_letter(lang: str, letters: list[dict], letter: dict, rng: random.Random) -> dict:
    words = letter.get("words") or []
    if not words:
        raise _pool_error(lang, f"letter {letter['id']} has no example words")
    # Deterministic correct option: the owning letter's first example word.
    # Grading for word_letter expects exactly this target.
    correct = words[0].get("target", "")
    own_targets = {
        grading.normalize_text(word.get("target", ""))
        for word in words
        if isinstance(word.get("target"), str)
    }
    candidates: list[str] = []
    for other in letters:
        if other["id"] == letter["id"]:
            continue
        for word in other.get("words") or []:
            target = word.get("target", "")
            if grading.normalize_text(target) in own_targets:
                continue
            candidates.append(target)
    rng.shuffle(candidates)
    lower_cf = letter.get("lower", "").casefold()

    def _contains_letter(target: str) -> bool:
        return bool(lower_cf) and lower_cf in target.casefold()

    candidates.sort(key=_contains_letter)
    distractors = _pick_distinct(correct, candidates, 3)
    if len(distractors) < 3:
        raise _pool_error(lang, "need 4 distinct example words for word_letter")
    return {
        "qid": f"word_letter:{letter['id']}",
        "ref_id": letter["id"],
        "type": "word_letter",
        "prompt": {"letter": _display(letter)},
        "options": _options(correct, distractors, rng),
    }


def _build_case_sound(
    lang: str,
    letters: list[dict],
    all_cases: list[tuple[dict, dict]],
    letter: dict,
    case: dict,
    rng: random.Random,
) -> dict:
    expected = case.get("sound", "")
    case_sounds: list[str] = []
    for _, other_case in all_cases:
        if other_case.get("id") == case.get("id"):
            continue
        case_sounds.append(other_case.get("sound", ""))
    rng.shuffle(case_sounds)
    letter_latins = [item.get("latin", "") for item in letters if item.get("id") != letter.get("id")]
    rng.shuffle(letter_latins)
    distractors = _pick_distinct(expected, case_sounds + letter_latins, 3)
    if len(distractors) < 3:
        raise _pool_error(lang, "need 4 distinct sound options for case_sound")
    example = case.get("example") or {}
    return {
        "qid": f"case_sound:{case.get('id', '')}",
        "ref_id": case.get("id", ""),
        "type": "case_sound",
        "prompt": {
            "sentence": example.get("target", ""),
            "romanization": example.get("romanization", ""),
            "letter": _display(letter),
        },
        "options": _options(expected, distractors, rng),
    }


def _all_cases(letters: list[dict]) -> list[tuple[dict, dict]]:
    entries: list[tuple[dict, dict]] = []
    seen: set[str] = set()
    for letter in letters:
        for case in letter.get("cases") or []:
            case_id = case.get("id")
            if not isinstance(case_id, str) or case_id in seen:
                continue
            seen.add(case_id)
            entries.append((letter, case))
    return entries


def quiz_payload(conn, lang, count_raw=None, mode_raw=None, seed_raw=None) -> dict:
    lang = _require_lang(conn, lang)
    if count_raw is None:
        count = 10
    else:
        count = _parse_int(count_raw, "invalid_count", "'count' must be an integer between 1 and 20")
        if not 1 <= count <= 20:
            raise ApiError(400, "invalid_count", "'count' must be an integer between 1 and 20")
    if mode_raw is None:
        mode = "mixed"
    else:
        if not isinstance(mode_raw, str) or mode_raw not in QUIZ_MODES:
            raise ApiError(400, "invalid_mode", "'mode' must be one of: mixed, letters, cases")
        mode = mode_raw
    if seed_raw is None:
        seed = random.SystemRandom().randint(0, 2**31 - 1)
    else:
        seed = _parse_int(seed_raw, "invalid_seed", "'seed' must be an integer")

    rng = random.Random(seed)
    letters = _load_letters(conn, lang)
    all_cases = _all_cases(letters)
    needed = _allocate(mode, count)
    letter_needed = (
        needed.get("letter_latin", 0)
        + needed.get("latin_letter", 0)
        + needed.get("word_letter", 0)
    )
    case_needed = needed.get("case_sound", 0)
    if letter_needed and len(letters) < letter_needed:
        raise _pool_error(
            lang, f"need {letter_needed} distinct letters, found {len(letters)}"
        )
    if case_needed and len(all_cases) < case_needed:
        raise _pool_error(
            lang, f"need {case_needed} distinct contextual cases, found {len(all_cases)}"
        )

    shuffled_letters = list(letters)
    rng.shuffle(shuffled_letters)
    cursor = 0
    questions: list[dict] = []
    for qtype in ("letter_latin", "latin_letter", "word_letter"):
        amount = needed.get(qtype, 0)
        selected = shuffled_letters[cursor : cursor + amount]
        cursor += amount
        for letter in selected:
            if qtype == "letter_latin":
                questions.append(_build_letter_latin(lang, letters, letter, rng))
            elif qtype == "latin_letter":
                questions.append(_build_latin_letter(lang, letters, letter, rng))
            else:
                questions.append(_build_word_letter(lang, letters, letter, rng))

    if case_needed:
        shuffled_cases = list(all_cases)
        rng.shuffle(shuffled_cases)
        for letter, case in shuffled_cases[:case_needed]:
            questions.append(_build_case_sound(lang, letters, all_cases, letter, case, rng))

    rng.shuffle(questions)
    return {
        "lang": lang,
        "mode": mode,
        "count": len(questions),
        "seed": seed,
        "questions": questions,
    }


def _letter_feedback(letter: dict) -> dict:
    words = letter.get("words") or []
    return {
        "id": letter["id"],
        "upper": letter["upper"],
        "lower": letter["lower"],
        "name": letter["name"],
        "latin": letter["latin"],
        "pronunciation": letter["pronunciation"],
        "audio_text": letter["lower"],
        "example_word": words[0] if words else None,
    }


def _find_case(letters: list[dict], case_id: str):
    for letter in letters:
        for case in letter.get("cases") or []:
            if case.get("id") == case_id:
                return letter, case
    return None


def check_answer(conn, body) -> dict:
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    lang = _require_lang(conn, body.get("lang"))
    qtype = body.get("type")
    if qtype not in QUIZ_TYPES:
        raise ApiError(
            400,
            "invalid_type",
            "'type' must be one of: letter_latin, latin_letter, word_letter, case_sound",
        )
    ref_id = body.get("ref_id")
    if not isinstance(ref_id, str) or ref_id.strip() == "":
        raise ApiError(400, "invalid_ref", "'ref_id' must be a non-empty string")
    choice = body.get("choice_text")
    if not isinstance(choice, str):
        raise ApiError(400, "invalid_choice", "'choice_text' must be a string")

    letters = _load_letters(conn, lang)
    letters_by_id = {letter["id"]: letter for letter in letters}
    if qtype in ("letter_latin", "latin_letter", "word_letter"):
        letter = letters_by_id.get(ref_id)
        if letter is None:
            raise ApiError(404, "alphabet_ref_not_found", f"alphabet letter not found: {ref_id}")
        letter_fb = _letter_feedback(letter)
        if qtype == "letter_latin":
            expected = letter["latin"]
            correct = grading.normalize_text(choice) == grading.normalize_text(expected)
            return {
                "correct": correct,
                "expected": expected,
                "letter": letter_fb,
                "audio_text": letter["lower"],
            }
        if qtype == "latin_letter":
            expected = _display(letter)
            correct = grading.normalize_text(choice) == grading.normalize_text(expected)
            return {
                "correct": correct,
                "expected": expected,
                "letter": letter_fb,
                "audio_text": letter["lower"],
            }
        words = letter.get("words") or []
        expected_word = words[0] if words else None
        expected = expected_word.get("target", "") if expected_word else ""
        choice_norm = grading.normalize_text(choice)
        correct = (
            expected_word is not None
            and bool(expected)
            and choice_norm == grading.normalize_text(expected)
        )
        response = {
            "correct": correct,
            "expected": expected,
            "letter": letter_fb,
            "audio_text": expected,
        }
        if expected_word is not None:
            response["word"] = expected_word
        return response

    found = _find_case(letters, ref_id)
    if found is None:
        raise ApiError(404, "alphabet_ref_not_found", f"alphabet case not found: {ref_id}")
    letter, case = found
    expected = case.get("sound", "")
    correct = grading.normalize_text(choice) == grading.normalize_text(expected)
    example = case.get("example") or {}
    return {
        "correct": correct,
        "expected": expected,
        "letter": _letter_feedback(letter),
        "case": {
            "context": case.get("context", ""),
            "rule": case.get("rule", ""),
            "sound": expected,
            "example": example,
        },
        "explanation": case.get("rule", ""),
        "audio_text": example.get("target", ""),
    }


def complete_quiz(conn, body, now: datetime | None = None) -> dict:
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    lang = _require_lang(conn, body.get("lang"))
    total = body.get("total")
    if isinstance(total, bool) or not isinstance(total, int) or not 1 <= total <= 50:
        raise ApiError(400, "invalid_total", "'total' must be an integer between 1 and 50")
    correct = body.get("correct")
    if isinstance(correct, bool) or not isinstance(correct, int) or not 0 <= correct <= total:
        raise ApiError(400, "invalid_correct", "'correct' must be an integer between 0 and total")
    seconds_raw = body.get("seconds")
    seconds: float | None = None
    if seconds_raw is not None:
        if isinstance(seconds_raw, bool) or not isinstance(seconds_raw, (int, float)):
            raise ApiError(400, "invalid_seconds", "'seconds' must be a number between 5 and 3600")
        try:
            seconds_value = float(seconds_raw)
        except (OverflowError, ValueError):
            raise ApiError(400, "invalid_seconds", "'seconds' must be a number between 5 and 3600")
        if not math.isfinite(seconds_value) or not 5 <= seconds_value <= 3600:
            raise ApiError(400, "invalid_seconds", "'seconds' must be a number between 5 and 3600")
        seconds = seconds_value

    now = now or clock.now_utc()
    date = clock.local_date_for(now)
    now_iso = clock.to_iso(now)
    xp_gained = correct * XP_PER_CORRECT
    raw_minutes = (seconds / 60.0) if seconds is not None else (total * MINUTE_PER_QUESTION)
    minutes_credited = round(
        min(MAX_CREDITED_MINUTES, max(MIN_CREDITED_MINUTES, raw_minutes)), 1
    )
    event_payload = {
        "total": total,
        "correct": correct,
        "seconds": seconds_raw,
        "minutes_credited": minutes_credited,
        "xp_gained": xp_gained,
    }
    with conn:
        conn.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('alphabet_quiz_completed', ?, ?, ?, 'alphabet_quiz', NULL, ?, ?, ?)
            """,
            (
                date,
                now_iso,
                lang,
                minutes_credited,
                xp_gained,
                dbmod.dumps(event_payload),
            ),
        )
    settings = get_settings(conn)
    minutes_today = progress.minutes_on(conn, date)
    goal = settings["daily_minutes"]
    return {
        "xp_gained": xp_gained,
        "minutes_credited": minutes_credited,
        "correct": correct,
        "total": total,
        "streak": progress.streak_info(conn, date),
        "daily_goal": {
            "minutes_today": minutes_today,
            "goal": goal,
            "met": minutes_today >= goal,
        },
    }
