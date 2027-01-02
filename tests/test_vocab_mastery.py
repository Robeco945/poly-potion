"""T3 word mastery, weak-first ordering, results recording and Test my words API (AC31-AC37)."""

from __future__ import annotations

import json
import random
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import create_app
from backend import clock
from backend import core as core_mod
from backend import db as dbmod
from backend import drills as drills_mod
from backend import grading
from backend import mastery
from backend import production as production_mod
from backend import progress
from backend import schema
from backend import vocab

CONTENT_ROOT = Path(__file__).resolve().parent.parent / "content"
NOW = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-28T10:00:00+00:00"
TODAY = "2026-12-28"
BASELINE_EXPORT_KEYS = {
    "app", "export_version", "exported_at", "content_meta", "settings", "srs",
    "progress", "phrasebook", "chat", "tutor_memory",
}


@pytest.fixture
def full_app(tmp_path, set_now):
    set_now(NOW)
    application = create_app(
        db_path=tmp_path / "full.sqlite3", content_dir=CONTENT_ROOT, seed=True
    )
    application.config["TESTING"] = True
    return application


@pytest.fixture
def full_client(full_app):
    return full_app.test_client()


@pytest.fixture
def full_db(full_app):
    conn = dbmod.connect(full_app.config["DB_PATH"])
    yield conn
    conn.close()


def _unlock_language(db, lang: str) -> None:
    with db:
        db.execute(
            """
            INSERT OR REPLACE INTO lesson_progress
                (lesson_id, status, attempts, started_at, completed_at, updated_at)
            SELECT id, 'completed', 1, ?, ?, ? FROM lessons WHERE language = ?
            """,
            (NOW_ISO, NOW_ISO, NOW_ISO, lang),
        )


def _complete_lesson(db, lesson_id: str, status: str = "completed") -> None:
    with db:
        db.execute(
            """
            INSERT OR REPLACE INTO lesson_progress
                (lesson_id, status, attempts, started_at, completed_at, updated_at)
            VALUES (?, ?, 1, ?, ?, ?)
            """,
            (lesson_id, status, NOW_ISO, NOW_ISO if status == "completed" else None, NOW_ISO),
        )


def _save_srs_item(db, ref_type: str, ref_id: str, lang: str, suspended: int = 0) -> None:
    sid = f"srs:{ref_type}:{ref_id}"
    with db:
        db.execute(
            """
            INSERT OR REPLACE INTO srs_cards
                (id, language, ref_type, ref_id, source, front, back, ease, interval_days,
                 due_at, reps, lapses, state, suspended, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'test', 'f', 'b', 2.5, 0, ?, 0, 0, 'new', ?, ?, ?)
            """,
            (sid, lang, ref_type, ref_id, NOW_ISO, suspended, NOW_ISO, NOW_ISO),
        )


def _snapshot(conn, table: str) -> list[tuple]:
    rows = conn.execute(f"SELECT * FROM {table}").fetchall()
    return sorted((tuple(row) for row in rows), key=repr)


