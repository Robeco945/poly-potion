"""Pre-review recall modes addendum tests: AC40 english_meaning + direction, AC41 drill modes, AC42 Core modes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest.mock as mock
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import create_app
from backend import core as core_mod
from backend import db as dbmod
from backend import english_meaning
from backend import lessons as lessons_mod

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTENT_ROOT = REPO_ROOT / "content"
NOW = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-28T10:00:00+00:00"
ALL_LANGS = ("it", "fi", "ru", "uk", "zh")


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


def _complete_lessons(db, lesson_ids) -> None:
    with db:
        for lid in lesson_ids:
            db.execute(
                """
                INSERT OR REPLACE INTO lesson_progress
                    (lesson_id, status, attempts, started_at, completed_at, updated_at)
                VALUES (?, 'completed', 1, ?, ?, ?)
                """,
                (lid, NOW_ISO, NOW_ISO, NOW_ISO),
            )


def _snapshot(conn, table: str) -> list[tuple]:
    rows = conn.execute(f"SELECT * FROM {table}").fetchall()
    return sorted((tuple(row) for row in rows), key=repr)


def _insert_mastery(
    db, item_kind: str, ref_id: str, lang: str, *, attempts=0, correct_count=0, wrong_count=0,
    streak_correct=0, last_correct=None, last_served_at=None, last_tested_at=None, known_override=0,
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


def _insert_custom_item(
    db, item_id: str, lang: str, target: str, translation: str, lesson_id, *, kind="word", sort_order=1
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
# Import-order safety (AC42 circular-import guard) in fresh subprocesses
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "import backend.core, backend.production, backend.drills, backend.vocab",
        "import backend.vocab, backend.drills, backend.production, backend.core",
        "import backend.production, backend.core, backend.drills, backend.vocab, backend.english_meaning",
        "import backend.core; from backend import production; import backend.drills, backend.vocab",
    ],
)
def test_import_order_safety_in_fresh_subprocesses(code):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = str(REPO_ROOT)
    res = subprocess.run(
        [sys.executable, "-c", code + "; print('imports ok')"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, res.stderr
    assert "imports ok" in res.stdout


# ---------------------------------------------------------------------------
# AC40: english_meaning variants & grade_english_meaning
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "translation, accepted, expected, expected_full",
    [
        ("to speak", ["to speak", "speak", "TO SPEAK"], "to speak", "to speak"),
        ("a house", ["house", "a house", "A House"], "a house", "a house"),
        ("an apple", ["apple", "an apple"], "an apple", "an apple"),
        ("the cat", ["cat", "the cat", "THE CAT"], "the cat", "the cat"),
        ("Hi / Bye (informal)", ["hi", "bye", "Hi", "Bye", "BYE"], "Hi", "Hi / Bye (informal)"),
        ("Hello (formal / to strangers)", ["hello", "Hello"], "Hello", "Hello (formal / to strangers)"),
        ("you (informal singular)", ["you", "YOU"], "you", "you (informal singular)"),
        ("to speak (formal)", ["speak", "to speak"], "to speak", "to speak (formal)"),
    ],
)
def test_ac40_grade_english_meaning_accepts_variants(translation, accepted, expected, expected_full):
    for ans in accepted:
        res = english_meaning.grade_english_meaning(ans, translation)
        assert set(res.keys()) == {"correct", "near_miss", "accent_hint", "expected", "expected_full"}
        assert res["correct"] is True, (translation, ans, res)
        assert res["near_miss"] is False and res["accent_hint"] is False
        assert res["expected"] == expected
        assert res["expected_full"] == expected_full


def test_ac40_grade_english_meaning_rejections_near_miss_and_accents():
    # Unrelated answers are false with near_miss false.
    for ans in ("banana", "zzzzzzzz"):
        res = english_meaning.grade_english_meaning(ans, "to speak")
        assert res["correct"] is False and res["near_miss"] is False
    res_strangers = english_meaning.grade_english_meaning("strangers", "Hello (formal / to strangers)")
    assert res_strangers["correct"] is False
    assert english_meaning.grade_english_meaning("formal", "Hello (formal / to strangers)")["correct"] is False

    # Close typo 'spek' -> near_miss True for both 'speak' and 'to speak' (thanks to surface alternatives).
    for tr in ("speak", "to speak"):
        res = english_meaning.grade_english_meaning("spek", tr)
        assert res["correct"] is False and res["near_miss"] is True, (tr, res)

    # Case and diacritics tolerated per grade_text_answer (accent_hint True on accent-stripped match).
    res_cafe = english_meaning.grade_english_meaning("cafe", "café")
    assert res_cafe["correct"] is True and res_cafe["accent_hint"] is True
    assert english_meaning.grade_english_meaning("CAFÉ", "café")["correct"] is True

    # meaning_variants shape: (base_variants, surfaces) ordered-unique non-empty.
    # Base variants = parts + full cleaned string; each expands into itself, to-stripped and article-stripped surfaces.
    base, surfaces = english_meaning.meaning_variants("to speak; to talk (formal)")
    assert base == ["to speak", "to talk", "to speak; to talk"]
    assert {"to speak", "speak", "to talk", "talk"} <= set(surfaces)
    assert surfaces == list(dict.fromkeys(surfaces)) and all(s.strip() for s in surfaces)


def test_ac40_english_meaning_full_content_sweep(full_db):
    rows = full_db.execute(
        "SELECT translation FROM items WHERE translation IS NOT NULL AND translation != '' "
        "UNION ALL SELECT translation FROM core_words WHERE translation IS NOT NULL AND translation != ''"
    ).fetchall()
    assert len(rows) > 1000
    for r in rows:
        tr = r["translation"]
        base, surfaces = english_meaning.meaning_variants(tr)
        assert base and base[0].strip(), tr
        assert surfaces and all(s.strip() for s in surfaces), tr
        assert english_meaning.accepted_norms(tr), tr
        graded = english_meaning.grade_english_meaning("probe", tr)
        assert graded["expected"] and graded["expected_full"] == tr


def test_ac40_shared_english_grader_used_by_vocab_drill_and_core(full_client, full_db):
    # Real Core word it.core.2 has translation 'you (informal singular)'.
    r_vocab = full_client.post(
        "/api/languages/it/words/quiz/check",
        json={"kind": "core_word", "ref_id": "it.core.2", "type": "type_meaning", "answer": "you"},
    )
    assert r_vocab.status_code == 200
    dv = r_vocab.get_json()
    assert dv["correct"] is True and dv["expected"] == "you" and dv["expected_full"] == "you (informal singular)"

    # Custom item with 'to speak (formal)' in a completed lesson -> vocab check accepts 'speak'.
    lid = full_db.execute("SELECT id FROM lessons WHERE language = 'it' ORDER BY id LIMIT 1").fetchone()["id"]
    _complete_lessons(full_db, [lid])
    _insert_custom_item(full_db, "it.tm.speak", "it", "parlare-synth", "to speak (formal)", lid, sort_order=999)
    rv2 = full_client.post(
        "/api/languages/it/words/quiz/check",
        json={"kind": "item", "ref_id": "it.tm.speak", "type": "type_meaning", "answer": "speak"},
    )
    assert rv2.status_code == 200
    dv2 = rv2.get_json()
    assert dv2["correct"] is True and dv2["expected"] == "to speak" and dv2["expected_full"] == "to speak (formal)"
    assert {"correct", "near_miss", "accent_hint", "expected", "expected_full", "target", "translation", "literal", "romanization", "audio_text"} <= set(dv2.keys())

    # Same translation graded identically across vocab, drill and Core endpoints.
    full_db.execute("UPDATE core_words SET translation = 'to speak (formal)' WHERE id = 'it.core.2'")
    full_db.commit()
    answers = ["speak", "to speak", "banana", "spek"]
    for ans in answers:
        r1 = full_client.post("/api/languages/it/words/quiz/check", json={"kind": "core_word", "ref_id": "it.core.2", "type": "type_meaning", "answer": ans}).get_json()
        r2 = full_client.post("/api/lessons/it.l1/drill/check", json={"type": "type_meaning", "ref_id": "it.tm.speak", "answer": ans}).get_json()
        r3 = full_client.post("/api/core/check", json={"lang": "it", "type": "type_meaning", "ref_id": "it.core.2", "answer": ans}).get_json()
        assert (r1["correct"], r1["near_miss"], r1["accent_hint"], r1["expected"], r1["expected_full"]) == (
            r2["correct"], r2["near_miss"], r2["accent_hint"], r2["expected"], r2["expected_full"]
        ) == (r3["correct"], r3["near_miss"], r3["accent_hint"], r3["expected"], r3["expected_full"])


# ---------------------------------------------------------------------------
# AC40: direction on Test my words /words/quiz and /words/quiz/complete
# ---------------------------------------------------------------------------

EXPECTED_DIRECTION_TYPES = {
    ("type", "to_meaning"): {"type_meaning"},
    ("type", "to_target"): {"type_target"},
    ("type", "both"): {"type_target", "type_meaning"},
    ("mc", "to_meaning"): {"meaning_mc"},
    ("mc", "to_target"): {"word_mc"},
    ("mc", "both"): {"meaning_mc", "word_mc"},
    ("mixed", "to_meaning"): {"type_meaning", "meaning_mc"},
    ("mixed", "to_target"): {"type_target", "word_mc"},
    ("mixed", "both"): {"type_target", "type_meaning", "meaning_mc", "word_mc"},
}


def test_ac40_all_nine_style_direction_combinations(full_client, full_db):
    _unlock_language(full_db, "it")
    expected_top_keys = {
        "code", "style", "direction", "count", "total", "seed", "pool_size",
        "include_started", "include_phrases", "questions",
    }
    for style in ("type", "mc", "mixed"):
        for direction in ("to_meaning", "to_target", "both"):
            allowed_set = EXPECTED_DIRECTION_TYPES[(style, direction)]
            for count in (5, 10, 15, 20):
                for seeded in (True, False):
                    params = {"style": style, "direction": direction, "count": str(count)}
                    if seeded:
                        params["seed"] = str(count * 31 + len(style) + len(direction))
                    r = full_client.get("/api/languages/it/words/quiz", query_string=params)
                    assert r.status_code == 200, (style, direction, count, seeded, r.get_json())
                    d = r.get_json()
                    assert set(d.keys()) == expected_top_keys
                    assert d["direction"] == direction and d["style"] == style
                    qs = d["questions"]
                    assert d["pool_size"] >= 60
                    assert len(qs) == d["total"] == d["count"] == min(count, d["pool_size"]), (
                        style, direction, count, len(qs), d["pool_size"]
                    )
                    types = Counter(q["type"] for q in qs)
                    assert set(types.keys()) <= allowed_set, (style, direction, types)
                    expected_types_here = allowed_set if set(types.keys()) == allowed_set else set(types.keys())
                    if allowed_set == set(types.keys()) or len(allowed_set) == 1:
                        assert set(types.keys()) == expected_types_here
                    # On rich normal pool all allowed types fit within target_total -> all expected types appear.
                    assert set(types.keys()) == allowed_set, (style, direction, count, types)
                    assert len({(q["kind"], q["ref_id"]) for q in qs}) == len(qs)
                    assert len({q["id"] for q in qs}) == len(qs)
                    assert all("tier" not in q for q in qs)

                    if count == 10:
                        if (style, direction) == ("type", "both") or (style, direction) == ("mc", "both"):
                            assert sorted(types.values()) == [5, 5], (style, direction, types)
                        if style == "mixed" and direction == "to_meaning":
                            assert types == {"type_meaning": 5, "meaning_mc": 5}, types
                        if style == "mixed" and direction == "to_target":
                            assert types == {"type_target": 5, "word_mc": 5}, types
                        if style == "mixed" and direction == "both":
                            assert types["type_target"] + types["type_meaning"] == 5
                            assert types["meaning_mc"] + types["word_mc"] == 5
                    if count == 5 and style == "mixed" and direction == "to_meaning":
                        assert types == {"type_meaning": 3, "meaning_mc": 2}, types


def test_ac40_direction_omitted_or_empty_defaults_to_both(full_client, full_db):
    _unlock_language(full_db, "ru")
    r_omit = full_client.get("/api/languages/ru/words/quiz?style=mixed&count=10&seed=9")
    r_empty = full_client.get("/api/languages/ru/words/quiz?style=mixed&direction=&count=10&seed=9")
    r_both = full_client.get("/api/languages/ru/words/quiz?style=mixed&direction=both&count=10&seed=9")
    assert r_omit.status_code == r_empty.status_code == r_both.status_code == 200
    assert r_omit.get_json()["direction"] == "both"
    assert r_empty.get_json()["direction"] == "both"
    assert r_omit.data == r_empty.data == r_both.data  # byte-identical for explicit seed


def test_ac40_direction_validation_on_quiz_and_complete(full_client, full_db):
    r_bad = full_client.get("/api/languages/it/words/quiz?direction=sideways")
    assert r_bad.status_code == 400 and r_bad.get_json()["error"] == "invalid_direction"
    r_bad2 = full_client.get("/api/languages/it/words/quiz?direction=TO_MEANING")
    assert r_bad2.status_code == 400 and r_bad2.get_json()["error"] == "invalid_direction"

    url = "/api/languages/it/words/quiz/complete"
    base = {"total": 5, "correct": 3, "seconds": 40}
    for bad_dir in ("sideways", 123, "", True, "to_meaning "):
        r = full_client.post(url, json={**base, "direction": bad_dir})
        assert r.status_code == 400 and r.get_json()["error"] == "invalid_direction", (bad_dir, r.get_json())
    assert _snapshot(full_db, "events") == []
    assert _snapshot(full_db, "word_mastery") == []

    for d_val, expected_payload_dir in (("to_meaning", "to_meaning"), ("to_target", "to_target"), ("both", "both"), (None, "both"), ("OMIT", "both")):
        body = dict(base)
        if d_val != "OMIT":
            body["direction"] = d_val
        r = full_client.post(url, json=body)
        assert r.status_code == 200, r.get_json()
        assert r.get_json()["xp_gained"] == 9  # AC36 credit rules unchanged
    payloads = [json.loads(r["payload"]) for r in full_db.execute("SELECT payload FROM events WHERE type = 'vocab_test_completed' ORDER BY id").fetchall()]
    assert [p["direction"] for p in payloads] == ["to_meaning", "to_target", "both", "both", "both"]


def test_ac40_single_type_typed_resilient_when_mc_pool_unbuildable(full_client, full_db):
    # Isolated language 'xx' with 3 word items sharing one translation and zero core_words:
    # fallback distractors across items+core_words give <4 distinct translations -> meaning_mc unbuildable.
    with full_db:
        full_db.execute(
            "INSERT INTO languages (code, name, native_name, tts_lang, has_writing, romanization_required, sort_order) VALUES ('xx', 'TestLang', 'TestLang', '', 1, 0, 99)"
        )
        full_db.execute(
            "INSERT INTO units (id, language, title, description, cefr, theme, sort_order) VALUES ('xx.u1', 'xx', 'U', '', 'A1', '', 1)"
        )
        full_db.execute(
            "INSERT INTO lessons (id, unit_id, language, title, subtitle, type, cefr, estimated_minutes, sort_order) VALUES ('xx.l1', 'xx.u1', 'xx', 'L', '', 'lesson', 'A1', 5, 1)"
        )
    _complete_lessons(full_db, ["xx.l1"])
    for i, target in enumerate(("alpha1", "beta2", "gamma3")):
        _insert_custom_item(full_db, f"xx.i{i}", "xx", target, "shared meaning", "xx.l1", sort_order=i)

    r_type = full_client.get("/api/languages/xx/words/quiz?style=type&direction=to_meaning&count=10")
    assert r_type.status_code == 200, r_type.get_json()
    d_type = r_type.get_json()
    assert d_type["total"] == d_type["count"] == len(d_type["questions"]) == 3
    assert {q["type"] for q in d_type["questions"]} == {"type_meaning"}
    assert len({q["ref_id"] for q in d_type["questions"]}) == 3

    # mixed to_meaning also redistributes unfilled MC quota into type_meaning -> still 3 pure typed.
    r_mix = full_client.get("/api/languages/xx/words/quiz?style=mixed&direction=to_meaning&count=10&seed=4")
    assert r_mix.status_code == 200
    d_mix = r_mix.get_json()
    assert d_mix["total"] == d_mix["count"] == 3
    assert {q["type"] for q in d_mix["questions"]} == {"type_meaning"}

    # mc to_meaning has M == 0 on this pool -> 409 vocab_pool_empty.
    r_mc = full_client.get("/api/languages/xx/words/quiz?style=mc&direction=to_meaning&count=10")
    assert r_mc.status_code == 409 and r_mc.get_json()["error"] == "vocab_pool_empty"


def test_ac40_direction_seed_purity_and_unseeded_serve_effects(tmp_path, set_now):
    set_now(NOW)
    clean_app = create_app(db_path=tmp_path / "dclean.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    dirty_app = create_app(db_path=tmp_path / "ddirty.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    clean_app.config["TESTING"] = True
    dirty_app.config["TESTING"] = True
    cc, dc = clean_app.test_client(), dirty_app.test_client()
    cdb = dbmod.connect(clean_app.config["DB_PATH"])
    ddb = dbmod.connect(dirty_app.config["DB_PATH"])
    try:
        for db in (cdb, ddb):
            _unlock_language(db, "ru")
        with ddb:
            for r in ddb.execute("SELECT id, language FROM items WHERE language = 'ru'").fetchall():
                ddb.execute(
                    "INSERT INTO word_mastery (item_kind, ref_id, language, attempts, correct_count, wrong_count, streak_correct, last_correct, last_served_at, last_tested_at, known_override, updated_at) VALUES ('item', ?, ?, 3, 3, 0, 3, 1, '2027-01-01T00:00:00+00:00', '2027-01-02T00:00:00+00:00', 1, '2027-01-02T00:00:00+00:00')",
                    (r["id"], r["language"]),
                )
            ddb.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES ('lesson_drill:ru.l4', 'item:fake', '2027-01-01T00:00:00+00:00', 5)"
            )
        wm_before = _snapshot(ddb, "word_mastery")
        qh_before = _snapshot(ddb, "question_history")
        assert wm_before and _snapshot(cdb, "word_mastery") == []

        for style, direction in (("type", "to_meaning"), ("mc", "to_target"), ("mixed", "to_meaning"), ("mixed", "both"), ("type", "both")):
            for count in (5, 10, 20):
                url = f"/api/languages/ru/words/quiz?style={style}&direction={direction}&count={count}&seed=77"
                r_c = cc.get(url)
                r_d1 = dc.get(url)
                r_d2 = dc.get(url)
                assert r_c.status_code == r_d1.status_code == r_d2.status_code == 200
                assert r_c.data == r_d1.data == r_d2.data

        assert _snapshot(ddb, "word_mastery") == wm_before
        assert _snapshot(ddb, "question_history") == qh_before
        assert _snapshot(cdb, "word_mastery") == [] and _snapshot(cdb, "question_history") == []
        assert _snapshot(ddb, "events") == [] and _snapshot(ddb, "srs_cards") == []

        # Unseeded direction GET updates last_served_at only, zero question_history/events/srs writes.
        r_u = dc.get("/api/languages/ru/words/quiz?style=type&direction=to_target&count=10")
        assert r_u.status_code == 200
        qs = r_u.get_json()["questions"]
        assert {q["type"] for q in qs} == {"type_target"}
        for q in qs:
            row = ddb.execute("SELECT * FROM word_mastery WHERE item_kind='item' AND ref_id=?", (q["ref_id"],)).fetchone()
            assert row is not None and row["last_served_at"] == NOW_ISO and row["attempts"] == 3  # preserved attempts
        assert _snapshot(ddb, "question_history") == qh_before
        assert _snapshot(ddb, "events") == [] and _snapshot(ddb, "srs_cards") == []
    finally:
        cdb.close()
        ddb.close()


# ---------------------------------------------------------------------------
# AC41: Lesson drill mode ('mixed' default, 'type_meaning', 'type_target')
# ---------------------------------------------------------------------------


def test_ac41_drill_default_and_mixed_unchanged_and_mode_validation(full_client, full_db):
    _complete_lessons(full_db, ["ru.l0", "ru.l1", "ru.l2", "ru.l3"])
    r_omit = full_client.get("/api/lessons/ru.l4/drill?seed=42&count=10")
    r_mixed = full_client.get("/api/lessons/ru.l4/drill?mode=mixed&seed=42&count=10")
    r_empty = full_client.get("/api/lessons/ru.l4/drill?mode=&seed=42&count=10")
    assert r_omit.status_code == r_mixed.status_code == r_empty.status_code == 200
    assert r_omit.data == r_mixed.data == r_empty.data
    assert set(r_omit.get_json().keys()) == {"lesson_id", "language", "seed", "total", "questions"}

    for bad_mode in ("foo", "to_meaning", "to_target", "TYPE_MEANING"):
        r = full_client.get(f"/api/lessons/ru.l4/drill?mode={bad_mode}")
        assert r.status_code == 400 and r.get_json()["error"] == "invalid_mode"
    # Error precedence: lock/404 and invalid_count/invalid_seed before invalid_mode.
    assert full_client.get("/api/lessons/it.l2/drill?mode=foo").status_code == 403
    assert full_client.get("/api/lessons/nope.1/drill?mode=foo").status_code == 404
    assert full_client.get("/api/lessons/ru.l4/drill?count=abc&mode=foo").get_json()["error"] == "invalid_count"
    assert full_client.get("/api/lessons/ru.l4/drill?seed=abc&mode=foo").get_json()["error"] == "invalid_seed"


def test_ac41_drill_type_meaning_payload_caps_serve_and_seed_purity(full_client, full_db):
    _complete_lessons(full_db, ["ru.l0", "ru.l1", "ru.l2", "ru.l3"])
    lesson = dict(full_db.execute("SELECT * FROM lessons WHERE id = 'ru.l4'").fetchone())
    lesson_items = lessons_mod._lesson_items(full_db, lesson)
    expected_m = sum(
        1 for i in lesson_items
        if (i.get("target") or "").strip() and english_meaning.meaning_variants(i.get("translation") or "")[1]
    )
    assert expected_m >= 5
    lesson_item_ids = {i["id"] for i in lesson_items}

    qh_before = _snapshot(full_db, "question_history")
    ev_before = _snapshot(full_db, "events")
    srs_before = _snapshot(full_db, "srs_cards")

    for count in (5, 10, 15, 20):
        r = full_client.get(f"/api/lessons/ru.l4/drill?mode=type_meaning&count={count}")
        assert r.status_code == 200
        d = r.get_json()
        assert set(d.keys()) == {"lesson_id", "language", "seed", "total", "questions"}
        assert d["language"] == "ru" and d["lesson_id"] == "ru.l4"
        qs = d["questions"]
        assert d["total"] == len(qs) == min(count, expected_m)
        assert len({q["ref_id"] for q in qs}) == len(qs)
        for q in qs:
            assert set(q.keys()) == {"id", "type", "ref_id", "prompt"}
            assert q["type"] == "type_meaning" and q["id"] == f"type_meaning:{q['ref_id']}"
            assert q["ref_id"] in lesson_item_ids
            assert set(q["prompt"].keys()) == {"target", "romanization", "audio_text"}

    # Unseeded updates word_mastery.last_served_at only; question_history/events/srs untouched.
    assert _snapshot(full_db, "question_history") == qh_before
    assert _snapshot(full_db, "events") == ev_before and _snapshot(full_db, "srs_cards") == srs_before
    wm_after_serve = full_db.execute("SELECT * FROM word_mastery WHERE item_kind = 'item'").fetchall()
    assert wm_after_serve and all(r["attempts"] == 0 and r["last_served_at"] == NOW_ISO for r in wm_after_serve)

    # Explicit seed: pure & side-effect-free even with polluted word_mastery & question_history.
    full_db.execute(
        "INSERT OR REPLACE INTO word_mastery (item_kind, ref_id, language, attempts, streak_correct, last_correct, last_tested_at, known_override, updated_at) VALUES ('item', ?, 'ru', 9, 0, 0, '2020-01-01T00:00:00+00:00', 0, ?)",
        (lesson_items[0]["id"], NOW_ISO),
    )
    full_db.execute(
        "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES ('lesson_drill:ru.l4', 'exercise:decoy', '2099-01-01T00:00:00+00:00', 7)"
    )
    full_db.commit()
    wm_snap = _snapshot(full_db, "word_mastery")
    qh_snap = _snapshot(full_db, "question_history")
    s1 = full_client.get("/api/lessons/ru.l4/drill?mode=type_meaning&count=15&seed=5")
    s2 = full_client.get("/api/lessons/ru.l4/drill?mode=type_meaning&count=15&seed=5")
    assert s1.status_code == s2.status_code == 200 and s1.data == s2.data
    assert len(s1.get_json()["questions"]) == expected_m  # strict cap at M even with count 15/20
    assert _snapshot(full_db, "word_mastery") == wm_snap
    assert _snapshot(full_db, "question_history") == qh_snap


def test_ac41_drill_type_meaning_weak_first_selection(full_client, full_db):
    _complete_lessons(full_db, ["ru.l0", "ru.l1", "ru.l2", "ru.l3"])
    lesson = dict(full_db.execute("SELECT * FROM lessons WHERE id = 'ru.l4'").fetchone())
    item_ids = [
        i["id"] for i in lessons_mod._lesson_items(full_db, lesson)
        if (i.get("target") or "").strip() and english_meaning.meaning_variants(i.get("translation") or "")[1]
    ]
    assert len(item_ids) >= 6
    non_solid = set(item_ids[:3])
    # item 0 struggling, items 1 and 2 untested (no rows); all others solid.
    _insert_mastery(full_db, "item", item_ids[0], "ru", attempts=2, last_correct=0, wrong_count=2, streak_correct=0)
    for iid in item_ids[3:]:
        _insert_mastery(full_db, "item", iid, "ru", attempts=4, correct_count=4, streak_correct=4, last_correct=1)

    r3 = full_client.get("/api/lessons/ru.l4/drill?mode=type_meaning&count=3")
    assert {q["ref_id"] for q in r3.get_json()["questions"]} == non_solid

    # Reset serve timestamps on the 2 untested so last_served_at doesn't matter (still rank 1 < rank 3 regardless).
    r2 = full_client.get("/api/lessons/ru.l4/drill?mode=type_meaning&count=2")
    assert {q["ref_id"] for q in r2.get_json()["questions"]} <= non_solid


def test_ac41_drill_type_target_mode_and_zh_exclusion(full_client, full_db):
    _complete_lessons(full_db, ["ru.l0", "ru.l1", "ru.l2", "ru.l3"])
    r = full_client.get("/api/lessons/ru.l4/drill?mode=type_target&count=20")
    assert r.status_code == 200
    qs = r.get_json()["questions"]
    assert len(qs) == r.get_json()["total"] and len(qs) > 5
    assert all(q["type"] == "typed_recall" and q["id"] == f"typed_recall:{q['ref_id']}" for q in qs)
    assert all(set(q.keys()) == {"id", "type", "ref_id", "prompt"} for q in qs)
    assert "ru.item.ya-ne-znayu" in {q["ref_id"] for q in qs}

    # Existing typed_recall check branch grades RU Latin transliteration -> translit: true.
    rc = full_client.post(
        "/api/lessons/ru.l4/drill/check",
        json={"type": "typed_recall", "ref_id": "ru.item.ya-ne-znayu", "answer": "ya ne znayu"},
    )
    assert rc.status_code == 200 and rc.get_json()["correct"] is True and rc.get_json().get("translit") is True

    # ZH lesson: type_target has M=0 -> 409 drill_pool_empty; type_meaning works -> 200.
    _complete_lessons(full_db, ["zh.l1"])  # also ensure unlocked (inserts in_progress/completed states fine)
    _unlock_language(full_db, "zh")
    rz_t = full_client.get("/api/lessons/zh.l1/drill?mode=type_target&count=5")
    assert rz_t.status_code == 409 and rz_t.get_json()["error"] == "drill_pool_empty"
    rz_tm = full_client.get("/api/lessons/zh.l1/drill?mode=type_meaning&count=5")
    assert rz_tm.status_code == 200
    assert len(rz_tm.get_json()["questions"]) >= 1
    assert all(q["type"] == "type_meaning" for q in rz_tm.get_json()["questions"])


def test_ac41_drill_check_type_meaning_grading_validation_and_not_found_parity(full_client, full_db):
    url = "/api/lessons/it.l1/drill/check"
    before = {t: _snapshot(full_db, t) for t in ("word_mastery", "question_history", "events", "lesson_drill_stats", "srs_cards")}

    r_ok = full_client.post(url, json={"type": "type_meaning", "ref_id": "it.l1.ciao", "answer": "bye"})
    assert r_ok.status_code == 200
    d = r_ok.get_json()
    assert d["correct"] is True and d["expected"] == "Hi" and d["expected_full"] == "Hi / Bye (informal)"
    assert d["target"] == "Ciao" and d["translation"] == "Hi / Bye (informal)"
    assert {"correct", "near_miss", "accent_hint", "expected", "expected_full", "target", "translation", "literal", "romanization", "audio_text"} == set(d.keys())

    r_wrong = full_client.post(url, json={"type": "type_meaning", "ref_id": "it.l1.ciao", "answer": "banana"})
    assert r_wrong.status_code == 200 and r_wrong.get_json()["correct"] is False

    for body, code in (
        ({"type": "foo", "ref_id": "it.l1.ciao", "answer": "hi"}, "invalid_type"),
        ({"type": "type_meaning", "ref_id": "it.l1.ciao"}, "invalid_answer"),
        ({"type": "type_meaning", "ref_id": "it.l1.ciao", "answer": 123}, "invalid_answer"),
        ({"type": "type_meaning", "ref_id": "", "answer": "hi"}, "invalid_ref"),
        ({"type": "type_meaning", "ref_id": None, "answer": "hi"}, "invalid_ref"),
        ({"type": "type_meaning", "ref_id": "it.l1.ciao", "answer": "hi", "seed": "abc"}, "invalid_seed"),
    ):
        r = full_client.post(url, json=body)
        assert r.status_code == 400 and r.get_json()["error"] == code, (body, r.get_json())

    other_lesson_item = full_db.execute("SELECT id FROM items WHERE lesson_id = 'it.l4' LIMIT 1").fetchone()["id"]
    fi_item = full_db.execute("SELECT id FROM items WHERE language = 'fi' LIMIT 1").fetchone()["id"]
    for bad_ref in ("it.nonexistent.item.999", other_lesson_item, fi_item):
        r_tm = full_client.post(url, json={"type": "type_meaning", "ref_id": bad_ref, "answer": "hi"})
        r_tr = full_client.post(url, json={"type": "typed_recall", "ref_id": bad_ref, "answer": "hi"})
        assert (r_tm.status_code, r_tm.get_json()["error"]) == (r_tr.status_code, r_tr.get_json()["error"])
        assert r_tm.status_code == 404 and r_tm.get_json()["error"] == "drill_ref_not_found"

    for t, snap in before.items():
        assert _snapshot(full_db, t) == snap, t


def test_ac41_drill_type_meaning_end_to_end_check_then_complete(full_client, full_db):
    _complete_lessons(full_db, ["ru.l0", "ru.l1", "ru.l2", "ru.l3"])
    r = full_client.get("/api/lessons/ru.l4/drill?mode=type_meaning&count=5")
    assert r.status_code == 200
    qs = r.get_json()["questions"]
    assert len(qs) == 5

    results = []
    for idx, q in enumerate(qs):
        tr = full_db.execute("SELECT translation FROM items WHERE id = ?", (q["ref_id"],)).fetchone()["translation"]
        if idx < 3:
            ans = english_meaning.meaning_variants(tr)[0][0]
        else:
            ans = "zzzzzz wrong"
        chk = full_client.post("/api/lessons/ru.l4/drill/check", json={"type": q["type"], "ref_id": q["ref_id"], "answer": ans})
        assert chk.status_code == 200
        results.append({"kind": "item", "ref_id": q["ref_id"], "correct": chk.get_json()["correct"]})

    correct_sum = sum(1 for r in results if r["correct"])
    comp = full_client.post(
        "/api/lessons/ru.l4/drill/complete",
        json={"total": len(qs), "correct": correct_sum, "seconds": 30, "results": results},
    )
    assert comp.status_code == 200, comp.get_json()
    assert comp.get_json()["xp_gained"] == 3 * correct_sum
    for entry in results:
        row = full_db.execute(
            "SELECT attempts, last_correct, streak_correct FROM word_mastery WHERE item_kind = 'item' AND ref_id = ?",
            (entry["ref_id"],),
        ).fetchone()
        assert row is not None and row["attempts"] == 1
        assert row["last_correct"] == (1 if entry["correct"] else 0)


# ---------------------------------------------------------------------------
# AC42: Core type_meaning & type_target quiz modes and /check support
# ---------------------------------------------------------------------------


def test_ac42_core_modes_constants_unchanged(full_client):
    assert core_mod.QUIZ_TYPES == ("meaning_mc", "word_mc", "gap_fill", "sentence_build")
    assert core_mod.QUIZ_MODES == ("mixed", "meaning", "build")


@pytest.mark.parametrize("mode", ["type_meaning", "type_target"])
def test_ac42_core_typed_quiz_shapes_prompts_counts_all_langs(full_client, mode):
    for lang in ALL_LANGS:
        legacy = full_client.get(f"/api/core/quiz?lang={lang}&mode=mixed&count=20&seed=5").get_json()
        legacy_mm = next(q for q in legacy["questions"] if q["type"] == "meaning_mc")
        legacy_wm = next(q for q in legacy["questions"] if q["type"] == "word_mc")
        expected_top_keys = set(legacy.keys())

        for count in (None, 1, 5, 10, 15, 20):
            qs_args = {"lang": lang, "mode": mode}
            if count is not None:
                qs_args["count"] = str(count)
            r = full_client.get("/api/core/quiz", query_string=qs_args)
            assert r.status_code == 200, (lang, mode, count, r.get_json())
            d = r.get_json()
            assert set(d.keys()) == expected_top_keys == {"lang", "mode", "count", "seed", "questions"}
            expected_count = min(count or 10, 100)
            assert d["lang"] == lang and d["mode"] == mode
            assert d["count"] == len(d["questions"]) == expected_count
            qs = d["questions"]
            assert len({q["qid"] for q in qs}) == expected_count
            assert len({q["ref_id"] for q in qs}) == expected_count
            for q in qs:
                assert set(q.keys()) == {"qid", "ref_id", "type", "prompt"}
                assert "qid" in q and q["type"] == mode
                assert q["qid"] == f"{mode}:{q['ref_id']}"
                if mode == "type_meaning":
                    assert set(q["prompt"].keys()) == set(legacy_mm["prompt"].keys()) == {"word", "romanization", "audio_text"}
                else:
                    assert set(q["prompt"].keys()) == set(legacy_wm["prompt"].keys()) == {"translation", "group"}


def test_ac42_core_typed_quiz_validation_and_zero_m_buildable(full_client, full_db):
    assert full_client.get("/api/core/quiz?lang=it&mode=foo").status_code == 400
    assert full_client.get("/api/core/quiz?lang=it&mode=foo").get_json()["error"] == "invalid_mode"
    assert full_client.get("/api/core/quiz?lang=it&mode=to_meaning").get_json()["error"] == "invalid_mode"
    assert full_client.get("/api/core/quiz?lang=it&mode=type_meaning&count=21").get_json()["error"] == "invalid_count"
    assert full_client.get("/api/core/quiz?lang=it&mode=type_target&count=0").get_json()["error"] == "invalid_count"
    assert full_client.get("/api/core/quiz?lang=it&mode=type_meaning&seed=abc").get_json()["error"] == "invalid_seed"
    assert full_client.get("/api/core/quiz?lang=xx&mode=type_meaning").get_json()["error"] == "unknown_language"

    with mock.patch.object(core_mod, "_load_words", return_value=[]):
        r0 = full_client.get("/api/core/quiz?lang=it&mode=type_meaning&count=5")
        assert r0.status_code == 409 and r0.get_json()["error"] == "core_pool_too_small"
        r1 = full_client.get("/api/core/quiz?lang=it&mode=type_target&count=5")
        assert r1.status_code == 409 and r1.get_json()["error"] == "core_pool_too_small"


def test_ac42_core_typed_modes_weak_first_and_serve_only(full_client, full_db):
    word_ids = [r["id"] for r in full_db.execute("SELECT id FROM core_words WHERE lang = 'it' ORDER BY rank, id").fetchall()]
    solid_ids = set(word_ids[:10])
    for wid in solid_ids:
        _insert_mastery(full_db, "core_word", wid, "it", attempts=4, correct_count=4, streak_correct=4, last_correct=1)

    r = full_client.get("/api/core/quiz?lang=it&mode=type_meaning&count=20")
    assert r.status_code == 200
    qs = r.get_json()["questions"]
    chosen = {q["ref_id"] for q in qs}
    assert len(chosen) == 20 and chosen.isdisjoint(solid_ids)

    # word_mastery: 20 untested serve-only rows (attempts=0) + 10 preserved solid rows; zero question_history/events/srs.
    rows = full_db.execute("SELECT * FROM word_mastery").fetchall()
    assert len(rows) == 30
    for row in rows:
        if row["ref_id"] in solid_ids:
            assert (row["attempts"], row["streak_correct"], row["last_correct"]) == (4, 4, 1)
            assert row["last_served_at"] is None  # not served
        else:
            assert row["attempts"] == 0 and row["streak_correct"] == 0 and row["last_correct"] is None
            assert row["last_served_at"] == NOW_ISO and row["language"] == "it"
    assert _snapshot(full_db, "question_history") == []
    assert _snapshot(full_db, "events") == [] and _snapshot(full_db, "srs_cards") == []

    r2 = full_client.get("/api/core/quiz?lang=it&mode=type_target&count=5")
    assert r2.status_code == 200 and {q["type"] for q in r2.get_json()["questions"]} == {"type_target"}
    assert _snapshot(full_db, "question_history") == []


def test_ac42_core_typed_modes_seed_purity(tmp_path, set_now):
    set_now(NOW)
    clean_app = create_app(db_path=tmp_path / "cclean.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    dirty_app = create_app(db_path=tmp_path / "cdirty.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    clean_app.config["TESTING"] = True
    dirty_app.config["TESTING"] = True
    cc, dc = clean_app.test_client(), dirty_app.test_client()
    cdb = dbmod.connect(clean_app.config["DB_PATH"])
    ddb = dbmod.connect(dirty_app.config["DB_PATH"])
    try:
        with ddb:
            for r in ddb.execute("SELECT id, lang FROM core_words WHERE lang IN ('ru', 'zh')").fetchall():
                ddb.execute(
                    "INSERT INTO word_mastery (item_kind, ref_id, language, attempts, streak_correct, last_correct, last_served_at, known_override, updated_at) VALUES ('core_word', ?, ?, 2, 0, 0, '2027-01-01T00:00:00+00:00', 0, ?)",
                    (r["id"], r["lang"], NOW_ISO),
                )
            for r in ddb.execute("SELECT id FROM sentence_builders WHERE lang = 'ru'").fetchall():
                ddb.execute(
                    "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES ('core_builder:ru', ?, '2027-01-01T00:00:00+00:00', 2)",
                    (r["id"],),
                )
        wm_snap = _snapshot(ddb, "word_mastery")
        qh_snap = _snapshot(ddb, "question_history")
        for mode in ("type_meaning", "type_target"):
            for lang in ("ru", "zh"):
                url = f"/api/core/quiz?lang={lang}&mode={mode}&count=10&seed=42"
                r_c = cc.get(url)
                r_d1 = dc.get(url)
                r_d2 = dc.get(url)
                assert r_c.status_code == r_d1.status_code == r_d2.status_code == 200
                assert r_c.data == r_d1.data == r_d2.data
        assert _snapshot(ddb, "word_mastery") == wm_snap
        assert _snapshot(ddb, "question_history") == qh_snap
        assert _snapshot(cdb, "word_mastery") == [] and _snapshot(cdb, "question_history") == []
    finally:
        cdb.close()
        ddb.close()


def test_ac42_core_check_type_meaning_validation_grading_and_purity(full_client, full_db):
    url = "/api/core/check"
    cw = full_db.execute("SELECT id, word FROM core_words WHERE id = 'it.core.2'").fetchone()
    cw_ru = full_db.execute("SELECT id FROM core_words WHERE lang = 'ru' LIMIT 1").fetchone()["id"]
    before = {t: _snapshot(full_db, t) for t in ("word_mastery", "question_history", "events", "srs_cards")}

    for body, code in (
        ({"lang": "it", "type": "type_meaning", "ref_id": cw["id"]}, "invalid_answer"),
        ({"lang": "it", "type": "type_meaning", "ref_id": cw["id"], "answer": 123}, "invalid_answer"),
        ({"lang": "it", "type": "type_meaning", "ref_id": cw["id"], "answer": None}, "invalid_answer"),
        ({"lang": "it", "type": "type_meaning", "ref_id": cw["id"], "tokens": ["a"], "choice_text": "x"}, "invalid_answer"),
        ({"lang": "it", "type": "type_meaning", "ref_id": "", "answer": "x"}, "invalid_ref"),
        ({"lang": "it", "type": "unknown_type", "answer": "x", "ref_id": cw["id"]}, "invalid_type"),
    ):
        r = full_client.post(url, json=body)
        assert r.status_code == 400 and r.get_json()["error"] == code, (body, r.get_json())

    # Nonexistent and foreign-language ref -> 404 core_ref_not_found (same as legacy word refs).
    for bad_ref in ("it.core.nonexistent", cw_ru):
        r_new = full_client.post(url, json={"lang": "it", "type": "type_meaning", "ref_id": bad_ref, "answer": "you"})
        r_legacy = full_client.post(url, json={"lang": "it", "type": "meaning_mc", "ref_id": bad_ref, "choice_text": "you"})
        assert (r_new.status_code, r_new.get_json()["error"]) == (r_legacy.status_code, r_legacy.get_json()["error"]) == (404, "core_ref_not_found")

    r_ok = full_client.post(url, json={"lang": "it", "type": "type_meaning", "ref_id": cw["id"], "answer": "you"})
    assert r_ok.status_code == 200
    d = r_ok.get_json()
    assert set(d.keys()) == {"correct", "near_miss", "accent_hint", "expected", "expected_full", "word", "target", "translation", "literal", "romanization", "audio_text"}
    assert d["correct"] is True and d["expected"] == "you" and d["expected_full"] == "you (informal singular)"
    assert d["word"] == cw["word"] and d["target"] == cw["word"]

    # Real 'to ' translation on ru.core.42 ('to know') -> accepts 'know' and 'to know'.
    for ans in ("know", "to know"):
        rk = full_client.post(url, json={"lang": "ru", "type": "type_meaning", "ref_id": "ru.core.42", "answer": ans})
        assert rk.status_code == 200 and rk.get_json()["correct"] is True and rk.get_json()["expected"] == "to know"

    r_wrong = full_client.post(url, json={"lang": "it", "type": "type_meaning", "ref_id": cw["id"], "answer": "banana"})
    assert r_wrong.status_code == 200 and r_wrong.get_json()["correct"] is False

    for t, snap in before.items():
        assert _snapshot(full_db, t) == snap, t


def test_ac42_core_check_type_target_translit_pinyin_and_validation(full_client, full_db):
    url = "/api/core/check"
    ru_w = full_db.execute("SELECT id, word, romanization FROM core_words WHERE lang = 'ru' AND id = 'ru.core.42'").fetchone()
    before = {t: _snapshot(full_db, t) for t in ("word_mastery", "question_history", "events", "srs_cards")}

    # Missing/non-string answer -> invalid_answer (even when tokens/choice_text supplied).
    for extra in ({}, {"tokens": ["знать"]}, {"choice_text": "знать"}, {"answer": 5}):
        r = full_client.post(url, json={"lang": "ru", "type": "type_target", "ref_id": ru_w["id"], **extra})
        assert r.status_code == 400 and r.get_json()["error"] == "invalid_answer", (extra, r.get_json())

    # Literal 'ya ne znayu' on RU Core word (set word/romanization on temp DB row) -> translit True.
    full_db.execute("UPDATE core_words SET word = 'Я не знаю.', romanization = 'ya ne znayu' WHERE id = ?", (ru_w["id"],))
    full_db.commit()
    r_lit = full_client.post(url, json={"lang": "ru", "type": "type_target", "ref_id": ru_w["id"], "answer": "ya ne znayu"})
    assert r_lit.status_code == 200
    dl = r_lit.get_json()
    assert dl["correct"] is True and dl.get("translit") is True and "pinyin" not in dl
    assert dl["target"] == dl["word"] == dl["expected"] == "Я не знаю."

    # Real RU Core word via romanization from /api/core -> translit true; Cyrillic -> no translit key.
    words_ru = full_client.get("/api/core?lang=ru").get_json()["words"]
    w_real = next(w for w in words_ru if w["romanization"] and w["romanization"] != w["word"])
    rt_lat = full_client.post(url, json={"lang": "ru", "type": "type_target", "ref_id": w_real["id"], "answer": w_real["romanization"]}).get_json()
    assert rt_lat["correct"] is True and rt_lat.get("translit") is True
    assert rt_lat["target"] == rt_lat["word"] == w_real["word"]
    rt_cyr = full_client.post(url, json={"lang": "ru", "type": "type_target", "ref_id": w_real["id"], "answer": w_real["word"]}).get_json()
    assert rt_cyr["correct"] is True and "translit" not in rt_cyr and "pinyin" not in rt_cyr

    # ZH pinyin vs Hanzi.
    words_zh = full_client.get("/api/core?lang=zh").get_json()["words"]
    w_zh = next(w for w in words_zh if w["romanization"])
    r_pinyin = full_client.post(url, json={"lang": "zh", "type": "type_target", "ref_id": w_zh["id"], "answer": w_zh["romanization"]}).get_json()
    assert r_pinyin["correct"] is True and r_pinyin.get("pinyin") is True and "translit" not in r_pinyin
    r_hanzi = full_client.post(url, json={"lang": "zh", "type": "type_target", "ref_id": w_zh["id"], "answer": w_zh["word"]}).get_json()
    assert r_hanzi["correct"] is True and "pinyin" not in r_hanzi and "translit" not in r_hanzi
    assert r_hanzi["target"] == r_hanzi["word"] == w_zh["word"]

    # Foreign / nonexistent ref -> 404 core_ref_not_found.
    r_nf = full_client.post(url, json={"lang": "ru", "type": "type_target", "ref_id": w_zh["id"], "answer": "x"})
    assert r_nf.status_code == 404 and r_nf.get_json()["error"] == "core_ref_not_found"

    for t, snap in before.items():
        assert _snapshot(full_db, t) == snap, t


def test_ac42_core_legacy_check_validation_unchanged(full_client, full_db):
    w_id = full_db.execute("SELECT id FROM core_words WHERE lang = 'it' LIMIT 1").fetchone()["id"]
    b_id = full_db.execute("SELECT id FROM sentence_builders WHERE lang = 'it' LIMIT 1").fetchone()["id"]
    cases = [
        ({"lang": "it", "type": "meaning_mc", "ref_id": w_id, "answer": "x"}, "invalid_choice"),
        ({"lang": "it", "type": "word_mc", "ref_id": w_id, "answer": "x"}, "invalid_choice"),
        ({"lang": "it", "type": "gap_fill", "ref_id": b_id, "answer": "x"}, "invalid_choice"),
        ({"lang": "it", "type": "sentence_build", "ref_id": b_id, "answer": "x"}, "invalid_tokens"),
    ]
    for body, err in cases:
        r = full_client.post("/api/core/check", json=body)
        assert r.status_code == 400 and r.get_json()["error"] == err, (body, r.get_json())


@pytest.mark.parametrize("mode,check_type", [("type_meaning", "type_meaning"), ("type_target", "type_target")])
def test_ac42_core_typed_modes_end_to_end_check_then_complete(full_client, full_db, mode, check_type):
    r = full_client.get(f"/api/core/quiz?lang=it&mode={mode}&count=5")
    assert r.status_code == 200
    qs = r.get_json()["questions"]
    assert len(qs) == 5

    results = []
    for idx, q in enumerate(qs):
        if mode == "type_meaning":
            tr = full_db.execute("SELECT translation FROM core_words WHERE id = ?", (q["ref_id"],)).fetchone()["translation"]
            ans = english_meaning.meaning_variants(tr)[0][0] if idx < 3 else "zzzzzz wrong"
        else:
            target = full_db.execute("SELECT word FROM core_words WHERE id = ?", (q["ref_id"],)).fetchone()["word"]
            ans = target if idx < 4 else "zzzzzz wrong"
        chk = full_client.post("/api/core/check", json={"lang": "it", "type": check_type, "ref_id": q["ref_id"], "answer": ans})
        assert chk.status_code == 200, chk.get_json()
        results.append({"kind": "core_word", "ref_id": q["ref_id"], "correct": chk.get_json()["correct"]})

    correct_sum = sum(1 for r in results if r["correct"])
    assert correct_sum == (3 if mode == "type_meaning" else 4)
    comp = full_client.post(
        "/api/core/quiz/complete",
        json={"lang": "it", "total": 5, "correct": correct_sum, "seconds": 30, "results": results},
    )
    assert comp.status_code == 200, comp.get_json()
    assert comp.get_json()["xp_gained"] == 3 * correct_sum
    for entry in results:
        row = full_db.execute(
            "SELECT attempts, last_correct FROM word_mastery WHERE item_kind = 'core_word' AND ref_id = ?",
            (entry["ref_id"],),
        ).fetchone()
        assert row is not None and row["attempts"] == 1 and row["last_correct"] == (1 if entry["correct"] else 0)
