"""Learned-word pool, per-word mastery list and Test my words quiz APIs."""

from __future__ import annotations

import math
import random

from . import clock
from . import db as dbmod
from . import english_meaning
from . import grading
from . import mastery
from . import production
from . import progress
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
from .settings import get_settings

STYLES = ("mixed", "type", "mc")
QUIZ_TYPES = ("type_target", "type_meaning", "meaning_mc", "word_mc")
MC_TYPES = ("meaning_mc", "word_mc")
TYPED_TYPES = ("type_target", "type_meaning")
STYLE_TYPES = {
    "type": ["type_target", "type_meaning"],
    "mc": ["meaning_mc", "word_mc"],
    "mixed": ["type_target", "type_meaning", "meaning_mc", "word_mc"],
}
DIRECTIONS = ("to_meaning", "to_target", "both")
DIRECTION_TYPES = {
    "to_meaning": {"type_meaning", "meaning_mc"},
    "to_target": {"type_target", "word_mc"},
    "both": set(QUIZ_TYPES),
}


def require_lang(conn, code) -> str:
    row = (
        conn.execute("SELECT code FROM languages WHERE code = ?", (code,)).fetchone()
        if isinstance(code, str)
        else None
    )
    if row is None:
        raise ApiError(404, "unknown_language", f"unknown language: {code}")
    return code


def _scope_lists(include_started: bool, include_phrases: bool) -> tuple[tuple[str, ...], tuple[str, ...]]:
    statuses = ("completed", "in_progress") if include_started else ("completed",)
    kinds = ("word", "phrase") if include_phrases else ("word",)
    return statuses, kinds


def _item_candidate(i: dict) -> dict:
    target = i.get("target") or ""
    return {
        "kind": "item",
        "ref_id": i["id"],
        "id": i["id"],
        "target": target,
        "translation": i.get("translation") or "",
        "romanization": i.get("romanization"),
        "audio_text": i.get("audio_text") or target,
        "literal": i.get("literal"),
        "notes": i.get("notes") or "",
        "item_kind": i.get("kind"),
        "sort_order": i.get("sort_order") or 0,
    }


def _core_candidate(w: dict) -> dict:
    target = w.get("word") or ""
    return {
        "kind": "core_word",
        "ref_id": w["id"],
        "id": w["id"],
        "target": target,
        "translation": w.get("translation") or "",
        "romanization": w.get("romanization"),
        "audio_text": w.get("audio_text") or target,
        "literal": w.get("literal"),
        "notes": "",
        "item_kind": "core_word",
        "sort_order": w.get("sort_order", w.get("rank", 0)) or 0,
    }


def learned_pool(conn, lang, include_started=False, include_phrases=False) -> list[dict]:
    statuses, kinds = _scope_lists(bool(include_started), bool(include_phrases))
    st_ph = ",".join("?" for _ in statuses)
    k_ph = ",".join("?" for _ in kinds)
    rows_a = conn.execute(
        f"SELECT i.* FROM items i JOIN lesson_progress lp ON lp.lesson_id = i.lesson_id "
        f"WHERE i.language = ? AND i.kind IN ({k_ph}) AND lp.status IN ({st_ph}) "
        f"ORDER BY i.sort_order, i.id",
        [lang, *kinds, *statuses],
    ).fetchall()
    rows_b = conn.execute(
        f"SELECT i.* FROM items i JOIN srs_cards s ON s.ref_type = 'item' AND s.ref_id = i.id "
        f"WHERE i.language = ? AND i.kind IN ({k_ph}) "
        f"ORDER BY i.sort_order, i.id",
        [lang, *kinds],
    ).fetchall()
    rows_c = conn.execute(
        "SELECT w.* FROM core_words w JOIN srs_cards s ON s.ref_type = 'core_word' AND s.ref_id = w.id "
        "WHERE w.lang = ? ORDER BY w.sort_order, w.id",
        (lang,),
    ).fetchall()

    combined = [
        _item_candidate(dbmod.row_to_dict(r)) for r in [*rows_a, *rows_b]
    ] + [
        _core_candidate(dbmod.row_to_dict(r)) for r in rows_c
    ]
    combined.sort(key=lambda c: (0 if c["kind"] == "item" else 1, c["sort_order"], c["id"]))

    pool: list[dict] = []
    seen_ids: set[tuple[str, str]] = set()
    seen_targets: set[str] = set()
    for c in combined:
        target_norm = grading.normalize_text(c["target"])
        if not target_norm:
            continue
        id_key = (c["kind"], c["ref_id"])
        if id_key in seen_ids or target_norm in seen_targets:
            continue
        seen_ids.add(id_key)
        seen_targets.add(target_norm)
        pool.append(c)

    pool.sort(key=lambda c: (c["sort_order"], c["id"]))
    return pool


