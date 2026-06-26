#!/usr/bin/env python3
"""Weekly SEO/GEO plan builder.

Generates a weekly plan from local datasets. Offline only.

Usage:
    python3 workflows/weekly_seo_geo_plan.py --date YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools" / "geo_seo_os.py"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Weekly SEO/GEO plan builder")
    parser.add_argument("--date", dest="run_date", default=None)
    args = parser.parse_args(argv)

    run_date = args.run_date or date.today().isoformat()
    print(f"=== Weekly SEO/GEO Plan: {run_date} ===\n")

    steps = [
        ("Cost guard status", ["costs", "status"]),
        ("Weekly report (dry-run)", ["reports", "weekly", "--dry-run", "--date", run_date]),
        ("Dashboard (dry-run)", ["dashboard", "build", "--dry-run", "--date", run_date]),
    ]

    for label, cmd in steps:
        print(f"--- {label} ---")
        result = subprocess.run(
            [sys.executable, str(TOOLS), *cmd],
            cwd=str(ROOT),
        )
        print()
        if result.returncode != 0:
            print(f"WARNING: {label} returned non-zero exit code")

    print("=== Plan complete (offline, no API calls) ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
