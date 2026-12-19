"""Test helpers shared across test modules."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

from backend import db as dbmod


def copy_content(tmp_path: Path, source: Path) -> Path:
    dest = tmp_path / f"content_copy_{uuid.uuid4().hex[:8]}"
    shutil.copytree(source, dest)
    return dest


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def answer_for_item(conn, item: dict) -> dict:
    """Build a valid answer body for a session item, pulling answer keys from the DB."""
    kind = item["kind"]
    payload = item["payload"]
    if kind == "srs":
        return {"grade": "good"}
    if kind in ("quiz", "write"):
        row = conn.execute(
            "SELECT answer FROM exercises WHERE id = ?",
            (payload.get("exercise_id") or item["ref_id"],),
        ).fetchone()
        return {"answer": row["answer"]}
    if kind == "speak":
        return {"self_rating": 2}
    return {}


def answer_all_and_complete(client, conn, session: dict) -> dict:
    """Answer every pending item of a session (in order) and complete it."""
    for item in session["items"]:
        if item["status"] != "pending":
            continue
        body = answer_for_item(conn, item)
        resp = client.post(f"/api/sessions/{session['id']}/item/{item['seq']}/answer", json=body)
        assert resp.status_code == 200, resp.get_json()
    resp = client.post(f"/api/sessions/{session['id']}/complete", json={})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


def event_count(conn, event_type: str, **filters) -> int:
    sql = "SELECT COUNT(*) AS n FROM events WHERE type = ?"
    params = [event_type]
    for key, value in filters.items():
        sql += f" AND {key} = ?"
        params.append(value)
    return int(conn.execute(sql, params).fetchone()["n"])


def card_count(conn) -> int:
    return int(conn.execute("SELECT COUNT(*) AS n FROM srs_cards").fetchone()["n"])


def table_count(conn, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"])