def lesson_count(conn, lang: str, include_started: bool = False) -> int:
    statuses = ("completed", "in_progress") if include_started else ("completed",)
    st_ph = ",".join("?" for _ in statuses)
    row = conn.execute(
        f"SELECT COUNT(*) AS n FROM lesson_progress lp JOIN lessons l ON l.id = lp.lesson_id "
        f"WHERE l.language = ? AND lp.status IN ({st_ph})",
        [lang, *statuses],
    ).fetchone()
    return int(row["n"] or 0)


def meaning_variants(translation: str) -> tuple[list[str], set[str]]:
    variants, surfaces = english_meaning.meaning_variants(translation)
    norms = {grading.normalize_text(s) for s in surfaces if grading.normalize_text(s)}
    return variants, norms


def _tier_counts(pool: list[dict], mmap: dict) -> dict[str, int]:
    counts = {"struggling": 0, "untested": 0, "learning": 0, "solid": 0}
    for c in pool:
        tier = mastery.tier_for_row(mmap.get((c["kind"], c["ref_id"])))
        counts[tier] += 1
    return counts


def words_list_payload(
    conn, code: str, include_started: bool = False, include_phrases: bool = False
) -> dict:
    require_lang(conn, code)
    pool = learned_pool(conn, code, include_started, include_phrases)
    mmap = mastery.fetch_map(conn, code)
    counts = _tier_counts(pool, mmap)
    words = []
    for c in pool:
        row = mmap.get((c["kind"], c["ref_id"]))
        tier = mastery.tier_for_row(row)
        words.append(
            {
                "kind": c["kind"],
                "ref_id": c["ref_id"],
                "target": c["target"],
                "translation": c["translation"],
                "romanization": c["romanization"],
                "audio_text": c["audio_text"],
                "literal": c["literal"],
                "tier": tier,
                "mastery": {
                    "attempts": int(row["attempts"] or 0) if row else 0,
                    "correct_count": int(row["correct_count"] or 0) if row else 0,
                    "streak_correct": int(row["streak_correct"] or 0) if row else 0,
                    "last_correct": row["last_correct"] if row else None,
                    "last_tested_at": row["last_tested_at"] if row else None,
                    "known_override": bool(row["known_override"]) if row else False,
                },
            }
        )
    words.sort(key=lambda w: (mastery.TIER_RANKS[w["tier"]], grading.normalize_text(w["target"])))
    return {
        "code": code,
        "total": len(words),
        "lesson_count": lesson_count(conn, code, include_started),
        "include_started": bool(include_started),
        "include_phrases": bool(include_phrases),
        "counts": counts,
        "words": words,
    }


MAX_WORDS_COMPLETE_TOTAL = 500


def _parse_count(count_raw) -> int | str:
    if count_raw is None:
        return 10
    if isinstance(count_raw, str) and count_raw.strip().lower() == "all":
        return "all"
    count = _parse_int(
        count_raw, "invalid_count", "'count' must be an integer between 1 and 20, or 'all'"
    )
    if not 1 <= count <= 20:
        raise ApiError(400, "invalid_count", "'count' must be an integer between 1 and 20, or 'all'")
    return count


def _parse_style(style_raw) -> str:
    if style_raw is None:
        return "mixed"
    if not isinstance(style_raw, str) or style_raw not in STYLES:
        raise ApiError(400, "invalid_style", "'style' must be one of: mixed, type, mc")
    return style_raw


