"""Mandarin Chinese language profile."""

from __future__ import annotations

from .base import LanguageProfile

PROFILE = LanguageProfile(
    code="zh",
    name="Mandarin Chinese",
    native_name="中文",
    level_hint="A0 speaking-focused",
    level_instructions=(
        "The learner is A0 and focused on speaking and listening. Use very short, "
        "high-frequency Mandarin phrases in simplified hanzi, and always add a Pinyin "
        "line with tone marks."
    ),
    romanization="Pinyin",
    has_writing=False,
    romanization_required=True,
    accepts_latin_translit=False,
    accepts_pinyin=True,
    has_alphabet=False,
    typed_recall_allowed=False,
)
