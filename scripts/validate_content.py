#!/usr/bin/env python3
"""Validate Poly Potion content seeds and print counts per language.

Usage:
    .venv/bin/python scripts/validate_content.py [--content DIR]
Exit code 0 when valid, 1 when invalid.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import content as content_mod  # noqa: E402
from backend import db as dbmod  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Poly Potion content seeds")
    parser.add_argument("--content", default=str(dbmod.DEFAULT_CONTENT_DIR), help="content directory")
    args = parser.parse_args(argv)
    try:
        report = content_mod.validate_content(args.content)
    except content_mod.ContentValidationError as exc:
        print("Content validation failed:", file=sys.stderr)
        for err in exc.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(f"seed_version: {report['seed_version']}")
    for code, counts in report["languages"].items():
        print(
            f"{code}: "
            + ", ".join(f"{key}={value}" for key, value in counts.items())
        )
    print("totals: " + ", ".join(f"{key}={value}" for key, value in report["totals"].items()))
    print(json.dumps({"ok": True, "languages": report["languages"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