def _parse_direction(direction_raw) -> str:
    if direction_raw is None or direction_raw == "":
        return "both"
    if not isinstance(direction_raw, str) or direction_raw not in DIRECTIONS:
        raise ApiError(400, "invalid_direction", "'direction' must be one of: to_meaning, to_target, both")
    return direction_raw


def _split_even(n: int, types: list[str], quotas: dict[str, int]) -> None:
    if not types:
        return
    base, rem = divmod(n, len(types))
    for idx, t in enumerate(types):
        quotas[t] = base + (1 if idx < rem else 0)


def _desired_quotas(style: str, target_total: int, allowed_types: list[str] | None = None) -> dict[str, int]:
    if allowed_types is None:
        allowed_types = list(STYLE_TYPES[style])
    allowed_typed = [t for t in allowed_types if t in TYPED_TYPES]
    allowed_mc = [t for t in allowed_types if t in MC_TYPES]
    quotas = {t: 0 for t in QUIZ_TYPES}
    if style == "type":
        _split_even(target_total, allowed_typed, quotas)
    elif style == "mc":
        _split_even(target_total, allowed_mc, quotas)
    else:
        typed_total = (target_total + 1) // 2
        mc_total = target_total - typed_total
        _split_even(typed_total, allowed_typed, quotas)
        _split_even(mc_total, allowed_mc, quotas)
    return quotas


def _plan_assignments(
    ordered: list[dict],
    allowed_types: list[str],
    buildable_map: dict,
    desired: dict[str, int],
    target_total: int,
    rng: random.Random,
) -> list[tuple[dict, str]]:
    quota = dict(desired)
    placed = {t: 0 for t in QUIZ_TYPES}
    assigned: list[tuple[dict, str]] = []
    assigned_keys: set[tuple[str, str]] = set()

    def _assign(c: dict, qtype: str) -> None:
        ck = (c["kind"], c["ref_id"])
        assigned.append((c, qtype))
        assigned_keys.add(ck)
        placed[qtype] += 1
        quota[qtype] -= 1

    for c in ordered:
        if sum(quota.values()) <= 0 or len(assigned) >= target_total:
            break
        ck = (c["kind"], c["ref_id"])
        cands = [t for t in allowed_types if t in buildable_map[ck] and quota[t] > 0]
        if not cands:
            continue
        maxq = max(quota[t] for t in cands)
        top = [t for t in cands if quota[t] == maxq]
        chosen = top[0] if len(top) == 1 else rng.choice(top)
        _assign(c, chosen)

    if len(assigned) < target_total:
        for c in ordered:
            if len(assigned) >= target_total:
                break
            ck = (c["kind"], c["ref_id"])
            if ck in assigned_keys:
                continue
            deficits = {
                t: desired[t] - placed[t]
                for t in allowed_types
                if t in buildable_map[ck] and desired[t] - placed[t] > 0
            }
            if not deficits:
                continue
            maxd = max(deficits.values())
            top = [t for t in allowed_types if deficits.get(t) == maxd]
            chosen = top[0] if len(top) == 1 else rng.choice(top)
            _assign(c, chosen)

    if len(assigned) < target_total:
        for c in ordered:
            if len(assigned) >= target_total:
                break
            ck = (c["kind"], c["ref_id"])
            if ck in assigned_keys:
                continue
            cands = [t for t in allowed_types if t in buildable_map[ck]]
            if not cands:
                continue
            chosen = cands[0] if len(cands) == 1 else rng.choice(cands)
            _assign(c, chosen)

    return assigned


