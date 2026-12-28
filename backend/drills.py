"""Per-lesson dynamic drills: fresh question generation, grading, completion and stats."""

from __future__ import annotations

import math
import random
from datetime import datetime

from . import clock
from . import db as dbmod
from . import english_meaning
from . import grading
from . import lessons
from . import mastery
from . import progress
from . import quiz_history
from .core import (
    MAX_CREDITED_MINUTES,
    MIN_CREDITED_MINUTES,
    MINUTE_PER_QUESTION,
    XP_PER_CORRECT,
    _options,
    _parse_int,
    _pick_distinct,
)
from .errors import ApiError
from .languages import all_profiles, get_profile
from .sessions import public_exercise_payload
from .settings import get_settings

DRILL_SIZE = 10
MAX_GRAMMAR_QUESTIONS = 2
MAX_EXERCISE_QUESTIONS = 3
DRILLABLE_EXERCISE_TYPES = ("multiple_choice", "fill_blank", "write_short")
DRILL_QUESTION_TYPES = ("meaning_mc", "word_mc", "typed_recall", "grammar_mc", "exercise")
DRILL_MODES = ("mixed", "type_meaning", "type_target")
GRAMMAR_DIRECTIONS = ("t2e", "e2t")
# Hanzi needs an IME to type, so languages without typed recall stay MC-only.
TYPED_RECALL_EXCLUDED_LANGS = {
    profile.code for profile in all_profiles() if not profile.typed_recall_allowed
}


def _typed_recall_allowed(lang: str) -> bool:
    profile = get_profile(lang)
    return True if profile is None else profile.typed_recall_allowed


def _unlocked_lesson(conn, lesson_id: str) -> dict:
    lesson = lessons._lesson_or_404(conn, lesson_id)
    state = lessons._state_for(conn, lesson)
    if state["locked"]:
        raise ApiError(403, "lesson_locked", "complete the previous lesson to unlock this one")
    return lesson


def drill_stats(conn, lesson_id: str) -> dict | None:
    row = conn.execute(
        "SELECT attempts, best, last_score, last_at, best_pct, last_total FROM lesson_drill_stats WHERE lesson_id = ?",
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


def _language_items(conn, language: str, exclude_ids: set[str]) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM items WHERE language = ? ORDER BY sort_order, id", (language,)
    ).fetchall()
    return [dbmod.row_to_dict(r) for r in rows if r["id"] not in exclude_ids]


def _lesson_grammar(conn, lesson_id: str) -> list[dict]:
    rows = dbmod.rows_to_dicts(
        conn.execute(
            "SELECT * FROM grammar_points WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)
        ).fetchall()
    )
    points = []
    for g in rows:
        examples = dbmod.loads(g["examples"], [])
        if isinstance(examples, list) and examples:
            g["examples"] = examples
            points.append(g)
    return points


