"""Core-100 words, sentence patterns/builders, Mix & Match quiz and SRS save."""

from __future__ import annotations

import math
import random
import re
import unicodedata
from datetime import datetime

from . import clock
from . import db as dbmod
from . import english_meaning
from . import grading
from . import mastery
from . import progress
from . import quiz_history
from .errors import ApiError
from .settings import get_settings

CORE_GROUPS = [
    "pronouns",
    "question-words",
    "connectors",
    "politeness",
    "core-verbs",
    "grammar-words",
    "time-numbers",
    "everyday-nouns",
    "describing-words",
]
GROUP_LABELS = {
    "pronouns": "Pronouns",
    "question-words": "Question words",
    "connectors": "Connectors",
    "politeness": "Politeness",
    "core-verbs": "Core verbs",
    "grammar-words": "Grammar words",
    "time-numbers": "Time & numbers",
    "everyday-nouns": "Everyday nouns",
    "describing-words": "Describing words",
}
QUIZ_TYPES = ("meaning_mc", "word_mc", "gap_fill", "sentence_build")
QUIZ_MODES = ("mixed", "meaning", "build")
MODE_TYPE_ORDER = {
    "mixed": ["meaning_mc", "word_mc", "gap_fill", "sentence_build"],
    "meaning": ["meaning_mc", "word_mc"],
    "build": ["gap_fill", "sentence_build"],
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


def _word_from_row(row) -> dict:
    return {
        "id": row["id"],
        "language": row["lang"],
        "lang": row["lang"],
        "rank": row["rank"],
        "word": row["word"],
        "translation": row["translation"],
        "literal": row["literal"],
        "romanization": row["romanization"],
        "audio_text": row["audio_text"],
        "group": row["group_name"],
        "tags": dbmod.loads(row["tags"], []) or [],
        "sort_order": row["sort_order"],
        "pos": row["pos"] if row["pos"] else None,
        "form_groups": _json_list(row["form_groups"]),
        "examples": _json_list(row["examples"]),
    }


def _load_words(conn, lang: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM core_words WHERE lang = ? ORDER BY rank, id", (lang,)
    ).fetchall()
    return [_word_from_row(r) for r in rows]


def _pattern_from_row(row) -> dict:
    return {
        "id": row["id"],
        "language": row["lang"],
        "lang": row["lang"],
        "title": row["title"],
        "formula": row["formula"],
        "grammar_note": row["grammar_note"],
        "sort_order": row["sort_order"],
    }


def _load_patterns(conn, lang: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM sentence_patterns WHERE lang = ? ORDER BY sort_order, id", (lang,)
    ).fetchall()
    return [_pattern_from_row(r) for r in rows]


def _builder_from_row(row) -> dict:
    tokens = dbmod.loads(row["tokens"], [])
    if not isinstance(tokens, list):
        tokens = []
    return {
        "id": row["id"],
        "language": row["lang"],
        "lang": row["lang"],
        "pattern_id": row["pattern_id"],
        "target": row["target"],
        "translation": row["translation"],
        "literal": row["literal"],
        "romanization": row["romanization"],
        "tokens": tokens,
        "gap_word": row["gap_word"],
        "focus_word_id": row["focus_word_id"],
        "sort_order": row["sort_order"],
    }


def _load_builders(conn, lang: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM sentence_builders WHERE lang = ? ORDER BY sort_order, id", (lang,)
    ).fetchall()
    return [_builder_from_row(r) for r in rows]


def core_payload(conn, lang) -> dict:
    lang = _require_lang(conn, lang)
    words = _load_words(conn, lang)
    patterns = _load_patterns(conn, lang)
    builders = _load_builders(conn, lang)
    saved = {
        r["ref_id"]
        for r in conn.execute(
            "SELECT ref_id FROM srs_cards WHERE ref_type = 'core_word' AND language = ?", (lang,)
        ).fetchall()
    }

    group_counts: dict[str, int] = {}
    for word in words:
        group = word["group"]
        group_counts[group] = group_counts.get(group, 0) + 1
    groups = [
        {"id": group, "label": GROUP_LABELS.get(group, group), "count": group_counts[group]}
        for group in CORE_GROUPS
        if group_counts.get(group, 0) > 0
    ]

    examples_by_pattern: dict[str, list[dict]] = {}
    for builder in builders:
        examples_by_pattern.setdefault(builder["pattern_id"], []).append(
            {
                "id": builder["id"],
                "target": builder["target"],
                "translation": builder["translation"],
                "literal": builder["literal"],
                "romanization": builder["romanization"],
                "tokens": list(builder["tokens"]),
                "gap_word": builder["gap_word"],
                "focus_word_id": builder["focus_word_id"],
            }
        )

    words_out = [
        {
            "id": word["id"],
            "rank": word["rank"],
            "word": word["word"],
            "translation": word["translation"],
            "literal": word["literal"],
            "romanization": word["romanization"],
            "audio_text": word["audio_text"],
            "group": word["group"],
            "tags": word["tags"],
            "saved_to_srs": word["id"] in saved,
            "pos": word["pos"],
            "form_groups": word["form_groups"],
            "examples": word["examples"],
        }
        for word in words
    ]
    patterns_out = [
        {
            "id": pattern["id"],
            "title": pattern["title"],
            "formula": pattern["formula"],
            "grammar_note": pattern["grammar_note"],
            "examples": examples_by_pattern.get(pattern["id"], []),
        }
        for pattern in patterns
    ]
    return {
        "lang": lang,
        "total": len(words),
        "groups": groups,
        "words": words_out,
        "patterns": patterns_out,
        "counts": {
            "words": len(words),
            "patterns": len(patterns),
            "builders": len(builders),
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


def _word_distractor_candidates(words: list[dict], target: dict, field: str, rng: random.Random) -> list[str]:
    same_group = [
        w for w in words if w["id"] != target["id"] and w["group"] == target["group"]
    ]
    other = [w for w in words if w["id"] != target["id"] and w["group"] != target["group"]]
    rng.shuffle(same_group)
    rng.shuffle(other)
    return [w[field] for w in same_group + other]


def _options(correct: str, distractors: list[str], rng: random.Random) -> dict[str, str]:
    values = [correct] + distractors
    rng.shuffle(values)
    return {"a": values[0], "b": values[1], "c": values[2], "d": values[3]}


def _pool_error(lang: str, detail: str) -> ApiError:
    return ApiError(409, "core_pool_too_small", f"core quiz pool too small for {lang}: {detail}")


def _build_meaning_mc(lang: str, words: list[dict], word: dict, rng: random.Random) -> dict:
    candidates = _word_distractor_candidates(words, word, "translation", rng)
    distractors = _pick_distinct(word["translation"], candidates, 3)
    if len(distractors) < 3:
        raise _pool_error(lang, "need 4 distinct core words with distinct translations for meaning_mc")
    return {
        "qid": f"meaning_mc:{word['id']}",
        "ref_id": word["id"],
        "type": "meaning_mc",
        "prompt": {
            "word": word["word"],
            "romanization": word["romanization"],
            "audio_text": word["audio_text"],
        },
        "options": _options(word["translation"], distractors, rng),
    }


def _build_word_mc(lang: str, words: list[dict], word: dict, rng: random.Random) -> dict:
    candidates = _word_distractor_candidates(words, word, "word", rng)
    distractors = _pick_distinct(word["word"], candidates, 3)
    if len(distractors) < 3:
        raise _pool_error(lang, "need 4 distinct core words for word_mc")
    return {
        "qid": f"word_mc:{word['id']}",
        "ref_id": word["id"],
        "type": "word_mc",
        "prompt": {"translation": word["translation"], "group": word["group"]},
        "options": _options(word["word"], distractors, rng),
    }


_QUOTE_SINGLE = {"'", "’", "‘", "ʼ", "‛", "`", "＇"}
_QUOTE_DOUBLE = {'"', "“", "”", "„", "‟", "＂"}
_DASHES = {"-", "–", "—", "−", "‐", "‑"}


def _collapse_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _punct_class(ch: str) -> str:
    if ch in _QUOTE_SINGLE:
        return "'"
    if ch in _QUOTE_DOUBLE:
        return '"'
    if ch in _DASHES:
        return "-"
    return ch


def _is_punct_char(ch: str) -> bool:
    return unicodedata.category(ch).startswith("P")


def _normalize_with_map(text: str) -> tuple[str, list[int], str]:
    """Normalize surface text and map each normalized char back to its source index."""
    nfc = unicodedata.normalize("NFC", text or "")
    chars: list[str] = []
    mapping: list[int] = []
    for idx, ch in enumerate(nfc):
        for folded in ch.casefold():
            if folded.isspace():
                continue
            cat = unicodedata.category(folded)
            if cat.startswith("P") or cat in ("Sk", "So", "Cf"):
                continue
            chars.append(folded)
            mapping.append(idx)
    return "".join(chars), mapping, nfc


def _edge_punctuation(value: str) -> tuple[list[str], list[str]]:
    text = unicodedata.normalize("NFC", value or "").strip()
    i = 0
    lead: list[str] = []
    while i < len(text) and _is_punct_char(text[i]):
        lead.append(text[i])
        i += 1
    j = len(text)
    trail: list[str] = []
    while j > i and _is_punct_char(text[j - 1]):
        trail.append(text[j - 1])
        j -= 1
    return lead, list(reversed(trail))


def _extend_span_punctuation(
    target_text: str, start: int, end: int, gap_word: str
) -> tuple[int, int]:
    lead, trail = _edge_punctuation(gap_word)
    for expected in reversed(lead):
        if start <= 0:
            break
        ch = target_text[start - 1]
        if _is_punct_char(ch) and _punct_class(ch) == _punct_class(expected):
            start -= 1
        else:
            break
    for expected in trail:
        if end >= len(target_text):
            break
        ch = target_text[end]
        if _is_punct_char(ch) and _punct_class(ch) == _punct_class(expected):
            end += 1
        else:
            break
    return start, end


def _normalized_gap_blank(
    target_text: str, gap_word: str, tokens: list[str] | None, gap_index: int | None
) -> str | None:
    norm_target, mapping, nfc_target = _normalize_with_map(target_text)
    if not norm_target:
        return None
    span: tuple[int, int] | None = None
    if tokens and gap_index is not None:
        token_norms = [_normalize_with_map(str(tok))[0] for tok in tokens]
        if "".join(token_norms) == norm_target:
            prefix = sum(len(t) for t in token_norms[:gap_index])
            gap_len = len(token_norms[gap_index])
            if gap_len > 0 and prefix + gap_len <= len(norm_target):
                span = (prefix, prefix + gap_len)
    if span is None:
        gap_norm, _, _ = _normalize_with_map(gap_word)
        if gap_norm:
            pos = norm_target.find(gap_norm)
            if pos >= 0:
                span = (pos, pos + len(gap_norm))
    if span is None:
        return None
    start_n, end_n = span
    start = mapping[start_n]
    end = mapping[end_n - 1] + 1
    start, end = _extend_span_punctuation(nfc_target, start, end, gap_word)
    new = nfc_target[:start] + "___" + nfc_target[end:]
    return _collapse_spaces(new)


def _gap_sentence(target: str, gap_word: str, lang: str, tokens: list[str] | None = None) -> str:
    target_norm = unicodedata.normalize("NFC", target or "")
    gap_norm = unicodedata.normalize("NFC", gap_word or "")
    flags = 0 if lang == "zh" else re.IGNORECASE
    gap_index: int | None = None
    if tokens:
        for idx, tok in enumerate(tokens):
            if lang == "zh":
                matched = tok == gap_word
            else:
                matched = tok.casefold() == gap_word.casefold()
            if matched:
                gap_index = idx
                break
    if tokens and gap_index is not None:
        cursor = 0
        for idx, tok in enumerate(tokens):
            tok_norm = unicodedata.normalize("NFC", str(tok))
            if not tok_norm:
                continue
            match = re.compile(re.escape(tok_norm), flags).search(target_norm, cursor)
            if match is None:
                break
            if idx == gap_index:
                new = target_norm[: match.start()] + "___" + target_norm[match.end() :]
                return _collapse_spaces(new)
            cursor = match.end()
    result = _normalized_gap_blank(target_norm, gap_word, tokens, gap_index)
    if result is not None and "___" in result:
        return result
    new, count = re.subn(re.escape(gap_norm), "___", target_norm, count=1, flags=flags)
    if count == 0:
        new = target_norm.replace(gap_norm, "___", 1)
    result = _collapse_spaces(new)
    if "___" in result:
        return result
    return "___"


def _build_gap_fill(
    lang: str, words: list[dict], builders: list[dict], builder: dict, rng: random.Random
) -> dict:
    gap = builder["gap_word"]
    other_builders = [b for b in builders if b["id"] != builder["id"]]
    rng.shuffle(other_builders)
    candidates = [b["gap_word"] for b in other_builders]
    word_pool = list(words)
    rng.shuffle(word_pool)
    candidates.extend(w["word"] for w in word_pool)
    distractors = _pick_distinct(gap, candidates, 3)
    if len(distractors) < 3:
        raise _pool_error(lang, "need 4 distinct gap_fill options")
    return {
        "qid": f"gap_fill:{builder['id']}",
        "ref_id": builder["id"],
        "type": "gap_fill",
        "prompt": {
            "sentence": _gap_sentence(builder["target"], gap, lang, builder["tokens"]),
            "translation": builder["translation"],
        },
        "options": _options(gap, distractors, rng),
    }


def _build_sentence_build(
    lang: str, words: list[dict], builder: dict, rng: random.Random
) -> dict:
    tokens = [str(t) for t in builder["tokens"]]
    token_norms = {grading.normalize_text(t) for t in tokens}
    focus = next((w for w in words if w["id"] == builder["focus_word_id"]), None)
    same_group: list[dict] = []
    other: list[dict] = []
    for word in words:
        norm = grading.normalize_text(word["word"])
        if not norm or norm in token_norms:
            continue
        if focus is not None and word["group"] == focus["group"]:
            same_group.append(word)
        else:
            other.append(word)
    rng.shuffle(same_group)
    rng.shuffle(other)
    seen = set(token_norms)
    chosen: list[str] = []
    for word in same_group + other:
        norm = grading.normalize_text(word["word"])
        if norm in seen:
            continue
        seen.add(norm)
        chosen.append(word["word"])
        if len(chosen) >= 2:
            break
    if not chosen:
        raise _pool_error(lang, "need a distractor core word for sentence_build")
    desired = rng.choice([1, 2]) if len(chosen) >= 2 else 1
    distractors = chosen[:desired]
    tile_texts = tokens + distractors
    rng.shuffle(tile_texts)
    tiles = [{"id": f"t{idx}", "text": text} for idx, text in enumerate(tile_texts, start=1)]
    return {
        "qid": f"sentence_build:{builder['id']}",
        "ref_id": builder["id"],
        "type": "sentence_build",
        "prompt": {"translation": builder["translation"], "word_count": len(tokens)},
        "tiles": tiles,
    }


_GROUP_OF_QUIZ_TYPE = {
    "meaning_mc": "word",
    "word_mc": "word",
    "gap_fill": "builder",
    "sentence_build": "builder",
}


def _largest_remainder(
    total: int, types: list[str], weights: dict[str, float], rng: random.Random
) -> dict[str, int]:
    alloc = {t: 0 for t in types}
    if total <= 0 or not types:
        return alloc
    total_w = sum(weights[t] for t in types)
    if total_w > 0:
        shares = {t: total * weights[t] / total_w for t in types}
    else:
        shares = {t: total / len(types) for t in types}
    for t in types:
        alloc[t] = int(math.floor(shares[t]))
    rem = total - sum(alloc.values())
    tie = list(types)
    rng.shuffle(tie)
    tie.sort(key=lambda t: -(shares[t] - math.floor(shares[t])))
    idx = 0
    while rem > 0 and tie:
        alloc[tie[idx % len(tie)]] += 1
        rem -= 1
        idx += 1
    return alloc


def _plan_core_quotas(
    mode: str, count: int, word_cap: int, builder_cap: int, rng: random.Random
) -> tuple[dict[str, int], int]:
    allowed = MODE_TYPE_ORDER[mode]
    if mode == "mixed":
        weights = {t: rng.uniform(0.6, 1.4) for t in QUIZ_TYPES}
        caps = {"word": word_cap, "builder": builder_cap}
        active = [t for t in QUIZ_TYPES if caps[_GROUP_OF_QUIZ_TYPE[t]] > 0]
        target_total = min(count, word_cap + builder_cap)
        quotas = {t: 0 for t in QUIZ_TYPES}
        if count >= 4 and len(active) == len(QUIZ_TYPES):
            for t in QUIZ_TYPES:
                quotas[t] = 1
            extra = _largest_remainder(count - 4, list(QUIZ_TYPES), weights, rng)
            for t in QUIZ_TYPES:
                quotas[t] += extra[t]
        else:
            extra = _largest_remainder(count, active, weights, rng)
            for t in active:
                quotas[t] += extra[t]
    else:
        weights = {t: 1.0 for t in QUIZ_TYPES}
        caps = {"word": word_cap, "builder": builder_cap}
        target_total = min(count, word_cap if mode == "meaning" else builder_cap)
        quotas = {t: 0 for t in QUIZ_TYPES}
        quotas.update(_allocate(mode, target_total))

    for pair in (("meaning_mc", "word_mc"), ("gap_fill", "sentence_build")):
        present = [t for t in pair if t in allowed]
        if not present:
            continue
        group = _GROUP_OF_QUIZ_TYPE[present[0]]
        used = sum(quotas[t] for t in present)
        while used > caps[group]:
            for t in reversed(present):
                if quotas[t] > 0:
                    quotas[t] -= 1
                    used -= 1
                    break

    remaining = max(0, target_total - sum(quotas.values()))
    while remaining > 0:
        open_types = []
        for t in allowed:
            group = _GROUP_OF_QUIZ_TYPE[t]
            group_used = sum(quotas[x] for x in allowed if _GROUP_OF_QUIZ_TYPE[x] == group)
            if group_used < caps[group]:
                open_types.append(t)
        if not open_types:
            break
        tie = list(open_types)
        rng.shuffle(tie)
        tie.sort(key=lambda t: -weights[t])
        for t in tie:
            if remaining == 0:
                break
            group = _GROUP_OF_QUIZ_TYPE[t]
            group_used = sum(quotas[x] for x in allowed if _GROUP_OF_QUIZ_TYPE[x] == group)
            if group_used >= caps[group]:
                continue
            quotas[t] += 1
            remaining -= 1
    return quotas, target_total


def _core_typed_quiz(
    conn, lang: str, mode: str, count: int, seed: int, seeded: bool, rng: random.Random
) -> dict:
    words = _load_words(conn, lang)
    if mode == "type_meaning":
        eligible = [
            w for w in words if english_meaning.meaning_variants(w["translation"])[1]
        ]
    else:
        eligible = [w for w in words if (w["word"] or "").strip()]

    m_total = len(eligible)
    if m_total == 0:
        raise _pool_error(lang, f"no buildable {mode} questions")
    target_total = min(count, m_total)

    if seeded:
        ordered = list(eligible)
        rng.shuffle(ordered)
    else:
        mmap = mastery.fetch_map(conn, lang, ("core_word",))
        ordered = mastery.order_candidates(
            eligible, mmap, rng, key_fn=lambda w: ("core_word", w["id"])
        )

    questions: list[dict] = []
    for w in ordered[:target_total]:
        if mode == "type_meaning":
            prompt = {
                "word": w["word"],
                "romanization": w["romanization"],
                "audio_text": w["audio_text"],
            }
        else:
            prompt = {"translation": w["translation"], "group": w["group"]}
        questions.append(
            {
                "qid": f"{mode}:{w['id']}",
                "ref_id": w["id"],
                "type": mode,
                "prompt": prompt,
            }
        )
    rng.shuffle(questions)

    if not seeded:
        with conn:
            mastery.record_served(
                conn, [("core_word", q["ref_id"], lang) for q in questions]
            )

    return {
        "lang": lang,
        "mode": mode,
        "count": len(questions),
        "seed": seed,
        "questions": questions,
    }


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
        if not isinstance(mode_raw, str) or mode_raw not in (*QUIZ_MODES, "type_meaning", "type_target"):
            raise ApiError(400, "invalid_mode", "'mode' must be one of: mixed, meaning, build")
        mode = mode_raw
    seeded = seed_raw is not None
    if not seeded:
        seed = random.SystemRandom().randint(0, 2**31 - 1)
    else:
        seed = _parse_int(seed_raw, "invalid_seed", "'seed' must be an integer")

    rng = random.Random(seed)
    if mode in ("type_meaning", "type_target"):
        return _core_typed_quiz(conn, lang, mode, count, seed, seeded, rng)

    words = _load_words(conn, lang)
    builders = _load_builders(conn, lang)
    needed, target_total = _plan_core_quotas(mode, count, len(words), len(builders), rng)

    word_types = [t for t in MODE_TYPE_ORDER[mode] if t in ("meaning_mc", "word_mc")]
    builder_types = [t for t in MODE_TYPE_ORDER[mode] if t in ("gap_fill", "sentence_build")]

    if seeded:
        ordered_words = list(words)
        rng.shuffle(ordered_words)
        ordered_builders = list(builders)
        rng.shuffle(ordered_builders)
    else:
        builder_scope = f"core_builder:{lang}"
        hist = quiz_history.fetch_last_served(conn, {builder_scope})
        mmap = mastery.fetch_map(conn, lang, ("core_word",))
        ordered_words = mastery.order_candidates(
            words, mmap, rng, key_fn=lambda w: ("core_word", w["id"])
        )
        ordered_builders = quiz_history.order_by_recency(
            builders, builder_scope, lambda b: b["id"], hist, rng
        )

    questions: list[dict] = []
    used_word_ids: set[str] = set()
    used_builder_ids: set[str] = set()
    used_ref_ids: set[str] = set()
    used_qids: set[str] = set()
    type_counts = {t: 0 for t in QUIZ_TYPES}

    def _try_word(qtype: str, word: dict) -> bool:
        if word["id"] in used_word_ids:
            return False
        try:
            if qtype == "meaning_mc":
                q = _build_meaning_mc(lang, words, word, rng)
            else:
                q = _build_word_mc(lang, words, word, rng)
        except ApiError as exc:
            if exc.code != "core_pool_too_small":
                raise
            return False
        if not q or q.get("ref_id") in used_ref_ids or q.get("qid") in used_qids:
            return False
        questions.append(q)
        used_word_ids.add(word["id"])
        used_ref_ids.add(q["ref_id"])
        used_qids.add(q["qid"])
        type_counts[qtype] += 1
        return True

    def _try_builder(qtype: str, builder: dict) -> bool:
        if builder["id"] in used_builder_ids:
            return False
        try:
            if qtype == "gap_fill":
                q = _build_gap_fill(lang, words, builders, builder, rng)
            else:
                q = _build_sentence_build(lang, words, builder, rng)
        except ApiError as exc:
            if exc.code != "core_pool_too_small":
                raise
            return False
        if not q or q.get("ref_id") in used_ref_ids or q.get("qid") in used_qids:
            return False
        questions.append(q)
        used_builder_ids.add(builder["id"])
        used_ref_ids.add(q["ref_id"])
        used_qids.add(q["qid"])
        type_counts[qtype] += 1
        return True

    for qtype in word_types:
        for word in ordered_words:
            if type_counts[qtype] >= needed.get(qtype, 0):
                break
            _try_word(qtype, word)
    for qtype in builder_types:
        for builder in ordered_builders:
            if type_counts[qtype] >= needed.get(qtype, 0):
                break
            _try_builder(qtype, builder)

    if len(questions) < target_total and word_types:
        for word in ordered_words:
            if len(questions) >= target_total:
                break
            if word["id"] in used_word_ids:
                continue
            for qtype in word_types:
                if _try_word(qtype, word):
                    break
    if len(questions) < target_total and builder_types:
        for builder in ordered_builders:
            if len(questions) >= target_total:
                break
            if builder["id"] in used_builder_ids:
                continue
            for qtype in builder_types:
                if _try_builder(qtype, builder):
                    break

    if not questions:
        raise _pool_error(lang, "no buildable core quiz questions")

    rng.shuffle(questions)
    if not seeded:
        builder_scope = f"core_builder:{lang}"
        builder_entries = [
            (builder_scope, q["ref_id"])
            for q in questions
            if q["type"] in ("gap_fill", "sentence_build")
        ]
        quiz_history.record_served(conn, builder_entries)
        word_entries = [
            ("core_word", q["ref_id"], lang)
            for q in questions
            if q["type"] in ("meaning_mc", "word_mc")
        ]
        with conn:
            mastery.record_served(conn, word_entries)
    return {
        "lang": lang,
        "mode": mode,
        "count": len(questions),
        "seed": seed,
        "questions": questions,
    }


def _plain_token(value: str) -> str:
    return grading.strip_accents(grading.normalize_text(value))


def check_answer(conn, body) -> dict:
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_body", "body must be a JSON object")
    lang = _require_lang(conn, body.get("lang"))
    qtype = body.get("type")
    if qtype not in QUIZ_TYPES and qtype not in ("type_meaning", "type_target"):
        raise ApiError(
            400, "invalid_type", "'type' must be one of: meaning_mc, word_mc, gap_fill, sentence_build"
        )
    ref_id = body.get("ref_id")
    if not isinstance(ref_id, str) or ref_id.strip() == "":
        raise ApiError(400, "invalid_ref", "'ref_id' must be a non-empty string")

    if qtype in ("type_meaning", "type_target"):
        answer = body.get("answer")
        if not isinstance(answer, str):
            raise ApiError(400, "invalid_answer", "'answer' must be a string")
        row = conn.execute(
            "SELECT * FROM core_words WHERE id = ? AND lang = ?", (ref_id, lang)
        ).fetchone()
        if row is None:
            raise ApiError(404, "core_ref_not_found", f"core word not found: {ref_id}")
        word = _word_from_row(row)
        if qtype == "type_meaning":
            graded = english_meaning.grade_english_meaning(answer, word["translation"])
            return {
                "correct": graded["correct"],
                "near_miss": graded["near_miss"],
                "accent_hint": graded["accent_hint"],
                "expected": graded["expected"],
                "expected_full": graded["expected_full"],
                "word": word["word"],
                "target": word["word"],
                "translation": word["translation"],
                "literal": word["literal"],
                "romanization": word["romanization"],
                "audio_text": word["audio_text"],
            }
        from . import production

        item_dict = {
            "target": word["word"],
            "translation": word["translation"],
            "romanization": word["romanization"],
            "audio_text": word["audio_text"] or word["word"],
            "literal": word["literal"],
            "notes": "",
        }
        result = production.grade_word_item(item_dict, answer, lang)
        return {**result, "word": word["word"]}

    if qtype in ("meaning_mc", "word_mc", "gap_fill"):
        choice = body.get("choice_text")
        if not isinstance(choice, str):
            raise ApiError(400, "invalid_choice", "'choice_text' must be a string")
    else:
        tokens = body.get("tokens")
        if not isinstance(tokens, list) or not all(isinstance(t, str) for t in tokens):
            raise ApiError(400, "invalid_tokens", "'tokens' must be a list of strings")

    if qtype in ("meaning_mc", "word_mc"):
        row = conn.execute(
            "SELECT * FROM core_words WHERE id = ? AND lang = ?", (ref_id, lang)
        ).fetchone()
        if row is None:
            raise ApiError(404, "core_ref_not_found", f"core word not found: {ref_id}")
        word = _word_from_row(row)
        if qtype == "meaning_mc":
            expected = word["translation"]
        else:
            expected = word["word"]
        correct = grading.normalize_text(choice) == grading.normalize_text(expected)
        return {
            "correct": correct,
            "expected": expected,
            "word": word["word"],
            "translation": word["translation"],
            "literal": word["literal"],
            "romanization": word["romanization"],
            "audio_text": word["audio_text"],
        }

    builder_row = conn.execute(
        "SELECT * FROM sentence_builders WHERE id = ? AND lang = ?", (ref_id, lang)
    ).fetchone()
    if builder_row is None:
        raise ApiError(404, "core_ref_not_found", f"sentence builder not found: {ref_id}")
    builder = _builder_from_row(builder_row)
    if qtype == "gap_fill":
        expected = builder["gap_word"]
        correct = grading.normalize_text(choice) == grading.normalize_text(expected)
        return {
            "correct": correct,
            "expected": expected,
            "target": builder["target"],
            "translation": builder["translation"],
            "literal": builder["literal"],
            "romanization": builder["romanization"],
        }

    expected_tokens = builder["tokens"]
    submitted_tokens = body.get("tokens")
    correct = [_plain_token(str(t)) for t in submitted_tokens] == [
        _plain_token(str(t)) for t in expected_tokens
    ]
    return {
        "correct": correct,
        "expected": expected_tokens,
        "target": builder["target"],
        "translation": builder["translation"],
        "literal": builder["literal"],
        "romanization": builder["romanization"],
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

    validated_results = None
    if body.get("results") is not None:
        validated_results = mastery.validate_results(
            conn, body["results"], total=total, lang=lang, allowed_kinds=("core_word",)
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
    with conn:
        conn.execute(
            """
            INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload)
            VALUES ('core_quiz_completed', ?, ?, ?, 'core_quiz', NULL, ?, ?, ?)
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
        if validated_results is not None:
            mastery.record_results(conn, validated_results, lang, now_iso)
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


def toggle_save(conn, word_id: str, now: datetime | None = None) -> dict:
    row = conn.execute("SELECT * FROM core_words WHERE id = ?", (word_id,)).fetchone()
    if row is None:
        raise ApiError(404, "core_word_not_found", f"core word not found: {word_id}")
    word = _word_from_row(row)
    existing = conn.execute(
        "SELECT * FROM srs_cards WHERE ref_type = 'core_word' AND ref_id = ?", (word_id,)
    ).fetchone()
    if existing is not None:
        with conn:
            conn.execute("DELETE FROM srs_cards WHERE id = ?", (existing["id"],))
        return {"word_id": word_id, "saved_to_srs": False, "card_id": None}
    now = now or clock.now_utc()
    now_iso = clock.to_iso(now)
    card_id = f"srs:core:{word_id}"
    with conn:
        conn.execute(
            """
            INSERT INTO srs_cards
                (id, language, ref_type, ref_id, source, front, back, romanization, audio_text,
                 ease, interval_days, due_at, reps, lapses, state, suspended, created_at, updated_at)
            VALUES (?, ?, 'core_word', ?, 'core', ?, ?, ?, ?, 2.5, 0, ?, 0, 0, 'new', 0, ?, ?)
            """,
            (
                card_id,
                word["language"],
                word_id,
                word["word"],
                word["translation"],
                word["romanization"],
                word["audio_text"],
                now_iso,
                now_iso,
                now_iso,
            ),
        )
    return {"word_id": word_id, "saved_to_srs": True, "card_id": card_id}