def words_quiz_payload(
    conn,
    code: str,
    count_raw=None,
    style_raw=None,
    include_started: bool = False,
    include_phrases: bool = False,
    seed_raw=None,
    direction_raw=None,
) -> dict:
    require_lang(conn, code)
    count = _parse_count(count_raw)
    style = _parse_style(style_raw)
    direction = _parse_direction(direction_raw)
    seeded = seed_raw is not None
    if seeded:
        seed = _parse_int(seed_raw, "invalid_seed", "'seed' must be an integer")
    else:
        seed = random.SystemRandom().randint(0, 2**31 - 1)
    rng = random.Random(seed)

    include_started = bool(include_started)
    include_phrases = bool(include_phrases)
    pool = learned_pool(conn, code, include_started, include_phrases)
    if not pool:
        raise ApiError(409, "vocab_pool_empty", f"no learned words in pool for {code}")

    fallback_item_rows = conn.execute(
        "SELECT target, translation FROM items WHERE language = ? ORDER BY sort_order, id", (code,)
    ).fetchall()
    fallback_core_rows = conn.execute(
        "SELECT word, translation FROM core_words WHERE lang = ? ORDER BY sort_order, id", (code,)
    ).fetchall()

    pool_trans = [c["translation"] for c in pool if c["translation"]]
    pool_targets = [c["target"] for c in pool if c["target"]]
    fallback_trans = [
        r["translation"] for r in fallback_item_rows if r["translation"]
    ] + [
        r["translation"] for r in fallback_core_rows if r["translation"]
    ]
    fallback_targets = [
        r["target"] for r in fallback_item_rows if r["target"]
    ] + [
        r["word"] for r in fallback_core_rows if r["word"]
    ]

    trans_norms = {grading.normalize_text(t) for t in [*pool_trans, *fallback_trans] if grading.normalize_text(t)}
    target_norms = {
        grading.normalize_text(t) for t in [*pool_targets, *fallback_targets] if grading.normalize_text(t)
    }

    buildable_map: dict[tuple[str, str], set[str]] = {}
    for c in pool:
        ck = (c["kind"], c["ref_id"])
        _variants, m_norms = meaning_variants(c["translation"])
        types: set[str] = set()
        if c["target"] and c["target"].strip():
            types.add("type_target")
        if m_norms:
            types.add("type_meaning")
        c_trans_norm = grading.normalize_text(c["translation"])
        if c["translation"] and c["translation"].strip() and len(trans_norms - {c_trans_norm}) >= 3:
            types.add("meaning_mc")
        c_target_norm = grading.normalize_text(c["target"])
        if c["target"] and c["target"].strip() and len(target_norms - {c_target_norm}) >= 3:
            types.add("word_mc")
        buildable_map[ck] = types

    dir_types = DIRECTION_TYPES[direction]
    allowed_types = [t for t in STYLE_TYPES[style] if t in dir_types]
    allowed_set = set(allowed_types)
    m_style = sum(1 for c in pool if buildable_map[(c["kind"], c["ref_id"])] & allowed_set)
    if m_style == 0:
        raise ApiError(409, "vocab_pool_empty", f"no buildable word questions for {code}")
    target_total = m_style if count == "all" else min(count, m_style)

    if seeded:
        ordered = list(pool)
        rng.shuffle(ordered)
    else:
        mmap = mastery.fetch_map(conn, code)
        ordered = mastery.order_candidates(pool, mmap, rng)

    desired = _desired_quotas(style, target_total, allowed_types)
    assigned = _plan_assignments(ordered, allowed_types, buildable_map, desired, target_total, rng)
    rng.shuffle(assigned)

    questions: list[dict] = []
    for c, qtype in assigned:
        q = {
            "id": f"{qtype}:{c['kind']}:{c['ref_id']}",
            "type": qtype,
            "kind": c["kind"],
            "ref_id": c["ref_id"],
            "prompt": {},
        }
        if qtype == "type_target":
            q["prompt"] = {"translation": c["translation"]}
        elif qtype in ("type_meaning", "meaning_mc"):
            q["prompt"] = {
                "target": c["target"],
                "romanization": c["romanization"],
                "audio_text": c["audio_text"],
            }
            if qtype == "meaning_mc":
                t_list = list(pool_trans)
                f_list = list(fallback_trans)
                rng.shuffle(t_list)
                rng.shuffle(f_list)
                distractors = _pick_distinct(c["translation"], t_list + f_list, 3)
                q["options"] = _options(c["translation"], distractors, rng)
        else:
            q["prompt"] = {"translation": c["translation"]}
            t_list = list(pool_targets)
            f_list = list(fallback_targets)
            rng.shuffle(t_list)
            rng.shuffle(f_list)
            distractors = _pick_distinct(c["target"], t_list + f_list, 3)
            q["options"] = _options(c["target"], distractors, rng)
        questions.append(q)

    if not seeded:
        with conn:
            mastery.record_served(
                conn,
                [(q["kind"], q["ref_id"], code) for q in questions],
                now_iso=clock.to_iso(clock.now_utc()),
            )

    return {
        "code": code,
        "style": style,
        "direction": direction,
        "count": len(questions),
        "total": len(questions),
        "seed": seed,
        "pool_size": len(pool),
        "include_started": include_started,
        "include_phrases": include_phrases,
        "questions": questions,
    }


