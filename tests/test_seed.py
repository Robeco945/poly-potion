import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend import content, db as dbmod, schema
from helpers import copy_content, read_json, table_count, write_json

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"


def test_load_content_counts_and_idempotency(tmp_path):
    db_path = tmp_path / "seed.sqlite3"
    report = content.load_content(FIXTURE, db_path)
    assert report["seed_version"] == "test-1"
    assert set(report["languages"].keys()) == {"it", "fi", "ru", "uk", "zh"}
    it = report["languages"]["it"]
    assert it["units"] == 3
    assert it["lessons"] == 4
    assert it["items"] == 6
    assert it["dialogues"] == 2
    assert it["dialogue_lines"] == 4
    assert it["grammar_points"] == 2
    assert it["phrase_packs"] == 2
    assert it["script_modules"] == 0
    assert it["exercises"] == 14
    assert report["languages"]["fi"]["exercises"] == 12
    ru = report["languages"]["ru"]
    assert ru["script_modules"] == 1
    assert ru["grammar_points"] == 1
    assert ru["exercises"] == 5
    assert ru["items"] == 2

    conn = dbmod.connect(db_path)
    try:
        tables = ["languages", "units", "lessons", "items", "dialogues", "dialogue_lines",
                  "grammar_points", "phrase_packs", "script_modules", "exercises"]
        first = {t: table_count(conn, t) for t in tables}
        assert first["languages"] == 5
        assert first["items"] == 16
        report2 = content.load_content(FIXTURE, db_path)
        second = {t: table_count(conn, t) for t in tables}
        assert second == first
        assert report2["languages"] == report["languages"]
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM content_meta").fetchall()}
        assert meta["seed_version"] == "test-1"
        assert meta["schema_version"] == "1"
        assert meta["content_hash"] == report["content_hash"]
        # language metadata flags
        langs = {r["code"]: r for r in conn.execute("SELECT * FROM languages").fetchall()}
        assert langs["it"]["has_writing"] == 1
        assert langs["it"]["romanization_required"] == 0
        assert langs["ru"]["has_writing"] == 0
        assert langs["ru"]["romanization_required"] == 1
        # item situation inherited from phrase pack
        item = conn.execute("SELECT * FROM items WHERE id = 'it.item.caffe'").fetchone()
        assert item["situation"] == "cafe"
        assert json.loads(item["tags"]) == ["food", "drink"]
        # dialogue lines stable ids
        line_ids = [r["id"] for r in conn.execute("SELECT id FROM dialogue_lines WHERE dialogue_id = 'it.dlg.l1' ORDER BY seq")]
        assert line_ids == ["it.dlg.l1:1", "it.dlg.l1:2"]
    finally:
        conn.close()


def test_upsert_updates_content_but_preserves_user_state(tmp_path, set_now):
    dest = copy_content(tmp_path, FIXTURE)
    db_path = tmp_path / "upsert.sqlite3"
    content.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        with conn:
            conn.execute("UPDATE items SET favourite = 1 WHERE id = 'it.item.caffe'")
        path = dest / "it" / "course.json"
        data = read_json(path)
        for item in data["items"]:
            if item["id"] == "it.item.caffe":
                item["translation"] = "coffee (updated)"
        write_json(path, data)
        report = content.load_content(dest, db_path)
        assert report["languages"]["it"]["items"] == 6
        row = conn.execute("SELECT translation, favourite FROM items WHERE id = 'it.item.caffe'").fetchone()
        assert row["translation"] == "coffee (updated)"
        assert row["favourite"] == 1
        meta = dict(conn.execute("SELECT key, value FROM content_meta").fetchall())
        assert meta["content_hash"] == report["content_hash"]
    finally:
        conn.close()


def _mutated(tmp_path, mutate):
    dest = copy_content(tmp_path, FIXTURE)
    mutate(dest)
    return dest


def _expect_invalid(dest, needle):
    with pytest.raises(content.ContentValidationError) as exc:
        content.validate_content(dest)
    joined = " ".join(exc.value.errors)
    assert needle in joined, exc.value.errors
    return exc.value.errors


def _edit(dest, rel, mutate_fn):
    path = dest / rel
    data = read_json(path)
    mutate_fn(data)
    write_json(path, data)


def test_validation_missing_translation(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data["items"][0].pop("translation"))
    _expect_invalid(_mutated(tmp_path, mutate), "translation")


def test_validation_missing_audio_text(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data["items"][0].pop("audio_text"))
    _expect_invalid(_mutated(tmp_path, mutate), "audio_text")


