"""Idempotent, additive SQLite schema migrations for Poly Potion."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

from . import db as dbmod

DEFAULT_SCHEDULE = {
    "mon": "it",
    "tue": "fi",
    "wed": "it",
    "thu": "fi",
    "fri": "ru",
    "sat": "zh",
    "sun": "uk",
}
DEFAULT_ACTIVE_LANGUAGES = ["it", "fi", "ru", "uk", "zh"]

MIGRATION_1 = [
    """
    CREATE TABLE IF NOT EXISTS languages (
        code TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        native_name TEXT NOT NULL,
        tts_lang TEXT NOT NULL DEFAULT '',
        has_writing INTEGER NOT NULL DEFAULT 1,
        romanization_required INTEGER NOT NULL DEFAULT 0,
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS content_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        daily_minutes INTEGER NOT NULL DEFAULT 15,
        active_languages TEXT NOT NULL,
        schedule TEXT NOT NULL,
        tts_rate REAL NOT NULL DEFAULT 0.9,
        ai_engine TEXT NOT NULL DEFAULT 'auto',
        onboarded INTEGER NOT NULL DEFAULT 0,
        tutor_autoplay INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS units (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        cefr TEXT NOT NULL DEFAULT 'A1',
        theme TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS phrase_packs (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        situation TEXT NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS lessons (
        id TEXT PRIMARY KEY,
        unit_id TEXT NOT NULL REFERENCES units(id),
        language TEXT NOT NULL REFERENCES languages(code),
        title TEXT NOT NULL,
        subtitle TEXT NOT NULL DEFAULT '',
        type TEXT NOT NULL DEFAULT 'lesson',
        cefr TEXT NOT NULL DEFAULT 'A1',
        pack_id TEXT REFERENCES phrase_packs(id),
        estimated_minutes INTEGER NOT NULL DEFAULT 10,
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS items (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        kind TEXT NOT NULL DEFAULT 'word',
        target TEXT NOT NULL,
        translation TEXT NOT NULL,
        romanization TEXT,
        literal TEXT,
        audio_text TEXT NOT NULL,
        tags TEXT NOT NULL DEFAULT '[]',
        notes TEXT NOT NULL DEFAULT '',
        lesson_id TEXT REFERENCES lessons(id),
        pack_id TEXT REFERENCES phrase_packs(id),
        situation TEXT,
        favourite INTEGER NOT NULL DEFAULT 0,
        sort_order INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS dialogues (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        lesson_id TEXT REFERENCES lessons(id),
        pack_id TEXT REFERENCES phrase_packs(id),
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        situation TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS dialogue_lines (
        id TEXT PRIMARY KEY,
        dialogue_id TEXT NOT NULL REFERENCES dialogues(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        speaker TEXT NOT NULL DEFAULT '',
        target TEXT NOT NULL,
        translation TEXT NOT NULL,
        romanization TEXT,
        literal TEXT,
        audio_text TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        UNIQUE (dialogue_id, seq)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS grammar_points (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        lesson_id TEXT REFERENCES lessons(id),
        title TEXT NOT NULL,
        explanation TEXT NOT NULL,
        examples TEXT NOT NULL DEFAULT '[]',
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS script_modules (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        lesson_id TEXT REFERENCES lessons(id),
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        sections TEXT NOT NULL DEFAULT '[]',
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS exercises (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        lesson_id TEXT REFERENCES lessons(id),
        item_id TEXT REFERENCES items(id),
        type TEXT NOT NULL,
        prompt TEXT NOT NULL,
        payload TEXT NOT NULL DEFAULT '{}',
        answer TEXT NOT NULL,
        alternatives TEXT NOT NULL DEFAULT '[]',
        explanation TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS srs_cards (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        ref_type TEXT NOT NULL,
        ref_id TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'lesson',
        front TEXT NOT NULL,
        back TEXT NOT NULL,
        romanization TEXT,
        audio_text TEXT,
        ease REAL NOT NULL DEFAULT 2.5,
        interval_days REAL NOT NULL DEFAULT 0,
        due_at TEXT NOT NULL,
        reps INTEGER NOT NULL DEFAULT 0,
        lapses INTEGER NOT NULL DEFAULT 0,
        state TEXT NOT NULL DEFAULT 'new',
        suspended INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (ref_type, ref_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_srs_cards_due ON srs_cards (due_at)",
    "CREATE INDEX IF NOT EXISTS idx_srs_cards_lang_due ON srs_cards (language, due_at)",
    """
    CREATE TABLE IF NOT EXISTS srs_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id TEXT NOT NULL REFERENCES srs_cards(id) ON DELETE CASCADE,
        grade TEXT NOT NULL,
        reviewed_at TEXT NOT NULL,
        review_date TEXT NOT NULL,
        prev_ease REAL NOT NULL,
        prev_interval_days REAL NOT NULL,
        prev_due_at TEXT NOT NULL,
        prev_state TEXT NOT NULL,
        new_ease REAL NOT NULL,
        new_interval_days REAL NOT NULL,
        new_due_at TEXT NOT NULL,
        new_state TEXT NOT NULL,
        language TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_srs_reviews_card ON srs_reviews (card_id)",
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL DEFAULT 'daily',
        language TEXT NOT NULL REFERENCES languages(code),
        date TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'in_progress',
        daily_minutes INTEGER NOT NULL,
        xp INTEGER NOT NULL DEFAULT 0,
        minutes REAL NOT NULL DEFAULT 0,
        started_at TEXT NOT NULL,
        completed_at TEXT,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sessions_date ON sessions (date)",
    "CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions (status)",
    """
    CREATE TABLE IF NOT EXISTS session_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        kind TEXT NOT NULL,
        ref_type TEXT,
        ref_id TEXT,
        language TEXT NOT NULL,
        payload TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'pending',
        response TEXT NOT NULL DEFAULT '{}',
        result TEXT NOT NULL DEFAULT '{}',
        completed_at TEXT,
        UNIQUE (session_id, seq)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS lesson_progress (
        lesson_id TEXT PRIMARY KEY REFERENCES lessons(id) ON DELETE CASCADE,
        status TEXT NOT NULL DEFAULT 'in_progress',
        attempts INTEGER NOT NULL DEFAULT 0,
        started_at TEXT NOT NULL,
        completed_at TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT NOT NULL,
        date TEXT NOT NULL,
        created_at TEXT NOT NULL,
        language TEXT,
        ref_type TEXT,
        ref_id TEXT,
        minutes REAL NOT NULL DEFAULT 0,
        xp INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL DEFAULT '{}'
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_events_date ON events (date)",
    "CREATE INDEX IF NOT EXISTS idx_events_type_date ON events (type, date)",
    "CREATE INDEX IF NOT EXISTS idx_events_language ON events (language)",
    """
    CREATE TABLE IF NOT EXISTS chat_threads (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL REFERENCES languages(code),
        scenario TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '',
        engine_pref TEXT NOT NULL DEFAULT 'auto',
        last_engine TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        opencode_session_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_messages (
        id TEXT PRIMARY KEY,
        thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        engine TEXT,
        created_at TEXT NOT NULL,
        translation TEXT,
        translation_engine TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages (thread_id, created_at)",
    """
    CREATE TABLE IF NOT EXISTS tutor_memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lang TEXT NULL,
        kind TEXT NOT NULL,
        text TEXT NOT NULL,
        source_thread_id TEXT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_tutor_memory_created ON tutor_memory (created_at, id)",
    """
    CREATE TABLE IF NOT EXISTS core_words (
        id TEXT PRIMARY KEY,
        lang TEXT NOT NULL REFERENCES languages(code),
        rank INTEGER NOT NULL,
        word TEXT NOT NULL,
        translation TEXT NOT NULL,
        literal TEXT,
        romanization TEXT,
        audio_text TEXT NOT NULL,
        group_name TEXT NOT NULL,
        tags TEXT NOT NULL DEFAULT '[]',
        sort_order INTEGER NOT NULL DEFAULT 0,
        pos TEXT,
        form_groups TEXT NOT NULL DEFAULT '[]',
        examples TEXT NOT NULL DEFAULT '[]'
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_core_words_lang_rank ON core_words (lang, rank)",
    """
    CREATE TABLE IF NOT EXISTS sentence_patterns (
        id TEXT PRIMARY KEY,
        lang TEXT NOT NULL REFERENCES languages(code),
        title TEXT NOT NULL,
        formula TEXT NOT NULL,
        grammar_note TEXT NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sentence_patterns_lang ON sentence_patterns (lang, sort_order)",
    """
    CREATE TABLE IF NOT EXISTS sentence_builders (
        id TEXT PRIMARY KEY,
        lang TEXT NOT NULL REFERENCES languages(code),
        pattern_id TEXT NOT NULL REFERENCES sentence_patterns(id),
        target TEXT NOT NULL,
        translation TEXT NOT NULL,
        literal TEXT,
        romanization TEXT,
        tokens TEXT NOT NULL DEFAULT '[]',
        gap_word TEXT NOT NULL,
        focus_word_id TEXT NOT NULL REFERENCES core_words(id),
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sentence_builders_lang ON sentence_builders (lang, sort_order)",
    "CREATE INDEX IF NOT EXISTS idx_sentence_builders_pattern ON sentence_builders (pattern_id)",
    """
    CREATE TABLE IF NOT EXISTS alphabet_meta (
        lang TEXT PRIMARY KEY REFERENCES languages(code),
        title TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        special_notes TEXT NOT NULL DEFAULT '[]'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS alphabet_letters (
        id TEXT PRIMARY KEY,
        lang TEXT NOT NULL REFERENCES languages(code),
        sort_order INTEGER NOT NULL DEFAULT 0,
        upper TEXT NOT NULL,
        lower TEXT NOT NULL,
        name TEXT NOT NULL,
        pronunciation TEXT NOT NULL,
        latin TEXT NOT NULL,
        note TEXT,
        words TEXT NOT NULL DEFAULT '[]',
        cases TEXT NOT NULL DEFAULT '[]'
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_alphabet_letters_lang_sort ON alphabet_letters (lang, sort_order)",
]

MIGRATIONS: list[tuple[int, list[str]]] = [(1, MIGRATION_1)]


def _ensure_chat_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_threads)").fetchall()}
    if "opencode_session_id" not in cols:
        conn.execute("ALTER TABLE chat_threads ADD COLUMN opencode_session_id TEXT")


def _ensure_chat_message_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "translation" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN translation TEXT")
    if "translation_engine" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN translation_engine TEXT")


def _ensure_literal_columns(conn: sqlite3.Connection) -> None:
    item_cols = {row[1] for row in conn.execute("PRAGMA table_info(items)").fetchall()}
    if "literal" not in item_cols:
        conn.execute("ALTER TABLE items ADD COLUMN literal TEXT")
    line_cols = {row[1] for row in conn.execute("PRAGMA table_info(dialogue_lines)").fetchall()}
    if "literal" not in line_cols:
        conn.execute("ALTER TABLE dialogue_lines ADD COLUMN literal TEXT")


def _ensure_settings_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(settings)").fetchall()}
    if "tutor_autoplay" not in cols:
        conn.execute("ALTER TABLE settings ADD COLUMN tutor_autoplay INTEGER NOT NULL DEFAULT 1")


def _ensure_tutor_memory(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tutor_memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lang TEXT NULL,
            kind TEXT NOT NULL,
            text TEXT NOT NULL,
            source_thread_id TEXT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tutor_memory_created ON tutor_memory (created_at, id)")


def _ensure_core_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS core_words (
            id TEXT PRIMARY KEY,
            lang TEXT NOT NULL REFERENCES languages(code),
            rank INTEGER NOT NULL,
            word TEXT NOT NULL,
            translation TEXT NOT NULL,
            literal TEXT,
            romanization TEXT,
            audio_text TEXT NOT NULL,
            group_name TEXT NOT NULL,
            tags TEXT NOT NULL DEFAULT '[]',
            sort_order INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_core_words_lang_rank ON core_words (lang, rank)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sentence_patterns (
            id TEXT PRIMARY KEY,
            lang TEXT NOT NULL REFERENCES languages(code),
            title TEXT NOT NULL,
            formula TEXT NOT NULL,
            grammar_note TEXT NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sentence_patterns_lang ON sentence_patterns (lang, sort_order)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sentence_builders (
            id TEXT PRIMARY KEY,
            lang TEXT NOT NULL REFERENCES languages(code),
            pattern_id TEXT NOT NULL REFERENCES sentence_patterns(id),
            target TEXT NOT NULL,
            translation TEXT NOT NULL,
            literal TEXT,
            romanization TEXT,
            tokens TEXT NOT NULL DEFAULT '[]',
            gap_word TEXT NOT NULL,
            focus_word_id TEXT NOT NULL REFERENCES core_words(id),
            sort_order INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sentence_builders_lang ON sentence_builders (lang, sort_order)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sentence_builders_pattern ON sentence_builders (pattern_id)")


def _ensure_alphabet_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alphabet_meta (
            lang TEXT PRIMARY KEY REFERENCES languages(code),
            title TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            special_notes TEXT NOT NULL DEFAULT '[]'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alphabet_letters (
            id TEXT PRIMARY KEY,
            lang TEXT NOT NULL REFERENCES languages(code),
            sort_order INTEGER NOT NULL DEFAULT 0,
            upper TEXT NOT NULL,
            lower TEXT NOT NULL,
            name TEXT NOT NULL,
            pronunciation TEXT NOT NULL,
            latin TEXT NOT NULL,
            note TEXT,
            words TEXT NOT NULL DEFAULT '[]',
            cases TEXT NOT NULL DEFAULT '[]'
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alphabet_letters_lang_sort ON alphabet_letters (lang, sort_order)"
    )


def _ensure_core_word_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(core_words)").fetchall()}
    if "pos" not in cols:
        conn.execute("ALTER TABLE core_words ADD COLUMN pos TEXT")
    if "form_groups" not in cols:
        conn.execute("ALTER TABLE core_words ADD COLUMN form_groups TEXT NOT NULL DEFAULT '[]'")
    if "examples" not in cols:
        conn.execute("ALTER TABLE core_words ADD COLUMN examples TEXT NOT NULL DEFAULT '[]'")


def _ensure_lesson_drill_stats(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lesson_drill_stats (
            lesson_id TEXT PRIMARY KEY REFERENCES lessons(id) ON DELETE CASCADE,
            attempts INTEGER NOT NULL DEFAULT 0,
            best INTEGER NOT NULL DEFAULT 0,
            last_score INTEGER NOT NULL DEFAULT 0,
            last_at TEXT NOT NULL,
            best_pct INTEGER,
            last_total INTEGER
        )
        """
    )


def _ensure_lesson_production_stats(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lesson_production_stats (
            lesson_id TEXT PRIMARY KEY REFERENCES lessons(id) ON DELETE CASCADE,
            attempts INTEGER NOT NULL DEFAULT 0,
            best INTEGER NOT NULL DEFAULT 0,
            last_score INTEGER NOT NULL DEFAULT 0,
            last_at TEXT NOT NULL,
            best_pct INTEGER,
            last_total INTEGER
        )
        """
    )


def _ensure_question_history(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS question_history (
            scope TEXT NOT NULL,
            ref_id TEXT NOT NULL,
            last_served_at TEXT NOT NULL,
            seen_count INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (scope, ref_id)
        )
        """
    )


def _ensure_sentence_word_stats(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sentence_word_stats (
            language TEXT NOT NULL,
            word_key TEXT NOT NULL,
            display TEXT NOT NULL,
            correct_count INTEGER NOT NULL DEFAULT 0,
            missed_count INTEGER NOT NULL DEFAULT 0,
            substituted_count INTEGER NOT NULL DEFAULT 0,
            last_outcome TEXT NOT NULL DEFAULT '',
            last_got TEXT,
            last_target TEXT NOT NULL DEFAULT '',
            last_translation TEXT NOT NULL DEFAULT '',
            last_lesson_id TEXT NOT NULL DEFAULT '',
            last_seen_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (language, word_key)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sentence_word_stats_lang ON sentence_word_stats (language)"
    )


def _ensure_word_mastery(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS word_mastery (
            item_kind TEXT NOT NULL,
            ref_id TEXT NOT NULL,
            language TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            correct_count INTEGER NOT NULL DEFAULT 0,
            wrong_count INTEGER NOT NULL DEFAULT 0,
            streak_correct INTEGER NOT NULL DEFAULT 0,
            last_correct INTEGER,
            last_tested_at TEXT,
            last_served_at TEXT,
            known_override INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (item_kind, ref_id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_word_mastery_lang ON word_mastery (language)"
    )


def _backfill_best_stats_from_events(conn: sqlite3.Connection) -> None:
    aggregates: dict[tuple[str, str], list[int]] = {}
    rows = conn.execute(
        """
        SELECT id, type, ref_id, payload FROM events
        WHERE type IN ('lesson_drill_completed', 'lesson_production_completed')
        ORDER BY id ASC
        """
    ).fetchall()
    for row in rows:
        event_type, lesson_id, raw_payload = row[1], row[2], row[3]
        if not lesson_id:
            continue
        payload = dbmod.loads(raw_payload, {})
        if not isinstance(payload, dict):
            continue
        total = payload.get("total")
        correct = payload.get("correct")
        if isinstance(total, bool) or not isinstance(total, (int, float)) or total < 1:
            continue
        if isinstance(correct, bool) or not isinstance(correct, (int, float)):
            continue
        if not (math.isfinite(total) and math.isfinite(correct)):
            continue
        pct = int(100 * correct / total + 0.5)
        table = (
            "lesson_drill_stats"
            if event_type == "lesson_drill_completed"
            else "lesson_production_stats"
        )
        key = (table, lesson_id)
        entry = aggregates.get(key)
        if entry is None:
            aggregates[key] = [pct, int(total)]
        else:
            entry[0] = max(entry[0], pct)
            entry[1] = int(total)

    for table in ("lesson_drill_stats", "lesson_production_stats"):
        stats_rows = conn.execute(
            f"SELECT lesson_id, best_pct, last_total FROM {table}"
        ).fetchall()
        for srow in stats_rows:
            lesson_id, cur_pct, cur_total = srow[0], srow[1], srow[2]
            if cur_pct is not None and cur_total is not None:
                continue
            agg = aggregates.get((table, lesson_id))
            if agg is None:
                continue
            new_pct = cur_pct if cur_pct is not None else agg[0]
            new_total = cur_total if cur_total is not None else agg[1]
            conn.execute(
                f"UPDATE {table} SET best_pct = ?, last_total = ? WHERE lesson_id = ?",
                (new_pct, new_total, lesson_id),
            )


def _ensure_quiz_best_columns(conn: sqlite3.Connection) -> None:
    for table in ("lesson_drill_stats", "lesson_production_stats"):
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if "best_pct" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN best_pct INTEGER")
        if "last_total" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN last_total INTEGER")
    _backfill_best_stats_from_events(conn)


def _ensure_tutor_utility_sessions(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tutor_utility_sessions (
            scope TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )


def _ensure_settings_row(conn: sqlite3.Connection) -> None:
    now = dbmod.now_iso()
    conn.execute(
        """
        INSERT OR IGNORE INTO settings
            (id, daily_minutes, active_languages, schedule, tts_rate, ai_engine, onboarded, tutor_autoplay, created_at, updated_at)
        VALUES (1, 15, ?, ?, 0.9, 'auto', 0, 1, ?, ?)
        """,
        (
            dbmod.dumps(DEFAULT_ACTIVE_LANGUAGES),
            dbmod.dumps(DEFAULT_SCHEDULE),
            now,
            now,
        ),
    )


def init_db(db_or_conn) -> None:
    """Apply pending migrations. Safe to call repeatedly; never drops data."""
    own = not isinstance(db_or_conn, sqlite3.Connection)
    conn = dbmod.connect(db_or_conn) if own else db_or_conn
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        with conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations"
            ).fetchone()
            current = row[0] if row is not None else 0
            for version, statements in MIGRATIONS:
                if version <= current:
                    continue
                for statement in statements:
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, dbmod.now_iso()),
                )
            _ensure_chat_columns(conn)
            _ensure_chat_message_columns(conn)
            _ensure_literal_columns(conn)
            _ensure_settings_columns(conn)
            _ensure_tutor_memory(conn)
            _ensure_core_tables(conn)
            _ensure_core_word_columns(conn)
            _ensure_alphabet_tables(conn)
            _ensure_lesson_drill_stats(conn)
            _ensure_lesson_production_stats(conn)
            _ensure_question_history(conn)
            _ensure_sentence_word_stats(conn)
            _ensure_word_mastery(conn)
            _ensure_quiz_best_columns(conn)
            _ensure_tutor_utility_sessions(conn)
            _ensure_settings_row(conn)
    finally:
        if own:
            conn.close()
