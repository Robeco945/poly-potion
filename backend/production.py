"""Per-lesson production drill ("Build from scratch"): English prompt → typed target."""

from __future__ import annotations

import math
import random
from datetime import datetime

from . import clock
from . import db as dbmod
from . import drills
from . import grading
from . import lessons
from . import mastery
from . import progress
from . import quiz_history
from . import sentence_words
from .core import (
    MAX_CREDITED_MINUTES,
    MIN_CREDITED_MINUTES,
    MINUTE_PER_QUESTION,
    XP_PER_CORRECT,
    _parse_int,
)
from .errors import ApiError
from .languages import get_profile
from .settings import get_settings

PRODUCTION_SIZE = 10
MAX_SENTENCE_QUESTIONS = 5
PRODUCTION_TYPES = ("produce_word", "produce_sentence")


def _unlocked_lesson(conn, lesson_id: str) -> dict:
    return drills._unlocked_lesson(conn, lesson_id)


def production_stats(conn, lesson_id: str) -> dict | None:
    row = conn.execute(
        "SELECT attempts, best, last_score, last_at, best_pct, last_total FROM lesson_production_stats WHERE lesson_id = ?",
        (lesson_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "attempts": int(row["attempts"]),
        "best": int(row["best"]),
        "last_score": int(row["last_score"]),
        "last_at": row["last_at"],
        "best_pct": int(row["best_pct"]) if row["best_pct"] is not None else None,
        "last_total": int(row["last_total"]) if row["last_total"] is not None else None,
    }


def _nonempty(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _lesson_dialogue_lines(conn, lesson: dict) -> list[dict]:
    """Dialogue lines for a lesson, using the same pack fallback as lesson detail."""
    lesson_id = lesson["id"]
    dialogue_rows = conn.execute(
        "SELECT id FROM dialogues WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)
    ).fetchall()
    if not dialogue_rows and lesson.get("pack_id"):
        dialogue_rows = conn.execute(
            "SELECT id FROM dialogues WHERE pack_id = ? ORDER BY sort_order, id", (lesson["pack_id"],)
        ).fetchall()
    lines: list[dict] = []
    for dialogue in dialogue_rows:
        lines.extend(
            dbmod.rows_to_dicts(
                conn.execute(
                    "SELECT * FROM dialogue_lines WHERE dialogue_id = ? ORDER BY seq", (dialogue["id"],)
                ).fetchall()
            )
        )
    return lines


def _word_questions(conn, lesson: dict) -> list[dict]:
    questions = []
    for item in lessons._lesson_items(conn, lesson):
        if not _nonempty(item.get("target")) or not _nonempty(item.get("translation")):
            continue
        questions.append(
            {
                "id": f"produce_word:{item['id']}",
                "type": "produce_word",
                "ref_id": item["id"],
                "prompt": {"translation": item["translation"]},
                "target": item["target"],
            }
        )
    return questions


def _sentence_questions(conn, lesson: dict) -> list[dict]:
    questions = []
    for point in drills._lesson_grammar(conn, lesson["id"]):
        for index, example in enumerate(point["examples"]):
            if not isinstance(example, dict):
                continue
            if not _nonempty(example.get("target")) or not _nonempty(example.get("translation")):
                continue
            questions.append(
                {
                    "id": f"produce_sentence:grammar:{point['id']}:{index}",
                    "type": "produce_sentence",
                    "ref_id": f"{point['id']}:{index}",
                    "prompt": {"translation": example["translation"]},
                    "target": example["target"],
                }
            )
    for line in _lesson_dialogue_lines(conn, lesson):
        if not _nonempty(line.get("target")) or not _nonempty(line.get("translation")):
            continue
        questions.append(
            {
                "id": f"produce_sentence:dialogue:{line['id']}",
                "type": "produce_sentence",
                "ref_id": f"dialogue:{line['id']}",
                "prompt": {"translation": line["translation"]},
                "target": line["target"],
            }
        )
    return questions


def _dedupe_candidates(candidates: list[dict], seen_targets: set, seen_prompts: set) -> list[dict]:
    """Skip candidates whose normalized target or English prompt was already taken."""
    unique = []
    for candidate in candidates:
        target_key = grading.normalize_text(candidate["target"])
        prompt_key = grading.normalize_text(candidate["prompt"]["translation"])
        if not target_key or not prompt_key:
            continue
        if target_key in seen_targets or prompt_key in seen_prompts:
            continue
        seen_targets.add(target_key)
        seen_prompts.add(prompt_key)
        unique.append(candidate)
    return unique


def _public_question(candidate: dict) -> dict:
    return {key: candidate[key] for key in ("id", "type", "ref_id", "prompt")}


def _history_key(q: dict) -> str:
    if q["type"] == "produce_word":
        return f"item:{q['ref_id']}"
    return q["id"][len("produce_sentence:") :]


def production_payload(conn, lesson_id: str, seed_raw=None, count_raw=None) -> dict:
    lesson = _unlocked_lesson(conn, lesson_id)
    if seed_raw is None:
        seed = random.SystemRandom().randint(0, 2**31 - 1)
    else:
        seed = _parse_int(seed_raw, "invalid_seed", "'seed' must be an integer")
    count = drills._parse_count(count_raw)
    rng = random.Random(seed)

    # Dedupe before composition: sentences take priority, then words; a
    # candidate repeating an earlier normalized target or English prompt is
    # skipped so a run never asks the same thing twice.
    seen_targets: set[str] = set()
    seen_prompts: set[str] = set()
    sentences = _dedupe_candidates(_sentence_questions(conn, lesson), seen_targets, seen_prompts)
    words = _dedupe_candidates(_word_questions(conn, lesson), seen_targets, seen_prompts)
    if not words and not sentences:
        raise ApiError(409, "production_pool_empty", f"lesson {lesson_id} has no producible content")

    scope = f"production:{lesson_id}"
    if seed_raw is not None:
        rng.shuffle(words)
        rng.shuffle(sentences)
    else:
        hist = quiz_history.fetch_last_served(conn, {scope})
        sentences = quiz_history.order_by_recency(sentences, scope, _history_key, hist, rng)
        gaps = sentence_words.gap_counts(conn, lesson["language"])
        if gaps:
            sentences.sort(key=lambda q: -sentence_words.gap_score(q["target"], gaps))
        mmap = mastery.fetch_map(conn, lesson["language"], ("item",))
        words = mastery.order_candidates(
            words, mmap, rng, key_fn=lambda q: ("item", q["ref_id"])
        )

    s_target = min(len(sentences), count // 2)
    w_count = min(len(words), count - s_target)
    leftover = count - s_target - w_count
    s_count = s_target + min(leftover, len(sentences) - s_target)
    chosen = words[:w_count] + sentences[:s_count]
    if len(chosen) < count:
        chosen += words[w_count : w_count + (count - len(chosen))]
    rng.shuffle(chosen)
    if seed_raw is None:
        sentence_keys = [
            (scope, _history_key(q)) for q in chosen if q["type"] == "produce_sentence"
        ]
        quiz_history.record_served(conn, sentence_keys)
        word_entries = [
            ("item", q["ref_id"], lesson["language"])
            for q in chosen
            if q["type"] == "produce_word"
        ]
        with conn:
            mastery.record_served(conn, word_entries)
    return {
        "lesson_id": lesson_id,
        "language": lesson["language"],
        "seed": seed,
        "total": len(chosen),
        "questions": [_public_question(q) for q in chosen],
    }


def _pinyin_form(value) -> str:
    """Pinyin comparison form: case/punctuation-insensitive, tone marks and spaces ignored."""
    if not isinstance(value, str):
        return ""
    text = grading.strip_accents(grading.normalize_text(value))
    # "v" is a common keyboard stand-in for "ü" in pinyin (lvyou == lüyou).
    return "".join(ch for ch in text if not ch.isspace() and ch != "'").replace("v", "u")


def _grade(answer: str, target: str, language: str, romanization) -> dict:
    graded = grading.grade_text_answer(answer, target)
    correct = graded["correct"]
    near_miss = graded["near_miss"]
    accent_hint = graded["accent_hint"]
    pinyin_accepted = False
    translit_accepted = False
    profile = get_profile(language)
    # zh typed answers accept Hanzi OR pinyin (tone marks optional, spaces flexible),
    # because typing Hanzi needs an IME; ru/uk accept Latin transliteration because
    # a Cyrillic keyboard may not be available; other languages require their script.
    if not correct and profile is not None and profile.accepts_pinyin and _nonempty(romanization):
        user_pinyin = _pinyin_form(answer)
        stored_pinyin = _pinyin_form(romanization)
        if user_pinyin and stored_pinyin and user_pinyin == stored_pinyin:
            correct = True
            near_miss = False
            accent_hint = False
            pinyin_accepted = True
        elif user_pinyin and stored_pinyin and not near_miss:
            near_miss = grading.grade_text_answer(user_pinyin, stored_pinyin)["near_miss"]
    elif (
        not correct
        and profile is not None
        and profile.accepts_latin_translit
        and _nonempty(romanization)
    ):
        if grading.translit_match(answer, romanization):
            correct = True
            near_miss = False
            accent_hint = False
            translit_accepted = True
    return {
        "correct": correct,
        "near_miss": near_miss,
        "accent_hint": accent_hint,
        "pinyin": pinyin_accepted,
        "translit": translit_accepted,
    }


def _response(result: dict, **fields) -> dict:
    response = {
        "correct": result["correct"],
        "expected": fields.pop("expected"),
        "target": fields.pop("target"),
        "translation": fields.pop("translation"),
        "literal": fields.pop("literal"),
        "romanization": fields.pop("romanization"),
        "audio_text": fields.pop("audio_text"),
        "explanation": fields.pop("explanation"),
        "near_miss": result["near_miss"],
        "accent_hint": result["accent_hint"],
        "source": fields.pop("source"),
    }
    response.update(fields)
    if result.get("pinyin"):
        response["pinyin"] = True
    if result.get("translit"):
        response["translit"] = True
    return response


def grade_word_item(item: dict, answer: str, language: str) -> dict:
    result = _grade(answer, item["target"], language, item.get("romanization"))
    return _response(
        result,
        expected=item["target"],
        target=item["target"],
        translation=item["translation"],
        literal=item.get("literal"),
        romanization=item.get("romanization"),
        audio_text=item.get("audio_text") or item["target"],
        explanation=item.get("notes") or item.get("literal") or "",
        source="item",
    )


def _check_word(conn, lesson: dict, ref_id: str, answer: str) -> dict:
    item = next((i for i in lessons._lesson_items(conn, lesson) if i["id"] == ref_id), None)
    if item is None or not _nonempty(item.get("target")):
        raise ApiError(404, "production_ref_not_found", f"production item not found: {ref_id}")
    return grade_word_item(item, answer, lesson["language"])


def _split_grammar_ref(ref_id: str):
    point_id, sep, index_raw = ref_id.rpartition(":")
    if not sep or not point_id or not (index_raw.isascii() and index_raw.isdigit()):
        return None
    return point_id, int(index_raw)


def _check_sentence(conn, lesson: dict, ref_id: str, answer: str) -> dict:
    if ref_id.startswith("dialogue:"):
        line_id = ref_id[len("dialogue:") :]
        line = next((l for l in _lesson_dialogue_lines(conn, lesson) if l["id"] == line_id), None)
        if line is None or not _nonempty(line.get("target")):
            raise ApiError(404, "production_ref_not_found", f"production dialogue line not found: {ref_id}")
        result = _grade(answer, line["target"], lesson["language"], line.get("romanization"))
        response = _response(
            result,
            expected=line["target"],
            target=line["target"],
            translation=line["translation"],
            literal=line.get("literal"),
            romanization=line.get("romanization"),
            audio_text=line.get("audio_text") or line["target"],
            explanation=line.get("notes") or line.get("literal") or "",
            source="dialogue",
        )
        response["word_diff"] = sentence_words.record_attempt(
            conn,
            lesson["language"],
            line["target"],
            line.get("translation"),
            answer,
            correct=result["correct"],
            lesson_id=lesson["id"],
        )
        return response

    parsed = _split_grammar_ref(ref_id)
    if parsed is None:
        raise ApiError(404, "production_ref_not_found", f"production grammar example not found: {ref_id}")
    point_id, index = parsed
    point = next((p for p in drills._lesson_grammar(conn, lesson["id"]) if p["id"] == point_id), None)
    if point is None or index >= len(point["examples"]):
        raise ApiError(404, "production_ref_not_found", f"production grammar example not found: {ref_id}")
    example = point["examples"][index]
    if not isinstance(example, dict) or not _nonempty(example.get("target")):
        raise ApiError(404, "production_ref_not_found", f"production grammar example not found: {ref_id}")
    result = _grade(answer, example["target"], lesson["language"], example.get("romanization"))
    response = _response(
        result,
        expected=example["target"],
        target=example["target"],
        translation=example.get("translation") or "",
        literal=example.get("literal"),
        romanization=example.get("romanization"),
        audio_text=example.get("audio_text") or example["target"],
        explanation=point["explanation"],
        source="grammar",
        grammar_id=point["id"],
        title=point["title"],
    )
    response["word_diff"] = sentence_words.record_attempt(
        conn,
        lesson["language"],
        example["target"],
        example.get("translation"),
        answer,
        correct=result["correct"],
        lesson_id=lesson["id"],
    )
    return response


def check_production(conn, lesson_id: str, body) -> dict:
    lesson = _unlocked_lesson(conn, lesson_id)
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    qtype = body.get("type")
    if qtype not in PRODUCTION_TYPES:
        raise ApiError(400, "invalid_type", "'type' must be one of: produce_word, produce_sentence")
    ref_id = body.get("ref_id")
    if not isinstance(ref_id, str) or ref_id.strip() == "":
        raise ApiError(400, "invalid_ref", "'ref_id' must be a non-empty string")
    answer = body.get("answer")
    if not isinstance(answer, str):
        raise ApiError(400, "invalid_answer", "'answer' must be a string")
    if body.get("seed") is not None:
        _parse_int(body.get("seed"), "invalid_seed", "'seed' must be an integer")

    if qtype == "produce_word":
        return _check_word(conn, lesson, ref_id, answer)
    return _check_sentence(conn, lesson, ref_id, answer)


def complete_production(conn, lesson_id: str, body, now: datetime | None = None) -> dict:
    lesson = _unlocked_lesson(conn, lesson_id)
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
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

    validated_results = None
    if body.get("results") is not None:
        validated_results = mastery.validate_results(
            conn, body["results"], total=total, lang=lesson["language"], allowed_kinds=("item",)
        )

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
    stats_row = conn.execute(
        "SELECT attempts, best, best_pct FROM lesson_production_stats WHERE lesson_id = ?", (lesson_id,)
    ).fetchone()
    prev_best = int(stats_row["best"]) if stats_row is not None else None
    prev_best_pct = (
        int(stats_row["best_pct"])
        if stats_row is not None and stats_row["best_pct"] is not None
        else None
    )
    prev_attempts = int(stats_row["attempts"]) if stats_row is not None else 0
    pct = int(100 * correct / total + 0.5)
    best_pct = pct if prev_best_pct is None else max(prev_best_pct, pct)
    is_new_best = prev_best_pct is None or pct > prev_best_pct
    with conn:
        conn.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('lesson_production_completed', ?, ?, ?, 'lesson_production', ?, ?, ?, ?)
            """,
            (
                date,
                now_iso,
                lesson["language"],
                lesson_id,
                minutes_credited,
                xp_gained,
                dbmod.dumps(event_payload),
            ),
        )
        if stats_row is None:
            conn.execute(
                """
                INSERT INTO lesson_production_stats
                    (lesson_id, attempts, best, last_score, last_at, best_pct, last_total)
                VALUES (?, 1, ?, ?, ?, ?, ?)
                """,
                (lesson_id, correct, correct, now_iso, best_pct, total),
            )
        else:
            conn.execute(
                """
                UPDATE lesson_production_stats
                SET attempts = attempts + 1, best = MAX(best, ?), last_score = ?, last_at = ?,
                    best_pct = ?, last_total = ?
                WHERE lesson_id = ?
                """,
                (correct, correct, now_iso, best_pct, total, lesson_id),
            )
        if validated_results is not None:
            mastery.record_results(conn, validated_results, lesson["language"], now_iso)
    settings = get_settings(conn)
    minutes_today = progress.minutes_on(conn, date)
    goal = settings["daily_minutes"]
    best = correct if prev_best is None else max(prev_best, correct)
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
        "best": best,
        "best_pct": best_pct,
        "last_total": total,
        "attempts": prev_attempts + 1,
        "is_new_best": is_new_best,
    }
