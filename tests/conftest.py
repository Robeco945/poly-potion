from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from backend import clock  # noqa: E402
from backend import db as dbmod  # noqa: E402

FIXTURE_CONTENT = Path(__file__).resolve().parent / "fixtures" / "content"


def utc(year: int, month: int, day: int, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


@pytest.fixture
def content_dir() -> Path:
    return FIXTURE_CONTENT


@pytest.fixture
def set_now(monkeypatch):
    def _set(dt: datetime) -> datetime:
        monkeypatch.setattr(clock, "now_utc", lambda: dt)
        return dt

    return _set


@pytest.fixture
def app(tmp_path, set_now):
    set_now(utc(2026, 12, 18, 10, 0))
    application = create_app(
        db_path=tmp_path / "test.sqlite3",
        content_dir=FIXTURE_CONTENT,
        seed=True,
    )
    application.config["TESTING"] = True
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(app):
    conn = dbmod.connect(app.config["DB_PATH"])
    yield conn
    conn.close()


@pytest.fixture
def make_app(tmp_path, set_now):
    set_now(utc(2026, 12, 18, 10, 0))

    def _make(seed: bool = True, content_dir: Path | str | None = None):
        application = create_app(
            db_path=tmp_path / "test.sqlite3",
            content_dir=content_dir or FIXTURE_CONTENT,
            seed=seed,
        )
        application.config["TESTING"] = True
        return application

    return _make