def _language_grammar_examples(conn, lesson_id: str, language: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT examples FROM grammar_points
        WHERE language = ? AND (lesson_id IS NULL OR lesson_id != ?)
        ORDER BY sort_order, id
        """,
        (language, lesson_id),
    ).fetchall()
    examples: list[dict] = []
    for row in rows:
        parsed = dbmod.loads(row["examples"], [])
        if isinstance(parsed, list):
            examples.extend(ex for ex in parsed if isinstance(ex, dict))
    return examples


def _distinct_count(correct: str, candidates: list) -> int:
    seen = {grading.normalize_text(correct)}
    count = 0
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        norm = grading.normalize_text(candidate)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        count += 1
    return count


def _shuffled_candidates(own: list, fallback: list, rng: random.Random) -> list:
    own = list(own)
    fallback = list(fallback)
    rng.shuffle(own)
    rng.shuffle(fallback)
    return own + fallback


def _item_field_candidates(items: list[dict], language_items: list[dict], target_id: str, field: str) -> tuple[list, list]:
    own = [i[field] for i in items if i["id"] != target_id]
    others = [i[field] for i in language_items]
    return own, others


def _vocab_types(item: dict, items: list[dict], language_items: list[dict], lang: str) -> list[str]:
    types: list[str] = []
    for qtype, field in (("meaning_mc", "translation"), ("word_mc", "target")):
        own, others = _item_field_candidates(items, language_items, item["id"], field)
        if _distinct_count(item[field], own + others) >= 3:
            types.append(qtype)
    if _typed_recall_allowed(lang) and (item["target"] or "").strip():
        types.append("typed_recall")
    return types


def _vocab_pool(items: list[dict], language_items: list[dict], lang: str) -> list[dict]:
    return [
        {"item": item, "types": types}
        for item in items
        if (types := _vocab_types(item, items, language_items, lang))
    ]


def _grammar_entries(points: list[dict]) -> list[dict]:
    return [
        {"point": point, "index": index, "example": example}
        for point in points
        for index, example in enumerate(point["examples"])
    ]


def _grammar_pool(entries: list[dict], language_examples: list[dict]) -> list[dict]:
    pool = []
    for entry in entries:
        directions = []
        for direction in GRAMMAR_DIRECTIONS:
            field = "translation" if direction == "t2e" else "target"
            correct = entry["example"][field]
            own = [e["example"][field] for e in entries if e is not entry]
            fallback = [ex[field] for ex in language_examples]
            if _distinct_count(correct, own + fallback) >= 3:
                directions.append(direction)
        if directions:
            entry = {**entry, "directions": directions}
            pool.append(entry)
    return pool


def _build_item_mc(qtype: str, item: dict, items: list[dict], language_items: list[dict], rng: random.Random) -> dict:
    field = "translation" if qtype == "meaning_mc" else "target"
    own, others = _item_field_candidates(items, language_items, item["id"], field)
    distractors = _pick_distinct(item[field], _shuffled_candidates(own, others, rng), 3)
    if len(distractors) < 3:
        return {}
    if qtype == "meaning_mc":
        prompt = {"target": item["target"], "romanization": item["romanization"], "audio_text": item["audio_text"]}
    else:
        prompt = {"translation": item["translation"]}
    return {
        "id": f"{qtype}:{item['id']}",
        "type": qtype,
        "ref_id": item["id"],
        "prompt": prompt,
        "options": _options(item[field], distractors, rng),
    }


def _build_typed_recall(item: dict) -> dict:
    return {
        "id": f"typed_recall:{item['id']}",
        "type": "typed_recall",
        "ref_id": item["id"],
        "prompt": {"translation": item["translation"]},
    }


def _build_vocab_question(entry: dict, items: list[dict], language_items: list[dict], rng: random.Random) -> dict | None:
    qtype = rng.choice(entry["types"])
    if qtype == "typed_recall":
        return _build_typed_recall(entry["item"])
    return _build_item_mc(qtype, entry["item"], items, language_items, rng) or None


def _build_grammar_mc(entry: dict, entries: list[dict], language_examples: list[dict], rng: random.Random) -> dict | None:
    direction = rng.choice(entry["directions"])
    example = entry["example"]
    ref_id = f"{entry['point']['id']}:{entry['index']}:{direction}"
    if direction == "t2e":
        field = "translation"
        prompt = {"target": example["target"], "romanization": example.get("romanization")}
    else:
        field = "target"
        prompt = {"translation": example["translation"]}
    own = [e["example"][field] for e in entries if e is not entry]
    fallback = [ex[field] for ex in language_examples]
    distractors = _pick_distinct(example[field], _shuffled_candidates(own, fallback, rng), 3)
    if len(distractors) < 3:
        return None
    return {
        "id": f"grammar_mc:{ref_id}",
        "type": "grammar_mc",
        "ref_id": ref_id,
        "prompt": prompt,
        "options": _options(example[field], distractors, rng),
    }


def _build_exercise_question(exercise: dict) -> dict:
    return {
        "id": f"exercise:{exercise['id']}",
        "type": "exercise",
        "ref_id": exercise["id"],
        "exercise_type": exercise["type"],
        "prompt": exercise["prompt"],
        "payload": public_exercise_payload(exercise),
    }


def _parse_count(count_raw) -> int:
    if count_raw is None:
        return 10
    count = _parse_int(count_raw, "invalid_count", "'count' must be an integer between 1 and 20")
    if not 1 <= count <= 20:
        raise ApiError(400, "invalid_count", "'count' must be an integer between 1 and 20")
    return count


def _drill_typed_recall_payload(
    conn, lesson: dict, mode: str, count: int, seed: int, seeded: bool, rng: random.Random
) -> dict:
    lesson_id = lesson["id"]
    lang = lesson["language"]
    items = lessons._lesson_items(conn, lesson)
    if mode == "type_meaning":
        eligible = []
        for item in items:
            if not (item.get("target") or "").strip():
                continue
            _variants, surfaces = english_meaning.meaning_variants(item.get("translation") or "")
            if surfaces:
                eligible.append(item)
    else:
        eligible = (
            []
            if not _typed_recall_allowed(lang)
            else [item for item in items if (item.get("target") or "").strip()]
        )

    m_total = len(eligible)
    if m_total == 0:
        raise ApiError(409, "drill_pool_empty", f"lesson {lesson_id} has no eligible items for mode {mode}")
    target_total = min(count, m_total)

    if seeded:
        ordered = list(eligible)
        rng.shuffle(ordered)
    else:
        mmap = mastery.fetch_map(conn, lang, ("item",))
        ordered = mastery.order_candidates(
            eligible, mmap, rng, key_fn=lambda i: ("item", i["id"])
        )

    chosen_items = ordered[:target_total]
    questions: list[dict] = []
    for item in chosen_items:
        if mode == "type_meaning":
            questions.append(
                {
                    "id": f"type_meaning:{item['id']}",
                    "type": "type_meaning",
                    "ref_id": item["id"],
                    "prompt": {
                        "target": item["target"],
                        "romanization": item["romanization"],
                        "audio_text": item["audio_text"],
                    },
                }
            )
        else:
            questions.append(_build_typed_recall(item))
    rng.shuffle(questions)

    if not seeded:
        with conn:
            mastery.record_served(
                conn, [("item", q["ref_id"], lang) for q in questions]
            )

    return {
        "lesson_id": lesson_id,
        "language": lang,
        "seed": seed,
        "total": len(questions),
        "questions": questions,
    }


def drill_payload(conn, lesson_id: str, seed_raw=None, count_raw=None, mode_raw=None) -> dict:
    lesson = _unlocked_lesson(conn, lesson_id)
    if seed_raw is None:
        seed = random.SystemRandom().randint(0, 2**31 - 1)
    else:
        seed = _parse_int(seed_raw, "invalid_seed", "'seed' must be an integer")
    count = _parse_count(count_raw)
    if mode_raw is None or mode_raw == "":
        mode = "mixed"
    elif not isinstance(mode_raw, str) or mode_raw not in DRILL_MODES:
        raise ApiError(400, "invalid_mode", "'mode' must be one of: mixed, type_meaning, type_target")
    else:
        mode = mode_raw
    rng = random.Random(seed)
    lang = lesson["language"]

    if mode in ("type_meaning", "type_target"):
        return _drill_typed_recall_payload(
            conn, lesson, mode, count, seed, seed_raw is not None, rng
        )

    items = lessons._lesson_items(conn, lesson)
    language_items = _language_items(conn, lang, {i["id"] for i in items})
    points = _lesson_grammar(conn, lesson_id)
    entries = _grammar_entries(points)
    language_examples = _language_grammar_examples(conn, lesson_id, lang)
    exercises = [
        e for e in lessons._lesson_exercise_rows(conn, lesson) if e["type"] in DRILLABLE_EXERCISE_TYPES
    ]

    vocab_pool = _vocab_pool(items, language_items, lang)
    grammar_pool = _grammar_pool(entries, language_examples)
    if not vocab_pool and not grammar_pool and not exercises:
        raise ApiError(409, "drill_pool_empty", f"lesson {lesson_id} has no drillable content")

    scope = f"lesson_drill:{lesson_id}"
    if seed_raw is not None:
        rng.shuffle(exercises)
        rng.shuffle(grammar_pool)
        rng.shuffle(vocab_pool)
    else:
        hist = quiz_history.fetch_last_served(conn, {scope})
        exercises = quiz_history.order_by_recency(
            exercises, scope, lambda e: f"exercise:{e['id']}", hist, rng
        )
        grammar_pool = quiz_history.order_by_recency(
            grammar_pool, scope, lambda e: f"grammar:{e['point']['id']}:{e['index']}", hist, rng
        )
        mmap = mastery.fetch_map(conn, lang, ("item",))
        vocab_pool = mastery.order_candidates(
            vocab_pool, mmap, rng, key_fn=lambda e: ("item", e["item"]["id"])
        )

    ex_target = (3 * count + 5) // 10
    gr_target = (2 * count + 2) // 10
    ex_count = min(ex_target, len(exercises))
    grammar_count = min(gr_target, len(grammar_pool))
    vocab_count = min(len(vocab_pool), max(0, count - ex_count - grammar_count))
    leftover = max(0, count - ex_count - grammar_count - vocab_count)
    grammar_count += min(leftover, len(grammar_pool) - grammar_count)
    leftover = max(0, count - ex_count - grammar_count - vocab_count)
    ex_count += min(leftover, len(exercises) - ex_count)

    questions: list[dict] = []
    used_qids: set[str] = set()
    used_ref_ids: set[str] = set()
    tried_ex: set[str] = set()
    tried_grammar: set[tuple[str, int]] = set()
    tried_vocab: set[str] = set()

    def _add(q) -> bool:
        if not q or q["id"] in used_qids or q["ref_id"] in used_ref_ids:
            return False
        questions.append(q)
        used_qids.add(q["id"])
        used_ref_ids.add(q["ref_id"])
        return True

    def _take_exercises(limit: int) -> None:
        added = 0
        for e in exercises:
            if added >= limit or len(questions) >= count:
                break
            if e["id"] in tried_ex:
                continue
            tried_ex.add(e["id"])
            if _add(_build_exercise_question(e)):
                added += 1

    def _take_grammar(limit: int) -> None:
        added = 0
        for entry in grammar_pool:
            if added >= limit or len(questions) >= count:
                break
            ekey = (entry["point"]["id"], entry["index"])
            if ekey in tried_grammar:
                continue
            tried_grammar.add(ekey)
            if _add(_build_grammar_mc(entry, entries, language_examples, rng)):
                added += 1

    def _take_vocab(limit: int) -> None:
        added = 0
        for entry in vocab_pool:
            if added >= limit or len(questions) >= count:
                break
            item_id = entry["item"]["id"]
            if item_id in tried_vocab:
                continue
            tried_vocab.add(item_id)
            if _add(_build_vocab_question(entry, items, language_items, rng)):
                added += 1

    _take_exercises(ex_count)
    _take_grammar(grammar_count)
    _take_vocab(vocab_count)
    if len(questions) < count:
        _take_grammar(count - len(questions))
        _take_exercises(count - len(questions))
        _take_vocab(count - len(questions))

    if not questions:
        raise ApiError(409, "drill_pool_empty", f"lesson {lesson_id} has no drillable content")

    rng.shuffle(questions)
    if seed_raw is None:
        history_keys = []
        served_vocab = []
        for q in questions:
            if q["type"] == "grammar_mc":
                point_id, idx, _direction = q["ref_id"].rsplit(":", 2)
                history_keys.append(f"grammar:{point_id}:{idx}")
            elif q["type"] == "exercise":
                history_keys.append(f"exercise:{q['ref_id']}")
            else:
                served_vocab.append(("item", q["ref_id"], lang))
        quiz_history.record_served(conn, [(scope, key) for key in history_keys])
        with conn:
            mastery.record_served(conn, served_vocab)

    return {
        "lesson_id": lesson_id,
        "language": lang,
        "seed": seed,
        "total": len(questions),
        "questions": questions,
    }


def _item_response(item: dict, correct: bool, expected: str, **extra) -> dict:
    response = {
        "correct": correct,
        "expected": expected,
        "target": item["target"],
        "translation": item["translation"],
        "literal": item["literal"],
        "romanization": item["romanization"],
        "audio_text": item["audio_text"],
        "explanation": item["notes"] or item["literal"] or "",
    }
    response.update(extra)
    return response


def _check_item_question(qtype: str, items: list[dict], ref_id: str, answer: str, lang: str) -> dict:
    item = next((i for i in items if i["id"] == ref_id), None)
    if item is None:
        raise ApiError(404, "drill_ref_not_found", f"drill item not found: {ref_id}")
    if qtype == "typed_recall":
        graded = grading.grade_text_answer(answer, item["target"])
        correct = graded["correct"]
        near_miss = graded["near_miss"]
        accent_hint = graded["accent_hint"]
        translit_accepted = False
        profile = get_profile(lang)
        if (
            not correct
            and profile is not None
            and profile.accepts_latin_translit
            and (item.get("romanization") or "").strip()
        ):
            if grading.translit_match(answer, item["romanization"]):
                correct = True
                near_miss = False
                accent_hint = False
                translit_accepted = True
        extra = {"near_miss": near_miss, "accent_hint": accent_hint}
        if translit_accepted:
            extra["translit"] = True
        return _item_response(item, correct, item["target"], **extra)
    field = "translation" if qtype == "meaning_mc" else "target"
    expected = item[field]
    correct = grading.normalize_text(answer) == grading.normalize_text(expected)
    return _item_response(item, correct, expected)


def _check_grammar_question(conn, lesson_id: str, ref_id: str, answer: str) -> dict:
    parts = ref_id.rsplit(":", 2)
    if len(parts) != 3 or parts[2] not in GRAMMAR_DIRECTIONS or not parts[1].isdigit():
        raise ApiError(400, "invalid_ref", "'ref_id' for grammar_mc must be '<grammar_id>:<index>:<direction>'")
    point_id, index_raw, direction = parts
    index = int(index_raw)
    point = next((p for p in _lesson_grammar(conn, lesson_id) if p["id"] == point_id), None)
    if point is None or index >= len(point["examples"]):
        raise ApiError(404, "drill_ref_not_found", f"drill grammar example not found: {ref_id}")
    example = point["examples"][index]
    expected = example["translation"] if direction == "t2e" else example["target"]
    correct = grading.normalize_text(answer) == grading.normalize_text(expected)
    return {
        "correct": correct,
        "expected": expected,
        "grammar_id": point_id,
        "title": point["title"],
        "explanation": point["explanation"],
        "target": example["target"],
        "translation": example["translation"],
        "romanization": example.get("romanization"),
        "literal": example.get("literal"),
    }


def _check_exercise_question(rows: list[dict], ref_id: str, answer: str) -> dict:
    exercise = next((e for e in rows if e["id"] == ref_id and e["type"] in DRILLABLE_EXERCISE_TYPES), None)
    if exercise is None:
        raise ApiError(404, "drill_ref_not_found", f"drill exercise not found: {ref_id}")
    exercise = dict(exercise)
    exercise["payload"] = dbmod.loads(exercise["payload"], {})
    exercise["alternatives"] = dbmod.loads(exercise["alternatives"], [])
    result = grading.check_exercise(exercise, answer)
    expected_text = None
    if exercise["type"] == "multiple_choice":
        for choice in exercise["payload"].get("choices", []):
            if choice.get("key") == result["expected"]:
                expected_text = choice.get("text")
                break
    return {
        "exercise_id": exercise["id"],
        "exercise_type": exercise["type"],
        **result,
        "expected_text": expected_text,
    }


def check_drill(conn, lesson_id: str, body) -> dict:
    lesson = _unlocked_lesson(conn, lesson_id)
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    qtype = body.get("type")
    if qtype not in DRILL_QUESTION_TYPES and qtype != "type_meaning":
        raise ApiError(
            400, "invalid_type", "'type' must be one of: meaning_mc, word_mc, typed_recall, grammar_mc, exercise"
        )
    ref_id = body.get("ref_id")
    if not isinstance(ref_id, str) or ref_id.strip() == "":
        raise ApiError(400, "invalid_ref", "'ref_id' must be a non-empty string")
    answer = body.get("answer")
    if not isinstance(answer, str):
        raise ApiError(400, "invalid_answer", "'answer' must be a string")
    if body.get("seed") is not None:
        _parse_int(body.get("seed"), "invalid_seed", "'seed' must be an integer")

    if qtype == "type_meaning":
        item = next(
            (i for i in lessons._lesson_items(conn, lesson) if i["id"] == ref_id), None
        )
        if item is None:
            raise ApiError(404, "drill_ref_not_found", f"drill item not found: {ref_id}")
        graded = english_meaning.grade_english_meaning(answer, item["translation"])
        return {
            "correct": graded["correct"],
            "near_miss": graded["near_miss"],
            "accent_hint": graded["accent_hint"],
            "expected": graded["expected"],
            "expected_full": graded["expected_full"],
            "target": item["target"],
            "translation": item["translation"],
            "literal": item["literal"],
            "romanization": item["romanization"],
            "audio_text": item["audio_text"],
        }

    if qtype in ("meaning_mc", "word_mc", "typed_recall"):
        return _check_item_question(
            qtype, lessons._lesson_items(conn, lesson), ref_id, answer, lesson["language"]
        )
    if qtype == "grammar_mc":
        return _check_grammar_question(conn, lesson_id, ref_id, answer)
    return _check_exercise_question(lessons._lesson_exercise_rows(conn, lesson), ref_id, answer)


def complete_drill(conn, lesson_id: str, body, now: datetime | None = None) -> dict:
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
        "SELECT attempts, best, best_pct FROM lesson_drill_stats WHERE lesson_id = ?", (lesson_id,)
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
            VALUES ('lesson_drill_completed', ?, ?, ?, 'lesson_drill', ?, ?, ?, ?)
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
                INSERT INTO lesson_drill_stats
                    (lesson_id, attempts, best, last_score, last_at, best_pct, last_total)
                VALUES (?, 1, ?, ?, ?, ?, ?)
                """,
                (lesson_id, correct, correct, now_iso, best_pct, total),
            )
        else:
            conn.execute(
                """
                UPDATE lesson_drill_stats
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
