"""Registry of supported language profiles."""

from __future__ import annotations

from . import fi, it, ru, uk, zh
from .base import LanguageProfile

_PROFILES: dict[str, LanguageProfile] = {
    profile.code: profile
    for profile in (
        it.PROFILE,
        fi.PROFILE,
        ru.PROFILE,
        uk.PROFILE,
        zh.PROFILE,
    )
}
_ORDER = ("it", "fi", "ru", "uk", "zh")


def get_profile(code: str) -> LanguageProfile | None:
    if not isinstance(code, str):
        return None
    return _PROFILES.get(code)


def all_profiles() -> list[LanguageProfile]:
    return [_PROFILES[code] for code in _ORDER]
