"""Italian language profile."""

from __future__ import annotations

from .base import LanguageProfile

PROFILE = LanguageProfile(
    code="it",
    name="Italian",
    native_name="Italiano",
    level_hint="A1 → conversational B1",
    level_instructions=(
        "The learner is A1 and working toward conversational B1, with family from "
        "Squinzano (Lecce, Puglia). Use simple standard Italian; when the scenario is "
        "family or Squinzano you may add light Salento/Pugliese warmth."
    ),
    romanization=None,
    has_writing=True,
    romanization_required=False,
    accepts_latin_translit=False,
    accepts_pinyin=False,
    has_alphabet=False,
    typed_recall_allowed=True,
)
