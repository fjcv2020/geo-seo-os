#!/usr/bin/env python3
"""Daily governance health check.

Runs all CLI governance checks and reports status. Offline only.

Usage:
    python3 workflows/daily_governance_health.py --date YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools" / "geo_seo_os.py"

CHECKS = [
    "wiki-check",
    "claim-check",
    "source-check",
    "freshness-check",
    "secret-scan",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Daily governance health check")
    parser.add_argument("--date", dest="run_date", default=None)
    args = parser.parse_args(argv)

    run_date = args.run_date or date.today().isoformat()
    print(f"=== Governance Health Check: {run_date} ===\n")

    failed = 0
    for check in CHECKS:
        print(f"Running {check}...")
        result = subprocess.run(
            [sys.executable, str(TOOLS), check],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
        if result.returncode != 0:
            failed += 1
            print(f"  FAIL: {check}")
            for line in result.stdout.strip().splitlines():
                print(f"    {line}")
            for line in result.stderr.strip().splitlines():
                print(f"    {line}")
        else:
            print(f"  OK: {check}")
        print()

    print(f"=== Summary: {len(CHECKS) - failed}/{len(CHECKS)} checks passed ===")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