def test_validation_missing_romanization_for_ru_uk_zh(tmp_path):
    def mutate_ru(d):
        _edit(d, "ru/pack.json", lambda data: data["items"][0].pop("romanization"))
    _expect_invalid(_mutated(tmp_path, mutate_ru), "romanization")

    def mutate_uk_line(d):
        _edit(d, "uk/pack.json", lambda data: data["dialogues"][0]["lines"][0].pop("romanization"))
    _expect_invalid(_mutated(tmp_path, mutate_uk_line), "romanization")

    def mutate_zh_speak(d):
        _edit(d, "zh/pack.json", lambda data: data["exercises"][1]["payload"].pop("romanization"))
    _expect_invalid(_mutated(tmp_path, mutate_zh_speak), "romanization")


def test_validation_missing_audio_text_in_speak_payload(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data["exercises"][3]["payload"].pop("audio_text"))
    _expect_invalid(_mutated(tmp_path, mutate), "audio_text")


def test_validation_write_short_not_allowed_for_ru(tmp_path):
    def mutate(d):
        def add(data):
            data["exercises"].append(
                {
                    "id": "ru.ex.badwrite",
                    "type": "write_short",
                    "prompt": "Write hi",
                    "payload": {},
                    "answer": "Привет",
                }
            )
        _edit(d, "ru/pack.json", add)
    _expect_invalid(_mutated(tmp_path, mutate), "write_short is not allowed for ru")


def test_validation_duplicate_id(tmp_path):
    def mutate(d):
        def dup(data):
            data["units"].append(dict(data["units"][0]))
        _edit(d, "it/course.json", dup)
    _expect_invalid(_mutated(tmp_path, mutate), "duplicate id")


