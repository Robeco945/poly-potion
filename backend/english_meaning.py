"""Shared tolerant English-meaning variants, surfaces and grading (leaf module)."""

from __future__ import annotations

import re

from . import grading


def _expand_variant(v: str) -> list[str]:
    expanded = [v]
    to_stripped = re.sub(r"(?i)^to\s+", "", v)
    if to_stripped != v and to_stripped.strip():
        expanded.append(to_stripped)
    art_stripped = re.sub(r"(?i)^(?:a|an|the)\s+", "", v)
    if art_stripped != v and art_stripped.strip():
        expanded.append(art_stripped)
    return expanded


def meaning_variants(translation: str) -> tuple[list[str], list[str]]:
    """Return (base_variants, surfaces): ordered-unique non-empty base variants and expanded surfaces."""
    raw = translation or ""
    stripped = re.sub(r"\([^)]*\)", " ", raw)
    cleaned = re.sub(r"\s+", " ", stripped).strip()
    if not cleaned:
        cleaned = raw.strip()
    parts = [p.strip() for p in re.split(r"[;/]", cleaned) if p.strip()]

    base_variants: list[str] = []
    seen_base: set[str] = set()
    for v in [*parts, cleaned]:
        if v and v not in seen_base:
            seen_base.add(v)
            base_variants.append(v)

    surfaces: list[str] = []
    seen_surf: set[str] = set()
    for v in base_variants:
        for s in _expand_variant(v):
            if s and s not in seen_surf:
                seen_surf.add(s)
                surfaces.append(s)
    return base_variants, surfaces


def accepted_norms(translation: str) -> set[str]:
    _variants, surfaces = meaning_variants(translation)
    return {grading.normalize_text(s) for s in surfaces if grading.normalize_text(s)}


def grade_english_meaning(answer: str, translation: str) -> dict:
    base_variants, surfaces = meaning_variants(translation)
    expected = base_variants[0] if base_variants else (translation or "").strip()
    alternatives = [s for s in surfaces if s != expected]
    g = grading.grade_text_answer(answer, expected, alternatives=alternatives)
    return {
        "correct": g["correct"],
        "near_miss": g["near_miss"],
        "accent_hint": g["accent_hint"],
        "expected": expected,
        "expected_full": translation,
    }
