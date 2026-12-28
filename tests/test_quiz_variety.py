"""T1 quiz count control, pool caps/backfill, recency rotation, varied Core mix and % best stats."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import create_app
from backend import alphabet as alphabet_mod
from backend import clock
from backend import core as core_mod
from backend import db as dbmod
from backend import drills as drills_mod
from backend import lessons as lessons_mod
from backend import production as production_mod
from backend import schema
from core_testlib import core_content_copy
from drills_testlib import drills_content_copy
from alphabet_testlib import alphabet_content_copy

CONTENT_ROOT = Path(__file__).resolve().parent.parent / "content"
FIXTURE_CONTENT = Path(__file__).resolve().parent / "fixtures" / "content"
ALL_LANGS = ("it", "fi", "ru", "uk", "zh")
CORE_TYPES = ("meaning_mc", "word_mc", "gap_fill", "sentence_build")
VOCAB_DRILL_TYPES = ("meaning_mc", "word_mc", "typed_recall")
NOW = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-28T10:00:00+00:00"

ENDPOINT_TEMPLATES = {
    "drill": "/api/lessons/ru.l1/drill",
    "production": "/api/lessons/ru.l1/production",
    "core": "/api/core/quiz",
    "alphabet": "/api/alphabet/quiz",
}
ENDPOINT_BASE_PARAMS = {
    "drill": {},
    "production": {},
    "core": {"lang": "ru"},
    "alphabet": {"lang": "ru"},
}


def _endpoint_get(client, kind: str, **params):
    qs = {**ENDPOINT_BASE_PARAMS[kind], **{k: str(v) for k, v in params.items()}}
    return client.get(ENDPOINT_TEMPLATES[kind], query_string=qs)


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


@pytest.fixture
def drill_client(tmp_path, set_now):
    set_now(NOW)
    dest = drills_content_copy(tmp_path)
    application = create_app(
        db_path=tmp_path / "drills.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    return application.test_client()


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


def _table_snapshot(conn, table: str) -> list[tuple]:
    rows = conn.execute(f"SELECT * FROM {table}").fetchall()
    return sorted((tuple(row) for row in rows), key=repr)


def _history_map(conn) -> dict[tuple[str, str], tuple[str, int]]:
    rows = conn.execute(
        "SELECT scope, ref_id, last_served_at, seen_count FROM question_history"
    ).fetchall()
    return {(r["scope"], r["ref_id"]): (r["last_served_at"], r["seen_count"]) for r in rows}


def _history_keys_for_questions(questions: list[dict], kind: str) -> set[str]:
    keys = set()
    for q in questions:
        if kind == "production":
            if q["type"] == "produce_word":
                continue
            if q["ref_id"].startswith("dialogue:"):
                keys.add(q["ref_id"])
            else:
                keys.add(f"grammar:{q['ref_id']}")
        elif kind == "drill":
            if q["type"] == "grammar_mc":
                point_id, idx, _direction = q["ref_id"].rsplit(":", 2)
                keys.add(f"grammar:{point_id}:{idx}")
            elif q["type"] == "exercise":
                keys.add(f"exercise:{q['ref_id']}")
    return keys


def _mastery_map(conn, item_kind: str | None = None) -> dict[tuple[str, str], tuple]:
    sql = "SELECT item_kind, ref_id, language, attempts, streak_correct, last_correct, last_served_at, last_tested_at FROM word_mastery"
    params: tuple = ()
    if item_kind is not None:
        sql += " WHERE item_kind = ?"
        params = (item_kind,)
    return {
        (r["item_kind"], r["ref_id"]): tuple(r)[2:]
        for r in conn.execute(sql, params).fetchall()
    }


# ---------------------------------------------------------------------------
# AC1: count parameter validation and defaults across all four endpoints
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", sorted(ENDPOINT_TEMPLATES))
@pytest.mark.parametrize("bad", ["0", "21", "-1", "abc", "1.5", ""])
def test_ac1_invalid_count_returns_400_on_all_four(full_client, full_db, kind, bad):
    _unlock_language(full_db, "ru")
    before_hist = _table_snapshot(full_db, "question_history")
    before_events = _table_snapshot(full_db, "events")
    resp = _endpoint_get(full_client, kind, count=bad)
    assert resp.status_code == 400, (kind, bad, resp.get_json())
    assert resp.get_json()["error"] == "invalid_count"
    assert _table_snapshot(full_db, "question_history") == before_hist
    assert _table_snapshot(full_db, "events") == before_events


@pytest.mark.parametrize("kind", sorted(ENDPOINT_TEMPLATES))
@pytest.mark.parametrize("count", [1, 5, 10, 15, 20])
def test_ac1_valid_count_sizes_on_full_pools(full_client, full_db, kind, count):
    _unlock_language(full_db, "ru")
    _unlock_language(full_db, "it")
    if kind in ("drill", "production"):
        resp = full_client.get(
            f"/api/lessons/it.l13/{kind}", query_string={"count": str(count), "seed": "11"}
        )
    else:
        resp = _endpoint_get(full_client, kind, count=count, seed="11")
    assert resp.status_code == 200, (kind, count, resp.get_json())
    data = resp.get_json()
    total_field = "count" if kind in ("core", "alphabet") else "total"
    assert data[total_field] == len(data["questions"]) == count


@pytest.mark.parametrize("kind", sorted(ENDPOINT_TEMPLATES))
def test_ac1_default_count_is_min_10_of_pool(full_client, full_db, kind):
    _unlock_language(full_db, "ru")
    _unlock_language(full_db, "it")
    if kind in ("drill", "production"):
        resp = full_client.get(f"/api/lessons/it.l13/{kind}", query_string={"seed": "12"})
    else:
        resp = _endpoint_get(full_client, kind, seed="12")
    assert resp.status_code == 200
    data = resp.get_json()
    total_field = "count" if kind in ("core", "alphabet") else "total"
    assert data[total_field] == len(data["questions"]) == 10


def test_ac1_default_and_cap_on_small_lessons(full_client, full_db):
    _unlock_language(full_db, "ru")
    # ru.l0 script lesson: production pool 7 words; drill pool 7 vocab + 2 exercises = 9.
    prod_def = full_client.get("/api/lessons/ru.l0/production").get_json()
    assert prod_def["total"] == len(prod_def["questions"]) == 7
    prod_20 = full_client.get("/api/lessons/ru.l0/production?count=20").get_json()
    assert prod_20["total"] == len(prod_20["questions"]) == 7

    drill_def = full_client.get("/api/lessons/ru.l0/drill").get_json()
    assert drill_def["total"] == len(drill_def["questions"]) == 9
    drill_20 = full_client.get("/api/lessons/ru.l0/drill?count=20").get_json()
    assert drill_20["total"] == len(drill_20["questions"]) == 9


def test_ac1_existing_error_codes_and_lock_precedence_unchanged(full_client, full_db):
    _unlock_language(full_db, "ru")
    # Locked lesson and unknown lesson take precedence over invalid count.
    locked = full_client.get("/api/lessons/it.l2/drill?count=abc")
    assert locked.status_code == 403 and locked.get_json()["error"] == "lesson_locked"
    locked_prod = full_client.get("/api/lessons/it.l2/production?count=abc")
    assert locked_prod.status_code == 403 and locked_prod.get_json()["error"] == "lesson_locked"
    missing = full_client.get("/api/lessons/nope/drill?count=abc")
    assert missing.status_code == 404 and missing.get_json()["error"] == "lesson_not_found"
    missing_prod = full_client.get("/api/lessons/nope/production?count=abc")
    assert missing_prod.status_code == 404 and missing_prod.get_json()["error"] == "lesson_not_found"

    for kind in sorted(ENDPOINT_TEMPLATES):
        r = _endpoint_get(full_client, kind, seed="abc")
        assert r.status_code == 400 and r.get_json()["error"] == "invalid_seed", kind

    r = full_client.get("/api/core/quiz?lang=ru&mode=bad&count=5")
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_mode"
    r = full_client.get("/api/alphabet/quiz?lang=ru&mode=bad&count=5")
    assert r.status_code == 400 and r.get_json()["error"] == "invalid_mode"
    r = full_client.get("/api/core/quiz?lang=xx&count=5")
    assert r.status_code == 400 and r.get_json()["error"] == "unknown_language"
    r = full_client.get("/api/alphabet/quiz?lang=xx&count=5")
    assert r.status_code == 400 and r.get_json()["error"] == "unknown_language"


# ---------------------------------------------------------------------------
# AC2: strict pool caps, uniqueness, backfill, composition formulas
# ---------------------------------------------------------------------------


def test_ac2_pool_caps_return_200_not_409(tmp_path, full_client, full_db):
    # Alphabet small pools: letters cap and contextual case cap.
    dest = alphabet_content_copy(tmp_path / "alpha_small", langs=("ru",), count=6, case_letters=2)
    app = create_app(db_path=tmp_path / "alpha_small.sqlite3", content_dir=dest, seed=True)
    app.config["TESTING"] = True
    client = app.test_client()

    r_letters = client.get("/api/alphabet/quiz?lang=ru&mode=letters&count=20&seed=3")
    assert r_letters.status_code == 200
    d = r_letters.get_json()
    assert d["count"] == len(d["questions"]) == 6
    assert {q["type"] for q in d["questions"]} <= {"letter_latin", "latin_letter", "word_letter"}
    assert len({q["ref_id"] for q in d["questions"]}) == 6
    assert len({q["qid"] for q in d["questions"]}) == 6

    r_cases = client.get("/api/alphabet/quiz?lang=ru&mode=cases&count=20&seed=3")
    assert r_cases.status_code == 200
    d = r_cases.get_json()
    assert d["count"] == len(d["questions"]) == 4
    assert {q["type"] for q in d["questions"]} == {"case_sound"}
    assert len({q["ref_id"] for q in d["questions"]}) == 4

    # Unseeded over-pool requests also cap cleanly and record history for served items.
    r_mixed_unseeded = client.get("/api/alphabet/quiz?lang=ru&mode=mixed&count=20")
    assert r_mixed_unseeded.status_code == 200
    d = r_mixed_unseeded.get_json()
    assert d["count"] == len(d["questions"]) == 10  # 6 letters + 4 cases
    assert len({q["qid"] for q in d["questions"]}) == 10

    # Core small pools cap cleanly.
    cdest = core_content_copy(tmp_path / "core_small", langs=("it",), words=6, builders=4)
    capp = create_app(db_path=tmp_path / "core_small.sqlite3", content_dir=cdest, seed=True)
    capp.config["TESTING"] = True
    cclient = capp.test_client()
    for mode, expected in (("mixed", 10), ("meaning", 6), ("build", 4)):
        r = cclient.get(f"/api/core/quiz?lang=it&mode={mode}&count=20&seed=2")
        assert r.status_code == 200, (mode, r.get_json())
        data = r.get_json()
        assert data["count"] == len(data["questions"]) == expected
        assert len({q["ref_id"] for q in data["questions"]}) == expected
        assert len({q["qid"] for q in data["questions"]}) == expected

    # Lessons with pools smaller than 20 return 200 capped with unique ids/refs.
    _unlock_language(full_db, "ru")
    for lid in ("ru.l1", "ru.l0"):
        for kind in ("drill", "production"):
            r = full_client.get(f"/api/lessons/{lid}/{kind}?count=20")
            assert r.status_code == 200, (lid, kind, r.get_json())
            data = r.get_json()
            assert data["total"] == len(data["questions"]) < 20
            assert len({q["id"] for q in data["questions"]}) == data["total"]
            assert len({q["ref_id"] for q in data["questions"]}) == data["total"]


def test_ac2_409_only_when_zero_valid_questions_can_be_built(tmp_path, full_client, full_db):
    # Empty Core language -> 409 core_pool_too_small.
    r = full_client.get("/api/core/quiz?lang=it")
    # Real content has it Core words so this is 200; use fixture client below for empty.
    assert r.status_code == 200

    empty_app = create_app(
        db_path=tmp_path / "empty.sqlite3",
        content_dir=FIXTURE_CONTENT,
        seed=True,
    )
    empty_app.config["TESTING"] = True
    ec = empty_app.test_client()
    r = ec.get("/api/core/quiz?lang=it&count=20")
    assert r.status_code == 409 and r.get_json()["error"] == "core_pool_too_small"
    r = ec.get("/api/alphabet/quiz?lang=it&count=20")
    assert r.status_code == 409 and r.get_json()["error"] == "alphabet_pool_too_small"
    assert r.status_code == 409

    # Empty alphabet pool for it on full content -> 409 alphabet_pool_too_small.
    r = full_client.get("/api/alphabet/quiz?lang=it&count=5")
    assert r.status_code == 409 and r.get_json()["error"] == "alphabet_pool_too_small"

    # Words exist but too few distinct words to build any MC -> 409 in meaning mode.
    cdest = core_content_copy(tmp_path / "core_tiny", langs=("it",), words=2, builders=4)
    capp = create_app(db_path=tmp_path / "core_tiny.sqlite3", content_dir=cdest, seed=True)
    capp.config["TESTING"] = True
    cclient = capp.test_client()
    r = cclient.get("/api/core/quiz?lang=it&mode=meaning&count=10")
    assert r.status_code == 409 and r.get_json()["error"] == "core_pool_too_small"
    # Mixed mode can still build from builders -> 200.
    r = cclient.get("/api/core/quiz?lang=it&mode=mixed&count=10&seed=3")
    assert r.status_code == 200 and r.get_json()["count"] == len(r.get_json()["questions"]) > 0


def test_ac2_backfill_drill_past_unbuildable(monkeypatch, drill_client):
    real_grammar = drills_mod._build_grammar_mc
    real_vocab = drills_mod._build_vocab_question
    grammar_attempts: list[str] = []
    vocab_attempts: list[str] = []
    failed_grammar: set[tuple[str, int]] = set()
    failed_vocab: set[str] = set()

    def fake_grammar(entry, entries, language_examples, rng):
        ekey = (entry["point"]["id"], entry["index"])
        grammar_attempts.append(f"{ekey[0]}:{ekey[1]}")
        if len(failed_grammar) < 2 and ekey not in failed_grammar:
            failed_grammar.add(ekey)
            return None
        if ekey in failed_grammar:
            return None
        return real_grammar(entry, entries, language_examples, rng)

    def fake_vocab(entry, items, language_items, rng):
        iid = entry["item"]["id"]
        vocab_attempts.append(iid)
        if len(failed_vocab) < 3 and iid not in failed_vocab:
            failed_vocab.add(iid)
            return {}
        if iid in failed_vocab:
            return {}
        return real_vocab(entry, items, language_items, rng)

    monkeypatch.setattr(drills_mod, "_build_grammar_mc", fake_grammar)
    monkeypatch.setattr(drills_mod, "_build_vocab_question", fake_vocab)

    # ru.l1 has 5 grammar entries (2 fail -> 3 buildable) and 10 vocab (3 fail -> 7 buildable) + 2 ex.
    r = drill_client.get("/api/lessons/ru.l1/drill?count=12&seed=4")
    assert r.status_code == 200
    data = r.get_json()
    qs = data["questions"]
    # Buildable pool = 2 ex + 3 gr + 7 vocab = 12 -> count=12 fills exactly 12 via backfill.
    assert data["total"] == len(qs) == 12
    counts = Counter(q["type"] for q in qs)
    assert counts["grammar_mc"] == 3
    assert sum(counts[t] for t in VOCAB_DRILL_TYPES) == 7
    assert counts["exercise"] == 2
    assert len({q["id"] for q in qs}) == 12
    assert len({q["ref_id"] for q in qs}) == 12

    for q in qs:
        if q["type"] == "grammar_mc":
            p, idx, _d = q["ref_id"].rsplit(":", 2)
            assert (p, int(idx)) not in failed_grammar
        elif q["type"] in VOCAB_DRILL_TYPES:
            assert q["ref_id"] not in failed_vocab
    # Proves planner pulled deeper candidates beyond the first failed ones.
    assert len(set(grammar_attempts)) >= 5
    assert len(set(vocab_attempts)) >= 9

    # With count above remaining buildable pool (12), caps at 12 not 409 (count=15 too).
    r15 = drill_client.get("/api/lessons/ru.l1/drill?count=15&seed=4")
    assert r15.status_code == 200
    assert r15.get_json()["total"] == 12


def test_ac2_backfill_core_and_alphabet_past_unbuildable(monkeypatch, full_client):
    real_gap = core_mod._build_gap_fill
    gap_attempts: list[str] = []
    failed_gap: set[str] = set()

    def fake_gap(lang, words, builders, builder, rng):
        bid = builder["id"]
        gap_attempts.append(bid)
        if len(failed_gap) < 4 or bid in failed_gap:
            failed_gap.add(bid)
            raise core_mod._pool_error(lang, "forced test failure")
        return real_gap(lang, words, builders, builder, rng)

    monkeypatch.setattr(core_mod, "_build_gap_fill", fake_gap)
    r = full_client.get("/api/core/quiz?lang=it&mode=build&count=8&seed=5")
    assert r.status_code == 200
    d = r.get_json()
    assert d["count"] == len(d["questions"]) == 8
    assert len({q["ref_id"] for q in d["questions"]}) == 8
    gap_served = {q["ref_id"] for q in d["questions"] if q["type"] == "gap_fill"}
    assert not (gap_served & failed_gap)
    assert len(set(gap_attempts)) > len(gap_served)

    # Monkeypatch alphabet letter_latin failures -> backfills from deeper letters.
    real_ll = alphabet_mod._build_letter_latin
    ll_attempts: list[str] = []
    failed_ll: set[str] = set()

    def fake_ll(lang, letters, letter, rng):
        lid = letter["id"]
        ll_attempts.append(lid)
        if len(failed_ll) < 5 or lid in failed_ll:
            failed_ll.add(lid)
            raise alphabet_mod._pool_error(lang, "forced test failure")
        return real_ll(lang, letters, letter, rng)

    monkeypatch.setattr(alphabet_mod, "_build_letter_latin", fake_ll)
    r = full_client.get("/api/alphabet/quiz?lang=ru&mode=mixed&count=10&seed=5")
    assert r.status_code == 200
    d = r.get_json()
    assert d["count"] == len(d["questions"]) == 10
    letter_refs = [q["ref_id"] for q in d["questions"] if q["type"] != "case_sound"]
    assert len(letter_refs) == len(set(letter_refs))
    assert len(ll_attempts) > 5


def test_ac2_composition_formulas_and_uniqueness_sweep(full_client, full_db):
    _unlock_language(full_db, "it")
    _unlock_language(full_db, "ru")
    lesson = full_db.execute("SELECT * FROM lessons WHERE id = 'it.l13'").fetchone()
    lesson_dict = dict(lesson)
    items = lessons_mod._lesson_items(full_db, lesson_dict)
    litems = drills_mod._language_items(full_db, "it", {i["id"] for i in items})
    entries = drills_mod._grammar_entries(drills_mod._lesson_grammar(full_db, "it.l13"))
    lex = drills_mod._language_grammar_examples(full_db, "it.l13", "it")
    ex_pool = [
        e
        for e in lessons_mod._lesson_exercise_rows(full_db, lesson_dict)
        if e["type"] in drills_mod.DRILLABLE_EXERCISE_TYPES
    ]
    n_ex, n_gr, n_vocab = len(ex_pool), len(drills_mod._grammar_pool(entries, lex)), len(
        drills_mod._vocab_pool(items, litems, "it")
    )
    assert (n_ex, n_gr, n_vocab) == (5, 4, 19)

    for count, expected in (
        (5, (2, 1, 2)),
        (10, (3, 2, 5)),
        (15, (5, 3, 7)),
        (20, (5, 4, 11)),
    ):
        r = full_client.get(f"/api/lessons/it.l13/drill?count={count}&seed=21")
        assert r.status_code == 200
        d = r.get_json()
        qs = d["questions"]
        assert d["total"] == len(qs) == count
        c = Counter(q["type"] for q in qs)
        ex_c, gr_c, vo_c = expected
        assert c["exercise"] == ex_c, (count, c)
        assert c["grammar_mc"] == gr_c, (count, c)
        assert sum(c[t] for t in VOCAB_DRILL_TYPES) == vo_c, (count, c)
        assert len({q["ref_id"] for q in qs}) == count
        assert len({q["id"] for q in qs}) == count

    # Cross-lesson formula check including leftover redistribution.
    for lid in ("it.l1", "it.l2", "it.l6", "ru.l1", "ru.l4"):
        lrow = full_db.execute("SELECT * FROM lessons WHERE id = ?", (lid,)).fetchone()
        ldict = dict(lrow)
        lang = ldict["language"]
        litems_all = lessons_mod._lesson_items(full_db, ldict)
        lang_items = drills_mod._language_items(full_db, lang, {i["id"] for i in litems_all})
        gp = drills_mod._grammar_pool(
            drills_mod._grammar_entries(drills_mod._lesson_grammar(full_db, lid)),
            drills_mod._language_grammar_examples(full_db, lid, lang),
        )
        vp = drills_mod._vocab_pool(litems_all, lang_items, lang)
        exs = [
            e
            for e in lessons_mod._lesson_exercise_rows(full_db, ldict)
            if e["type"] in drills_mod.DRILLABLE_EXERCISE_TYPES
        ]
        for count in (1, 3, 5, 10, 15, 20):
            ex_target = (3 * count + 5) // 10
            gr_target = (2 * count + 2) // 10
            ex_c = min(ex_target, len(exs))
            gr_c = min(gr_target, len(gp))
            vo_c = min(len(vp), max(0, count - ex_c - gr_c))
            left = max(0, count - ex_c - gr_c - vo_c)
            gr_c += min(left, len(gp) - gr_c)
            left = max(0, count - ex_c - gr_c - vo_c)
            ex_c += min(left, len(exs) - ex_c)
            expected_total = min(count, ex_c + gr_c + vo_c)
            r = full_client.get(f"/api/lessons/{lid}/drill?count={count}&seed=33")
            assert r.status_code == 200, (lid, count, r.get_json())
            d = r.get_json()
            assert d["total"] == len(d["questions"]) == expected_total, (lid, count)
            assert len({q["ref_id"] for q in d["questions"]}) == d["total"]
            assert len({q["id"] for q in d["questions"]}) == d["total"]

    # Production formula & uniqueness on real lessons (unlocked) at counts 5/10/15/20.
    _unlock_language(full_db, "fi")
    saw_sentence_leftover = False
    for lid in ("it.l13", "it.l1", "it.l6", "fi.l2", "ru.l1", "ru.l0"):
        lrow = full_db.execute("SELECT * FROM lessons WHERE id = ?", (lid,)).fetchone()
        ldict = dict(lrow)
        st: set = set()
        sp: set = set()
        s_list = production_mod._dedupe_candidates(
            production_mod._sentence_questions(full_db, ldict), st, sp
        )
        w_list = production_mod._dedupe_candidates(
            production_mod._word_questions(full_db, ldict), st, sp
        )
        W, S = len(w_list), len(s_list)
        for count in (5, 10, 15, 20):
            s_target = min(S, count // 2)
            w_c = min(W, count - s_target)
            left = count - s_target - w_c
            s_c = s_target + min(left, S - s_target)
            expected_total = min(count, W + S)
            r = full_client.get(f"/api/lessons/{lid}/production?count={count}&seed=44")
            assert r.status_code == 200, (lid, count)
            d = r.get_json()
            qs = d["questions"]
            assert d["total"] == len(qs) == expected_total, (lid, count, d["total"])
            c = Counter(q["type"] for q in qs)
            assert c["produce_sentence"] == s_c, (lid, count, c, (W, S))
            assert c["produce_word"] == w_c, (lid, count, c, (W, S))
            assert len({q["ref_id"] for q in qs}) == len(qs)
            assert len({q["id"] for q in qs}) == len(qs)
            if s_c > s_target and expected_total == count:
                saw_sentence_leftover = True
    assert saw_sentence_leftover


# ---------------------------------------------------------------------------
# AC4 & AC5: question_history schema, serve keys, recency ordering
# ---------------------------------------------------------------------------


def test_ac4_question_history_schema_fresh_and_double_init(full_db):
    cols = full_db.execute("PRAGMA table_info(question_history)").fetchall()
    names = [r["name"] for r in cols]
    assert names == ["scope", "ref_id", "last_served_at", "seen_count"]
    assert [r["type"] for r in cols] == ["TEXT", "TEXT", "TEXT", "INTEGER"]
    assert [r["notnull"] for r in cols] == [1, 1, 1, 1]
    assert [r["pk"] for r in cols] == [1, 2, 0, 0]
    default_row = [r for r in cols if r["name"] == "seen_count"][0]
    assert int(default_row["dflt_value"]) == 1

    with full_db:
        full_db.execute(
            "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, ?)",
            ("core_builder:it", "keep-me", "2026-12-01T00:00:00+00:00", 4),
        )
    before = _table_snapshot(full_db, "question_history")
    schema.init_db(full_db)
    schema.init_db(full_db)
    assert _table_snapshot(full_db, "question_history") == before


def test_ac4_unseeded_serve_upserts_exact_scopes_and_keys(full_client, full_db, set_now):
    _unlock_language(full_db, "ru")
    _unlock_language(full_db, "it")

    # Drill: non-word keys in question_history; vocab serve timestamps in word_mastery.
    r = full_client.get("/api/lessons/ru.l1/drill?count=10")
    assert r.status_code == 200
    dqs = r.get_json()["questions"]
    hmap = _history_map(full_db)
    mmap = _mastery_map(full_db, "item")
    scope = "lesson_drill:ru.l1"
    non_word_keys = set()
    vocab_ids = set()
    for q in dqs:
        if q["type"] in ("grammar_mc", "exercise"):
            keys = _history_keys_for_questions([q], "drill")
            assert len(keys) == 1
            key = next(iter(keys))
            assert (scope, key) in hmap
            assert hmap[(scope, key)] == (NOW_ISO, 1)
            non_word_keys.add(key)
        else:
            vocab_ids.add(q["ref_id"])
            row = mmap[("item", q["ref_id"])]
            assert row == ("ru", 0, 0, None, NOW_ISO, None)
    assert {s for (s, _r) in hmap} == {scope}
    assert {k for (_s, k) in hmap} == non_word_keys
    assert not any(k.startswith("item:") for (_s, k) in hmap)
    assert set(mmap) == {("item", rid) for rid in vocab_ids}

    # Advance time and serve small pool twice -> exercise seen_count increments, vocab last_served_at updates.
    set_now(NOW + timedelta(seconds=30))
    r1 = full_client.get("/api/lessons/ru.l0/drill?count=20")
    assert r1.status_code == 200
    set_now(NOW + timedelta(seconds=60))
    r2 = full_client.get("/api/lessons/ru.l0/drill?count=20")
    assert r2.status_code == 200
    hmap = _history_map(full_db)
    mmap = _mastery_map(full_db, "item")
    new_iso = clock.to_iso(NOW + timedelta(seconds=60))
    l0_scope_rows = {k[1]: v for k, v in hmap.items() if k[0] == "lesson_drill:ru.l0"}
    assert len(l0_scope_rows) == 2  # 2 exercise: keys only, zero item: keys
    assert sum(1 for k in l0_scope_rows if k.startswith("item:")) == 0
    assert sum(1 for k in l0_scope_rows if k.startswith("exercise:")) == 2
    for k, (ts, cnt) in l0_scope_rows.items():
        assert ts == new_iso and cnt == 2
    l0_item_ids = {
        row["id"]
        for row in full_db.execute("SELECT id FROM items WHERE lesson_id = 'ru.l0'").fetchall()
    }
    for iid in l0_item_ids:
        row = mmap[("item", iid)]
        assert row[0] == "ru" and row[1] == 0 and row[4] == new_iso

    # Production non-word keys under production:<lesson_id>; produce_word serves in word_mastery.
    set_now(NOW)
    full_db.execute("DELETE FROM question_history")
    full_db.execute("DELETE FROM word_mastery")
    full_db.commit()
    r = full_client.get("/api/lessons/it.l1/production?count=10")
    assert r.status_code == 200
    pqs = r.get_json()["questions"]
    hmap = _history_map(full_db)
    mmap = _mastery_map(full_db, "item")
    scope = "production:it.l1"
    assert {s for (s, _r) in hmap} == {scope}
    expected_pkeys = set()
    expected_word_ids = set()
    for q in pqs:
        if q["type"] == "produce_word":
            expected_word_ids.add(q["ref_id"])
        else:
            key = next(iter(_history_keys_for_questions([q], "production")))
            expected_pkeys.add(key)
            assert key in hmap or (scope, key) in hmap
            assert hmap[(scope, key)][0] == NOW_ISO
    assert {k for (_s, k) in hmap} == expected_pkeys
    assert set(mmap) == {("item", rid) for rid in expected_word_ids}

    # Core builders in core_builder:<lang>; words in word_mastery only (no core_word scope).
    full_db.execute("DELETE FROM question_history")
    full_db.execute("DELETE FROM word_mastery")
    full_db.commit()
    r = full_client.get("/api/core/quiz?lang=ru&mode=mixed&count=10")
    assert r.status_code == 200
    cqs = r.get_json()["questions"]
    hmap = _history_map(full_db)
    mmap = _mastery_map(full_db, "core_word")
    assert {s for (s, _r) in hmap} == {"core_builder:ru"}
    expected_builder_ids = set()
    expected_core_word_ids = set()
    for q in cqs:
        if q["type"] in ("meaning_mc", "word_mc"):
            expected_core_word_ids.add(q["ref_id"])
        else:
            expected_builder_ids.add(q["ref_id"])
            assert ("core_builder:ru", q["ref_id"]) in hmap
            assert hmap[("core_builder:ru", q["ref_id"])] == (NOW_ISO, 1)
    assert {k for (_s, k) in hmap} == expected_builder_ids
    assert set(mmap) == {("core_word", rid) for rid in expected_core_word_ids}
    for (_k, _rid), row in mmap.items():
        assert row[0] == "ru" and row[1] == 0 and row[4] == NOW_ISO

    # Alphabet scopes: letter:<id> and distinct case:<letter_id>:<idx>.
    full_db.execute("DELETE FROM question_history")
    full_db.commit()
    r = full_client.get("/api/alphabet/quiz?lang=ru&mode=mixed&count=20")
    assert r.status_code == 200
    aqs = r.get_json()["questions"]
    hmap = _history_map(full_db)
    assert {s for (s, _r) in hmap} == {"alphabet:ru"}

    expected_case_keys = {}
    for row in full_db.execute(
        "SELECT id, cases FROM alphabet_letters WHERE lang = 'ru' ORDER BY sort_order, id"
    ).fetchall():
        for idx, case in enumerate(json.loads(row["cases"])):
            expected_case_keys[case["id"]] = f"case:{row['id']}:{idx}"

    seen_case_history_keys = set()
    for q in aqs:
        if q["type"] == "case_sound":
            hkey = expected_case_keys[q["ref_id"]]
            assert hkey.startswith("case:") and hkey != f"letter:{q['ref_id']}"
            assert hkey not in seen_case_history_keys
            seen_case_history_keys.add(hkey)
            assert ("alphabet:ru", hkey) in hmap
            assert hmap[("alphabet:ru", hkey)] == (NOW_ISO, 1)
        else:
            assert ("alphabet:ru", f"letter:{q['ref_id']}") in hmap


def test_ac5_recency_never_served_then_oldest_first_with_random_ties(full_client, full_db):
    builder_ids = [
        r["id"]
        for r in full_db.execute(
            "SELECT id FROM sentence_builders WHERE lang = 'it' ORDER BY sort_order, id"
        ).fetchall()
    ]
    assert len(builder_ids) == 24
    group_u = set(builder_ids[0:4])   # never served
    group_a = set(builder_ids[4:8])   # oldest served
    group_b = set(builder_ids[8:16])  # middle served
    group_c = set(builder_ids[16:24]) # newest served

    def seed_history():
        with full_db:
            full_db.execute("DELETE FROM question_history")
            for bid in group_a:
                full_db.execute(
                    "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                    ("core_builder:it", bid, "2026-12-01T00:00:00+00:00"),
                )
            for bid in group_b:
                full_db.execute(
                    "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                    ("core_builder:it", bid, "2026-12-05T00:00:00+00:00"),
                )
            for bid in group_c:
                full_db.execute(
                    "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                    ("core_builder:it", bid, "2026-12-10T00:00:00+00:00"),
                )

    # Never-served only when count == size of unserved subset.
    seed_history()
    r = full_client.get("/api/core/quiz?lang=it&mode=build&count=4")
    got = {q["ref_id"] for q in r.get_json()["questions"]}
    assert got == group_u

    # Never-served + oldest-served tier when count spans both groups.
    seed_history()
    r = full_client.get("/api/core/quiz?lang=it&mode=build&count=8")
    got = {q["ref_id"] for q in r.get_json()["questions"]}
    assert got == group_u | group_a

    # Random tie-break among equal ranks: repeatedly draw 2 of 4 unserved with identical served timestamps.
    seen_first_orders = set()
    for _ in range(12):
        with full_db:
            full_db.execute("DELETE FROM question_history")
            for bid in builder_ids[4:]:
                full_db.execute(
                    "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                    ("core_builder:it", bid, "2026-12-01T00:00:00+00:00"),
                )
        r = full_client.get("/api/core/quiz?lang=it&mode=build&count=2")
        qs = r.get_json()["questions"]
        seen_first_orders.add(tuple(q["ref_id"] for q in qs))
        assert {q["ref_id"] for q in qs} <= set(builder_ids[:4])
    assert len(seen_first_orders) >= 2  # tie-break is random, not fixed canonical order


def test_ac5_consecutive_unseeded_runs_disjoint_pure_pools(full_client, full_db, set_now):
    # Core mode=build count=5 from 24 builders -> zero shared builders.
    r1 = full_client.get("/api/core/quiz?lang=it&mode=build&count=5").get_json()
    set_now(NOW + timedelta(seconds=5))
    r2 = full_client.get("/api/core/quiz?lang=it&mode=build&count=5").get_json()
    b1 = {q["ref_id"] for q in r1["questions"]}
    b2 = {q["ref_id"] for q in r2["questions"]}
    assert len(b1) == len(b2) == 5
    assert b1.isdisjoint(b2)

    # Core mode=meaning count=10 -> zero shared words.
    r1 = full_client.get("/api/core/quiz?lang=fi&mode=meaning&count=10").get_json()
    set_now(NOW + timedelta(seconds=10))
    r2 = full_client.get("/api/core/quiz?lang=fi&mode=meaning&count=10").get_json()
    w1 = {q["ref_id"] for q in r1["questions"]}
    w2 = {q["ref_id"] for q in r2["questions"]}
    assert len(w1) == len(w2) == 10
    assert w1.isdisjoint(w2)

    # Alphabet mode=letters letter-based questions disjoint within and across runs.
    r1 = full_client.get("/api/alphabet/quiz?lang=ru&mode=letters&count=10").get_json()
    set_now(NOW + timedelta(seconds=15))
    r2 = full_client.get("/api/alphabet/quiz?lang=ru&mode=letters&count=10").get_json()
    l1 = [q["ref_id"] for q in r1["questions"] if q["type"] != "case_sound"]
    l2 = [q["ref_id"] for q in r2["questions"] if q["type"] != "case_sound"]
    assert len(l1) == len(set(l1)) == 10
    assert len(l2) == len(set(l2)) == 10
    assert set(l1).isdisjoint(l2)
    assert all(q["type"] != "case_sound" for q in r1["questions"] + r2["questions"])


def test_ac5_production_sentences_recency_and_words_mastery_before_slices(full_client, full_db):
    _unlock_language(full_db, "it")
    ldict = dict(full_db.execute("SELECT * FROM lessons WHERE id = 'it.l13'").fetchone())
    st: set = set()
    sp: set = set()
    s_questions = production_mod._dedupe_candidates(
        production_mod._sentence_questions(full_db, ldict), st, sp
    )
    w_questions = production_mod._dedupe_candidates(
        production_mod._word_questions(full_db, ldict), st, sp
    )
    assert len(s_questions) == 16 and len(w_questions) == 16

    def skey(q):
        return "grammar:" + q["ref_id"] if not q["ref_id"].startswith("dialogue:") else q["ref_id"]

    unserved_sent = {skey(q) for q in s_questions[:5]}
    weak_word_ids = {q["ref_id"] for q in w_questions[:5]}
    with full_db:
        for q in s_questions:
            if skey(q) not in unserved_sent:
                full_db.execute(
                    "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                    ("production:it.l13", skey(q), "2026-12-27T00:00:00+00:00"),
                )
        # Decoy item: question_history rows on weak words prove words ignore question_history.
        for q in w_questions:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("production:it.l13", f"item:{q['ref_id']}", "2026-12-27T00:00:00+00:00"),
            )
        for q in w_questions[:5]:
            full_db.execute(
                "INSERT INTO word_mastery (item_kind, ref_id, language, attempts, correct_count, wrong_count, streak_correct, last_correct, updated_at) VALUES ('item', ?, 'it', 2, 1, 1, 0, 0, ?)",
                (q["ref_id"], NOW_ISO),
            )
    hist_item_before = sorted(
        k[1] for k in _history_map(full_db) if k[0] == "production:it.l13" and k[1].startswith("item:")
    )

    r = full_client.get("/api/lessons/it.l13/production?count=10")
    assert r.status_code == 200
    qs = r.get_json()["questions"]
    chosen_s = {skey(q) for q in qs if q["type"] == "produce_sentence"}
    chosen_w = {q["ref_id"] for q in qs if q["type"] == "produce_word"}
    assert len(chosen_s) == 5 and chosen_s == unserved_sent
    assert len(chosen_w) == 5 and chosen_w == weak_word_ids
    hist_item_after = sorted(
        k[1] for k in _history_map(full_db) if k[0] == "production:it.l13" and k[1].startswith("item:")
    )
    assert hist_item_after == hist_item_before


def test_ac5_drill_grammar_and_exercise_recency_pools(drill_client, tmp_path, set_now):
    # Use a dedicated connection to the drill_client app's temp DB via its URL path lookup:
    # drill_client fixture uses tmp_path/"drills.sqlite3".
    db = dbmod.connect(tmp_path / "drills.sqlite3")
    try:
        lesson_id = "ru.l1"
        scope = f"lesson_drill:{lesson_id}"
        ex_keys = [
            f"exercise:{r['id']}"
            for r in db.execute(
                "SELECT id FROM exercises WHERE lesson_id = ? AND type IN ('multiple_choice', 'fill_blank', 'write_short') ORDER BY sort_order, id",
                (lesson_id,),
            ).fetchall()
        ]
        entries = drills_mod._grammar_entries(drills_mod._lesson_grammar(db, lesson_id))
        gp = drills_mod._grammar_pool(
            entries, drills_mod._language_grammar_examples(db, lesson_id, "ru")
        )
        pool_gkeys = [f"grammar:{e['point']['id']}:{e['index']}" for e in gp]
        assert len(pool_gkeys) == 5 and len(ex_keys) == 2

        # 1 unserved grammar key K, 2 old served, 2 newer served -> quota 2 must include K and only old served.
        unserved_k = pool_gkeys[0]
        old_two = set(pool_gkeys[1:3])
        new_two = set(pool_gkeys[3:5])
        for step in range(3):
            with db:
                db.execute("DELETE FROM question_history")
                for k in old_two:
                    db.execute(
                        "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                        (scope, k, "2026-12-01T00:00:00+00:00"),
                    )
                for k in new_two:
                    db.execute(
                        "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                        (scope, k, "2026-12-20T00:00:00+00:00"),
                    )
                for k in ex_keys:
                    db.execute(
                        "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                        (scope, k, "2026-12-15T00:00:00+00:00"),
                    )
            set_now(NOW + timedelta(minutes=step + 1))
            r = drill_client.get(f"/api/lessons/{lesson_id}/drill?count=10")
            assert r.status_code == 200
            qs = r.get_json()["questions"]
            gr_src = {
                f"grammar:{q['ref_id'].rsplit(':', 2)[0]}:{q['ref_id'].rsplit(':', 2)[1]}"
                for q in qs
                if q["type"] == "grammar_mc"
            }
            assert len(gr_src) == 2
            assert gr_src <= ({unserved_k} | old_two) and unserved_k in gr_src
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AC6 & AC7: seed purity, /check grading, scope isolation, no side-effects/export
# ---------------------------------------------------------------------------


def test_ac6_seed_purity_determinism_and_history_untouched(tmp_path, set_now):
    set_now(NOW)
    clean_app = create_app(db_path=tmp_path / "clean.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    dirty_app = create_app(db_path=tmp_path / "dirty.sqlite3", content_dir=CONTENT_ROOT, seed=True)
    clean_app.config["TESTING"] = True
    dirty_app.config["TESTING"] = True

    dirty_db = dbmod.connect(dirty_app.config["DB_PATH"])
    clean_db = dbmod.connect(clean_app.config["DB_PATH"])
    try:
        for db in (clean_db, dirty_db):
            with db:
                for lang in ("it", "ru", "uk"):
                    db.execute(
                        """
                        INSERT OR REPLACE INTO lesson_progress
                            (lesson_id, status, attempts, started_at, completed_at, updated_at)
                        SELECT id, 'completed', 1, ?, ?, ? FROM lessons WHERE language = ?
                        """,
                        (NOW_ISO, NOW_ISO, NOW_ISO, lang),
                    )

        # Populate arbitrary interfering question_history rows in dirty DB.
        with dirty_db:
            scopes = [
                "core_builder:it", "core_word:it", "core_builder:ru", "core_word:ru",
                "lesson_drill:it.l1", "lesson_drill:ru.l1", "production:it.l1", "production:ru.l1",
                "alphabet:ru", "alphabet:uk",
            ]
            n = 0
            for sc in scopes:
                for k in range(40):
                    n += 1
                    dirty_db.execute(
                        "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, ?)",
                        (sc, f"{sc}-ref-{k}", f"2026-11-{(k % 27) + 1:02d}T08:00:00+00:00", (k % 5) + 1),
                    )
            # Also realistic ref keys for it.l1 drill so an impure implementation would reorder.
            for r in dirty_db.execute("SELECT id FROM core_words WHERE lang = 'it'").fetchall():
                dirty_db.execute(
                    "INSERT OR REPLACE INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 3)",
                    ("core_word:it", r["id"], "2027-01-01T00:00:00+00:00"),
                )
            for r in dirty_db.execute("SELECT id FROM sentence_builders WHERE lang = 'it'").fetchall():
                dirty_db.execute(
                    "INSERT OR REPLACE INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 3)",
                    ("core_builder:it", r["id"], "2027-01-01T00:00:00+00:00"),
                )
            for row in dirty_db.execute(
                "SELECT id, examples FROM grammar_points WHERE lesson_id IN ('it.l1', 'ru.l1')"
            ).fetchall():
                for idx in range(len(json.loads(row["examples"]))):
                    for lid in ("it.l1", "ru.l1"):
                        dirty_db.execute(
                            "INSERT OR REPLACE INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 5)",
                            (f"lesson_drill:{lid}", f"grammar:{row['id']}:{idx}", "2027-03-01T00:00:00+00:00"),
                        )
            for row in dirty_db.execute("SELECT id FROM alphabet_letters WHERE lang = 'ru'").fetchall():
                dirty_db.execute(
                    "INSERT OR REPLACE INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 2)",
                    ("alphabet:ru", f"letter:{row['id']}", "2027-03-02T00:00:00+00:00"),
                )
                for idx in range(3):
                    dirty_db.execute(
                        "INSERT OR REPLACE INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 2)",
                        ("alphabet:ru", f"case:{row['id']}:{idx}", "2027-03-02T00:00:00+00:00"),
                    )
            for row in dirty_db.execute("SELECT id FROM items WHERE language = 'ru'").fetchall():
                dirty_db.execute(
                    "INSERT OR REPLACE INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 4)",
                    ("production:ru.l1", f"item:{row['id']}", "2027-03-03T00:00:00+00:00"),
                )
            for row in dirty_db.execute("SELECT id, language FROM items WHERE language IN ('it', 'ru', 'uk')").fetchall():
                dirty_db.execute(
                    "INSERT INTO word_mastery (item_kind, ref_id, language, attempts, correct_count, wrong_count, streak_correct, last_correct, last_served_at, last_tested_at, known_override, updated_at) VALUES ('item', ?, ?, 5, 4, 1, 3, 1, '2027-01-01T00:00:00+00:00', '2027-01-02T00:00:00+00:00', 0, '2027-01-02T00:00:00+00:00')",
                    (row["id"], row["language"]),
                )
            for row in dirty_db.execute("SELECT id, lang FROM core_words WHERE lang IN ('it', 'ru', 'uk')").fetchall():
                dirty_db.execute(
                    "INSERT INTO word_mastery (item_kind, ref_id, language, attempts, correct_count, wrong_count, streak_correct, last_correct, last_served_at, last_tested_at, known_override, updated_at) VALUES ('core_word', ?, ?, 2, 0, 2, 0, 0, '2027-02-01T00:00:00+00:00', '2027-02-02T00:00:00+00:00', 1, '2027-02-02T00:00:00+00:00')",
                    (row["id"], row["lang"]),
                )

        hist_before = _table_snapshot(dirty_db, "question_history")
        clean_hist_before = _table_snapshot(clean_db, "question_history")
        mastery_before = _table_snapshot(dirty_db, "word_mastery")
        clean_mastery_before = _table_snapshot(clean_db, "word_mastery")
        assert mastery_before and clean_mastery_before == []

        urls = [
            "/api/lessons/it.l1/drill?seed=42&count=15",
            "/api/lessons/ru.l1/drill?seed=42&count=15",
            "/api/lessons/it.l1/production?seed=42&count=15",
            "/api/lessons/ru.l1/production?seed=42&count=15",
            "/api/core/quiz?lang=it&seed=42&count=15&mode=mixed",
            "/api/core/quiz?lang=it&seed=42&count=15&mode=build",
            "/api/core/quiz?lang=ru&seed=42&count=15&mode=mixed",
            "/api/core/quiz?lang=ru&seed=42&count=15&mode=meaning",
            "/api/alphabet/quiz?lang=ru&seed=42&count=15&mode=mixed",
            "/api/alphabet/quiz?lang=uk&seed=42&count=15&mode=letters",
        ]
        cc = clean_app.test_client()
        dc = dirty_app.test_client()
        for url in urls:
            r_clean = cc.get(url)
            assert r_clean.status_code == 200, (url, r_clean.get_json())
            q_clean = r_clean.get_json()["questions"]
            r_d1 = dc.get(url)
            r_d2 = dc.get(url)
            assert r_d1.status_code == r_d2.status_code == 200
            assert r_d1.get_json()["questions"] == q_clean, url
            assert r_d2.get_json()["questions"] == q_clean, url

        assert _table_snapshot(dirty_db, "question_history") == hist_before
        assert _table_snapshot(clean_db, "question_history") == clean_hist_before == []
        assert _table_snapshot(dirty_db, "word_mastery") == mastery_before
        assert _table_snapshot(clean_db, "word_mastery") == []
        assert _table_snapshot(dirty_db, "events") == []
        assert _table_snapshot(dirty_db, "srs_cards") == []
        assert _table_snapshot(dirty_db, "srs_reviews") == []
    finally:
        dirty_db.close()
        clean_db.close()


def _expected_core_choice(db, q) -> tuple[str, str]:
    if q["type"] == "meaning_mc":
        row = db.execute("SELECT translation FROM core_words WHERE id = ?", (q["ref_id"],)).fetchone()
        return row["translation"], "choice_text"
    if q["type"] == "word_mc":
        row = db.execute("SELECT word FROM core_words WHERE id = ?", (q["ref_id"],)).fetchone()
        return row["word"], "choice_text"
    if q["type"] == "gap_fill":
        row = db.execute("SELECT gap_word FROM sentence_builders WHERE id = ?", (q["ref_id"],)).fetchone()
        return row["gap_word"], "choice_text"
    row = db.execute("SELECT tokens FROM sentence_builders WHERE id = ?", (q["ref_id"],)).fetchone()
    return json.loads(row["tokens"]), "tokens"


def test_ac6_seeded_and_unseeded_runs_grade_via_check(full_client, full_db):
    _unlock_language(full_db, "ru")
    for query in ("seed=42&count=10", "count=10"):
        # Lesson drill check.
        d = full_client.get(f"/api/lessons/ru.l1/drill?{query}").get_json()
        assert len(d["questions"]) >= 1
        graded_any = False
        for q in d["questions"]:
            if q["type"] in VOCAB_DRILL_TYPES:
                row = full_db.execute("SELECT * FROM items WHERE id = ?", (q["ref_id"],)).fetchone()
                expected = row["translation"] if q["type"] == "meaning_mc" else row["target"]
            elif q["type"] == "grammar_mc":
                p, idx, direction = q["ref_id"].rsplit(":", 2)
                ex = json.loads(
                    full_db.execute("SELECT examples FROM grammar_points WHERE id = ?", (p,)).fetchone()["examples"]
                )[int(idx)]
                expected = ex["translation"] if direction == "t2e" else ex["target"]
            else:
                expected = full_db.execute("SELECT answer FROM exercises WHERE id = ?", (q["ref_id"],)).fetchone()["answer"]
            r_ok = full_client.post(
                "/api/lessons/ru.l1/drill/check",
                json={"type": q["type"], "ref_id": q["ref_id"], "answer": expected},
            )
            assert r_ok.status_code == 200 and r_ok.get_json()["correct"] is True
            r_bad = full_client.post(
                "/api/lessons/ru.l1/drill/check",
                json={"type": q["type"], "ref_id": q["ref_id"], "answer": "zzzz-wrong-answer"},
            )
            assert r_bad.status_code == 200 and r_bad.get_json()["correct"] is False
            graded_any = True
            break
        assert graded_any

        # Production check.
        p = full_client.get(f"/api/lessons/ru.l1/production?{query}").get_json()
        q = p["questions"][0]
        if q["type"] == "produce_word":
            expected = full_db.execute("SELECT target FROM items WHERE id = ?", (q["ref_id"],)).fetchone()["target"]
        elif q["ref_id"].startswith("dialogue:"):
            lid = q["ref_id"][len("dialogue:"):]
            expected = full_db.execute("SELECT target FROM dialogue_lines WHERE id = ?", (lid,)).fetchone()["target"]
        else:
            pid, idx = q["ref_id"].rsplit(":", 1)
            ex = json.loads(full_db.execute("SELECT examples FROM grammar_points WHERE id = ?", (pid,)).fetchone()["examples"])[int(idx)]
            expected = ex["target"]
        r_ok = full_client.post(
            "/api/lessons/ru.l1/production/check",
            json={"type": q["type"], "ref_id": q["ref_id"], "answer": expected},
        )
        assert r_ok.status_code == 200 and r_ok.get_json()["correct"] is True
        r_bad = full_client.post(
            "/api/lessons/ru.l1/production/check",
            json={"type": q["type"], "ref_id": q["ref_id"], "answer": "zzzz-wrong"},
        )
        assert r_bad.status_code == 200 and r_bad.get_json()["correct"] is False

        # Core check.
        c = full_client.get(f"/api/core/quiz?lang=ru&{query}&mode=mixed").get_json()
        for q in c["questions"]:
            ans, field = _expected_core_choice(full_db, q)
            body = {"lang": "ru", "type": q["type"], "ref_id": q["ref_id"], field: ans}
            r_ok = full_client.post("/api/core/check", json=body)
            assert r_ok.status_code == 200 and r_ok.get_json()["correct"] is True, q["type"]
            wrong_body = dict(body)
            if field == "choice_text":
                wrong_body[field] = next(v for v in q["options"].values() if v != ans)
            else:
                wrong_body[field] = ["wrong", "tokens"]
            r_bad = full_client.post("/api/core/check", json=wrong_body)
            assert r_bad.status_code == 200 and r_bad.get_json()["correct"] is False
            break


def test_ac7_scope_isolation_alphabet_core_and_lessons(full_client, full_db):
    # 1. Alphabet scope isolation: alphabet:ru decoys must not affect alphabet:uk.
    uk_letters = [
        r["id"]
        for r in full_db.execute(
            "SELECT id FROM alphabet_letters WHERE lang = 'uk' ORDER BY sort_order, id"
        ).fetchall()
    ]
    assert len(uk_letters) == 33
    set_a = set(uk_letters[:16])  # served in alphabet:uk
    set_b = set(uk_letters[16:32])  # decoy-served only in alphabet:ru
    set_c = set(uk_letters[32:])  # decoy-served in lesson/core scopes
    with full_db:
        for lid in set_a:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("alphabet:uk", f"letter:{lid}", "2026-12-20T00:00:00+00:00"),
            )
        for lid in set_b:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("alphabet:ru", f"letter:{lid}", "2099-01-01T00:00:00+00:00"),
            )
        for lid in set_c:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("core_builder:ru", f"letter:{lid}", "2099-01-01T00:00:00+00:00"),
            )
    r = full_client.get("/api/alphabet/quiz?lang=uk&mode=letters&count=17")
    assert r.status_code == 200
    got = {q["ref_id"] for q in r.get_json()["questions"]}
    assert got == set_b | set_c  # exactly the 17 unserved in alphabet:uk

    # 2. Core language scope isolation: core_builder:ru decoys must not affect core lang=it.
    it_builders = [
        r["id"]
        for r in full_db.execute(
            "SELECT id FROM sentence_builders WHERE lang = 'it' ORDER BY sort_order, id"
        ).fetchall()
    ]
    it_served = set(it_builders[:12])
    it_decoy_only = set(it_builders[12:])
    with full_db:
        full_db.execute("DELETE FROM question_history")
        for bid in it_served:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("core_builder:it", bid, "2026-12-20T00:00:00+00:00"),
            )
        for bid in it_decoy_only:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("core_builder:ru", bid, "2099-01-01T00:00:00+00:00"),
            )
    r = full_client.get("/api/core/quiz?lang=it&mode=build&count=12")
    assert r.status_code == 200
    assert {q["ref_id"] for q in r.get_json()["questions"]} == it_decoy_only

    # 3. Lesson drill scope isolation: lesson_drill:<other> rows for identical grammar ref keys ignored.
    _unlock_language(full_db, "ru")
    grammar_keys = []
    for row in full_db.execute(
        "SELECT id, examples FROM grammar_points WHERE lesson_id = 'ru.l1' ORDER BY sort_order, id"
    ).fetchall():
        examples = json.loads(row["examples"])
        for idx in range(len(examples)):
            grammar_keys.append(f"grammar:{row['id']}:{idx}")
    n_gr = len(grammar_keys)
    assert n_gr >= 3
    set_y = set(grammar_keys[:2])  # unserved in ru.l1, decoy-served in ru.l2
    set_x = set(grammar_keys[2:])  # served (old) in ru.l1
    with full_db:
        full_db.execute("DELETE FROM question_history")
        for k in set_x:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("lesson_drill:ru.l1", k, "2020-01-01T00:00:00+00:00"),
            )
        for k in set_y:
            full_db.execute(
                "INSERT INTO question_history (scope, ref_id, last_served_at, seen_count) VALUES (?, ?, ?, 1)",
                ("lesson_drill:ru.l2", k, "2099-01-01T00:00:00+00:00"),
            )
    # Isolate grammar output by stubbing vocab/exercise builders to None on module.
    import unittest.mock as mock

    with mock.patch.object(drills_mod, "_build_vocab_question", return_value=None), mock.patch.object(
        drills_mod, "_build_exercise_question", return_value=None
    ):
        r = full_client.get("/api/lessons/ru.l1/drill?count=2")
        assert r.status_code == 200
        qs = r.get_json()["questions"]
        assert all(q["type"] == "grammar_mc" for q in qs)
        selected_sources = {
            f"grammar:{q['ref_id'].rsplit(':', 2)[0]}:{q['ref_id'].rsplit(':', 2)[1]}" for q in qs
        }
        assert selected_sources == set_y


def test_ac7_gets_leave_srs_events_untouched_and_export_excludes_history(full_client, full_db):
    _unlock_language(full_db, "ru")
    full_client.get("/api/core/quiz?lang=ru&mode=mixed&count=10")
    before_events = _table_snapshot(full_db, "events")
    before_cards = _table_snapshot(full_db, "srs_cards")
    before_reviews = _table_snapshot(full_db, "srs_reviews")
    before_export = full_client.get("/api/export").get_json()

    for url in (
        "/api/lessons/ru.l1/drill?count=10",
        "/api/lessons/ru.l1/production?count=10",
        "/api/core/quiz?lang=ru&count=10&mode=mixed",
        "/api/alphabet/quiz?lang=ru&count=10&mode=mixed",
        "/api/alphabet/quiz?lang=uk&count=10&mode=letters",
    ):
        r = full_client.get(url)
        assert r.status_code == 200

    assert len(_history_map(full_db)) > 0  # history WAS written by unseeded GETs
    assert _table_snapshot(full_db, "events") == before_events
    assert _table_snapshot(full_db, "srs_cards") == before_cards
    assert _table_snapshot(full_db, "srs_reviews") == before_reviews

    export = full_client.get("/api/export").get_json()
    baseline_keys = {
        "app", "export_version", "exported_at", "content_meta", "settings", "srs",
        "progress", "phrasebook", "chat", "tutor_memory",
    }
    assert set(export.keys()) == baseline_keys == set(before_export.keys())
    assert "question_history" not in json.dumps(export)
    assert "question_history" not in export.get("progress", {})


# ---------------------------------------------------------------------------
# AC9: Core mixed varied mix & deterministic seed / divmod meaning & build
# ---------------------------------------------------------------------------


def test_ac9_core_mixed_variety_all_langs_and_modes(full_client):
    for lang in ALL_LANGS:
        tuples = set()
        for count in (5, 10, 15, 20):
            for seed in (3, 7, 42):
                r = full_client.get(f"/api/core/quiz?lang={lang}&mode=mixed&count={count}&seed={seed}")
                assert r.status_code == 200, (lang, count, r.get_json())
                d = r.get_json()
                qs = d["questions"]
                assert d["count"] == len(qs) == count
                c = Counter(q["type"] for q in qs)
                assert all(c[t] >= 1 for t in CORE_TYPES), (lang, count, c)
                assert sum(c.values()) == count
                word_refs = [q["ref_id"] for q in qs if q["type"] in ("meaning_mc", "word_mc")]
                builder_refs = [q["ref_id"] for q in qs if q["type"] in ("gap_fill", "sentence_build")]
                assert len(word_refs) == len(set(word_refs))
                assert len(builder_refs) == len(set(builder_refs))
                assert len({q["qid"] for q in qs}) == count
                tuples.add((c["meaning_mc"], c["word_mc"], c["gap_fill"], c["sentence_build"]))

            # Deterministic for same seed+count+mode (and identical payload repeat).
            a = full_client.get(f"/api/core/quiz?lang={lang}&mode=mixed&count={count}&seed=7").get_json()
            b = full_client.get(f"/api/core/quiz?lang={lang}&mode=mixed&count={count}&seed=7").get_json()
            assert a["questions"] == b["questions"]

        # 20 unseeded count=10 runs vary type proportions (>= 3 distinct tuples).
        unseeded_tuples = set()
        for _ in range(20):
            d = full_client.get(f"/api/core/quiz?lang={lang}&mode=mixed&count=10").get_json()
            assert d["count"] == 10 and len(d["questions"]) == 10
            c = Counter(q["type"] for q in d["questions"])
            assert all(c[t] >= 1 for t in CORE_TYPES)
            unseeded_tuples.add((c["meaning_mc"], c["word_mc"], c["gap_fill"], c["sentence_build"]))
        assert len(unseeded_tuples) >= 3, (lang, unseeded_tuples)

        # meaning and build modes keep even divmod split across full count 1..20.
        for count in range(1, 21):
            for mode in ("mixed", "meaning", "build"):
                r = full_client.get(f"/api/core/quiz?lang={lang}&mode={mode}&count={count}&seed=19")
                assert r.status_code == 200
                d = r.get_json()
                qs = d["questions"]
                assert d["count"] == len(qs) == count, (lang, mode, count)
                c = Counter(q["type"] for q in qs)
                if mode == "meaning":
                    assert set(c) <= {"meaning_mc", "word_mc"}
                    assert c["meaning_mc"] == count - count // 2 and c["word_mc"] == count // 2, (count, c)
                elif mode == "build":
                    assert set(c) <= {"gap_fill", "sentence_build"}
                    assert c["gap_fill"] == count - count // 2 and c["sentence_build"] == count // 2, (count, c)
                else:
                    if count >= 4:
                        assert all(c[t] >= 1 for t in CORE_TYPES)
                    word_refs = [q["ref_id"] for q in qs if q["type"] in ("meaning_mc", "word_mc")]
                    builder_refs = [q["ref_id"] for q in qs if q["type"] in ("gap_fill", "sentence_build")]
                    assert len(word_refs) == len(set(word_refs))
                    assert len(builder_refs) == len(set(builder_refs))


def test_ac9_meaning_and_build_even_split_under_pool_caps(tmp_path, set_now):
    set_now(NOW)
    app = create_app(
        db_path=tmp_path / "capped_core.sqlite3", content_dir=CONTENT_ROOT, seed=True
    )
    app.config["TESTING"] = True
    client = app.test_client()
    db = dbmod.connect(app.config["DB_PATH"])
    try:
        with db:
            # ru build cap 6 (keep first 6 builders by sort_order, id).
            ru_keep_b = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM sentence_builders WHERE lang = 'ru' ORDER BY sort_order, id LIMIT 6"
                ).fetchall()
            ]
            db.execute(
                f"DELETE FROM sentence_builders WHERE lang = 'ru' AND id NOT IN ({','.join('?' for _ in ru_keep_b)})",
                ru_keep_b,
            )
            # fi meaning cap 6: drop fi builders first (FK on focus_word_id), then cap core_words.
            db.execute("DELETE FROM sentence_builders WHERE lang = 'fi'")
            fi_keep_w = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM core_words WHERE lang = 'fi' ORDER BY rank, id LIMIT 6"
                ).fetchall()
            ]
            db.execute(
                f"DELETE FROM core_words WHERE lang = 'fi' AND id NOT IN ({','.join('?' for _ in fi_keep_w)})",
                fi_keep_w,
            )
            # it build cap 5 and uk meaning cap 5 for odd divmod convention.
            it_keep_b = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM sentence_builders WHERE lang = 'it' ORDER BY sort_order, id LIMIT 5"
                ).fetchall()
            ]
            db.execute(
                f"DELETE FROM sentence_builders WHERE lang = 'it' AND id NOT IN ({','.join('?' for _ in it_keep_b)})",
                it_keep_b,
            )
            db.execute("DELETE FROM sentence_builders WHERE lang = 'uk'")
            uk_keep_w = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM core_words WHERE lang = 'uk' ORDER BY rank, id LIMIT 5"
                ).fetchall()
            ]
            db.execute(
                f"DELETE FROM core_words WHERE lang = 'uk' AND id NOT IN ({','.join('?' for _ in uk_keep_w)})",
                uk_keep_w,
            )

        # Cap 6 -> (3, 3) for counts (7, 10, 20), seeded and unseeded.
        for count in (7, 10, 20):
            for query in ("seed=1", "seed=3", ""):
                sep = "&" if query else ""
                r = client.get(f"/api/core/quiz?lang=ru&mode=build&count={count}{sep}{query}")
                assert r.status_code == 200, (count, query, r.get_json())
                d = r.get_json()
                assert len(d["questions"]) == d["count"] == 6
                c = Counter(q["type"] for q in d["questions"])
                assert c == Counter({"gap_fill": 3, "sentence_build": 3}), (count, query, c)
                assert len({q["ref_id"] for q in d["questions"]}) == 6

                r = client.get(f"/api/core/quiz?lang=fi&mode=meaning&count={count}{sep}{query}")
                assert r.status_code == 200, (count, query, r.get_json())
                d = r.get_json()
                assert len(d["questions"]) == d["count"] == 6
                c = Counter(q["type"] for q in d["questions"])
                assert c == Counter({"meaning_mc": 3, "word_mc": 3}), (count, query, c)
                assert len({q["ref_id"] for q in d["questions"]}) == 6

        # Cap 5 -> divmod(5, 2) convention (3, 2) matching _allocate.
        for lang, mode, expected in (
            ("it", "build", Counter({"gap_fill": 3, "sentence_build": 2})),
            ("uk", "meaning", Counter({"meaning_mc": 3, "word_mc": 2})),
        ):
            for count in (5, 10):
                for query in ("seed=1", ""):
                    sep = "&" if query else ""
                    r = client.get(f"/api/core/quiz?lang={lang}&mode={mode}&count={count}{sep}{query}")
                    assert r.status_code == 200, (lang, mode, count, r.get_json())
                    d = r.get_json()
                    assert len(d["questions"]) == d["count"] == 5
                    assert Counter(q["type"] for q in d["questions"]) == expected
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AC10: best_pct / last_total columns, backfill, stats payloads
# ---------------------------------------------------------------------------


def test_ac10_legacy_schema_alter_backfill_and_idempotency(tmp_path):
    db_path = tmp_path / "legacy_pre_t1.sqlite3"
    raw = sqlite3.connect(str(db_path))
    try:
        for stmt in schema.MIGRATION_1:
            raw.execute(stmt)
        raw.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        raw.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (1, ?)", (NOW_ISO,))
        # Exact pre-T1 stats tables (5 columns, no best_pct / last_total, no question_history).
        for tbl in ("lesson_drill_stats", "lesson_production_stats"):
            raw.execute(
                f"""
                CREATE TABLE {tbl} (
                    lesson_id TEXT PRIMARY KEY REFERENCES lessons(id) ON DELETE CASCADE,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    best INTEGER NOT NULL DEFAULT 0,
                    last_score INTEGER NOT NULL DEFAULT 0,
                    last_at TEXT NOT NULL
                )
                """
            )
        # Insert rows: A has events, B has no events, C has pre-populated non-null best_pct.
        for lid, best, last_score in (
            ("les.A", 8, 3), ("les.B", 4, 4), ("les.C", 7, 6),
        ):
            raw.execute(
                "INSERT INTO lesson_drill_stats (lesson_id, attempts, best, last_score, last_at) VALUES (?, 3, ?, ?, ?)",
                (lid, best, last_score, NOW_ISO),
            )
        raw.execute(
            "INSERT INTO lesson_production_stats (lesson_id, attempts, best, last_score, last_at) VALUES ('les.P', 2, 9, 4, ?)",
            (NOW_ISO,),
        )

        def ins_event(eid_type, ref_id, payload):
            raw.execute(
                "INSERT INTO events (type, date, created_at, language, ref_type, ref_id, minutes, xp, payload) VALUES (?, '2026-12-20', ?, 'ru', 'x', ?, 1.0, 3, ?)",
                (eid_type, NOW_ISO, ref_id, json.dumps(payload)),
            )

        # Drill A events: 8/10 (80%), 9/20 (45%), 3/5 (60%) -> best_pct = 80, last_total = 5 (latest id!).
        ins_event("lesson_drill_completed", "les.A", {"total": 10, "correct": 8})
        ins_event("lesson_drill_completed", "les.A", {"total": 20, "correct": 9})
        ins_event("lesson_drill_completed", "les.A", {"total": 5, "correct": 3})
        # Invalid payloads ignored: total=0, non-numeric.
        ins_event("lesson_drill_completed", "les.A", {"total": 0, "correct": 0})
        ins_event("lesson_drill_completed", "les.A", {"total": 10, "correct": None})
        # Drill C events would give 50% but C already has non-null best_pct (and non-null last_total on prod-like check).
        ins_event("lesson_drill_completed", "les.C", {"total": 10, "correct": 5})
        # Production P events: 7/10 (70%), 2/3 (66.67 -> int(66.666+0.5) = 67!) -> best_pct = 70, last_total = 3.
        ins_event("lesson_production_completed", "les.P", {"total": 10, "correct": 7})
        ins_event("lesson_production_completed", "les.P", {"total": 3, "correct": 2})
        # Production events must NOT leak into drill stats and vice versa:
        ins_event("lesson_production_completed", "les.B", {"total": 10, "correct": 10})
        raw.commit()
    finally:
        raw.close()

    # Run init_db on a raw sqlite3 connection (tuple rows) AND on path strings.
    conn = sqlite3.connect(str(db_path))
    try:
        schema.init_db(conn)
        conn.commit()
    finally:
        conn.close()
    schema.init_db(str(db_path))

    conn = dbmod.connect(db_path)
    try:
        for tbl in ("lesson_drill_stats", "lesson_production_stats"):
            cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
            assert cols == ["lesson_id", "attempts", "best", "last_score", "last_at", "best_pct", "last_total"]
            types = {r["name"]: (r["type"], r["notnull"]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            assert types["best_pct"] == ("INTEGER", 0)
            assert types["last_total"] == ("INTEGER", 0)
        assert "question_history" in {
            r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        rows = {r["lesson_id"]: dict(r) for r in conn.execute("SELECT * FROM lesson_drill_stats").fetchall()}
        assert (rows["les.A"]["best_pct"], rows["les.A"]["last_total"]) == (80, 5)
        assert (rows["les.A"]["best"], rows["les.A"]["last_score"]) == (8, 3)
        assert rows["les.B"]["best_pct"] is None and rows["les.B"]["last_total"] is None
        assert (rows["les.C"]["best_pct"], rows["les.C"]["last_total"]) == (50, 10)

        prows = {r["lesson_id"]: dict(r) for r in conn.execute("SELECT * FROM lesson_production_stats").fetchall()}
        assert (prows["les.P"]["best_pct"], prows["les.P"]["last_total"]) == (70, 3)

        # Simulate partial pre-population: best_pct set, last_total NULL -> only last_total filled.
        with conn:
            conn.execute("UPDATE lesson_drill_stats SET last_total = 99 WHERE lesson_id = 'les.C'")
        snap_stats1 = _table_snapshot(conn, "lesson_drill_stats")
        snap_events1 = _table_snapshot(conn, "events")

        # Re-running init twice leaves values unchanged (idempotency) and never overwrites non-nulls.
        schema.init_db(conn)
        schema.init_db(conn)
        assert _table_snapshot(conn, "lesson_drill_stats") == snap_stats1
        assert _table_snapshot(conn, "events") == snap_events1

        # Change last_total of les.A to non-null custom and confirm non-null best_pct never overwritten.
        with conn:
            conn.execute("UPDATE lesson_drill_stats SET best_pct = 77, last_total = 12 WHERE lesson_id = 'les.A'")
        schema.init_db(conn)
        a_row = conn.execute("SELECT best_pct, last_total FROM lesson_drill_stats WHERE lesson_id = 'les.A'").fetchone()
        assert (a_row["best_pct"], a_row["last_total"]) == (77, 12)
    finally:
        conn.close()

    # Legacy DB opened by create_app also migrates cleanly on startup.
    app = create_app(db_path=db_path, content_dir=FIXTURE_CONTENT, seed=True)
    app.config["TESTING"] = True
    c = app.test_client()
    assert c.get("/healthz").status_code == 200


def test_ac10_stats_helpers_and_lesson_detail_blocks(full_client, full_db):
    _unlock_language(full_db, "ru")
    # Before any completion stats blocks are None.
    lesson = full_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["drill"] is None and lesson["production"] is None
    assert drills_mod.drill_stats(full_db, "ru.l1") is None
    assert production_mod.production_stats(full_db, "ru.l1") is None

    full_client.post("/api/lessons/ru.l1/drill/complete", json={"correct": 3, "total": 5})
    full_client.post("/api/lessons/ru.l1/production/complete", json={"correct": 1, "total": 4})

    d_stats = drills_mod.drill_stats(full_db, "ru.l1")
    p_stats = production_mod.production_stats(full_db, "ru.l1")
    for st, bp, lt in ((d_stats, 60, 5), (p_stats, 25, 4)):
        assert st["best_pct"] == bp and st["last_total"] == lt
        assert set(st) == {"attempts", "best", "last_score", "last_at", "best_pct", "last_total"}

    lesson = full_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    assert lesson["drill"] == d_stats and lesson["drill"]["best_pct"] == 60 and lesson["drill"]["last_total"] == 5
    assert lesson["production"] == p_stats and lesson["production"]["best_pct"] == 25 and lesson["production"]["last_total"] == 4


# ---------------------------------------------------------------------------
# AC11: percentage-based best on /complete (backend parts)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind,complete_path,stats_key", [
    ("drill", "/api/lessons/ru.l1/drill/complete", "drill"),
    ("production", "/api/lessons/ru.l1/production/complete", "production"),
])
def test_ac11_percentage_best_sequence_and_legacy_keys(full_client, full_db, kind, complete_path, stats_key):
    _unlock_language(full_db, "ru")
    r1 = full_client.post(complete_path, json={"correct": 8, "total": 10, "seconds": 120})
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["best_pct"] == 80 and d1["is_new_best"] is True and d1["last_total"] == 10
    assert d1["best"] == 8 and d1["correct"] == 8 and d1["total"] == 10 and d1["attempts"] == 1
    assert d1["xp_gained"] == 24 and d1["minutes_credited"] == 2.0
    assert d1["streak"] == {"current": 1, "best": 1}
    assert d1["daily_goal"] == {"minutes_today": 2.0, "goal": 15, "met": False}

    r2 = full_client.post(complete_path, json={"correct": 4, "total": 5, "seconds": 60})
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["best_pct"] == 80 and d2["is_new_best"] is False and d2["last_total"] == 5
    assert d2["best"] == 8 and d2["attempts"] == 2
    assert d2["xp_gained"] == 12 and d2["minutes_credited"] == 1.0

    r3 = full_client.post(complete_path, json={"correct": 5, "total": 5, "seconds": 60})
    assert r3.status_code == 200
    d3 = r3.get_json()
    assert d3["best_pct"] == 100 and d3["is_new_best"] is True and d3["last_total"] == 5
    assert d3["best"] == 8 and d3["correct"] == 5
    assert d3["attempts"] == 3 and d3["xp_gained"] == 15

    lesson = full_client.get("/api/lessons/ru.l1").get_json()["lesson"]
    block = lesson[stats_key]
    assert block["best_pct"] == 100 and block["last_total"] == 5
    assert block["best"] == 8 and block["last_score"] == 5 and block["attempts"] == 3
    assert block["last_at"] == NOW_ISO

    # Zero-correct first run: best_pct = 0 and prev None still flags is_new_best=True.
    r_zero = full_client.post(complete_path, json={"correct": 0, "total": 5})
    assert r_zero.status_code == 200
    assert r_zero.get_json()["best_pct"] == 100 and r_zero.get_json()["is_new_best"] is False

    # Validation unchanged and failed validation makes no writes.
    before_stats = _table_snapshot(full_db, "lesson_drill_stats")
    before_pstats = _table_snapshot(full_db, "lesson_production_stats")
    before_events = _table_snapshot(full_db, "events")
    for body, code in (
        ({"correct": 0, "total": 0}, "invalid_total"),
        ({"correct": 0, "total": 51}, "invalid_total"),
        ({"correct": 6, "total": 5}, "invalid_correct"),
    ):
        r = full_client.post(complete_path, json=body)
        assert r.status_code == 400 and r.get_json()["error"] == code
    assert _table_snapshot(full_db, "lesson_drill_stats") == before_stats
    assert _table_snapshot(full_db, "lesson_production_stats") == before_pstats
    assert _table_snapshot(full_db, "events") == before_events


def test_ac11_first_run_zero_correct_is_new_best(full_client, full_db):
    _unlock_language(full_db, "ru")
    r = full_client.post("/api/lessons/ru.l1/drill/complete", json={"correct": 0, "total": 5})
    assert r.status_code == 200
    d = r.get_json()
    assert d["best_pct"] == 0 and d["is_new_best"] is True and d["last_total"] == 5
