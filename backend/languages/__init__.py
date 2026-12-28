"""Per-language profiles and capability flags."""

from .base import LanguageProfile
from .registry import all_profiles, get_profile

__all__ = ["LanguageProfile", "get_profile", "all_profiles"]
