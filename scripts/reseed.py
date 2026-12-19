#!/usr/bin/env python3
"""Re-seed content into the SQLite database (idempotent).

Usage:
    .venv/bin/python scripts/reseed.py [--content DIR] [--db PATH] [--validate-only]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import content as content_mod  # noqa: E402
from backend import db as dbmod  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and load Poly Potion content seeds")
    parser.add_argument("--content", default=str(dbmod.DEFAULT_CONTENT_DIR), help="content directory")
    parser.add_argument("--db", default=os.environ.get("POLY_POTION_DB", str(dbmod.DEFAULT_DB_PATH)), help="SQLite DB path")
    parser.add_argument("--validate-only", action="store_true", help="validate only, do not write DB")
    args = parser.parse_args(argv)

    if args.validate_only:
        try:
            report = content_mod.validate_content(args.content)
        except content_mod.ContentValidationError as exc:
            print("Content validation failed:", file=sys.stderr)
            for err in exc.errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    try:
        report = content_mod.load_content(args.content, args.db)
    except content_mod.ContentValidationError as exc:
        print("Content validation failed:", file=sys.stderr)
        for err in exc.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
