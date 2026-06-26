"""Weekly report builder (offline, reads local datasets only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from geo_seo_os.config import Settings


@dataclass(frozen=True)
class WeeklySnapshot:
    total_rows: int
    date: str


@dataclass(frozen=True)
class WeeklyReportResult:
    dry_run_text: str
    snapshot: WeeklySnapshot
    outputs: list[Path] = field(default_factory=list)


def build_weekly_report(
    settings: Settings,
    run_date: str | None = None,
    dry_run: bool = True,
    report: bool = False,
    limit: int | None = None,
) -> WeeklyReportResult:
    """Build a weekly SEO/GEO report from local datasets."""
    parsed = date.fromisoformat(run_date) if run_date else date.today()
    date_slug = parsed.isoformat()

    processed = settings.data_processed_dir
    csv_files = sorted(processed.glob("*.csv"))
    total_rows = 0
    for csvf in csv_files:
        total_rows += sum(1 for _ in csvf.open(encoding="utf-8")) - 1

    snapshot = WeeklySnapshot(total_rows=max(total_rows, 0), date=date_slug)
    dry_text = (
        f"Weekly report dry-run for {settings.project.brand} ({date_slug})\n"
        f"Processed datasets: {len(csv_files)}\n"
        f"Total rows: {snapshot.total_rows}\n"
        "No provider APIs were called."
    )

    outputs: list[Path] = []
    if report and not dry_run:
        report_path = settings.reports_dir / f"weekly-{date_slug}.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            f"# Weekly Report: {settings.project.brand}\n\n"
            f"**Date:** {date_slug}\n\n"
            f"**Datasets:** {len(csv_files)}\n"
            f"**Total rows:** {snapshot.total_rows}\n\n"
            "## Summary\n\n_No provider APIs were called._\n",
            encoding="utf-8",
        )
        outputs.append(report_path)

    return WeeklyReportResult(dry_run_text=dry_text, snapshot=snapshot, outputs=outputs)
