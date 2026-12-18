"""Time helpers. All local dates use Europe/Helsinki (server timezone)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Europe/Helsinki")
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def local_date_for(dt: datetime | None = None) -> str:
    dt = dt or now_utc()
    return dt.astimezone(LOCAL_TZ).date().isoformat()


def local_date() -> str:
    return local_date_for()


def weekday_key(date_str: str) -> str:
    return WEEKDAYS[date.fromisoformat(date_str).weekday()]


def date_add_days(date_str: str, days: int) -> str:
    return (date.fromisoformat(date_str) + timedelta(days=days)).isoformat()


def date_range(start_date: str, days: int) -> list[str]:
    return [date_add_days(start_date, i) for i in range(days)]