def words_check(conn, code: str, body) -> dict:
    require_lang(conn, code)
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    kind = body.get("kind")
    if not isinstance(kind, str) or kind not in ("item", "core_word"):
        raise ApiError(400, "invalid_kind", "'kind' must be 'item' or 'core_word'")
    ref_id = body.get("ref_id")
    if not isinstance(ref_id, str) or ref_id.strip() == "":
        raise ApiError(400, "invalid_ref", "'ref_id' must be a non-empty string")
    qtype = body.get("type")
    if not isinstance(qtype, str) or qtype not in QUIZ_TYPES:
        raise ApiError(400, "invalid_type", "'type' must be one of: type_target, type_meaning, meaning_mc, word_mc")
    choice_text = None
    answer = ""
    if qtype in MC_TYPES:
        choice_text = body.get("choice_text")
        if not isinstance(choice_text, str):
            raise ApiError(400, "invalid_choice", "'choice_text' must be a string")
    else:
        answer = body["answer"] if "answer" in body else ""
        if not isinstance(answer, str):
            raise ApiError(400, "invalid_answer", "'answer' must be a string")

    if kind == "core_word":
        row = conn.execute(
            "SELECT * FROM core_words WHERE id = ? AND lang = ?", (ref_id, code)
        ).fetchone()
        if row is None:
            raise ApiError(404, "word_not_found", f"word not found: {ref_id}")
        item = _core_candidate(dbmod.row_to_dict(row))
    else:
        row = conn.execute(
            "SELECT * FROM items WHERE id = ? AND language = ?", (ref_id, code)
        ).fetchone()
        if row is None:
            raise ApiError(404, "word_not_found", f"word not found: {ref_id}")
        item = _item_candidate(dbmod.row_to_dict(row))

    if qtype == "type_target":
        return production.grade_word_item(item, answer, code)

    full_translation = item["translation"]
    audio_text = item["audio_text"] or item["target"]
    if qtype == "type_meaning":
        graded = english_meaning.grade_english_meaning(answer, full_translation)
        return {
            "correct": graded["correct"],
            "near_miss": graded["near_miss"],
            "accent_hint": graded["accent_hint"],
            "expected": graded["expected"],
            "expected_full": graded["expected_full"],
            "target": item["target"],
            "translation": full_translation,
            "literal": item["literal"],
            "romanization": item["romanization"],
            "audio_text": audio_text,
        }

    if qtype == "meaning_mc":
        expected = full_translation
    else:
        expected = item["target"]
    norm_choice = grading.normalize_text(choice_text)
    correct = bool(norm_choice) and norm_choice == grading.normalize_text(expected)
    return {
        "correct": correct,
        "expected": expected,
        "target": item["target"],
        "translation": item["translation"],
        "literal": item["literal"],
        "romanization": item["romanization"],
        "audio_text": audio_text,
    }


def _parse_seconds(body) -> tuple[object, float | None]:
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
    return seconds_raw, seconds


