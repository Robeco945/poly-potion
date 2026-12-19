from backend import db as dbmod
from helpers import copy_content, read_json, table_count, write_json
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["app"] == "poly-potion"
    assert data["seed_version"] == "test-1"


def test_static_index_and_spa_catch_all(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Poly Potion" in resp.data
    resp = client.get("/some/client/route")
    assert resp.status_code == 200
    assert b"Poly Potion" in resp.data
    resp = client.get("/static/index.html")
    assert resp.status_code == 200
    assert b"Poly Potion" in resp.data


def test_unknown_api_routes_return_json(client):
    resp = client.get("/api/nope")
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "not_found"
    resp = client.post("/api/settings")
    assert resp.status_code == 405
    assert resp.get_json()["error"] == "method_not_allowed"


def test_app_factory_env_db_path(tmp_path, monkeypatch, set_now):
    from datetime import datetime, timezone
    from app import create_app

    set_now(datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    db_path = tmp_path / "env.sqlite3"
    monkeypatch.setenv("POLY_POTION_DB", str(db_path))
    application = create_app(seed=False)
    assert application.config["DB_PATH"] == str(db_path)
    assert db_path.exists()
    conn = dbmod.connect(db_path)
    try:
        assert table_count(conn, "settings") == 1
        assert table_count(conn, "languages") == 0
    finally:
        conn.close()


def test_create_app_auto_reseeds_when_content_changes(make_app, tmp_path):
    dest = copy_content(tmp_path, FIXTURE)
    app1 = make_app(seed=True, content_dir=dest)
    conn = dbmod.connect(app1.config["DB_PATH"])
    try:
        assert table_count(conn, "items") == 16
    finally:
        conn.close()

    # Unchanged content -> no duplicate rows
    app2 = make_app(seed=True, content_dir=dest)
    conn = dbmod.connect(app2.config["DB_PATH"])
    try:
        assert table_count(conn, "items") == 16
        assert table_count(conn, "languages") == 5
    finally:
        conn.close()

    # Changed content -> auto reseed on app creation
    path = dest / "it" / "course.json"
    data = read_json(path)
    data["items"][0]["translation"] = "Hi (seed v2)"
    write_json(path, data)
    app3 = make_app(seed=True, content_dir=dest)
    conn = dbmod.connect(app3.config["DB_PATH"])
    try:
        row = conn.execute("SELECT translation FROM items WHERE id = 'it.item.ciao'").fetchone()
        assert row["translation"] == "Hi (seed v2)"
        assert table_count(conn, "items") == 16
    finally:
        conn.close()