def test_validation_duplicate_id_across_files(tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    write_json(dest / "it" / "zz_extra.json", {"schema_version": 1, "units": [{"id": "it.u1", "title": "Dup"}]})
    _expect_invalid(dest, "duplicate id")


def test_validation_unknown_references(tmp_path):
    def bad_unit(d):
        _edit(d, "it/course.json", lambda data: data["lessons"][0].__setitem__("unit_id", "it.u9"))
    _expect_invalid(_mutated(tmp_path, bad_unit), "unknown unit_id")

    def bad_lesson(d):
        _edit(d, "it/course.json", lambda data: data["items"][0].__setitem__("lesson_id", "it.l9"))
    _expect_invalid(_mutated(tmp_path, bad_lesson), "unknown lesson_id")

    def bad_pack(d):
        _edit(d, "it/course.json", lambda data: data["items"][2].__setitem__("pack_id", "it.pack.nope"))
    _expect_invalid(_mutated(tmp_path, bad_pack), "unknown pack_id")


def test_validation_cross_language_reference(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data["items"][0].__setitem__("lesson_id", "fi.l1"))
    _expect_invalid(_mutated(tmp_path, mutate), "belongs to another language")


def test_validation_id_prefix_rule(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data["items"][0].__setitem__("id", "fi.sneaky"))
    _expect_invalid(_mutated(tmp_path, mutate), "must start with 'it.'")


def test_validation_multiple_choice_answer_key(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data["exercises"][0].__setitem__("answer", "Z"))
    _expect_invalid(_mutated(tmp_path, mutate), "multiple_choice answer")


def test_validation_fill_blank_marker(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data["exercises"][1]["payload"].__setitem__("sentence", "Un caffe per favore"))
    _expect_invalid(_mutated(tmp_path, mutate), "fill_blank payload.sentence")


def test_validation_script_module_only_for_script_languages(tmp_path):
    def mutate(d):
        def add(data):
            data["script_modules"] = [
                {
                    "id": "it.script.bad",
                    "title": "Nope",
                    "sections": [{"title": "x", "body": "y"}],
                }
            ]
        _edit(d, "it/course.json", add)
    _expect_invalid(_mutated(tmp_path, mutate), "script_modules are only allowed")


def test_validation_invalid_json_and_unknown_language_dir(tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    (dest / "it" / "broken.json").write_text("{ not json", encoding="utf-8")
    _expect_invalid(dest, "invalid JSON")

    dest2 = copy_content(tmp_path, FIXTURE)
    (dest2 / "de").mkdir()
    write_json(dest2 / "de" / "x.json", {"schema_version": 1})
    _expect_invalid(dest2, "does not match any language")

    dest3 = copy_content(tmp_path, FIXTURE)
    (dest3 / "zh" / "pack.json").unlink()
    _expect_invalid(dest3, "no *.json seed files")


def test_validation_unknown_top_level_key(tmp_path):
    def mutate(d):
        _edit(d, "it/course.json", lambda data: data.__setitem__("bogus", []))
    _expect_invalid(_mutated(tmp_path, mutate), "unknown key 'bogus'")


def test_validation_missing_seed_version(tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    manifest = read_json(dest / "languages.json")
    manifest.pop("seed_version")
    write_json(dest / "languages.json", manifest)
    _expect_invalid(dest, "seed_version")


def test_failed_load_leaves_db_unchanged(tmp_path):
    db_path = tmp_path / "guard.sqlite3"
    content.load_content(FIXTURE, db_path)
    dest = copy_content(tmp_path, FIXTURE)
    _edit(dest, "it/course.json", lambda data: data["items"][0].pop("translation"))
    with pytest.raises(content.ContentValidationError):
        content.load_content(dest, db_path)
    conn = dbmod.connect(db_path)
    try:
        row = conn.execute("SELECT translation FROM items WHERE id = 'it.item.ciao'").fetchone()
        assert row["translation"] == "Hello / Hi"
        assert table_count(conn, "items") == 16
    finally:
        conn.close()


def test_admin_reseed_endpoint(make_app, tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    application = make_app(seed=True, content_dir=dest)
    client = application.test_client()
    resp = client.post("/api/admin/reseed")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["seed_version"] == "test-1"
    assert data["languages"]["it"]["items"] == 6

    # Mutate content on disk and reseed again
    _edit(dest, "it/course.json", lambda d: d["items"][0].__setitem__("translation", "Hi there"))
    resp = client.post("/api/admin/reseed")
    assert resp.status_code == 200
    conn = dbmod.connect(application.config["DB_PATH"])
    try:
        row = conn.execute("SELECT translation FROM items WHERE id = 'it.item.ciao'").fetchone()
        assert row["translation"] == "Hi there"
    finally:
        conn.close()


def test_admin_reseed_reports_validation_errors(make_app, tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    _edit(dest, "it/course.json", lambda d: d["items"][0].pop("translation"))
    application = make_app(seed=False, content_dir=dest)
    client = application.test_client()
    resp = client.post("/api/admin/reseed")
    assert resp.status_code == 400
    data = resp.get_json()
    assert data["error"] == "content_validation_failed"
    assert any("translation" in e for e in data["errors"])


def test_scripts_validate_content_and_reseed(tmp_path):
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(FIXTURE)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "seed_version: test-1" in proc.stdout
    assert "it: units=3" in proc.stdout

    dest = copy_content(tmp_path, FIXTURE)
    _edit(dest, "it/course.json", lambda d: d["items"][0].pop("audio_text"))
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py"), "--content", str(dest)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "audio_text" in proc.stderr

    db_path = tmp_path / "cli.sqlite3"
    for _ in range(2):
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "reseed.py"),
                "--content",
                str(FIXTURE),
                "--db",
                str(db_path),
            ],
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stderr
    conn = dbmod.connect(db_path)
    try:
        assert table_count(conn, "languages") == 5
        assert table_count(conn, "items") == 16
        assert conn.execute("SELECT value FROM content_meta WHERE key = 'seed_version'").fetchone()["value"] == "test-1"
    finally:
        conn.close()

    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "validate_content.py"),
            "--content",
            str(dest),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1


def test_repo_content_valid():
    repo_content = ROOT / "content"
    report = content.validate_content(repo_content)
    assert report["seed_version"] != "placeholder-2026-12-18"
    assert set(report["languages"].keys()) == {"it", "fi", "ru", "uk", "zh"}
    for code, counts in report["languages"].items():
        assert counts["lessons"] >= 8, code
        assert counts["items"] >= 60, code
        assert counts["exercises"] >= 32, code
    for code in ("it", "fi"):
        assert report["languages"][code]["lessons"] >= 12
    for code in ("ru", "uk", "zh"):
        assert report["languages"][code]["script_modules"] == 1
        assert report["languages"][code]["phrase_packs"] >= 8


def test_init_db_is_idempotent(tmp_path):
    db_path = tmp_path / "schema.sqlite3"
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    try:
        assert table_count(conn, "settings") == 1
        row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        assert row["daily_minutes"] == 15
    finally:
        conn.close()
    schema.init_db(db_path)
    conn = dbmod.connect(db_path)
    schema.init_db(conn)
    conn.close()
    conn = dbmod.connect(db_path)
    try:
        assert table_count(conn, "settings") == 1
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == [1]
    finally:
        conn.close()
