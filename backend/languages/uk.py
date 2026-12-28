"""Ukrainian language profile."""

from __future__ import annotations

from .base import LanguageProfile

PROFILE = LanguageProfile(
    code="uk",
    name="Ukrainian",
    native_name="Українська",
    level_hint="A0 speaking-focused",
    level_instructions=(
        "The learner is A0 and focused on speaking and listening. Use very short, "
        "high-frequency phrases in Cyrillic, and always add a Romanization line."
    ),
    romanization="Romanization",
    has_writing=False,
    romanization_required=True,
    accepts_latin_translit=True,
    accepts_pinyin=False,
    has_alphabet=True,
    typed_recall_allowed=True,
)