def words_complete(conn, code: str, body) -> dict:
    require_lang(conn, code)
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    total = body.get("total")
    if (
        isinstance(total, bool)
        or not isinstance(total, int)
        or not 1 <= total <= MAX_WORDS_COMPLETE_TOTAL
    ):
        raise ApiError(
            400,
            "invalid_total",
            f"'total' must be an integer between 1 and {MAX_WORDS_COMPLETE_TOTAL}",
        )
    correct = body.get("correct")
    if isinstance(correct, bool) or not isinstance(correct, int) or not 0 <= correct <= total:
        raise ApiError(400, "invalid_correct", "'correct' must be an integer between 0 and total")
    seconds_raw, seconds = _parse_seconds(body)

    style_raw = body.get("style")
    style = _parse_style(style_raw)

    direction_raw = body.get("direction")
    if direction_raw is not None and (
        not isinstance(direction_raw, str) or direction_raw not in DIRECTIONS
    ):
        raise ApiError(400, "invalid_direction", "'direction' must be one of: to_meaning, to_target, both")
    direction = direction_raw or "both"

    flags: dict[str, bool] = {}
    for name in ("include_started", "include_phrases"):
        val = body[name] if name in body else False
        if type(val) is not bool:
            raise ApiError(400, "invalid_body", f"'{name}' must be a boolean")
        flags[name] = val

    validated_results = None
    if body.get("results") is not None:
        validated_results = mastery.validate_results(
            conn,
            body["results"],
            total=total,
            lang=code,
            allowed_kinds=mastery.ALL_ITEM_KINDS,
            max_results=MAX_WORDS_COMPLETE_TOTAL,
        )

    now = clock.now_utc()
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
        "style": style,
        "direction": direction,
    }
    with conn:
        if validated_results is not None:
            mastery.record_results(conn, validated_results, code, now_iso)
        conn.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('vocab_test_completed', ?, ?, ?, 'language', ?, ?, ?, ?)
            """,
            (
                date,
                now_iso,
                code,
                code,
                minutes_credited,
                xp_gained,
                dbmod.dumps(event_payload),
            ),
        )

    pool = learned_pool(conn, code, flags["include_started"], flags["include_phrases"])
    mmap = mastery.fetch_map(conn, code)
    counts = _tier_counts(pool, mmap)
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
        "counts": counts,
    }


def words_set_known(conn, code: str, body) -> dict:
    require_lang(conn, code)
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    kind = body.get("kind")
    if not isinstance(kind, str) or kind not in ("item", "core_word"):
        raise ApiError(400, "invalid_kind", "'kind' must be 'item' or 'core_word'")
    ref_id = body.get("ref_id")
    if not isinstance(ref_id, str) or ref_id.strip() == "":
        raise ApiError(400, "invalid_ref", "'ref_id' must be a non-empty string")
    known = body.get("known")
    if type(known) is not bool:
        raise ApiError(400, "invalid_body", "'known' must be a boolean")

    if kind == "core_word":
        found = conn.execute(
            "SELECT id FROM core_words WHERE id = ? AND lang = ?", (ref_id, code)
        ).fetchone()
    else:
        found = conn.execute(
            "SELECT id FROM items WHERE id = ? AND language = ?", (ref_id, code)
        ).fetchone()
    if found is None:
        raise ApiError(404, "word_not_found", f"word not found: {ref_id}")

    now_iso = clock.to_iso(clock.now_utc())
    with conn:
        conn.execute(
            """
            INSERT INTO word_mastery (
                item_kind, ref_id, language, attempts, correct_count, wrong_count,
                streak_correct, last_correct, last_served_at, last_tested_at,
                known_override, updated_at
            ) VALUES (?, ?, ?, 0, 0, 0, 0, NULL, NULL, NULL, ?, ?)
            ON CONFLICT(item_kind, ref_id) DO UPDATE SET
                known_override = excluded.known_override,
                updated_at = excluded.updated_at
            """,
            (kind, ref_id, code, 1 if known else 0, now_iso),
        )
    row = conn.execute(
        "SELECT * FROM word_mastery WHERE item_kind = ? AND ref_id = ?", (kind, ref_id)
    ).fetchone()
    return {"kind": kind, "ref_id": ref_id, "known": known, "tier": mastery.tier_for_row(row)}
