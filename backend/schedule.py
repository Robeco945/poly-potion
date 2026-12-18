"""Weekly schedule resolution: which language is today's main language."""

from __future__ import annotations

from . import clock


def resolve_main_language(schedule: dict, active_languages: list[str], weekday: str) -> dict:
    """Return the scheduled language and the effective main language.

    If the scheduled language is inactive, walk forward through the week
    (wrapping) to the next day whose scheduled language is active. Falls back
    to the first active language if the schedule contains none of them.
    """
    scheduled = schedule.get(weekday)
    if scheduled in active_languages:
        return {"scheduled_language": scheduled, "main_language": scheduled, "fallback": False}
    try:
        start = clock.WEEKDAYS.index(weekday)
    except ValueError:
        start = 0
    for offset in range(1, 8):
        day = clock.WEEKDAYS[(start + offset) % 7]
        candidate = schedule.get(day)
        if candidate in active_languages:
            return {"scheduled_language": scheduled, "main_language": candidate, "fallback": True}
    fallback = active_languages[0] if active_languages else scheduled or "it"
    return {"scheduled_language": scheduled, "main_language": fallback, "fallback": True}


def main_language_for_date(schedule: dict, active_languages: list[str], date_str: str) -> dict:
    weekday = clock.weekday_key(date_str)
    result = resolve_main_language(schedule, active_languages, weekday)
    result["weekday"] = weekday
    return result
