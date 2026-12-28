"""v2h backend tests: Core API, Mix & Match quiz/check/complete, SRS save."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone

import pytest

from app import create_app
from backend import clock
from backend import db as dbmod
from core_testlib import core_content_copy
from helpers import answer_all_and_complete, event_count, read_json, write_json

EXPECTED_GROUPS = [
    "pronouns",
    "question-words",
    "connectors",
    "politeness",
    "core-verbs",
    "grammar-words",
    "time-numbers",
    "everyday-nouns",
    "describing-words",
]
NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def core_app(tmp_path, set_now):
    set_now(NOW)
    dest = core_content_copy(tmp_path)
    application = create_app(
        db_path=tmp_path / "core_api.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    return application


@pytest.fixture
def core_client(core_app):
    return core_app.test_client()


@pytest.fixture
def core_db(core_app):
    conn = dbmod.connect(core_app.config["DB_PATH"])
    yield conn
    conn.close()


def _edit(dest, rel, mutate_fn):
    path = dest / rel
    data = read_json(path)
    mutate_fn(data)
    write_json(path, data)


# --- GET /api/core ---------------------------------------------------------


def test_core_get_grouping_order_saved_and_patterns(core_client, core_db):
    resp = core_client.get("/api/core?lang=it")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["lang"] == "it"
    assert data["total"] == 100
    assert data["counts"] == {"words": 100, "patterns": 8, "builders": 20}
    assert [g["id"] for g in data["groups"]] == EXPECTED_GROUPS
    assert sum(g["count"] for g in data["groups"]) == 100
    assert data["groups"][0] == {"id": "pronouns", "label": "Pronouns", "count": 12}
    assert all(g["label"] for g in data["groups"])

    words = data["words"]
    assert [w["rank"] for w in words] == list(range(1, 101))
    first = words[0]
    assert first == {
        "id": "it.core.1",
        "rank": 1,
        "word": "itword1",
        "translation": "meaning it 1",
        "literal": "itword1 (meaning it 1)",
        "romanization": None,
        "audio_text": "itword1",
        "group": "pronouns",
        "tags": ["core"],
        "saved_to_srs": False,
        "pos": "verb",
        "form_groups": [
            {
                "label": "Present",
                "forms": [
                    {
                        "label": "form 1",
                        "form": "itword1-form-1-1",
                        "romanization": None,
                        "note": "usage note 1",
                    },
                    {
                        "label": "form 2",
                        "form": "itword1-form-1-2",
                        "romanization": None,
                    },
                    {
                        "label": "form 3",
                        "form": "itword1-form-1-3",
                        "romanization": None,
                    },
                ],
            },
            {
                "label": "Past",
                "forms": [
                    {
                        "label": "form 1",
                        "form": "itword1-form-2-1",
                        "romanization": None,
                    },
                    {
                        "label": "form 2",
                        "form": "itword1-form-2-2",
                        "romanization": None,
                    },
                    {
                        "label": "form 3",
                        "form": "itword1-form-2-3",
                        "romanization": None,
                    },
                ],
            },
        ],
        "examples": [
            {
                "target": "itword1 example 1.",
                "translation": "Example sentence 1.1.",
                "literal": "itword1 (word) example 1",
                "romanization": None,
            },
            {
                "target": "itword1 example 2.",
                "translation": "Example sentence 1.2.",
                "literal": "itword1 (word) example 2",
                "romanization": None,
            },
        ],
    }
    assert all(w["saved_to_srs"] is False for w in words)

    assert words[1]["pos"] == "verb"
    assert "note" not in words[1]["form_groups"][0]["forms"][0]
    assert words[10]["pos"] == "noun"
    assert [g["label"] for g in words[10]["form_groups"]] == ["Variants"]
    assert len(words[10]["form_groups"][0]["forms"]) == 3
    assert words[10]["examples"][1]["target"] == "itword11 example 2."
    for word in words:
        assert {"pos", "form_groups", "examples"} <= set(word.keys())

    ru = core_client.get("/api/core?lang=ru").get_json()
    assert ru["words"][0]["romanization"] == "rurom1"
    assert (
        ru["words"][0]["form_groups"][0]["forms"][0]["romanization"]
        == "rurom form 1-1-1"
    )
    assert ru["words"][0]["examples"][0]["romanization"] == "rurom example 1.1"

    patterns = data["patterns"]
    assert [p["title"] for p in patterns] == [f"Pattern {i}" for i in range(1, 9)]
    assert set(patterns[0].keys()) == {"id", "title", "formula", "grammar_note", "examples"}
    assert patterns[0]["formula"] == "[subject] + [verb] + [object]"
    assert patterns[0]["grammar_note"] == "Plain-English grammar note for pattern 1."
    assert len(patterns[0]["examples"]) == 3
    assert len(patterns[4]["examples"]) == 2
    example = patterns[0]["examples"][0]
    assert set(example.keys()) == {
        "id",
        "target",
        "translation",
        "literal",
        "romanization",
        "tokens",
        "gap_word",
        "focus_word_id",
    }
    assert example["target"] == "ittok1a ittok1b ittok1c."
    assert example["tokens"] == ["ittok1a", "ittok1b", "ittok1c"]
    assert example["gap_word"] == "ittok1b"
    assert example["focus_word_id"] == "it.core.1"

    # Every pattern example exposes correct-order tokens from its builder row.
    seen_examples = []
    for pattern_idx, pattern in enumerate(patterns, start=1):
        expected_ids = [
            f"it.sb.{n}" for n in range(1, 21) if ((n - 1) % 8) + 1 == pattern_idx
        ]
        assert [ex["id"] for ex in pattern["examples"]] == expected_ids
        for ex in pattern["examples"]:
            assert set(ex.keys()) == {
                "id",
                "target",
                "translation",
                "literal",
                "romanization",
                "tokens",
                "gap_word",
                "focus_word_id",
            }
            row = core_db.execute(
                "SELECT tokens FROM sentence_builders WHERE id = ?", (ex["id"],)
            ).fetchone()
            assert ex["tokens"] == json.loads(row["tokens"])
            n = int(ex["id"].rsplit(".", 1)[1])
            assert ex["tokens"] == [f"ittok{n}a", f"ittok{n}b", f"ittok{n}c"]
            seen_examples.append(ex["id"])
    assert len(seen_examples) == 20
    assert len(set(seen_examples)) == 20

    # Saving toggles saved_to_srs in the core payload for that language only.
    assert core_client.post("/api/core/words/it.core.1/save").status_code == 200
    after = core_client.get("/api/core?lang=it").get_json()
    saved_ids = [w["id"] for w in after["words"] if w["saved_to_srs"]]
    assert saved_ids == ["it.core.1"]
    fi_after = core_client.get("/api/core?lang=fi").get_json()
    assert all(w["saved_to_srs"] is False for w in fi_after["words"])


def test_core_get_defaults_when_forms_absent(tmp_path, set_now):
    set_now(NOW)
    dest = core_content_copy(tmp_path, langs=("it",))

    def strip_first_word(data):
        word = data["core_words"][0]
        word.pop("pos", None)
        word.pop("form_groups", None)
        word.pop("examples", None)

    _edit(dest, "it/core.json", strip_first_word)
    application = create_app(
        db_path=tmp_path / "core_no_forms.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    client = application.test_client()
    resp = client.get("/api/core?lang=it")
    assert resp.status_code == 200
    words = resp.get_json()["words"]
    assert words[0]["pos"] is None
    assert words[0]["form_groups"] == []
    assert words[0]["examples"] == []
    assert words[1]["pos"] == "verb"
    assert len(words[1]["form_groups"]) == 2
    assert len(words[1]["examples"]) == 2


def test_core_get_empty_content_and_language_validation(client, core_client):
    empty = client.get("/api/core?lang=it").get_json()
    assert empty == {
        "lang": "it",
        "total": 0,
        "groups": [],
        "words": [],
        "patterns": [],
        "counts": {"words": 0, "patterns": 0, "builders": 0},
    }

    for url in ("/api/core", "/api/core?lang="):
        resp = core_client.get(url)
        assert resp.status_code == 400
        assert resp.get_json()["error"] == "invalid_lang"
    resp = core_client.get("/api/core?lang=xx")
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "unknown_language"

    # Inactive languages remain accessible (like the phrasebook).
    assert core_client.put("/api/settings", json={"active_languages": ["fi"]}).status_code == 200
    assert core_client.get("/api/core?lang=it").status_code == 200


# --- GET /api/core/quiz ----------------------------------------------------


def test_core_quiz_mixed_seed_shapes_and_no_answer_leaks(core_client, core_db):
    resp = core_client.get("/api/core/quiz?lang=it&seed=42")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["lang"] == "it"
    assert data["mode"] == "mixed"
    assert data["count"] == 10
    assert data["seed"] == 42
    questions = data["questions"]
    assert len(questions) == 10
    counts = Counter(q["type"] for q in questions)
    assert set(counts) == {"meaning_mc", "word_mc", "gap_fill", "sentence_build"}
    assert all(counts[t] >= 1 for t in ("meaning_mc", "word_mc", "gap_fill", "sentence_build"))
    assert sum(counts.values()) == 10
    assert core_client.get("/api/core/quiz?lang=it&seed=42").get_json() == data
    assert core_client.get("/api/core/quiz?lang=it&seed=43").get_json()["seed"] == 43

    raw = resp.get_data(as_text=True)
    for banned in (
        '"answer"',
        '"correct"',
        '"expected"',
        '"literal"',
        '"target"',
        '"form_groups"',
        '"examples"',
        '"pos":',
    ):
        assert banned not in raw

    word_refs = []
    builder_refs = []
    for q in questions:
        assert q["qid"] == f"{q['type']}:{q['ref_id']}"
        assert set(q.keys()) in (
            {"qid", "ref_id", "type", "prompt", "options"},
            {"qid", "ref_id", "type", "prompt", "tiles"},
        )
        if q["type"] == "meaning_mc":
            word_refs.append(q["ref_id"])
            row = core_db.execute(
                "SELECT * FROM core_words WHERE id = ?", (q["ref_id"],)
            ).fetchone()
            assert set(q["prompt"].keys()) == {"word", "romanization", "audio_text"}
            assert q["prompt"]["word"] == row["word"]
            assert q["prompt"]["audio_text"] == row["audio_text"]
            assert q["prompt"]["romanization"] == row["romanization"]
            options = q["options"]
            assert set(options.keys()) == {"a", "b", "c", "d"}
            assert len(set(options.values())) == 4
            assert row["translation"] in options.values()
        elif q["type"] == "word_mc":
            word_refs.append(q["ref_id"])
            row = core_db.execute(
                "SELECT * FROM core_words WHERE id = ?", (q["ref_id"],)
            ).fetchone()
            assert set(q["prompt"].keys()) == {"translation", "group"}
            assert q["prompt"]["translation"] == row["translation"]
            assert q["prompt"]["group"] == row["group_name"]
            options = q["options"]
            assert set(options.keys()) == {"a", "b", "c", "d"}
            assert len(set(options.values())) == 4
            assert row["word"] in options.values()
        elif q["type"] == "gap_fill":
            builder_refs.append(q["ref_id"])
            row = core_db.execute(
                "SELECT * FROM sentence_builders WHERE id = ?", (q["ref_id"],)
            ).fetchone()
            assert set(q["prompt"].keys()) == {"sentence", "translation"}
            assert "___" in q["prompt"]["sentence"]
            assert row["gap_word"] not in q["prompt"]["sentence"]
            assert q["prompt"]["translation"] == row["translation"]
            options = q["options"]
            assert set(options.keys()) == {"a", "b", "c", "d"}
            assert len(set(options.values())) == 4
            assert row["gap_word"] in options.values()
        else:
            builder_refs.append(q["ref_id"])
            row = core_db.execute(
                "SELECT * FROM sentence_builders WHERE id = ?", (q["ref_id"],)
            ).fetchone()
            tokens = json.loads(row["tokens"])
            assert set(q["prompt"].keys()) == {"translation", "word_count"}
            assert "literal" not in q["prompt"]
            assert q["prompt"]["translation"] == row["translation"]
            assert q["prompt"]["word_count"] == len(tokens)
            tiles = q["tiles"]
            assert len(tokens) + 1 <= len(tiles) <= len(tokens) + 2
            assert [t["id"] for t in tiles] == [f"t{i}" for i in range(1, len(tiles) + 1)]
            texts = [t["text"] for t in tiles]
            assert all(text in texts for text in tokens)
            extras = [text for text in texts if text not in tokens]
            assert 1 <= len(extras) <= 2
            assert len(set(extras)) == len(extras)
    assert len(word_refs) == len(set(word_refs)) == counts["meaning_mc"] + counts["word_mc"]
    assert len(builder_refs) == len(set(builder_refs)) == counts["gap_fill"] + counts["sentence_build"]
    assert len(word_refs) + len(builder_refs) == 10


def test_core_quiz_modes_counts_and_validation(core_client, client):
    meaning = core_client.get("/api/core/quiz?lang=it&count=10&mode=meaning&seed=7").get_json()
    assert meaning["mode"] == "meaning"
    assert Counter(q["type"] for q in meaning["questions"]) == {
        "meaning_mc": 5,
        "word_mc": 5,
    }
    meaning_refs = [q["ref_id"] for q in meaning["questions"]]
    assert len(set(meaning_refs)) == 10

    build = core_client.get("/api/core/quiz?lang=it&count=10&mode=build&seed=7").get_json()
    assert build["mode"] == "build"
    assert Counter(q["type"] for q in build["questions"]) == {
        "gap_fill": 5,
        "sentence_build": 5,
    }
    build_refs = [q["ref_id"] for q in build["questions"]]
    assert len(set(build_refs)) == 10

    one = core_client.get("/api/core/quiz?lang=it&count=1&mode=mixed&seed=1").get_json()
    assert one["count"] == 1
    assert len(one["questions"]) == 1
    assert one["questions"][0]["type"] in ("meaning_mc", "word_mc", "gap_fill", "sentence_build")

    twenty = core_client.get("/api/core/quiz?lang=it&count=20&mode=mixed&seed=3").get_json()
    assert twenty["count"] == 20
    twenty_counts = Counter(q["type"] for q in twenty["questions"])
    assert set(twenty_counts) == {"meaning_mc", "word_mc", "gap_fill", "sentence_build"}
    assert all(twenty_counts[t] >= 1 for t in ("meaning_mc", "word_mc", "gap_fill", "sentence_build"))
    assert sum(twenty_counts.values()) == 20
    word_refs = [
        q["ref_id"]
        for q in twenty["questions"]
        if q["type"] in ("meaning_mc", "word_mc")
    ]
    builder_refs = [
        q["ref_id"]
        for q in twenty["questions"]
        if q["type"] in ("gap_fill", "sentence_build")
    ]
    assert len(word_refs) == len(set(word_refs)) == twenty_counts["meaning_mc"] + twenty_counts["word_mc"]
    assert len(builder_refs) == len(set(builder_refs)) == twenty_counts["gap_fill"] + twenty_counts["sentence_build"]
    assert len(word_refs) + len(builder_refs) == 20

    for url, code in (
        ("/api/core/quiz", "invalid_lang"),
        ("/api/core/quiz?lang=", "invalid_lang"),
        ("/api/core/quiz?lang=xx", "unknown_language"),
        ("/api/core/quiz?lang=it&count=0", "invalid_count"),
        ("/api/core/quiz?lang=it&count=21", "invalid_count"),
        ("/api/core/quiz?lang=it&count=abc", "invalid_count"),
        ("/api/core/quiz?lang=it&count=", "invalid_count"),
        ("/api/core/quiz?lang=it&mode=foo", "invalid_mode"),
        ("/api/core/quiz?lang=it&seed=abc", "invalid_seed"),
        ("/api/core/quiz?lang=it&seed=", "invalid_seed"),
    ):
        resp = core_client.get(url)
        assert resp.status_code == 400, (url, resp.status_code)
        assert resp.get_json()["error"] == code, url

    # Language with no core content -> pool too small.
    resp = client.get("/api/core/quiz?lang=it")
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "core_pool_too_small"


# --- POST /api/core/check --------------------------------------------------


def test_core_check_all_types_correct_wrong_and_errors(core_client):
    # meaning_mc
    resp = core_client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "meaning_mc",
            "ref_id": "it.core.1",
            "choice_text": "meaning it 1",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["correct"] is True
    assert data["expected"] == "meaning it 1"
    assert data["word"] == "itword1"
    assert data["translation"] == "meaning it 1"
    assert data["literal"] == "itword1 (meaning it 1)"
    assert data["romanization"] is None
    assert data["audio_text"] == "itword1"

    tolerated = core_client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "meaning_mc",
            "ref_id": "it.core.1",
            "choice_text": "  MEANING IT 1!! ",
        },
    ).get_json()
    assert tolerated["correct"] is True
    wrong = core_client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "meaning_mc",
            "ref_id": "it.core.1",
            "choice_text": "meaning it 2",
        },
    ).get_json()
    assert wrong["correct"] is False
    assert wrong["expected"] == "meaning it 1"
    assert wrong["translation"] == "meaning it 1"

    # word_mc
    resp = core_client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "word_mc",
            "ref_id": "it.core.2",
            "choice_text": " ITWORD2! ",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["correct"] is True
    assert data["expected"] == "itword2"
    assert data["word"] == "itword2"
    assert data["translation"] == "meaning it 2"
    wrong = core_client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "word_mc",
            "ref_id": "it.core.2",
            "choice_text": "itword3",
        },
    ).get_json()
    assert wrong["correct"] is False
    assert wrong["expected"] == "itword2"

    # gap_fill
    resp = core_client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "gap_fill",
            "ref_id": "it.sb.1",
            "choice_text": "ITTOK1B!",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["correct"] is True
    assert data["expected"] == "ittok1b"
    assert data["target"] == "ittok1a ittok1b ittok1c."
    assert data["translation"] == "Builder sentence it 1."
    assert data["literal"] == "ittok1a (a) ittok1b (b) ittok1c (c)"
    assert data["romanization"] is None
    wrong = core_client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "gap_fill",
            "ref_id": "it.sb.1",
            "choice_text": "ittok2b",
        },
    ).get_json()
    assert wrong["correct"] is False
    assert wrong["expected"] == "ittok1b"

    # sentence_build
    expected_tokens = ["ittok1a", "ittok1b", "ittok1c"]
    for tokens, correct in (
        (expected_tokens, True),
        (["ITTOK1A!", "ittok1b", "ITTOK1C?"], True),
        (["ittok1b", "ittok1a", "ittok1c"], False),
        (expected_tokens + ["ittok2a"], False),
        ([], False),
    ):
        resp = core_client.post(
            "/api/core/check",
            json={
                "lang": "it",
                "type": "sentence_build",
                "ref_id": "it.sb.1",
                "tokens": tokens,
            },
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["correct"] is correct, tokens
        assert data["expected"] == expected_tokens
        assert data["target"] == "ittok1a ittok1b ittok1c."
        assert data["translation"] == "Builder sentence it 1."
        assert data["literal"] == "ittok1a (a) ittok1b (b) ittok1c (c)"

    # ru response exposes romanization
    ru = core_client.post(
        "/api/core/check",
        json={
            "lang": "ru",
            "type": "meaning_mc",
            "ref_id": "ru.core.1",
            "choice_text": "meaning ru 1",
        },
    ).get_json()
    assert ru["correct"] is True
    assert ru["romanization"] == "rurom1"

    # body/type/ref validation
    resp = core_client.post(
        "/api/core/check", data="[]", content_type="application/json"
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_body"
    resp = core_client.post(
        "/api/core/check", data="not json", content_type="application/json"
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_body"

    bad_cases = [
        ({}, "invalid_lang"),
        ({"lang": "xx"}, "unknown_language"),
        ({"lang": "it"}, "invalid_type"),
        ({"lang": "it", "type": "other"}, "invalid_type"),
        ({"lang": "it", "type": "meaning_mc"}, "invalid_ref"),
        ({"lang": "it", "type": "meaning_mc", "ref_id": "it.core.1"}, "invalid_choice"),
        (
            {"lang": "it", "type": "word_mc", "ref_id": "it.core.1", "choice_text": 5},
            "invalid_choice",
        ),
        (
            {"lang": "it", "type": "gap_fill", "ref_id": "it.sb.1"},
            "invalid_choice",
        ),
        (
            {"lang": "it", "type": "sentence_build", "ref_id": "it.sb.1"},
            "invalid_tokens",
        ),
        (
            {"lang": "it", "type": "sentence_build", "ref_id": "it.sb.1", "tokens": "a b"},
            "invalid_tokens",
        ),
        (
            {"lang": "it", "type": "sentence_build", "ref_id": "it.sb.1", "tokens": ["a", 5]},
            "invalid_tokens",
        ),
    ]
    for body, code in bad_cases:
        resp = core_client.post("/api/core/check", json=body)
        assert resp.status_code == 400, (body, resp.status_code)
        assert resp.get_json()["error"] == code, body

    not_found = [
        {"lang": "it", "type": "meaning_mc", "ref_id": "it.core.999", "choice_text": "x"},
        {"lang": "it", "type": "word_mc", "ref_id": "it.sb.1", "choice_text": "x"},
        {"lang": "it", "type": "gap_fill", "ref_id": "it.core.1", "choice_text": "x"},
        {"lang": "fi", "type": "meaning_mc", "ref_id": "it.core.1", "choice_text": "x"},
        {"lang": "it", "type": "sentence_build", "ref_id": "it.sb.999", "tokens": []},
    ]
    for body in not_found:
        resp = core_client.post("/api/core/check", json=body)
        assert resp.status_code == 404, body
        assert resp.get_json()["error"] == "core_ref_not_found"


def test_core_check_accent_tolerance_and_gap_sentences(tmp_path, set_now):
    set_now(NOW)
    dest = core_content_copy(tmp_path, langs=("it", "zh"))

    def edit_it(data):
        data["sentence_builders"][0].update(
            {
                "tokens": ["Voglio", "un", "caffè"],
                "target": "Voglio un caffè.",
                "translation": "I want a coffee.",
                "literal": "Voglio (I want) un (a) caffè (coffee)",
                "gap_word": "caffè",
            }
        )
        data["sentence_builders"][1].update(
            {
                "tokens": ["Voglio", "andare", "a", "casa"],
                "target": "Voglio andare a casa.",
                "translation": "I want to go home.",
                "literal": "Voglio (I want) andare (to go) a (to) casa (home)",
                "gap_word": "a",
            }
        )

    def edit_zh(data):
        data["sentence_builders"][0].update(
            {
                "tokens": ["我", "要", "咖啡"],
                "target": "我要咖啡。",
                "translation": "I want coffee.",
                "literal": "我 (I) 要 (want) 咖啡 (coffee)",
                "gap_word": "咖啡",
            }
        )

    _edit(dest, "it/core.json", edit_it)
    _edit(dest, "zh/core.json", edit_zh)
    application = create_app(
        db_path=tmp_path / "core_accent.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    client = application.test_client()

    for tokens, correct in (
        (["Voglio", "un", "caffè"], True),
        (["voglio", "un", "caffe"], True),  # case + missing accent tolerated
        (["Voglio", "un", "caffè."], True),  # punctuation tolerated
        (["un", "Voglio", "caffè"], False),
    ):
        data = client.post(
            "/api/core/check",
            json={"lang": "it", "type": "sentence_build", "ref_id": "it.sb.1", "tokens": tokens},
        ).get_json()
        assert data["correct"] is correct, tokens

    # gap_fill compares the exact word (accent-sensitive, case/punct-insensitive).
    for choice, correct in (("caffè", True), ("CAFFÈ!", True), ("caffe", False)):
        data = client.post(
            "/api/core/check",
            json={"lang": "it", "type": "gap_fill", "ref_id": "it.sb.1", "choice_text": choice},
        ).get_json()
        assert data["correct"] is correct, choice

    zh_ok = client.post(
        "/api/core/check",
        json={
            "lang": "zh",
            "type": "sentence_build",
            "ref_id": "zh.sb.1",
            "tokens": ["我", "要", "咖啡"],
        },
    ).get_json()
    assert zh_ok["correct"] is True
    zh_gap = client.post(
        "/api/core/check",
        json={"lang": "zh", "type": "gap_fill", "ref_id": "zh.sb.1", "choice_text": "咖啡"},
    ).get_json()
    assert zh_gap["correct"] is True

    # Quiz gap sentence blanks the exact token cleanly.
    def find_gap(lang, builder_id):
        for seed in range(1, 60):
            quiz = client.get(
                f"/api/core/quiz?lang={lang}&mode=build&count=20&seed={seed}"
            ).get_json()
            for q in quiz["questions"]:
                if q["qid"] == f"gap_fill:{builder_id}":
                    return q
        raise AssertionError(f"gap_fill:{builder_id} not generated")

    gap_q = find_gap("it", "it.sb.1")
    assert gap_q["prompt"]["sentence"] == "Voglio un ___."
    assert gap_q["prompt"]["translation"] == "I want a coffee."
    short_gap_q = find_gap("it", "it.sb.2")
    assert short_gap_q["prompt"]["sentence"] == "Voglio andare ___ casa."
    assert short_gap_q["prompt"]["translation"] == "I want to go home."
    zh_gap_q = find_gap("zh", "zh.sb.1")
    assert zh_gap_q["prompt"]["sentence"] == "我要___。"


def test_core_gap_sentence_fallback_punctuation_and_quotes(tmp_path, set_now):
    set_now(NOW)
    dest = core_content_copy(tmp_path, langs=("it",))

    def edit_it(data):
        data["sentence_builders"][0].update(
            {
                "tokens": ["Voglio", "un", "caffè,"],
                "target": "Voglio un caffè.",
                "translation": "I want a coffee.",
                "literal": "Voglio (I want) un (a) caffè (coffee)",
                "gap_word": "caffè,",
            }
        )
        data["sentence_builders"][1].update(
            {
                "tokens": ["Voglio", "l'", "acqua"],
                "target": "Voglio l’acqua.",
                "translation": "I want water.",
                "literal": "Voglio (I want) l' (the) acqua (water)",
                "gap_word": "l'",
            }
        )

    _edit(dest, "it/core.json", edit_it)
    application = create_app(
        db_path=tmp_path / "core_gap_fallback.sqlite3", content_dir=dest, seed=True
    )
    application.config["TESTING"] = True
    client = application.test_client()

    def find_gap(builder_id):
        for seed in range(1, 60):
            quiz = client.get(
                f"/api/core/quiz?lang=it&mode=build&count=20&seed={seed}"
            ).get_json()
            for q in quiz["questions"]:
                if q["qid"] == f"gap_fill:{builder_id}":
                    return q
        raise AssertionError(f"gap_fill:{builder_id} not generated")

    trailing = find_gap("it.sb.1")
    assert "___" in trailing["prompt"]["sentence"]
    assert trailing["prompt"]["sentence"] == "Voglio un ___."
    assert trailing["prompt"]["translation"] == "I want a coffee."

    curly = find_gap("it.sb.2")
    assert "___" in curly["prompt"]["sentence"]
    assert curly["prompt"]["sentence"] == "Voglio ___acqua."
    assert curly["prompt"]["translation"] == "I want water."

    for builder_id, gap_word in (("it.sb.1", "caffè,"), ("it.sb.2", "l'")):
        resp = client.post(
            "/api/core/check",
            json={
                "lang": "it",
                "type": "gap_fill",
                "ref_id": builder_id,
                "choice_text": gap_word,
            },
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["correct"] is True
        assert data["expected"] == gap_word
        assert data["translation"]
        assert data["target"].endswith(".")

    sentence_build = client.post(
        "/api/core/check",
        json={
            "lang": "it",
            "type": "sentence_build",
            "ref_id": "it.sb.2",
            "tokens": ["Voglio", "l'", "acqua"],
        },
    ).get_json()
    assert sentence_build["correct"] is True


def test_core_gap_sentence_always_contains_blank():
    from backend import core as core_mod

    assert (
        core_mod._gap_sentence(
            "Voglio un caffè.", "caffè,", "it", ["Voglio", "un", "caffè,"]
        )
        == "Voglio un ___."
    )
    assert (
        core_mod._gap_sentence(
            "Voglio l’acqua.", "l'", "it", ["Voglio", "l'", "acqua"]
        )
        == "Voglio ___acqua."
    )
    assert core_mod._gap_sentence("Parola sconosciuta", "zzz", "it", None) == "___"
    assert core_mod._gap_sentence("", "x", "it", None) == "___"


# --- POST /api/core/quiz/complete ------------------------------------------


def test_core_quiz_complete_xp_minutes_event_streak_daily_goal(
    core_client, core_db, set_now
):
    set_now(NOW)
    assert core_client.put("/api/settings", json={"daily_minutes": 5}).status_code == 200
    resp = core_client.post(
        "/api/core/quiz/complete",
        json={"lang": "it", "total": 10, "correct": 7, "seconds": 120},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["xp_gained"] == 21
    assert data["minutes_credited"] == 2.0
    assert data["correct"] == 7
    assert data["total"] == 10
    assert data["streak"] == {"current": 1, "best": 1}
    assert data["daily_goal"] == {"minutes_today": 2.0, "goal": 5, "met": False}

    assert event_count(core_db, "core_quiz_completed") == 1
    event = core_db.execute(
        "SELECT * FROM events WHERE type = 'core_quiz_completed'"
    ).fetchone()
    assert event["date"] == "2026-12-18"
    assert event["created_at"] == clock.to_iso(NOW)
    assert event["language"] == "it"
    assert event["ref_type"] == "core_quiz"
    assert event["minutes"] == 2.0
    assert event["xp"] == 21
    payload = json.loads(event["payload"])
    assert payload == {
        "total": 10,
        "correct": 7,
        "seconds": 120,
        "minutes_credited": 2.0,
        "xp_gained": 21,
    }

    home = core_client.get("/api/home").get_json()
    assert home["minutes_today"] == 2.0
    assert home["streak"] == {"current": 1, "best": 1}
    progress = core_client.get("/api/progress").get_json()
    assert progress["daily_goal"][-1] == {
        "date": "2026-12-18",
        "minutes": 2.0,
        "goal": 5,
        "met": False,
    }
    lang_it = progress["languages"][0]
    assert lang_it["code"] == "it"
    assert lang_it["xp"] == 21
    assert lang_it["minutes"] == 2.0

    # A second call adds another event/minutes; streak stays 1 for the same day.
    resp2 = core_client.post(
        "/api/core/quiz/complete",
        json={"lang": "it", "total": 10, "correct": 10, "seconds": 400},
    )
    data2 = resp2.get_json()
    assert data2["xp_gained"] == 30
    assert data2["minutes_credited"] == 6.7
    assert data2["streak"] == {"current": 1, "best": 1}
    assert data2["daily_goal"] == {"minutes_today": 8.7, "goal": 5, "met": True}
    assert event_count(core_db, "core_quiz_completed") == 2

    export = core_client.get("/api/export").get_json()
    types = {e["type"] for e in export["progress"]["events"]}
    assert "core_quiz_completed" in types


def test_core_quiz_complete_minutes_formula_bounds(core_client):
    cases = [
        ({"lang": "it", "total": 10, "correct": 0}, 0, 2.0),
        ({"lang": "it", "total": 1, "correct": 1}, 3, 1.0),
        ({"lang": "it", "total": 50, "correct": 20}, 60, 10.0),
        ({"lang": "it", "total": 10, "correct": 5, "seconds": 5}, 15, 1.0),
        ({"lang": "it", "total": 10, "correct": 9, "seconds": 3600}, 27, 60.0),
        ({"lang": "it", "total": 10, "correct": 4, "seconds": 120.5}, 12, 2.0),
        ({"lang": "it", "total": 10, "correct": 4, "seconds": None}, 12, 2.0),
    ]
    for body, xp, minutes in cases:
        resp = core_client.post("/api/core/quiz/complete", json=body)
        assert resp.status_code == 200, (body, resp.get_json())
        data = resp.get_json()
        assert data["xp_gained"] == xp, body
        assert data["minutes_credited"] == minutes, body


def test_core_quiz_complete_validation_errors(core_client, core_db):
    resp = core_client.post(
        "/api/core/quiz/complete", data="[]", content_type="application/json"
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_body"
    resp = core_client.post(
        "/api/core/quiz/complete", data="not json", content_type="application/json"
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_body"

    bad = [
        ({}, "invalid_lang"),
        ({"lang": "xx", "total": 10, "correct": 1}, "unknown_language"),
        ({"lang": "it", "total": 0, "correct": 0}, "invalid_total"),
        ({"lang": "it", "total": 51, "correct": 0}, "invalid_total"),
        ({"lang": "it", "total": "10", "correct": 0}, "invalid_total"),
        ({"lang": "it", "total": True, "correct": 0}, "invalid_total"),
        ({"lang": "it", "total": 1.5, "correct": 0}, "invalid_total"),
        ({"lang": "it", "total": 10, "correct": -1}, "invalid_correct"),
        ({"lang": "it", "total": 10, "correct": 11}, "invalid_correct"),
        ({"lang": "it", "total": 10, "correct": "1"}, "invalid_correct"),
        ({"lang": "it", "total": 10, "correct": True}, "invalid_correct"),
        ({"lang": "it", "total": 10, "correct": 1, "seconds": 4}, "invalid_seconds"),
        ({"lang": "it", "total": 10, "correct": 1, "seconds": 3601}, "invalid_seconds"),
        ({"lang": "it", "total": 10, "correct": 1, "seconds": "120"}, "invalid_seconds"),
        ({"lang": "it", "total": 10, "correct": 1, "seconds": True}, "invalid_seconds"),
        ({"lang": "it", "total": 10, "correct": 1, "seconds": 10**400}, "invalid_seconds"),
    ]
    for body, code in bad:
        resp = core_client.post("/api/core/quiz/complete", json=body)
        assert resp.status_code == 400, (body, resp.status_code)
        assert resp.get_json()["error"] == code, body
    assert event_count(core_db, "core_quiz_completed") == 0


def test_core_quiz_streak_days_and_combines_with_session(
    core_client, core_db, set_now
):
    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    d1 = core_client.post(
        "/api/core/quiz/complete", json={"lang": "it", "total": 10, "correct": 5}
    ).get_json()
    assert d1["streak"] == {"current": 1, "best": 1}
    assert d1["minutes_credited"] == 2.0

    # Next day: complete the daily session (day counts) then another core quiz.
    set_now(datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc))
    assert core_client.put(
        "/api/settings", json={"active_languages": ["it"], "daily_minutes": 5}
    ).status_code == 200
    session = core_client.post("/api/sessions/daily").get_json()
    done = answer_all_and_complete(core_client, core_db, session)
    assert done["streak"] == {"current": 2, "best": 2}

    before = core_client.get("/api/home").get_json()
    assert before["minutes_today"] == done["minutes"]
    quiz2 = core_client.post(
        "/api/core/quiz/complete", json={"lang": "it", "total": 10, "correct": 10}
    ).get_json()
    assert quiz2["streak"] == {"current": 2, "best": 2}
    after = core_client.get("/api/home").get_json()
    assert after["minutes_today"] == round(before["minutes_today"] + quiz2["minutes_credited"], 2)
    assert after["streak"] == {"current": 2, "best": 2}

    # Following day with no activity: current streak stays alive through yesterday.
    set_now(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc))
    home = core_client.get("/api/home").get_json()
    assert home["streak"] == {"current": 2, "best": 2}
    assert home["minutes_today"] == 0.0

    # Skip two days -> current resets, best preserved; a core quiz revives it.
    set_now(datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc))
    home = core_client.get("/api/home").get_json()
    assert home["streak"] == {"current": 0, "best": 2}
    d5 = core_client.post(
        "/api/core/quiz/complete",
        json={"lang": "fi", "total": 10, "correct": 0, "seconds": 60},
    ).get_json()
    assert d5["xp_gained"] == 0
    assert d5["minutes_credited"] == 1.0
    assert d5["streak"] == {"current": 1, "best": 2}


def test_core_quiz_uses_helsinki_date(core_client, core_db, set_now):
    # 23:30 UTC on 18/12 is 01:30 on 19/12 in Helsinki.
    set_now(datetime(2026, 12, 18, 23, 30, tzinfo=timezone.utc))
    data = core_client.post(
        "/api/core/quiz/complete", json={"lang": "it", "total": 10, "correct": 5}
    ).get_json()
    assert data["streak"] == {"current": 1, "best": 1}
    event = core_db.execute(
        "SELECT date FROM events WHERE type = 'core_quiz_completed'"
    ).fetchone()
    assert event["date"] == "2026-12-19"


# --- SRS save toggle + due/session/grade -----------------------------------


def test_core_save_toggle_srs_due_session_and_grade(core_client, core_db, set_now):
    set_now(NOW)
    core = core_client.get("/api/core?lang=it").get_json()
    assert all(w["saved_to_srs"] is False for w in core["words"])

    resp = core_client.post("/api/core/words/it.core.999/save")
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "core_word_not_found"

    resp = core_client.post("/api/core/words/it.core.1/save")
    assert resp.status_code == 200
    saved = resp.get_json()
    assert saved == {
        "word_id": "it.core.1",
        "saved_to_srs": True,
        "card_id": "srs:core:it.core.1",
    }
    card_id = saved["card_id"]
    card_row = core_db.execute("SELECT * FROM srs_cards WHERE id = ?", (card_id,)).fetchone()
    assert card_row["language"] == "it"
    assert card_row["ref_type"] == "core_word"
    assert card_row["ref_id"] == "it.core.1"
    assert card_row["source"] == "core"
    assert card_row["front"] == "itword1"
    assert card_row["back"] == "meaning it 1"
    assert card_row["romanization"] is None
    assert card_row["audio_text"] == "itword1"
    assert card_row["state"] == "new"
    assert card_row["due_at"] == clock.to_iso(NOW)

    core = core_client.get("/api/core?lang=it").get_json()
    assert [w["id"] for w in core["words"] if w["saved_to_srs"]] == ["it.core.1"]

    due = core_client.get("/api/srs/due?limit=200").get_json()
    assert due["total_due"] == 1
    card = due["cards"][0]
    assert card["id"] == card_id
    assert card["ref_type"] == "core_word"
    assert card["ref_id"] == "it.core.1"
    assert card["front"] == "itword1"
    assert card["back"] == "meaning it 1"
    assert card["literal"] == "itword1 (meaning it 1)"
    assert card["romanization"] is None
    assert card["audio_text"] == "itword1"
    assert card["language"] == "it"

    graded = core_client.post(f"/api/srs/{card_id}/grade", json={"grade": "good"})
    assert graded.status_code == 200
    gcard = graded.get_json()["card"]
    assert gcard["front"] == "itword1"
    assert gcard["back"] == "meaning it 1"
    assert gcard["literal"] == "itword1 (meaning it 1)"
    assert gcard["reps"] == 1
    assert gcard["state"] == "review"
    assert gcard["interval_days"] == 1.0
    assert event_count(core_db, "srs_graded") == 1
    assert core_client.get("/api/srs/due").get_json()["total_due"] == 0

    # A new due core card (ru) is included in the ru daily session SRS items
    # (language-separated: the active Italian session no longer includes it).
    resp = core_client.post("/api/core/words/ru.core.1/save")
    assert resp.status_code == 200
    ru_card_id = resp.get_json()["card_id"]
    assert ru_card_id == "srs:core:ru.core.1"
    ru_card_row = core_db.execute("SELECT * FROM srs_cards WHERE id = ?", (ru_card_id,)).fetchone()
    assert ru_card_row["romanization"] == "rurom1"
    ru_core = core_client.get("/api/core?lang=ru").get_json()
    assert ru_core["words"][0]["saved_to_srs"] is True

    ru_due = core_client.get("/api/srs/due?limit=200&lang=ru").get_json()
    assert ru_due["total_due"] == 1
    ru_due_card = ru_due["cards"][0]
    assert ru_due_card["literal"] == "ruword1 (meaning ru 1)"
    assert ru_due_card["romanization"] == "rurom1"

    assert core_client.put(
        "/api/settings", json={"active_languages": ["it"], "daily_minutes": 10}
    ).status_code == 200
    it_session = core_client.post("/api/sessions/daily").get_json()
    assert all(item["language"] == "it" for item in it_session["items"])
    session = core_client.post("/api/sessions/daily", json={"lang": "ru"}).get_json()
    first = session["items"][0]
    assert first["kind"] == "srs"
    payload = first["payload"]
    assert payload["card_id"] == ru_card_id
    assert payload["front"] == "ruword1"
    assert payload["back"] == "meaning ru 1"
    assert payload["literal"] == "ruword1 (meaning ru 1)"
    assert payload["romanization"] == "rurom1"
    assert payload["audio_text"] == "ruword1"
    assert payload["ref_type"] == "core_word"
    assert payload["ref_id"] == "ru.core.1"
    assert payload["language"] == "ru"

    answer = core_client.post(
        f"/api/sessions/{session['id']}/item/1/answer", json={"grade": "good"}
    )
    assert answer.status_code == 200
    result = answer.get_json()["result"]
    assert result["grade"] == "good"
    assert result["interval_days"] == 1.0
    assert answer.get_json()["session"]["xp"] == 2
    ru_state = core_db.execute(
        "SELECT state, reps FROM srs_cards WHERE id = ?", (ru_card_id,)
    ).fetchone()
    assert ru_state["state"] == "review" and ru_state["reps"] == 1

    # Toggle removes the SRS card (even after grading); saving again recreates it.
    resp = core_client.post("/api/core/words/ru.core.1/save")
    assert resp.status_code == 200
    assert resp.get_json() == {"word_id": "ru.core.1", "saved_to_srs": False, "card_id": None}
    assert core_db.execute(
        "SELECT 1 FROM srs_cards WHERE ref_type = 'core_word' AND ref_id = 'ru.core.1'"
    ).fetchone() is None
    assert core_client.get("/api/srs/due?lang=ru").get_json()["total_due"] == 0
    assert core_client.get("/api/core?lang=ru").get_json()["words"][0]["saved_to_srs"] is False

    resp = core_client.post("/api/core/words/ru.core.1/save")
    assert resp.get_json()["saved_to_srs"] is True
    assert core_db.execute(
        "SELECT COUNT(*) AS n FROM srs_cards WHERE ref_type = 'core_word' AND ref_id = 'ru.core.1'"
    ).fetchone()["n"] == 1
    resp = core_client.post("/api/core/words/ru.core.1/save")
    assert resp.get_json()["saved_to_srs"] is False


def test_core_export_keeps_shape_and_includes_core_cards_and_events(core_client):
    assert core_client.post("/api/core/words/zh.core.1/save").status_code == 200
    assert core_client.post(
        "/api/core/quiz/complete", json={"lang": "zh", "total": 10, "correct": 5, "seconds": 60}
    ).status_code == 200
    data = core_client.get("/api/export").get_json()
    assert set(data.keys()) == {
        "app",
        "export_version",
        "exported_at",
        "content_meta",
        "settings",
        "srs",
        "progress",
        "phrasebook",
        "chat",
        "tutor_memory",
    }
    assert len(data["srs"]["cards"]) == 1
    card = data["srs"]["cards"][0]
    assert card["ref_type"] == "core_word"
    assert card["ref_id"] == "zh.core.1"
    assert card["front"] == "zhword1"
    assert card["romanization"] == "zhrom1"
    core_event = next(
        e for e in data["progress"]["events"] if e["type"] == "core_quiz_completed"
    )
    assert core_event["language"] == "zh"
    assert core_event["xp"] == 15
    assert core_event["minutes"] == 1.0