def _insert_mastery(
    db,
    item_kind: str,
    ref_id: str,
    lang: str,
    *,
    attempts: int = 0,
    correct_count: int = 0,
    wrong_count: int = 0,
    streak_correct: int = 0,
    last_correct=None,
    last_served_at=None,
    last_tested_at=None,
    known_override: int = 0,
) -> None:
    with db:
        db.execute(
            """
            INSERT OR REPLACE INTO word_mastery
                (item_kind, ref_id, language, attempts, correct_count, wrong_count,
                 streak_correct, last_correct, last_served_at, last_tested_at,
                 known_override, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_kind, ref_id, lang, attempts, correct_count, wrong_count,
                streak_correct, last_correct, last_served_at, last_tested_at,
                known_override, NOW_ISO,
            ),
        )


def _get_mastery_row(db, item_kind: str, ref_id: str):
    return db.execute(
        "SELECT * FROM word_mastery WHERE item_kind = ? AND ref_id = ?",
        (item_kind, ref_id),
    ).fetchone()


def _insert_custom_lesson(db, lesson_id: str, lang: str) -> None:
    unit_id = db.execute(
        "SELECT id FROM units WHERE language = ? ORDER BY sort_order, id LIMIT 1", (lang,)
    ).fetchone()["id"]
    with db:
        db.execute(
            """
            INSERT INTO lessons (id, unit_id, language, title, subtitle, type, cefr, estimated_minutes, sort_order)
            VALUES (?, ?, ?, 'Test pool', '', 'lesson', 'A1', 5, 999)
            """,
            (lesson_id, unit_id, lang),
        )


def _insert_custom_item(
    db,
    item_id: str,
    lang: str,
    target: str,
    translation: str,
    *,
    kind: str = "word",
    lesson_id=None,
    sort_order: int = 1,
) -> None:
    with db:
        db.execute(
            """
            INSERT INTO items
                (id, language, kind, target, translation, romanization, literal, audio_text,
                 tags, notes, lesson_id, favourite, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, NULL, NULL, ?, '[]', '', ?, 0, ?, ?, ?)
            """,
            (item_id, lang, kind, target, translation, target or "audio", lesson_id, sort_order, NOW_ISO, NOW_ISO),
        )


# ---------------------------------------------------------------------------
# AC31: schema, omitted results, validation atomicity, valid upserts
# ---------------------------------------------------------------------------


def test_ac31_schema_columns_pk_and_double_init(full_db, tmp_path):
    expected_cols = {
        "item_kind": ("TEXT", 1),
        "ref_id": ("TEXT", 1),
        "language": ("TEXT", 1),
        "attempts": ("INTEGER", 1),
        "correct_count": ("INTEGER", 1),
        "wrong_count": ("INTEGER", 1),
        "streak_correct": ("INTEGER", 1),
        "last_correct": ("INTEGER", 0),
        "last_tested_at": ("TEXT", 0),
        "last_served_at": ("TEXT", 0),
        "known_override": ("INTEGER", 1),
        "updated_at": ("TEXT", 1),
    }
    cols = full_db.execute("PRAGMA table_info(word_mastery)").fetchall()
    assert {r["name"] for r in cols} == set(expected_cols)
    assert len(cols) == 12
    for r in cols:
        t, notnull = expected_cols[r["name"]]
        assert (r["type"], r["notnull"]) == (t, notnull), r["name"]
    pk = {r["name"]: r["pk"] for r in cols if r["pk"]}
    assert pk == {"item_kind": 1, "ref_id": 2}
    indexes = {
        r["name"]
        for r in full_db.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='word_mastery'"
        ).fetchall()
    }
    assert "idx_word_mastery_lang" in indexes

    # Legacy pre-T3 DB without word_mastery gains it without touching other rows.
    legacy_path = tmp_path / "legacy.sqlite3"
    schema.init_db(str(legacy_path))
    conn = dbmod.connect(legacy_path)
    try:
        with conn:
            conn.execute("DROP TABLE word_mastery")
            conn.execute(
                "INSERT INTO events (type, date, created_at, language, minutes, xp, payload) VALUES ('keep', '2026-12-01', ?, 'ru', 1, 3, '{}')",
                (NOW_ISO,),
            )
        events_before = _snapshot(conn, "events")
        settings_before = _snapshot(conn, "settings")
        schema.init_db(conn)
        schema.init_db(conn)
        assert _snapshot(conn, "events") == events_before
        assert _snapshot(conn, "settings") == settings_before
        assert conn.execute("SELECT COUNT(*) FROM word_mastery").fetchone()[0] == 0
    finally:
        conn.close()

    _insert_mastery(full_db, "item", "keep.row", "ru", attempts=3, streak_correct=2)
    before_wm = _snapshot(full_db, "word_mastery")
    other_tables = {
        t: _snapshot(full_db, t)
        for t in ("events", "srs_cards", "srs_reviews", "lesson_progress", "question_history", "lesson_drill_stats")
    }
    schema.init_db(full_db)
    schema.init_db(full_db)
    assert _snapshot(full_db, "word_mastery") == before_wm
    for t, snap in other_tables.items():
        assert _snapshot(full_db, t) == snap, t


def _baseline_complete_payloads(kind: str, lesson_id: str, lang: str) -> tuple[str, dict]:
    if kind == "drill":
        return f"/api/lessons/{lesson_id}/drill/complete", {"total": 5, "correct": 4, "seconds": 70}
    if kind == "production":
        return f"/api/lessons/{lesson_id}/production/complete", {"total": 5, "correct": 2, "seconds": 80}
    return "/api/core/quiz/complete", {"lang": lang, "total": 5, "correct": 3, "seconds": 90}


@pytest.mark.parametrize("kind", ["drill", "production", "core"])
def test_ac31_results_omitted_or_none_byte_identical_to_baseline(tmp_path, set_now, kind):
    set_now(NOW)
    lesson_id = "ru.l1"
    lang = "ru"
    url, payload = _baseline_complete_payloads(kind, lesson_id, lang)
    results_by_variant = {}
    snapshots_by_variant = {}
    for variant in ("omitted", "none"):
        db_path = tmp_path / f"{kind}-{variant}.sqlite3"
        app = create_app(db_path=db_path, content_dir=CONTENT_ROOT, seed=True)
        app.config["TESTING"] = True
        c = app.test_client()
        conn = dbmod.connect(db_path)
        try:
            _unlock_language(conn, lang)
            body = dict(payload)
            if variant == "none":
                body["results"] = None
            r = c.post(url, json=body)
            assert r.status_code == 200, r.get_json()
            results_by_variant[variant] = r.get_json()
            snapshots_by_variant[variant] = {
                t: _snapshot(conn, t)
                for t in ("events", "lesson_drill_stats", "lesson_production_stats", "word_mastery")
            }
            assert _snapshot(conn, "word_mastery") == []
        finally:
            conn.close()
    assert results_by_variant["omitted"] == results_by_variant["none"]
    assert snapshots_by_variant["omitted"] == snapshots_by_variant["none"]


@pytest.mark.parametrize("endpoint", ["drill", "production", "core"])
def test_ac31_invalid_results_matrix_zero_writes(full_client, full_db, endpoint):
    _unlock_language(full_db, "ru")
    ru_items = [r["id"] for r in full_db.execute("SELECT id FROM items WHERE language = 'ru' ORDER BY id LIMIT 60").fetchall()]
    ru_cores = [r["id"] for r in full_db.execute("SELECT id FROM core_words WHERE lang = 'ru' ORDER BY id LIMIT 60").fetchall()]
    fi_item = full_db.execute("SELECT id FROM items WHERE language = 'fi' LIMIT 1").fetchone()["id"]
    it_core = full_db.execute("SELECT id FROM core_words WHERE lang = 'it' LIMIT 1").fetchone()["id"]
    ru_item = ru_items[0]
    ru_core = ru_cores[0]

    if endpoint == "drill":
        url = "/api/lessons/ru.l1/drill/complete"
        base = {"total": 5, "correct": 3, "seconds": 40}
        valid_kind, valid_ref = "item", ru_item
        other_kind, other_valid_ref = "core_word", ru_core
        foreign_ref = fi_item
        stats_table = "lesson_drill_stats"
    elif endpoint == "production":
        url = "/api/lessons/ru.l1/production/complete"
        base = {"total": 5, "correct": 3, "seconds": 40}
        valid_kind, valid_ref = "item", ru_item
        other_kind, other_valid_ref = "core_word", ru_core
        foreign_ref = fi_item
        stats_table = "lesson_production_stats"
    else:
        url = "/api/core/quiz/complete"
        base = {"lang": "ru", "total": 5, "correct": 3, "seconds": 40}
        valid_kind, valid_ref = "core_word", ru_core
        other_kind, other_valid_ref = "item", ru_item
        foreign_ref = it_core
        stats_table = "lesson_production_stats"

    # Pre-populate existing stats & mastery rows so we prove updates do not happen on failure.
    seed_body = {**base, "results": [{"kind": valid_kind, "ref_id": valid_ref, "correct": True}]}
    assert full_client.post(url, json=seed_body).status_code == 200
    _insert_mastery(full_db, valid_kind, other_valid_ref if other_kind == valid_kind else valid_ref, "ru", attempts=2)

    invalid_cases = [
        "not a list",
        123,
        {"a": 1},
        [dict(kind=valid_kind, ref_id=valid_ref, correct=True)] * 6,  # len 6 > total 5
        [dict(kind=valid_kind, ref_id=other_valid_ref, correct=True)] * 2 + [
            dict(kind=valid_kind, ref_id=rid, correct=True)
            for rid in (ru_cores if valid_kind == "core_word" else ru_items)[1:49]
        ],  # len > 50 with total=50 tested separately below
        [123],
        ["not-dict"],
        [None],
        [{"ref_id": valid_ref, "correct": True}],
        [{"kind": other_kind, "ref_id": other_valid_ref, "correct": True}],
        [{"kind": "unknown", "ref_id": valid_ref, "correct": True}],
        [{"kind": None, "ref_id": valid_ref, "correct": True}],
        [{"kind": valid_kind, "correct": True}],
        [{"kind": valid_kind, "ref_id": "", "correct": True}],
        [{"kind": valid_kind, "ref_id": "   ", "correct": True}],
        [{"kind": valid_kind, "ref_id": 42, "correct": True}],
        [{"kind": valid_kind, "ref_id": None, "correct": True}],
        [{"kind": valid_kind, "ref_id": valid_ref, "correct": 1}],
        [{"kind": valid_kind, "ref_id": valid_ref, "correct": 0}],
        [{"kind": valid_kind, "ref_id": valid_ref, "correct": "true"}],
        [{"kind": valid_kind, "ref_id": valid_ref, "correct": None}],
        [{"kind": valid_kind, "ref_id": valid_ref}],
        [
            {"kind": valid_kind, "ref_id": valid_ref, "correct": True},
            {"kind": valid_kind, "ref_id": valid_ref, "correct": False},
        ],
        [{"kind": valid_kind, "ref_id": "nonexistent.ref.id.999", "correct": True}],
        [{"kind": valid_kind, "ref_id": foreign_ref, "correct": True}],
        # Mix one valid entry before invalid entry to prove no partial upsert.
        [
            {"kind": valid_kind, "ref_id": valid_ref, "correct": False},
            {"kind": valid_kind, "ref_id": "nonexistent.ref.id.999", "correct": True},
        ],
    ]
    # Deduplicate not needed; run each case and check 400 invalid_results + zero table writes.
    for case in invalid_cases:
        before = {
            t: _snapshot(full_db, t)
            for t in ("word_mastery", "lesson_drill_stats", "lesson_production_stats", "events")
        }
        r = full_client.post(url, json={**base, "results": case})
        assert r.status_code == 400, (endpoint, case, r.get_json())
        assert r.get_json()["error"] == "invalid_results", (endpoint, case, r.get_json())
        for t, snap in before.items():
            assert _snapshot(full_db, t) == snap, (endpoint, t, case)

    # len(results) > 50 specifically with total=50 (unique non-existent refs fail on existence, so use 51 distinct valid refs).
    pool_for_kind = ru_cores if valid_kind == "core_word" else ru_items
    refs_51 = pool_for_kind[:51]
    assert len(refs_51) == 51
    over50 = [{"kind": valid_kind, "ref_id": rid, "correct": True} for rid in refs_51]
    before = _snapshot(full_db, "events")
    r = full_client.post(url, json={**base, "total": 50, "correct": 50, "results": over50})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_results"
    assert _snapshot(full_db, "events") == before

    # Existing error precedence preserved when total is invalid AND results invalid.
    r = full_client.post(url, json={**base, "total": 0, "results": "bad"})
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_total"


def test_ac31_valid_results_upserts_subset_empty_and_preserves(full_client, full_db, set_now):
    _unlock_language(full_db, "ru")
    ru_item_a = full_db.execute("SELECT id FROM items WHERE language = 'ru' ORDER BY id LIMIT 1").fetchone()["id"]
    ru_item_b = full_db.execute("SELECT id FROM items WHERE language = 'ru' ORDER BY id LIMIT 1 OFFSET 1").fetchone()["id"]
    ru_core = full_db.execute("SELECT id FROM core_words WHERE lang = 'ru' ORDER BY id LIMIT 1").fetchone()["id"]

    served_ts = "2026-12-20T08:00:00+00:00"
    _insert_mastery(
        full_db, "item", ru_item_a, "ru",
        attempts=0, last_served_at=served_ts, known_override=1,
    )

    # Run 1: A correct, B wrong. total=4 (subset results len 2 < total 4).
    r1 = full_client.post(
        "/api/lessons/ru.l1/drill/complete",
        json={
            "total": 4, "correct": 1, "seconds": 30,
            "results": [
                {"kind": "item", "ref_id": ru_item_a, "correct": True},
                {"kind": "item", "ref_id": ru_item_b, "correct": False},
            ],
        },
    )
    assert r1.status_code == 200, r1.get_json()
    a1 = _get_mastery_row(full_db, "item", ru_item_a)
    assert (a1["attempts"], a1["correct_count"], a1["wrong_count"], a1["streak_correct"], a1["last_correct"]) == (1, 1, 0, 1, 1)
    assert a1["known_override"] == 1 and a1["last_served_at"] == served_ts
    assert a1["last_tested_at"] == NOW_ISO and a1["updated_at"] == NOW_ISO and a1["language"] == "ru"
    b1 = _get_mastery_row(full_db, "item", ru_item_b)
    assert (b1["attempts"], b1["correct_count"], b1["wrong_count"], b1["streak_correct"], b1["last_correct"]) == (1, 0, 1, 0, 0)
    assert b1["language"] == "ru"

    # Run 2 (+30s): A wrong -> attempts=2, correct_count=1, wrong_count=1, streak=0, last_correct=0.
    later_iso = clock.to_iso(NOW + timedelta(seconds=30))
    set_now(NOW + timedelta(seconds=30))
    r2 = full_client.post(
        "/api/lessons/ru.l1/drill/complete",
        json={
            "total": 2, "correct": 1, "seconds": 30,
            "results": [
                {"kind": "item", "ref_id": ru_item_a, "correct": False},
                {"kind": "item", "ref_id": ru_item_b, "correct": True},
            ],
        },
    )
    assert r2.status_code == 200
    a2 = _get_mastery_row(full_db, "item", ru_item_a)
    assert (a2["attempts"], a2["correct_count"], a2["wrong_count"], a2["streak_correct"], a2["last_correct"]) == (2, 1, 1, 0, 0)
    assert a2["known_override"] == 1 and a2["last_served_at"] == served_ts
    assert a2["last_tested_at"] == later_iso and a2["updated_at"] == later_iso
    b2 = _get_mastery_row(full_db, "item", ru_item_b)
    assert (b2["attempts"], b2["correct_count"], b2["wrong_count"], b2["streak_correct"], b2["last_correct"]) == (2, 1, 1, 1, 1)

    # Production results + results: [] no-op + Core core_word results.
    before_wm_count = len(_snapshot(full_db, "word_mastery"))
    rp = full_client.post(
        "/api/lessons/ru.l1/production/complete",
        json={
            "total": 3, "correct": 3, "seconds": 30, "results": [],
        },
    )
    assert rp.status_code == 200
    assert len(_snapshot(full_db, "word_mastery")) == before_wm_count

    rp2 = full_client.post(
        "/api/lessons/ru.l1/production/complete",
        json={
            "total": 3, "correct": 2, "seconds": 30,
            "results": [{"kind": "item", "ref_id": ru_item_b, "correct": True}],
        },
    )
    assert rp2.status_code == 200
    assert _get_mastery_row(full_db, "item", ru_item_b)["attempts"] == 3

    rc = full_client.post(
        "/api/core/quiz/complete",
        json={
            "lang": "ru", "total": 5, "correct": 4, "seconds": 40,
            "results": [{"kind": "core_word", "ref_id": ru_core, "correct": True}],
        },
    )
    assert rc.status_code == 200
    cw = _get_mastery_row(full_db, "core_word", ru_core)
    assert (cw["attempts"], cw["correct_count"], cw["streak_correct"], cw["last_correct"], cw["language"]) == (1, 1, 1, 1, "ru")


# ---------------------------------------------------------------------------
# AC32: tiers, weak-first ordering across word pools, serve upserts, non-word recency
# ---------------------------------------------------------------------------


def test_ac32_tier_precedence_unit_dicts_and_rows(full_db):
    cases = [
        (None, "untested", 1),
        ({"known_override": 1, "attempts": 0, "last_correct": 0, "streak_correct": 0}, "solid", 3),
        ({"known_override": 1, "attempts": 9, "last_correct": 0, "streak_correct": 0}, "solid", 3),
        ({"known_override": 0, "attempts": 0, "last_correct": 0, "streak_correct": 5}, "untested", 1),
        ({"known_override": 0, "attempts": 2, "last_correct": 0, "streak_correct": 5}, "struggling", 0),
        ({"known_override": 0, "attempts": 4, "last_correct": 1, "streak_correct": 3}, "solid", 3),
        ({"known_override": 0, "attempts": 4, "last_correct": 1, "streak_correct": 4}, "solid", 3),
        ({"known_override": 0, "attempts": 2, "last_correct": 1, "streak_correct": 1}, "learning", 2),
        ({"known_override": 0, "attempts": 2, "last_correct": 1, "streak_correct": 2}, "learning", 2),
        ({"known_override": 0, "attempts": 2, "last_correct": None, "streak_correct": 0}, "learning", 2),
    ]
    for row, expected_name, expected_rank in cases:
        assert mastery.tier_for_row(row) == expected_name
        assert mastery.tier_rank(row) == expected_rank
        assert mastery.tier_info(row) == (expected_rank, expected_name)
    assert mastery.TIERS == ("struggling", "untested", "learning", "solid")

    # Also verify sqlite3.Row handling from DB.
    _insert_mastery(full_db, "item", "row.tier.test", "ru", attempts=2, last_correct=0, streak_correct=5)
    srow = full_db.execute("SELECT * FROM word_mastery WHERE ref_id = 'row.tier.test'").fetchone()
    assert mastery.tier_for_row(srow) == "struggling"
    assert mastery.tier_rank(srow) == 0


def test_ac32_order_candidates_abcd_and_last_activity_tiebreak():
    mmap = {
        ("item", "A"): {"known_override": 0, "attempts": 4, "streak_correct": 4, "last_correct": 1, "last_tested_at": "2026-12-01T00:00:00+00:00", "last_served_at": None},
        ("item", "B"): {"known_override": 0, "attempts": 0, "streak_correct": 0, "last_correct": None, "last_tested_at": None, "last_served_at": None},
        ("item", "C"): {"known_override": 0, "attempts": 2, "streak_correct": 0, "last_correct": 0, "last_tested_at": "2026-12-20T00:00:00+00:00", "last_served_at": None},
        ("item", "D"): {"known_override": 0, "attempts": 2, "streak_correct": 1, "last_correct": 1, "last_tested_at": "2026-12-10T00:00:00+00:00", "last_served_at": None},
    }
    cands = [{"kind": "item", "ref_id": k} for k in "ABCD"]
    rng = random.Random(7)
    ordered1 = mastery.order_candidates(cands, mmap, rng)
    assert [c["ref_id"] for c in ordered1] == ["C", "B", "D", "A"]
    assert [c["ref_id"] for c in mastery.order_candidates(cands, mmap, random.Random(1))[:1]] == ["C"]
    assert {c["ref_id"] for c in mastery.order_candidates(cands, mmap, random.Random(2))[:3]} == {"C", "B", "D"}
    assert "A" in {c["ref_id"] for c in mastery.order_candidates(cands, mmap, random.Random(3))[:4]}

    # last_activity = max(last_tested_at, last_served_at): served later moves untested behind unserved.
    mmap_untested = {
        ("item", "u1"): {"attempts": 0, "last_tested_at": None, "last_served_at": "2026-12-20T00:00:00+00:00", "known_override": 0, "streak_correct": 0},
        ("item", "u2"): {"attempts": 0, "last_tested_at": None, "last_served_at": None, "known_override": 0, "streak_correct": 0},
        ("item", "u3"): {"attempts": 0, "last_tested_at": None, "last_served_at": "2026-12-25T00:00:00+00:00", "known_override": 0, "streak_correct": 0},
    }
    u_cands = [{"kind": "item", "ref_id": k} for k in ("u1", "u2", "u3")]
    out = mastery.order_candidates(u_cands, mmap_untested, random.Random(0))
    assert [c["ref_id"] for c in out] == ["u2", "u1", "u3"]


def test_ac32_core_meaning_and_mixed_weak_first_end_to_end(full_client, full_db, set_now):
    word_ids = [r["id"] for r in full_db.execute("SELECT id FROM core_words WHERE lang = 'it' ORDER BY rank, id").fetchall()]
    assert len(word_ids) == 100
    a_solid, b_untested, c_strug, d_learn = word_ids[0], word_ids[1], word_ids[2], word_ids[3]

    # Make 96 fillers solid with later last_tested_at so A is the earliest solid after C/B/D.
    for wid in word_ids[4:]:
        _insert_mastery(
            full_db, "core_word", wid, "it",
            attempts=5, correct_count=5, streak_correct=5, last_correct=1,
            last_tested_at="2026-06-01T00:00:00+00:00",
        )
    _insert_mastery(full_db, "core_word", a_solid, "it", attempts=4, correct_count=4, streak_correct=4, last_correct=1, last_tested_at="2026-02-01T00:00:00+00:00")
    _insert_mastery(full_db, "core_word", b_untested, "it", attempts=0)
    _insert_mastery(full_db, "core_word", c_strug, "it", attempts=2, correct_count=1, wrong_count=1, streak_correct=0, last_correct=0)
    _insert_mastery(full_db, "core_word", d_learn, "it", attempts=2, correct_count=1, wrong_count=1, streak_correct=1, last_correct=1)

    r1 = full_client.get("/api/core/quiz?lang=it&mode=meaning&count=1")
    assert r1.status_code == 200
    assert [q["ref_id"] for q in r1.get_json()["questions"]] == [c_strug]

    r3 = full_client.get("/api/core/quiz?lang=it&mode=meaning&count=3")
    assert {q["ref_id"] for q in r3.get_json()["questions"]} == {c_strug, b_untested, d_learn}
    assert a_solid not in {q["ref_id"] for q in r3.get_json()["questions"]}

    r4 = full_client.get("/api/core/quiz?lang=it&mode=meaning&count=4")
    assert {q["ref_id"] for q in r4.get_json()["questions"]} == {c_strug, b_untested, d_learn, a_solid}

    # Core mixed mode: word picks draw from weak-first ordered_words (C, B, D before solid words).
    for count in (5, 10):
        set_now(NOW + timedelta(seconds=count * 10))
        rm = full_client.get(f"/api/core/quiz?lang=it&mode=mixed&count={count}")
        assert rm.status_code == 200
        qs = rm.get_json()["questions"]
        word_refs = [q["ref_id"] for q in qs if q["type"] in ("meaning_mc", "word_mc")]
        assert c_strug in word_refs  # tier-0 word always picked first for word slots
        if len(word_refs) >= 3:
            assert {c_strug, b_untested, d_learn} <= set(word_refs)


def test_ac32_drill_and_production_weak_first_word_pools(full_client, full_db):
    _unlock_language(full_db, "fi")
    lesson_items = [
        r["id"] for r in full_db.execute(
            "SELECT id FROM items WHERE lesson_id = 'fi.l10' ORDER BY sort_order, id"
        ).fetchall()
    ]
    assert len(lesson_items) == 11
    non_solid = set(lesson_items[:3])
    w_strug = lesson_items[0]
    _insert_mastery(full_db, "item", w_strug, "fi", attempts=2, correct_count=1, wrong_count=1, last_correct=0, streak_correct=0)
    _insert_mastery(full_db, "item", lesson_items[1], "fi", attempts=0)
    _insert_mastery(full_db, "item", lesson_items[2], "fi", attempts=2, correct_count=1, wrong_count=1, last_correct=1, streak_correct=1)
    for iid in lesson_items[3:]:
        _insert_mastery(full_db, "item", iid, "fi", attempts=4, correct_count=4, last_correct=1, streak_correct=4, known_override=1)

    for _ in range(4):
        rd = full_client.get("/api/lessons/fi.l10/drill?count=10")
        assert rd.status_code == 200
        qs = rd.get_json()["questions"]
        vqs = [q for q in qs if q["type"] in ("meaning_mc", "word_mc", "typed_recall")]
        k = len(vqs)
        assert k >= 3
        v_ids = {q["ref_id"] for q in vqs}
        # Non-solid words are exhausted before any solid word enters.
        assert v_ids & non_solid == non_solid
        assert len(v_ids & non_solid) == min(len(non_solid), k)
        # Non-word drill questions only recorded in question_history (no item: keys).
        h_scopes_keys = full_db.execute("SELECT scope, ref_id FROM question_history").fetchall()
        assert all(not r["ref_id"].startswith("item:") for r in h_scopes_keys)

    rp = full_client.get("/api/lessons/fi.l10/production?count=5")
    assert rp.status_code == 200
    pqs = rp.get_json()["questions"]
    pw = [q["ref_id"] for q in pqs if q["type"] == "produce_word"]
    assert len(pw) == len(set(pw))
    if len(pw) >= 2:
        assert w_strug in pw
        # Struggling word comes before solid words: no more solid words chosen than (len(pw) - non_solid_in_pool).
        chosen_non_solid = set(pw) & non_solid
        assert len(chosen_non_solid) == min(len(non_solid), len(pw))
    # question_history for production contains only grammar/dialogue keys, zero item: keys.
    p_hist = [
        r["ref_id"] for r in full_db.execute("SELECT ref_id FROM question_history WHERE scope = 'production:fi.l10'").fetchall()
    ]
    assert all(not k.startswith("item:") for k in p_hist)
    # Served word items had last_served_at updated while attempts/streak/last_correct preserved.
    w_row = _get_mastery_row(full_db, "item", w_strug)
    assert w_row["last_served_at"] is not None
    assert (w_row["attempts"], w_row["streak_correct"], w_row["last_correct"]) == (2, 0, 0)


def test_ac32_serve_upsert_untested_rotation_and_no_stats_change(full_client, full_db, set_now):
    r1 = full_client.get("/api/core/quiz?lang=fi&mode=meaning&count=10")
    assert r1.status_code == 200
    w1 = {q["ref_id"] for q in r1.get_json()["questions"]}
    assert len(w1) == 10

    rows1 = full_db.execute(
        f"SELECT * FROM word_mastery WHERE item_kind = 'core_word' AND language = 'fi' AND ref_id IN ({','.join('?' for _ in w1)})",
        list(w1),
    ).fetchall()
    assert len(rows1) == 10
    for row in rows1:
        assert (row["attempts"], row["correct_count"], row["wrong_count"], row["streak_correct"], row["last_correct"]) == (0, 0, 0, 0, None)
        assert row["last_served_at"] == NOW_ISO and row["last_tested_at"] is None
        assert mastery.tier_for_row(row) == "untested"  # still untested after serve-only

    # Advance clock by 1s -> second unseeded run rotates untested words via last_served_at (0 overlap).
    set_now(NOW + timedelta(seconds=1))
    r2 = full_client.get("/api/core/quiz?lang=fi&mode=meaning&count=10")
    w2 = {q["ref_id"] for q in r2.get_json()["questions"]}
    assert len(w2) == 10 and w1.isdisjoint(w2)
    set_now(NOW + timedelta(seconds=2))
    r3 = full_client.get("/api/core/quiz?lang=fi&mode=meaning&count=10")
    w3 = {q["ref_id"] for q in r3.get_json()["questions"]}
    assert len(w3) == 10 and w3.isdisjoint(w1 | w2)
    all_served = full_db.execute(
        "SELECT attempts, correct_count, wrong_count, streak_correct, last_correct FROM word_mastery WHERE language = 'fi' AND item_kind = 'core_word'"
    ).fetchall()
    assert len(all_served) == 30
    assert all(tuple(r) == (0, 0, 0, 0, None) for r in all_served)

    # Explicitly test last_activity tie-break with different explicit last_served_at on untested rows.
    t_old = "2026-12-01T00:00:00+00:00"
    t_new = "2026-12-20T00:00:00+00:00"
    _insert_mastery(full_db, "core_word", "u-old", "fi", attempts=0, last_served_at=t_old)
    _insert_mastery(full_db, "core_word", "u-new", "fi", attempts=0, last_served_at=t_new)
    mmap = mastery.fetch_map(full_db, "fi", ("core_word",))
    assert mastery.last_activity(mmap[("core_word", "u-old")]) == t_old
    assert mastery.tier_for_row(mmap[("core_word", "u-old")]) == "untested"


def test_ac32_miss_on_solid_drops_to_struggling_and_next_quiz_picks_it(full_client, full_db):
    word_ids = [r["id"] for r in full_db.execute("SELECT id FROM core_words WHERE lang = 'uk' ORDER BY rank, id").fetchall()]
    target = word_ids[50]
    for wid in word_ids[:20]:
        _insert_mastery(full_db, "core_word", wid, "uk", attempts=3, correct_count=3, streak_correct=3, last_correct=1)
    # Target is solid, and 20 other words are solid too, 79 untested (rank 1).
    _insert_mastery(full_db, "core_word", target, "uk", attempts=4, correct_count=4, streak_correct=4, last_correct=1)
    assert mastery.tier_for_row(_get_mastery_row(full_db, "core_word", target)) == "solid"

    r = full_client.post(
        "/api/core/quiz/complete",
        json={
            "lang": "uk", "total": 5, "correct": 4, "seconds": 40,
            "results": [{"kind": "core_word", "ref_id": target, "correct": False}],
        },
    )
    assert r.status_code == 200
    row = _get_mastery_row(full_db, "core_word", target)
    assert (row["attempts"], row["streak_correct"], row["last_correct"], row["wrong_count"]) == (5, 0, 0, 1)
    assert mastery.tier_for_row(row) == "struggling"

    q = full_client.get("/api/core/quiz?lang=uk&mode=meaning&count=1")
    assert q.status_code == 200
    assert [item["ref_id"] for item in q.get_json()["questions"]] == [target]


def test_ac32_alphabet_never_touches_mastery_and_nonword_recency(full_client, full_db):
    for r in full_db.execute("SELECT id FROM items WHERE language = 'ru' LIMIT 20").fetchall():
        _insert_mastery(full_db, "item", r["id"], "ru", attempts=2, last_correct=0)
    wm_before = _snapshot(full_db, "word_mastery")
    ra = full_client.get("/api/alphabet/quiz?lang=ru&mode=mixed&count=15")
    assert ra.status_code == 200
    assert _snapshot(full_db, "word_mastery") == wm_before
    # Alphabet serve only writes alphabet:ru question_history scope.
    assert {r["scope"] for r in full_db.execute("SELECT DISTINCT scope FROM question_history").fetchall()} == {"alphabet:ru"}

    # Core build mode ignores word_mastery decoys and follows question_history recency for builders.
    with full_db:
        full_db.execute("DELETE FROM question_history")
        full_db.execute("DELETE FROM word_mastery")
    b_ids = [r["id"] for r in full_db.execute("SELECT id FROM sentence_builders WHERE lang = 'ru' ORDER BY sort_order, id").fetchall()]
    with full_db:
        for bid in b_ids[:19]:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES ('core_builder:ru', ?, '2026-12-27T00:00:00+00:00', 1)",
                (bid,),
            )
    for bid in b_ids:
        _insert_mastery(full_db, "core_word", bid, "ru", attempts=2, last_correct=0)  # decoy wrong item_kind
    rb = full_client.get("/api/core/quiz?lang=ru&mode=build&count=5")
    assert {q["ref_id"] for q in rb.get_json()["questions"]} == set(b_ids[19:])
    assert {r["scope"] for r in full_db.execute("SELECT DISTINCT scope FROM question_history").fetchall()} == {"core_builder:ru"}


# ---------------------------------------------------------------------------
# AC33: learned pool rules and /words list
# ---------------------------------------------------------------------------


def test_ac33_learned_pool_matrix_dedupe_flags_and_list_readonly(full_client, full_db):
    # Controlled lessons on 'it' (fresh full DB has 0 lesson_progress and 0 srs_cards).
    for lid, st in (("it.l4", "completed"), ("it.l5", "in_progress")):
        _complete_lesson(full_db, lid, st)
    # it.l7 has no lesson_progress row.

    _insert_custom_item(full_db, "it.t.word_done", "it", "word_done_unique", "trans done", kind="word", lesson_id="it.l4", sort_order=10)
    _insert_custom_item(full_db, "it.t.word_prog", "it", "alpha_prog_unique", "trans prog", kind="word", lesson_id="it.l5", sort_order=11)
    _insert_custom_item(full_db, "it.t.word_unstarted", "it", "unstarted_unique", "trans unstarted", kind="word", lesson_id="it.l7", sort_order=12)
    _insert_custom_item(full_db, "it.t.word_saved", "it", "saved_word_unique", "trans saved", kind="word", lesson_id="it.l5", sort_order=13)
    _insert_custom_item(full_db, "it.t.word_susp", "it", "suspended_saved_unique", "trans susp", kind="word", lesson_id="it.l7", sort_order=14)
    _save_srs_item(full_db, "item", "it.t.word_saved", "it")
    _save_srs_item(full_db, "item", "it.t.word_susp", "it", suspended=1)

    _insert_custom_item(full_db, "it.t.phrase_done", "it", "phrase_done_unique", "ph done", kind="phrase", lesson_id="it.l4", sort_order=15)
    _insert_custom_item(full_db, "it.t.phrase_saved", "it", "phrase_saved_unique", "ph saved", kind="phrase", lesson_id="it.l7", sort_order=16)
    _save_srs_item(full_db, "item", "it.t.phrase_saved", "it")
    _insert_custom_item(full_db, "it.t.sentence_done", "it", "sentence_done_unique", "sent done", kind="sentence", lesson_id="it.l4", sort_order=17)
    _insert_custom_item(full_db, "it.t.sentence_saved", "it", "sentence_saved_unique", "sent saved", kind="sentence", lesson_id="it.l4", sort_order=18)
    _save_srs_item(full_db, "item", "it.t.sentence_saved", "it")

    # Core word saved vs unsaved.
    core_rows = full_db.execute("SELECT id, word FROM core_words WHERE lang = 'it' ORDER BY rank, id").fetchall()
    cw_saved = core_rows[0]
    cw_unsaved = core_rows[1]
    _save_srs_item(full_db, "core_word", cw_saved["id"], "it")

    # Dedupe: custom item shares normalized target with cw_saved -> item preferred over core_word.
    _insert_custom_item(full_db, "it.t.dup_core_target", "it", cw_saved["word"].upper() + "!", "same meaning item", kind="word", lesson_id="it.l4", sort_order=5)

    default_pool = vocab.learned_pool(full_db, "it")
    default_ids = {(c["kind"], c["ref_id"]) for c in default_pool}
    default_targets = {grading.normalize_text(c["target"]) for c in default_pool}

    assert ("item", "it.t.word_done") in default_ids
    assert ("item", "it.t.word_saved") in default_ids  # saved word from in_progress lesson
    assert ("item", "it.t.word_susp") in default_ids    # suspended card still counts as saved
    assert ("core_word", cw_saved["id"]) not in default_ids  # deduped into item twin (same normalized target)
    assert ("item", "it.t.dup_core_target") in default_ids

    assert ("item", "it.t.word_prog") not in default_ids
    assert ("item", "it.t.word_unstarted") not in default_ids
    assert ("item", "it.t.phrase_done") not in default_ids
    assert ("item", "it.t.phrase_saved") not in default_ids
    assert not any(rid in ("it.t.sentence_done", "it.t.sentence_saved") for (_k, rid) in default_ids)
    assert ("core_word", cw_unsaved["id"]) not in default_ids  # unsaved core word never enters

    # Uniqueness invariants of pool.
    assert len(default_ids) == len(default_pool)
    assert len(default_targets) == len(default_pool)
    assert "" not in default_targets

    started_pool = vocab.learned_pool(full_db, "it", include_started=True)
    started_ids = {(c["kind"], c["ref_id"]) for c in started_pool}
    assert ("item", "it.t.word_prog") in started_ids
    assert ("item", "it.t.word_unstarted") not in started_ids  # still no progress row
    assert not any(rid in ("it.t.phrase_done", "it.t.sentence_done") for (_k, rid) in started_ids)

    both_pool = vocab.learned_pool(full_db, "it", include_started=True, include_phrases=True)
    both_ids = {(c["kind"], c["ref_id"]) for c in both_pool}
    assert ("item", "it.t.phrase_done") in both_ids
    assert ("item", "it.t.phrase_saved") in both_ids
    assert not any(rid in ("it.t.sentence_done", "it.t.sentence_saved") for (_k, rid) in both_ids)

    # Endpoint payload shape, booleans, lesson_count, read-only guarantee.
    tables_to_watch = ("lesson_progress", "srs_cards", "events", "word_mastery", "question_history", "srs_reviews")
    snaps = {t: _snapshot(full_db, t) for t in tables_to_watch}

    r = full_client.get("/api/languages/it/words")
    assert r.status_code == 200
    d = r.get_json()
    assert set(d.keys()) == {"code", "total", "lesson_count", "include_started", "include_phrases", "counts", "words"}
    assert d["code"] == "it"
    assert d["include_started"] is False and d["include_phrases"] is False
    assert d["total"] == len(d["words"]) == len(default_pool)
    assert d["lesson_count"] == 1  # only it.l4 completed for it (it.l5 is in_progress)
    assert set(d["counts"].keys()) == {"struggling", "untested", "learning", "solid"}
    assert sum(d["counts"].values()) == d["total"]
    for w in d["words"]:
        assert set(w.keys()) == {"kind", "ref_id", "target", "translation", "romanization", "audio_text", "literal", "tier", "mastery"}
        assert w["kind"] in ("item", "core_word")
        assert w["tier"] in mastery.TIERS
        assert set(w["mastery"].keys()) == {"attempts", "correct_count", "streak_correct", "last_correct", "last_tested_at", "known_override"}
        assert type(w["mastery"]["known_override"]) is bool

    r_flags = full_client.get("/api/languages/it/words?include_started=yes&include_phrases=true")
    df = r_flags.get_json()
    assert df["include_started"] is True and df["include_phrases"] is True
    assert df["lesson_count"] == 2  # completed + in_progress lessons for it
    assert r_flags.status_code == 200

    r_flags2 = full_client.get("/api/languages/it/words?include_started=1&include_phrases=on")
    assert r_flags2.get_json()["include_started"] is True and r_flags2.get_json()["include_phrases"] is True
    r_flags3 = full_client.get("/api/languages/it/words?include_started=0&include_phrases=false")
    assert r_flags3.get_json()["include_started"] is False and r_flags3.get_json()["include_phrases"] is False

    r404 = full_client.get("/api/languages/xx/words")
    assert r404.status_code == 404 and r404.get_json()["error"] == "unknown_language"

    for t, snap in snaps.items():
        assert _snapshot(full_db, t) == snap, t


def test_ac33_words_list_sorted_by_tier_rank_not_alphabetical_tier_or_target(full_client, full_db):
    _insert_custom_lesson(full_db, "it.tl_sort", "it")
    _complete_lesson(full_db, "it.tl_sort", "completed")
    specs = [
        ("it.ts.1", "aaa-solid", "s1", "solid"),
        ("it.ts.2", "zzz-strug", "s2", "struggling"),
        ("it.ts.3", "bbb-learn", "s3", "learning"),
        ("it.ts.4", "mmm-unt", "s4", "untested"),
        ("it.ts.5", "ccc-strug", "s5", "struggling"),
    ]
    for iid, target, trans, _tier in specs:
        _insert_custom_item(full_db, iid, "it", target, trans, lesson_id="it.tl_sort")

    for iid, _target, _tr, tier in specs:
        if tier == "solid":
            _insert_mastery(full_db, "item", iid, "it", attempts=4, correct_count=4, streak_correct=4, last_correct=1)
        elif tier == "struggling":
            _insert_mastery(full_db, "item", iid, "it", attempts=2, correct_count=1, wrong_count=1, last_correct=0, streak_correct=0)
        elif tier == "learning":
            _insert_mastery(full_db, "item", iid, "it", attempts=2, correct_count=1, wrong_count=1, last_correct=1, streak_correct=1)
        else:
            _insert_mastery(full_db, "item", iid, "it", attempts=0)

    r = full_client.get("/api/languages/it/words")
    assert r.status_code == 200
    d = r.get_json()
    assert d["total"] == 5 and d["lesson_count"] == 1
    assert d["counts"] == {"struggling": 2, "untested": 1, "learning": 1, "solid": 1}
    # Expected order: struggling sorted by norm target (ccc-strug then zzz-strug), then untested, learning, solid (aaa-solid LAST!).
    assert [w["target"] for w in d["words"]] == ["ccc-strug", "zzz-strug", "mmm-unt", "bbb-learn", "aaa-solid"]
    assert [w["tier"] for w in d["words"]] == ["struggling", "struggling", "untested", "learning", "solid"]


# ---------------------------------------------------------------------------
# AC34: /words/quiz validation, quotas, caps, weak-first, seed purity
# ---------------------------------------------------------------------------


def _independent_buildable_and_m_style(conn, pool: list[dict], style: str) -> tuple[int, dict]:
    fallback_trans = [r[0] for r in conn.execute("SELECT translation FROM items WHERE language = 'it'").fetchall()] + [
        r[0] for r in conn.execute("SELECT translation FROM core_words WHERE lang = 'it'").fetchall()
    ]
    fallback_targets = [r[0] for r in conn.execute("SELECT target FROM items WHERE language = 'it'").fetchall()] + [
        r[0] for r in conn.execute("SELECT word FROM core_words WHERE lang = 'it'").fetchall()
    ]
    t_norms = {grading.normalize_text(t) for t in fallback_trans if t and grading.normalize_text(t)}
    w_norms = {grading.normalize_text(t) for t in fallback_targets if t and grading.normalize_text(t)}
    allowed = {
        "type": {"type_target", "type_meaning"},
        "mc": {"meaning_mc", "word_mc"},
        "mixed": {"type_target", "type_meaning", "meaning_mc", "word_mc"},
    }[style]
    buildable = {}
    for c in pool:
        types = set()
        if (c["target"] or "").strip():
            types.add("type_target")
        if vocab.meaning_variants(c["translation"])[1]:
            types.add("type_meaning")
        if (c["translation"] or "").strip() and len(t_norms - {grading.normalize_text(c["translation"])}) >= 3:
            types.add("meaning_mc")
        if (c["target"] or "").strip() and len(w_norms - {grading.normalize_text(c["target"])}) >= 3:
            types.add("word_mc")
        buildable[(c["kind"], c["ref_id"])] = types
    m_style = sum(1 for c in pool if buildable[(c["kind"], c["ref_id"])] & allowed)
    return m_style, buildable


def _entity_field(conn, kind: str, ref_id: str, field: str):
    if kind == "item":
        return conn.execute(f"SELECT {field} FROM items WHERE id = ?", (ref_id,)).fetchone()[0]
    col = "word" if field == "target" else field
    return conn.execute(f"SELECT {col} FROM core_words WHERE id = ?", (ref_id,)).fetchone()[0]


def test_ac34_quiz_validation_and_empty_pool(full_client, full_db):
    assert full_client.get("/api/languages/xx/words/quiz").status_code == 404
    r404 = full_client.get("/api/languages/xx/words/quiz")
    assert r404.get_json()["error"] == "unknown_language"

    # Default pool empty on fresh full DB with no completed lessons and no SRS cards.
    assert vocab.learned_pool(full_db, "fi") == []
    assert vocab.learned_pool(full_db, "zh") == []
    for code in ("fi", "zh"):
        r = full_client.get(f"/api/languages/{code}/words/quiz")
        assert r.status_code == 409 and r.get_json()["error"] == "vocab_pool_empty"

    # Make a non-empty pool and verify param validation + statuses.
    _complete_lesson(full_db, "fi.l10", "completed")
    for bad_count in ("0", "21", "-1", "abc", "1.5", ""):
        r = full_client.get("/api/languages/fi/words/quiz", query_string={"count": bad_count})
        assert r.status_code == 400 and r.get_json()["error"] == "invalid_count", (bad_count, r.get_json())
    for good_count in ("1", "5", "10", "20"):
        r = full_client.get("/api/languages/fi/words/quiz", query_string={"count": good_count, "seed": "3"})
        assert r.status_code == 200
    r_style = full_client.get("/api/languages/fi/words/quiz?style=foo")
    assert r_style.status_code == 400 and r_style.get_json()["error"] == "invalid_style"
    r_seed = full_client.get("/api/languages/fi/words/quiz?seed=abc")
    assert r_seed.status_code == 400 and r_seed.get_json()["error"] == "invalid_seed"


def test_words_quiz_all_count_tests_entire_pool_and_completes(full_client, full_db):
    _unlock_language(full_db, "it")
    pool = vocab.learned_pool(full_db, "it")
    assert len(pool) > 50
    m_style, _ = _independent_buildable_and_m_style(full_db, pool, "mixed")

    r = full_client.get(
        "/api/languages/it/words/quiz",
        query_string={"style": "mixed", "direction": "both", "count": "ALL", "seed": "7"},
    )
    assert r.status_code == 200, r.get_json()
    d = r.get_json()
    assert d["pool_size"] == len(pool)
    assert d["count"] == d["total"] == len(d["questions"]) == m_style

    results = [
        {"kind": q["kind"], "ref_id": q["ref_id"], "correct": i % 2 == 0}
        for i, q in enumerate(d["questions"])
    ]
    correct = sum(1 for r_ in results if r_["correct"])
    done = full_client.post(
        "/api/languages/it/words/quiz/complete",
        json={
            "total": len(results),
            "correct": correct,
            "seconds": 600,
            "style": "mixed",
            "direction": "both",
            "include_started": False,
            "include_phrases": False,
            "results": results,
        },
    )
    assert done.status_code == 200, done.get_json()
    assert done.get_json()["total"] == len(results)
    wm = full_db.execute(
        "SELECT COUNT(*) FROM word_mastery WHERE language = 'it' AND last_tested_at IS NOT NULL"
    ).fetchone()[0]
    assert wm == len(results)


def test_ac34_styles_quotas_caps_and_mc_buildability(full_client, full_db):
    _unlock_language(full_db, "it")
    # Save a few core words too so pool mixes 'item' and 'core_word' kinds.
    row = full_db.execute("SELECT id FROM core_words WHERE lang = 'it' ORDER BY rank LIMIT 1 OFFSET 40").fetchone()
    _save_srs_item(full_db, "core_word", row["id"], "it")
    pool = vocab.learned_pool(full_db, "it")
    assert len(pool) >= 80
    assert {c["kind"] for c in pool} == {"item", "core_word"}

    for style in ("mixed", "type", "mc"):
        m_style, _ = _independent_buildable_and_m_style(full_db, pool, style)
        assert m_style >= 20  # rich normal pool so quotas not pool-capped
        for count in (5, 10, 15, 20):
            for seeded in (False, True):
                qs_args = {"style": style, "count": str(count)}
                if seeded:
                    qs_args["seed"] = str(count * 13 + len(style))
                r = full_client.get("/api/languages/it/words/quiz", query_string=qs_args)
                assert r.status_code == 200, (style, count, seeded, r.get_json())
                d = r.get_json()
                qs = d["questions"]
                expected_len = min(count, m_style)
                assert len(qs) == d["total"] == d["count"] == expected_len
                assert d["code"] == "it" and d["style"] == style and d["pool_size"] == len(pool)
                assert d["include_started"] is False and d["include_phrases"] is False
                assert isinstance(d["seed"], int)
                assert set(d.keys()) == {"code", "style", "direction", "count", "total", "seed", "pool_size", "include_started", "include_phrases", "questions"}
                assert d["direction"] == "both"  # direction omitted -> default 'both' (AC40)

                assert len({(q["kind"], q["ref_id"]) for q in qs}) == expected_len
                assert len({q["id"] for q in qs}) == expected_len
                types = Counter(q["type"] for q in qs)
                if style == "mc":
                    assert set(types) <= {"meaning_mc", "word_mc"}
                    if count == 10:
                        assert types["meaning_mc"] == 5 and types["word_mc"] == 5
                elif style == "type":
                    assert set(types) <= {"type_target", "type_meaning"}
                    if count == 10:
                        assert types["type_target"] == 5 and types["type_meaning"] == 5
                else:
                    typed = types["type_target"] + types["type_meaning"]
                    mc = types["meaning_mc"] + types["word_mc"]
                    assert typed == (count + 1) // 2, (count, typed, types)
                    assert mc == count - typed
                    assert all(types[t] >= 1 for t in vocab.QUIZ_TYPES), (count, types)

                for q in qs:
                    assert q["kind"] in ("item", "core_word")
                    assert q["id"] == f"{q['type']}:{q['kind']}:{q['ref_id']}"
                    assert "tier" not in q
                    assert q["type"] in vocab.QUIZ_TYPES
                    if q["type"] in ("type_target", "type_meaning"):
                        assert set(q.keys()) == {"id", "type", "kind", "ref_id", "prompt"}
                    else:
                        assert set(q.keys()) == {"id", "type", "kind", "ref_id", "prompt", "options"}
                        opts = list(q["options"].values())
                        assert set(q["options"].keys()) == {"a", "b", "c", "d"}
                        assert len(opts) == 4 and len({grading.normalize_text(o) for o in opts}) == 4
                    if q["type"] in ("type_target", "word_mc"):
                        assert set(q["prompt"].keys()) == {"translation"}
                    else:
                        assert set(q["prompt"].keys()) == {"target", "romanization", "audio_text"}

                    # Correct field value must be among MC options and prompts match entity field.
                    if q["type"] == "type_target":
                        assert q["prompt"]["translation"] == _entity_field(full_db, q["kind"], q["ref_id"], "translation")
                    elif q["type"] == "type_meaning":
                        assert q["prompt"]["target"] == _entity_field(full_db, q["kind"], q["ref_id"], "target")
                    elif q["type"] == "meaning_mc":
                        assert _entity_field(full_db, q["kind"], q["ref_id"], "translation") in q["options"].values()
                    elif q["type"] == "word_mc":
                        assert _entity_field(full_db, q["kind"], q["ref_id"], "target") in q["options"].values()


def test_ac34_pool_caps_and_quota_redistribution(full_client, full_db):
    # Small pool: 3 words only, count=20 -> 200 with 3 questions (strict cap, not 409).
    _insert_custom_lesson(full_db, "it.small", "it")
    _complete_lesson(full_db, "it.small", "completed")
    for i in range(3):
        _insert_custom_item(full_db, f"it.sm.{i}", "it", f"targetword{i}", f"meaning{i}", lesson_id="it.small")

    r = full_client.get("/api/languages/it/words/quiz?count=20&style=mixed&seed=5")
    assert r.status_code == 200
    d = r.get_json()
    assert len(d["questions"]) == d["total"] == d["count"] == 3
    assert d["pool_size"] == 3

    m_mc, _ = _independent_buildable_and_m_style(
        full_db, vocab.learned_pool(full_db, "it"), "mc"
    )
    r_mc = full_client.get("/api/languages/it/words/quiz?count=20&style=mc&seed=5")
    assert r_mc.status_code == 200
    assert r_mc.get_json()["total"] == min(20, m_mc)

    # Quota redistribution: 8 candidates with target but unusable translation for type_meaning.
    full_db.execute("DELETE FROM lesson_progress")
    full_db.execute("DELETE FROM word_mastery")
    full_db.commit()
    _insert_custom_lesson(full_db, "it.redist", "it")
    _complete_lesson(full_db, "it.redist", "completed")
    for i in range(8):
        _insert_custom_item(full_db, f"it.rd.{i}", "it", f"targetonly{i}", "///", lesson_id="it.redist", sort_order=i)
    pool = vocab.learned_pool(full_db, "it")
    m_type, _ = _independent_buildable_and_m_style(full_db, pool, "type")
    assert len(pool) == 8 and m_type == 8
    r2 = full_client.get("/api/languages/it/words/quiz?count=10&style=type&seed=9")
    assert r2.status_code == 200
    qs2 = r2.get_json()["questions"]
    assert len(qs2) == 8 and all(q["type"] == "type_target" for q in qs2)


def test_ac34_unseeded_weak_first_and_serve_side_effects_only(full_client, full_db, set_now):
    _unlock_language(full_db, "fi")
    pool = vocab.learned_pool(full_db, "fi")
    assert len(pool) >= 20
    # Mark 5 pool candidates as struggling (tier 0) -> all 5 must appear in count=10 unseeded quiz.
    struggling_keys = {(c["kind"], c["ref_id"]) for c in pool[:5]}
    for kind, ref_id in struggling_keys:
        _insert_mastery(full_db, kind, ref_id, "fi", attempts=2, last_correct=0, wrong_count=2, correct_count=0, streak_correct=0)

    ev_before = _snapshot(full_db, "events")
    srs_before = _snapshot(full_db, "srs_cards")
    rev_before = _snapshot(full_db, "srs_reviews")
    qh_before = _snapshot(full_db, "question_history")

    r = full_client.get("/api/languages/fi/words/quiz?style=mixed&count=10")
    assert r.status_code == 200
    qs = r.get_json()["questions"]
    got_keys = {(q["kind"], q["ref_id"]) for q in qs}
    assert struggling_keys <= got_keys

    for table, snap in (("events", ev_before), ("srs_cards", srs_before), ("srs_reviews", rev_before), ("question_history", qh_before)):
        assert _snapshot(full_db, table) == snap, table

    # Served entries got word_mastery.last_served_at == NOW_ISO; attempts still unchanged (5 pre-seeded + others 0).
    for kind, ref_id in got_keys:
        row = _get_mastery_row(full_db, kind, ref_id)
        assert row is not None and row["last_served_at"] == NOW_ISO and row["language"] == "fi"
    assert sum(1 for _ in full_db.execute("SELECT 1 FROM word_mastery").fetchall()) == len(got_keys)


def test_ac34_seeded_quiz_byte_identical_and_ignores_mastery_and_history(tmp_path, set_now):
    set_now(NOW)
    clean_app = create_app(db_path=tmp_path / "vclean.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    dirty_app = create_app(db_path=tmp_path / "vdirty.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    clean_app.config["TESTING"] = True
    dirty_app.config["TESTING"] = True
    cc, dc = clean_app.test_client(), dirty_app.test_client()
    cdb = dbmod.connect(clean_app.config["DB_PATH"])
    ddb = dbmod.connect(dirty_app.config["DB_PATH"])
    try:
        for db in (cdb, ddb):
            with db:
                db.execute(
                    "INSERT INTO lesson_progress (lesson_id, status, attempts, started_at, completed_at, updated_at) SELECT id, 'completed', 1, ?, ?, ? FROM lessons WHERE language IN ('it', 'ru')",
                    (NOW_ISO, NOW_ISO, NOW_ISO),
                )
        with ddb:
            for r in ddb.execute("SELECT id, language FROM items WHERE language IN ('it', 'ru')").fetchall():
                ddb.execute(
                    "INSERT INTO word_mastery (item_kind, ref_id, language, attempts, correct_count, wrong_count, streak_correct, last_correct, last_served_at, last_tested_at, known_override, updated_at) VALUES ('item', ?, ?, 7, 1, 6, 0, 0, '2027-05-01T00:00:00+00:00', '2027-05-02T00:00:00+00:00', 0, '2027-05-02T00:00:00+00:00')",
                    (r["id"], r["language"]),
                )
            for r in ddb.execute("SELECT id, lang FROM core_words WHERE lang IN ('it', 'ru')").fetchall():
                ddb.execute(
                    "INSERT INTO word_mastery (item_kind, ref_id, language, attempts, correct_count, wrong_count, streak_correct, last_correct, last_served_at, last_tested_at, known_override, updated_at) VALUES ('core_word', ?, ?, 9, 9, 0, 9, 1, '2027-06-01T00:00:00+00:00', '2027-06-01T00:00:00+00:00', 1, '2027-06-01T00:00:00+00:00')",
                    (r["id"], r["lang"]),
                )
            ddb.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES ('words:it', 'x', '2027-01-01T00:00:00+00:00', 99)"
            )
        wm_before = _snapshot(ddb, "word_mastery")
        qh_before = _snapshot(ddb, "question_history")
        assert wm_before and _snapshot(cdb, "word_mastery") == []

        for code in ("it", "ru"):
            for style in ("mixed", "type", "mc"):
                for count in (5, 10, 20):
                    for flags in ("", "&include_started=1&include_phrases=true"):
                        url = f"/api/languages/{code}/words/quiz?style={style}&count={count}&seed=123{flags}"
                        r_clean = cc.get(url)
                        r_d1 = dc.get(url)
                        r_d2 = dc.get(url)
                        assert r_clean.status_code == r_d1.status_code == r_d2.status_code == 200
                        assert r_clean.data == r_d1.data == r_d2.data
                        assert r_clean.get_json()["questions"] == r_d1.get_json()["questions"]

        assert _snapshot(ddb, "word_mastery") == wm_before
        assert _snapshot(ddb, "question_history") == qh_before
        assert _snapshot(cdb, "word_mastery") == []
        assert _snapshot(cdb, "question_history") == []
        assert _snapshot(ddb, "events") == []
    finally:
        cdb.close()
        ddb.close()


# ---------------------------------------------------------------------------
# AC35: /words/quiz/check validation, grading rules and MC invariant
# ---------------------------------------------------------------------------


def test_ac35_check_validation_errors_and_zero_writes(full_client, full_db):
    ru_item = full_db.execute("SELECT id FROM items WHERE language = 'ru' LIMIT 1").fetchone()["id"]
    fi_item = full_db.execute("SELECT id FROM items WHERE language = 'fi' LIMIT 1").fetchone()["id"]
    ru_core = full_db.execute("SELECT id FROM core_words WHERE lang = 'ru' LIMIT 1").fetchone()["id"]
    fi_core = full_db.execute("SELECT id FROM core_words WHERE lang = 'fi' LIMIT 1").fetchone()["id"]
    url = "/api/languages/ru/words/quiz/check"
    base = {"kind": "item", "ref_id": ru_item, "type": "type_target", "answer": "x"}

    assert full_client.post("/api/languages/xx/words/quiz/check", json=base).status_code == 404
    assert full_client.post(url, data="not json", content_type="text/plain").status_code == 400
    non_dict = full_client.post(url, json=[1, 2])
    assert non_dict.status_code == 400 and non_dict.get_json()["error"] == "invalid_body"

    cases = [
        ({"kind": "bad"}, "invalid_kind"),
        ({"kind": None}, "invalid_kind"),
        ({"kind": 1}, "invalid_kind"),
        ({"ref_id": ""}, "invalid_ref"),
        ({"ref_id": "  "}, "invalid_ref"),
        ({"ref_id": 42}, "invalid_ref"),
        ({"type": "produce_word"}, "invalid_type"),
        ({"type": "gap_fill"}, "invalid_type"),
        ({"type": "meaning_mc"}, "invalid_choice"),
        ({"type": "word_mc", "choice_text": 123}, "invalid_choice"),
        ({"type": "meaning_mc", "choice_text": None}, "invalid_choice"),
        ({"answer": 123}, "invalid_answer"),
        ({"answer": True}, "invalid_answer"),
        ({"answer": None}, "invalid_answer"),
        ({"type": "type_meaning", "answer": ["a"]}, "invalid_answer"),
    ]
    for override, code in cases:
        r = full_client.post(url, json={**base, **override})
        assert r.status_code == 400 and r.get_json()["error"] == code, (override, r.status_code, r.get_json())

    # Foreign / nonexistent ref_id -> 404 word_not_found and never graded (no 'correct' in payload).
    for override in (
        {"ref_id": fi_item},  # valid fi item under ru code
        {"kind": "core_word", "ref_id": fi_core, "type": "word_mc", "choice_text": "x"},
        {"ref_id": "ru.does-not-exist"},
        {"kind": "core_word", "ref_id": ru_item, "type": "word_mc", "choice_text": "x"},  # item id in core table namespace
    ):
        r = full_client.post(url, json={**base, **override})
        assert r.status_code == 404 and r.get_json()["error"] == "word_not_found", (override, r.get_json())
        assert "correct" not in r.get_json()
    # Also core_word from ru under it -> 404.
    r_it = full_client.post(
        "/api/languages/it/words/quiz/check",
        json={"kind": "core_word", "ref_id": ru_core, "type": "word_mc", "choice_text": "x"},
    )
    assert r_it.status_code == 404 and r_it.get_json()["error"] == "word_not_found"

    # Omitted typed answer grades "" wrong (200, correct False).
    r_omit = full_client.post(url, json={"kind": "item", "ref_id": ru_item, "type": "type_target"})
    assert r_omit.status_code == 200 and r_omit.get_json()["correct"] is False

    for t in ("word_mastery", "events", "srs_cards", "srs_reviews"):
        assert _snapshot(full_db, t) == [], t


def test_ac35_type_target_matches_production_translit_and_pinyin(full_client, full_db):
    url = "/api/languages/ru/words/quiz/check"
    r_tr = full_client.post(url, json={"kind": "item", "ref_id": "ru.item.ya-ne-znayu", "type": "type_target", "answer": "ya ne znayu"})
    assert r_tr.status_code == 200
    d_tr = r_tr.get_json()
    assert d_tr["correct"] is True and d_tr.get("translit") is True and "pinyin" not in d_tr
    assert d_tr["expected"] == d_tr["target"]

    r_cyr = full_client.post(url, json={"kind": "item", "ref_id": "ru.item.ya-ne-znayu", "type": "type_target", "answer": "Я не знаю."})
    d_cyr = r_cyr.get_json()
    assert d_cyr["correct"] is True and "translit" not in d_cyr and "pinyin" not in d_cyr

    # ZH pinyin vs Hanzi.
    zh_row = full_db.execute(
        "SELECT id, target, romanization FROM items WHERE language = 'zh' AND romanization IS NOT NULL AND romanization != '' LIMIT 1"
    ).fetchone()
    zurl = "/api/languages/zh/words/quiz/check"
    zp = full_client.post(zurl, json={"kind": "item", "ref_id": zh_row["id"], "type": "type_target", "answer": zh_row["romanization"]}).get_json()
    assert zp["correct"] is True and zp.get("pinyin") is True and "translit" not in zp
    zh = full_client.post(zurl, json={"kind": "item", "ref_id": zh_row["id"], "type": "type_target", "answer": zh_row["target"]}).get_json()
    assert zh["correct"] is True and "pinyin" not in zh and "translit" not in zh

    # Byte-for-byte equivalence with production/check on real lesson items and core_word target checks.
    _unlock_language(full_db, "it")
    _unlock_language(full_db, "ru")
    compared = 0
    for lesson_id in ("it.l1", "it.l4", "ru.l4"):
        items = full_db.execute("SELECT id, target, romanization FROM items WHERE lesson_id = ? ORDER BY sort_order, id", (lesson_id,)).fetchall()
        lang = "it" if lesson_id.startswith("it") else "ru"
        for it in items[:4]:
            for ans in (it["target"], "zzzz wrong answer", it["romanization"] or it["target"]):
                r_words = full_client.post(
                    f"/api/languages/{lang}/words/quiz/check",
                    json={"kind": "item", "ref_id": it["id"], "type": "type_target", "answer": ans},
                )
                r_prod = full_client.post(
                    f"/api/lessons/{lesson_id}/production/check",
                    json={"type": "produce_word", "ref_id": it["id"], "answer": ans},
                )
                assert r_words.status_code == r_prod.status_code == 200
                assert r_words.get_json() == r_prod.get_json()
                compared += 1
    assert compared >= 30

    # core_word type_target also grades through shared grader.
    cw = full_db.execute("SELECT id, word, romanization FROM core_words WHERE lang = 'ru' AND romanization != '' LIMIT 1").fetchone()
    rcw = full_client.post(
        "/api/languages/ru/words/quiz/check",
        json={"kind": "core_word", "ref_id": cw["id"], "type": "type_target", "answer": cw["word"]},
    ).get_json()
    assert rcw["correct"] is True and rcw["expected"] == cw["word"] and "translit" not in rcw


def test_ac35_type_meaning_variants_examples_and_full_sweep(full_client, full_db):
    def check_meaning(code, kind, ref_id, answer):
        r = full_client.post(
            f"/api/languages/{code}/words/quiz/check",
            json={"kind": kind, "ref_id": ref_id, "type": "type_meaning", "answer": answer},
        )
        assert r.status_code == 200, r.get_json()
        return r.get_json()

    ciao = full_db.execute("SELECT translation FROM items WHERE id = 'it.l1.ciao'").fetchone()["translation"]
    assert ciao == "Hi / Bye (informal)"
    for ans in ("hi", "bye", "Hi", "Bye", "HI"):
        d = check_meaning("it", "item", "it.l1.ciao", ans)
        assert d["correct"] is True and d["near_miss"] is False and d["accent_hint"] is False
        assert d["expected"] == "Hi" and d["expected_full"] == "Hi / Bye (informal)"
        assert d["translation"] == "Hi / Bye (informal)" and d["target"] == "Ciao"
        assert {"correct", "near_miss", "accent_hint", "expected", "expected_full", "target", "translation", "literal", "romanization", "audio_text"} <= set(d.keys())

    zh_ok = check_meaning("ru", "item", "ru.item.zdravstvuyte", "hello")
    assert zh_ok["correct"] is True and zh_ok["expected"] == "Hello"
    assert zh_ok["expected_full"] == "Hello (formal / to strangers)"
    # Words inside parens (formal / to strangers) are NOT accepted as standalone variants.
    for bad in ("formal", "strangers", "to strangers"):
        assert check_meaning("ru", "item", "ru.item.zdravstvuyte", bad)["correct"] is False

    gm = check_meaning("it", "item", "it.l1.buongiorno", "good morning")
    assert gm["correct"] is True and gm["expected"] == "Good morning"
    gm_near = check_meaning("it", "item", "it.l1.buongiorno", "good mornin")
    assert gm_near["correct"] is False and isinstance(gm_near["near_miss"], bool) and gm_near["near_miss"] is True
    gm_wrong = check_meaning("it", "item", "it.l1.buongiorno", "zzzzzzzz")
    assert gm_wrong["correct"] is False and gm_wrong["near_miss"] is False

    # Sweep all non-empty translations in seeded full content.
    rows = full_db.execute(
        "SELECT translation FROM items WHERE translation IS NOT NULL AND translation != '' "
        "UNION ALL SELECT translation FROM core_words WHERE translation IS NOT NULL AND translation != ''"
    ).fetchall()
    assert len(rows) > 1000
    for r in rows:
        variants, norms = vocab.meaning_variants(r["translation"])
        assert variants and variants[0].strip(), r["translation"]
        assert len(norms) >= 1 and all(isinstance(n, str) and n.strip() for n in norms), r["translation"]


def test_ac35_mc_generated_options_exactly_one_grades_correct(full_client, full_db):
    _unlock_language(full_db, "it")
    for r in full_db.execute("SELECT id FROM core_words WHERE lang = 'it' ORDER BY rank LIMIT 5").fetchall():
        _save_srs_item(full_db, "core_word", r["id"], "it")

    seen_types = Counter()
    seen_kinds = Counter()
    checked_questions = 0
    for style in ("mc", "mixed"):
        for seed in range(1, 6):
            r = full_client.get(f"/api/languages/it/words/quiz?style={style}&count=20&seed={seed}")
            assert r.status_code == 200
            for q in r.get_json()["questions"]:
                if q["type"] not in ("meaning_mc", "word_mc"):
                    continue
                seen_types[q["type"]] += 1
                seen_kinds[q["kind"]] += 1
                results = []
                for opt in q["options"].values():
                    res = full_client.post(
                        "/api/languages/it/words/quiz/check",
                        json={"kind": q["kind"], "ref_id": q["ref_id"], "type": q["type"], "choice_text": opt},
                    )
                    assert res.status_code == 200
                    body = res.get_json()
                    assert {"target", "translation", "literal", "romanization", "audio_text", "expected", "correct"} <= set(body.keys())
                    if q["type"] == "meaning_mc":
                        assert body["expected"] == body["translation"]
                    else:
                        assert body["expected"] == body["target"]
                    results.append(body["correct"])
                assert sum(1 for c in results if c is True) == 1, (q, results)
                checked_questions += 1
    assert checked_questions > 50
    assert seen_types["meaning_mc"] > 0 and seen_types["word_mc"] > 0
    assert seen_kinds["item"] > 0 and seen_kinds["core_word"] > 0


# ---------------------------------------------------------------------------
# AC36: /words/quiz/complete, XP/minutes/streak/events/export
# ---------------------------------------------------------------------------


def test_ac36_complete_validation_matrix_and_atomicity(full_client, full_db):
    _complete_lesson(full_db, "ru.l1", "completed")
    ru_item = full_db.execute("SELECT id FROM items WHERE language = 'ru' LIMIT 1").fetchone()["id"]
    fi_item = full_db.execute("SELECT id FROM items WHERE language = 'fi' LIMIT 1").fetchone()["id"]
    it_core = full_db.execute("SELECT id FROM core_words WHERE lang = 'it' LIMIT 1").fetchone()["id"]

    base = {
        "total": 5, "correct": 3, "seconds": 60, "style": "mixed",
        "include_started": False, "include_phrases": False,
        "results": [{"kind": "item", "ref_id": ru_item, "correct": True}],
    }
    url = "/api/languages/ru/words/quiz/complete"

    assert full_client.post("/api/languages/xx/words/quiz/complete", json=base).status_code == 404
    assert full_client.post(url, json=["not", "dict"]).status_code == 400
    assert full_client.post(url, json=["not", "dict"]).get_json()["error"] == "invalid_body"

    cases = [
        ({"total": 0}, "invalid_total"),
        ({"total": 501}, "invalid_total"),
        ({"total": True}, "invalid_total"),
        ({"total": "5"}, "invalid_total"),
        ({"correct": -1}, "invalid_correct"),
        ({"correct": 6}, "invalid_correct"),
        ({"correct": True}, "invalid_correct"),
        ({"seconds": 4}, "invalid_seconds"),
        ({"seconds": 3601}, "invalid_seconds"),
        ({"seconds": True}, "invalid_seconds"),
        ({"seconds": "60"}, "invalid_seconds"),
        ({"style": "foo"}, "invalid_style"),
        ({"style": 123}, "invalid_style"),
        ({"include_started": "yes"}, "invalid_body"),
        ({"include_started": 1}, "invalid_body"),
        ({"include_phrases": "true"}, "invalid_body"),
        ({"include_phrases": 0}, "invalid_body"),
        ({"results": "bad"}, "invalid_results"),
        ({"results": [{"kind": "item", "ref_id": fi_item, "correct": True}]}, "invalid_results"),
        ({"results": [{"kind": "core_word", "ref_id": it_core, "correct": True}]}, "invalid_results"),
        ({"results": [{"kind": "item", "ref_id": ru_item, "correct": 1}]}, "invalid_results"),
        ({"results": [{"kind": "item", "ref_id": ru_item, "correct": True}, {"kind": "item", "ref_id": ru_item, "correct": False}]}, "invalid_results"),
        ({"total": 1, "correct": 1, "results": base["results"] + [{"kind": "item", "ref_id": "nope", "correct": True}]}, "invalid_results"),
    ]
    for override, expected_err in cases:
        r = full_client.post(url, json={**base, **override})
        assert r.status_code == 400, (override, r.status_code, r.get_json())
        assert r.get_json()["error"] == expected_err, (override, r.get_json())
    assert _snapshot(full_db, "events") == []
    assert _snapshot(full_db, "word_mastery") == []


def test_ac36_complete_credits_progress_counts_and_export(full_client, full_db):
    _complete_lesson(full_db, "ru.l0", "completed")
    _save_srs_item(full_db, "core_word", full_db.execute("SELECT id FROM core_words WHERE lang = 'ru' LIMIT 1").fetchone()["id"], "ru")

    words_before = full_client.get("/api/languages/ru/words").get_json()
    assert words_before["total"] >= 5
    pool_entries = words_before["words"]
    r_a, r_b = pool_entries[0], pool_entries[1]
    results = [
        {"kind": r_a["kind"], "ref_id": r_a["ref_id"], "correct": True},
        {"kind": r_b["kind"], "ref_id": r_b["ref_id"], "correct": False},
    ]

    date = clock.local_date_for(NOW)
    assert date == TODAY
    assert progress.minutes_on(full_db, date) == 0.0
    assert date not in progress.completed_dates(full_db)

    r1 = full_client.post(
        "/api/languages/ru/words/quiz/complete",
        json={
            "total": 10, "correct": 8, "seconds": 120, "style": "type",
            "include_started": False, "include_phrases": False, "results": results,
        },
    )
    assert r1.status_code == 200, r1.get_json()
    d1 = r1.get_json()
    assert set(d1.keys()) == {"xp_gained", "minutes_credited", "correct", "total", "streak", "daily_goal", "counts"}
    assert d1["xp_gained"] == 24 and d1["minutes_credited"] == 2.0
    assert d1["correct"] == 8 and d1["total"] == 10
    assert d1["streak"]["current"] >= 1 and d1["streak"]["best"] >= 1
    assert d1["daily_goal"]["minutes_today"] == 2.0 and d1["daily_goal"]["goal"] == 15 and d1["daily_goal"]["met"] is False

    # Mastery updated for both results (item and/or core_word kind) atomically.
    ra_row = _get_mastery_row(full_db, r_a["kind"], r_a["ref_id"])
    rb_row = _get_mastery_row(full_db, r_b["kind"], r_b["ref_id"])
    assert ra_row["attempts"] == 1 and ra_row["last_correct"] == 1
    assert rb_row["attempts"] == 1 and rb_row["last_correct"] == 0

    # progress.py aggregations reflect vocab_test_completed.
    assert progress.minutes_on(full_db, date) == 2.0
    assert date in progress.completed_dates(full_db)
    assert progress.minutes_by_date(full_db)[date] == 2.0
    assert progress.streak_info(full_db, date)["current"] >= 1

    prog = full_client.get("/api/progress").get_json()
    today_bars = [b for b in prog["daily_goal"] if b["date"] == date]
    assert len(today_bars) == 1 and today_bars[0]["minutes"] == 2.0
    assert prog["streak"]["current"] >= 1

    # Events row inserted exactly once with expected fields.
    ev_rows = full_db.execute("SELECT * FROM events WHERE type = 'vocab_test_completed'").fetchall()
    assert len(ev_rows) == 1
    ev = ev_rows[0]
    assert ev["language"] == "ru" and ev["minutes"] == 2.0 and ev["xp"] == 24 and ev["date"] == date
    assert json.loads(ev["payload"])["style"] == "type"

    # counts equal subsequent GET .../words counts.
    words_after = full_client.get("/api/languages/ru/words").get_json()
    assert d1["counts"] == words_after["counts"]
    assert sum(d1["counts"].values()) == words_after["total"]

    # Omitting results credits XP/minutes/events with zero mastery changes.
    wm_before = _snapshot(full_db, "word_mastery")
    r2 = full_client.post(
        "/api/languages/ru/words/quiz/complete",
        json={"total": 10, "correct": 5},  # seconds omitted -> total*0.2 = 2.0
    )
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["xp_gained"] == 15 and d2["minutes_credited"] == 2.0
    assert _snapshot(full_db, "word_mastery") == wm_before
    assert progress.minutes_on(full_db, date) == 4.0

    # seconds=None explicitly uses total*0.2 with min clamp 1.0 (total=5 -> max(1.0, 1.0) = 1.0).
    r3 = full_client.post(
        "/api/languages/ru/words/quiz/complete",
        json={"total": 5, "correct": 0, "seconds": None, "style": "mc"},
    )
    assert r3.status_code == 200 and r3.get_json()["minutes_credited"] == 1.0

    # Non-default pool flags in /complete body -> counts match GET .../words with same flags.
    r4 = full_client.post(
        "/api/languages/ru/words/quiz/complete",
        json={"total": 5, "correct": 3, "seconds": 30, "style": "mc", "include_started": True, "include_phrases": True},
    )
    assert r4.status_code == 200
    words_flags = full_client.get("/api/languages/ru/words?include_started=1&include_phrases=true").get_json()
    assert r4.get_json()["counts"] == words_flags["counts"]

    # Export contains progress.word_mastery matching DB order, top-level keys unchanged, no question_history.
    export = full_client.get("/api/export").get_json()
    assert set(export.keys()) == BASELINE_EXPORT_KEYS
    expected_wm = [
        dbmod.row_to_dict(r)
        for r in full_db.execute("SELECT * FROM word_mastery ORDER BY item_kind, ref_id").fetchall()
    ]
    assert export["progress"]["word_mastery"] == expected_wm
    assert "question_history" not in json.dumps(export)
    assert "question_history" not in export["progress"]


# ---------------------------------------------------------------------------
# AC37: /words/known validation, override toggle, tier restoration
# ---------------------------------------------------------------------------


def test_ac37_known_validation_and_zero_side_effects(full_client, full_db):
    ru_item = full_db.execute("SELECT id FROM items WHERE language = 'ru' AND kind = 'word' LIMIT 1").fetchone()["id"]
    fi_item = full_db.execute("SELECT id FROM items WHERE language = 'fi' LIMIT 1").fetchone()["id"]
    ru_core = full_db.execute("SELECT id FROM core_words WHERE lang = 'ru' LIMIT 1").fetchone()["id"]
    url = "/api/languages/ru/words/known"

    assert full_client.post("/api/languages/xx/words/known", json={"kind": "item", "ref_id": ru_item, "known": True}).status_code == 404

    assert full_client.post(url, json=[1]).get_json()["error"] == "invalid_body"
    assert full_client.post(url, data="x", content_type="text/plain").get_json()["error"] == "invalid_body"

    cases = [
        ({"kind": "other"}, 400, "invalid_kind"),
        ({"kind": None}, 400, "invalid_kind"),
        ({"ref_id": ""}, 400, "invalid_ref"),
        ({"ref_id": 5}, 400, "invalid_ref"),
        ({"known": 1}, 400, "invalid_body"),
        ({"known": 0}, 400, "invalid_body"),
        ({"known": "true"}, 400, "invalid_body"),
        ({"known": None}, 400, "invalid_body"),
        ({"ref_id": fi_item}, 404, "word_not_found"),
        ({"ref_id": "missing.ref.123"}, 404, "word_not_found"),
        ({"kind": "core_word", "ref_id": ru_item}, 404, "word_not_found"),
    ]
    base = {"kind": "item", "ref_id": ru_item, "known": True}
    for override, status, err in cases:
        r = full_client.post(url, json={**base, **override})
        assert r.status_code == status and r.get_json()["error"] == err, (override, r.status_code, r.get_json())
    assert _get_mastery_row(full_db, "core_word", ru_core) is None
    assert _snapshot(full_db, "word_mastery") == []
    assert _snapshot(full_db, "events") == []
    assert _snapshot(full_db, "srs_cards") == []


def test_ac37_known_toggle_updates_tier_counts_and_restores(full_client, full_db):
    _insert_custom_lesson(full_db, "ru.tl_known", "ru")
    _complete_lesson(full_db, "ru.tl_known", "completed")
    _insert_custom_item(full_db, "ru.k.lrn", "ru", "learnword", "learn trans", lesson_id="ru.tl_known", sort_order=1)
    _insert_custom_item(full_db, "ru.k.unt", "ru", "untword", "unt trans", lesson_id="ru.tl_known", sort_order=2)
    _insert_custom_item(full_db, "ru.k.str", "ru", "strword", "str trans", lesson_id="ru.tl_known", sort_order=3)

    _insert_mastery(full_db, "item", "ru.k.lrn", "ru", attempts=5, correct_count=3, wrong_count=2, streak_correct=2, last_correct=1)
    _insert_mastery(full_db, "item", "ru.k.str", "ru", attempts=2, correct_count=1, wrong_count=1, streak_correct=0, last_correct=0)

    def entry_for(rid):
        d = full_client.get("/api/languages/ru/words").get_json()
        found = [w for w in d["words"] if w["ref_id"] == rid]
        assert len(found) == 1
        return d["counts"], found[0]

    counts0, e_lrn0 = entry_for("ru.k.lrn")
    assert e_lrn0["tier"] == "learning"
    assert counts0 == {"struggling": 1, "untested": 1, "learning": 1, "solid": 0}

    # Mark learning word known=true -> solid in response, DB (stats preserved), and list/counts.
    ev_before = _snapshot(full_db, "events")
    srs_before = _snapshot(full_db, "srs_cards")
    r = full_client.post("/api/languages/ru/words/known", json={"kind": "item", "ref_id": "ru.k.lrn", "known": True})
    assert r.status_code == 200
    assert r.get_json() == {"kind": "item", "ref_id": "ru.k.lrn", "known": True, "tier": "solid"}
    row = _get_mastery_row(full_db, "item", "ru.k.lrn")
    assert row["known_override"] == 1 and row["attempts"] == 5 and row["streak_correct"] == 2
    counts1, e_lrn1 = entry_for("ru.k.lrn")
    assert e_lrn1["tier"] == "solid" and e_lrn1["mastery"]["known_override"] is True
    assert counts1 == {"struggling": 1, "untested": 1, "learning": 0, "solid": 1}

    # Unmark -> back to computed learning tier from attempts/streak.
    r2 = full_client.post("/api/languages/ru/words/known", json={"kind": "item", "ref_id": "ru.k.lrn", "known": False})
    assert r2.get_json() == {"kind": "item", "ref_id": "ru.k.lrn", "known": False, "tier": "learning"}
    _c, e_lrn2 = entry_for("ru.k.lrn")
    assert e_lrn2["tier"] == "learning" and e_lrn2["mastery"]["known_override"] is False

    # Untested word -> known true -> solid -> known false -> untested.
    ru_unt = full_client.post("/api/languages/ru/words/known", json={"kind": "item", "ref_id": "ru.k.unt", "known": True})
    assert ru_unt.get_json()["tier"] == "solid"
    _c, e_unt1 = entry_for("ru.k.unt")
    assert e_unt1["tier"] == "solid" and e_unt1["mastery"]["attempts"] == 0
    ru_unt2 = full_client.post("/api/languages/ru/words/known", json={"kind": "item", "ref_id": "ru.k.unt", "known": False})
    assert ru_unt2.get_json()["tier"] == "untested"
    _c, e_unt2 = entry_for("ru.k.unt")
    assert e_unt2["tier"] == "untested" and e_unt2["mastery"]["known_override"] is False

    # Struggling word known=true -> solid, known=false -> struggling.
    r_str = full_client.post("/api/languages/ru/words/known", json={"kind": "item", "ref_id": "ru.k.str", "known": True})
    assert r_str.get_json()["tier"] == "solid"
    r_str2 = full_client.post("/api/languages/ru/words/known", json={"kind": "item", "ref_id": "ru.k.str", "known": False})
    assert r_str2.get_json()["tier"] == "struggling"

    # Zero events/XP/srs_cards writes across all /known calls.
    assert _snapshot(full_db, "events") == ev_before
    assert _snapshot(full_db, "srs_cards") == srs_before
