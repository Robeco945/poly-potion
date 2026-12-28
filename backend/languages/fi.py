"""Finnish language profile."""

from __future__ import annotations

from .base import LanguageProfile

PROFILE = LanguageProfile(
    code="fi",
    name="Finnish",
    native_name="Suomi",
    level_hint="A2–B1 everyday",
    level_instructions=(
        "The learner lives in Finland and is working toward A2–B1 everyday "
        "conversational Finnish. Use common everyday phrases and simple structures."
    ),
    romanization=None,
    has_writing=True,
    romanization_required=False,
    accepts_latin_translit=False,
    accepts_pinyin=False,
    has_alphabet=False,
    typed_recall_allowed=True,
)
