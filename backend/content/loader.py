"""Content file loading, hashing and seeding orchestration."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from .. import clock
from .. import db as dbmod
from .. import schema
from .seed import _apply
from .validator import _counts_for, parse_and_validate


def content_hash(content_path: str | Path) -> str:
    root = Path(content_path)
    digest = hashlib.sha256()
    files = [root / "languages.json"]
    for lang_dir in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        files.extend(sorted(lang_dir.glob("*.json")))
    for path in files:
        if path.is_file():
            digest.update(str(path.relative_to(root)).encode("utf-8"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


def read_seed_meta(content_path: str | Path) -> dict:
    manifest = Path(content_path) / "languages.json"
    if not manifest.is_file():
        return {"seed_version": "", "content_hash": ""}
    data = json.loads(manifest.read_text(encoding="utf-8"))
    return {
        "seed_version": data.get("seed_version", ""),
        "content_hash": content_hash(content_path),
    }


def load_content(content_path: str | Path, db_or_conn=None) -> dict:
    """Validate and upsert all seed content. Idempotent; validates fully before writing."""
    validator = parse_and_validate(content_path)
    report = _counts_for(validator)
    report["content_hash"] = content_hash(content_path)

    own = False
    if isinstance(db_or_conn, sqlite3.Connection):
        conn = db_or_conn
    else:
        conn = dbmod.connect(db_or_conn if db_or_conn is not None else dbmod.DEFAULT_DB_PATH)
        own = True
    try:
        schema.init_db(conn)
        with conn:
            _apply(conn, validator)
        report["loaded_at"] = clock.to_iso(clock.now_utc())
        return report
    finally:
        if own:
            conn.close()
