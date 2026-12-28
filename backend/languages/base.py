"""Language profile definition shared by validation, prompts and grading."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageProfile:
    code: str
    name: str
    native_name: str
    level_hint: str
    level_instructions: str
    romanization: str | None
    has_writing: bool
    romanization_required: bool
    accepts_latin_translit: bool
    accepts_pinyin: bool
    has_alphabet: bool
    typed_recall_allowed: bool

    def prompt_dict(self) -> dict:
        return {
            "name": self.name,
            "native_name": self.native_name,
            "level_hint": self.level_hint,
            "level_instructions": self.level_instructions,
            "romanization": self.romanization,
        }
