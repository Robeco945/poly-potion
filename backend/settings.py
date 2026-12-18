"""Single-profile settings with validation."""

from __future__ import annotations

from . import clock
from . import db as dbmod

AI_ENGINES = ("auto", "opencode", "deepseek", "ollama")
ALLOWED_KEYS = {
    "daily_minutes",
    "active_languages",
    "schedule",
    "tts_rate",
    "ai_engine",
    "onboarded",
    "tutor_autoplay",
}


def _known_languages(conn) -> set[str]:
    return {r["code"] for r in conn.execute("SELECT code FROM languages").fetchall()}


def get_settings(conn) -> dict:
    row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    if row is None:
        from . import schema

        schema.init_db(conn)
        row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    return {
        "daily_minutes": row["daily_minutes"],
        "active_languages": dbmod.loads(row["active_languages"], []),
        "schedule": dbmod.loads(row["schedule"], {}),
        "tts_rate": row["tts_rate"],
        "ai_engine": row["ai_engine"],
        "onboarded": bool(row["onboarded"]),
        "tutor_autoplay": bool(row["tutor_autoplay"]),
        "updated_at": row["updated_at"],
    }


def validate_settings(conn, payload, current: dict) -> tuple[dict, list[str]]:
    errors: list[str] = []
    updates: dict = {}
    if not isinstance(payload, dict):
        return {}, ["body must be a JSON object"]
    for key in payload:
        if key not in ALLOWED_KEYS:
            errors.append(f"unknown setting '{key}'")
    known = _known_languages(conn)

    if "daily_minutes" in payload:
        value = payload["daily_minutes"]
        if isinstance(value, bool) or not isinstance(value, int):
            errors.append("daily_minutes must be an integer between 1 and 180")
        elif not 1 <= value <= 180:
            errors.append("daily_minutes must be between 1 and 180")
        else:
            updates["daily_minutes"] = value

    if "active_languages" in payload:
        value = payload["active_languages"]
        if not isinstance(value, list) or not value:
            errors.append("active_languages must be a non-empty list of language codes")
        elif not all(isinstance(v, str) for v in value):
            errors.append("active_languages must contain strings")
        elif len(set(value)) != len(value):
            errors.append("active_languages must not contain duplicates")
        elif not set(value).issubset(known):
            bad = sorted(set(value) - known)
            errors.append(f"active_languages contains unknown codes: {', '.join(bad)}")
        else:
            updates["active_languages"] = list(value)

    if "schedule" in payload:
        value = payload["schedule"]
        if not isinstance(value, dict):
            errors.append("schedule must be an object mapping weekday to language code")
        else:
            merged = dict(current.get("schedule", {}))
            for day, lang in value.items():
                if day not in clock.WEEKDAYS:
                    errors.append(f"schedule has unknown weekday '{day}' (use mon..sun)")
                    continue
                if not isinstance(lang, str) or lang not in known:
                    errors.append(f"schedule[{day}] has unknown language code {lang!r}")
                    continue
                merged[day] = lang
            missing = [d for d in clock.WEEKDAYS if d not in merged]
            if missing:
                errors.append(f"schedule is missing weekdays: {', '.join(missing)}")
            if not errors or all(d in merged for d in clock.WEEKDAYS):
                updates["schedule"] = {d: merged[d] for d in clock.WEEKDAYS}

    if "tts_rate" in payload:
        value = payload["tts_rate"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append("tts_rate must be a number between 0.5 and 2.0")
        elif not 0.5 <= float(value) <= 2.0:
            errors.append("tts_rate must be between 0.5 and 2.0")
        else:
            updates["tts_rate"] = round(float(value), 2)

    if "ai_engine" in payload:
        value = payload["ai_engine"]
        if value not in AI_ENGINES:
            errors.append(f"ai_engine must be one of: {', '.join(AI_ENGINES)}")
        else:
            updates["ai_engine"] = value

    if "onboarded" in payload:
        value = payload["onboarded"]
        if not isinstance(value, bool):
            errors.append("onboarded must be a boolean")
        else:
            updates["onboarded"] = 1 if value else 0

    if "tutor_autoplay" in payload:
        value = payload["tutor_autoplay"]
        if not isinstance(value, bool):
            errors.append("tutor_autoplay must be a boolean")
        else:
            updates["tutor_autoplay"] = 1 if value else 0

    return updates, errors


def update_settings(conn, payload) -> tuple[dict, list[str]]:
    current = get_settings(conn)
    updates, errors = validate_settings(conn, payload, current)
    if errors:
        return current, errors
    if "active_languages" in updates:
        updates["active_languages"] = dbmod.dumps(updates["active_languages"])
    if "schedule" in updates:
        updates["schedule"] = dbmod.dumps(updates["schedule"])
    if updates:
        assignments = ", ".join(f"{key} = ?" for key in updates)
        values = list(updates.values())
        values.append(dbmod.now_iso())
        with conn:
            conn.execute(f"UPDATE settings SET {assignments}, updated_at = ? WHERE id = 1", values)
    return get_settings(conn), []
