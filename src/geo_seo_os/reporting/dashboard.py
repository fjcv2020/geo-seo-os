"""Dashboard builder (offline, reads local datasets only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from geo_seo_os.config import Settings


@dataclass(frozen=True)
class DashboardSnapshot:
    total_rows: int
    date: str


@dataclass(frozen=True)
class DashboardResult:
    dry_run_text: str
    snapshot: DashboardSnapshot
    outputs: list[Path] = field(default_factory=list)


def build_dashboard(
    settings: Settings,
    run_date: str | None = None,
    dry_run: bool = True,
    write: bool = False,
    limit: int | None = None,
) -> DashboardResult:
    """Build the standalone offline SEO/GEO dashboard."""
    parsed = date.fromisoformat(run_date) if run_date else date.today()
    date_slug = parsed.isoformat()

    processed = settings.data_processed_dir
    csv_files = sorted(processed.glob("*.csv"))
    total_rows = 0
    for csvf in csv_files:
        total_rows += sum(1 for _ in csvf.open(encoding="utf-8")) - 1

    snapshot = DashboardSnapshot(total_rows=max(total_rows, 0), date=date_slug)
    dry_text = (
        f"Dashboard dry-run for {settings.project.brand} ({date_slug})\n"
        f"Processed datasets: {len(csv_files)}\n"
        f"Total rows: {snapshot.total_rows}\n"
        "No provider APIs were called."
    )

    outputs: list[Path] = []
    if write and not dry_run:
        dash_path = settings.dashboards_dir / f"dashboard-{date_slug}.html"
        dash_path.parent.mkdir(parents=True, exist_ok=True)
        dash_path.write_text(
            "<!DOCTYPE html>\n<html>\n<head>\n"
            f"<title>{settings.project.brand} Dashboard</title>\n"
            "</head>\n<body>\n"
            f"<h1>{settings.project.brand} SEO/GEO Dashboard</h1>\n"
            f"<p>Date: {date_slug}</p>\n"
            f"<p>Rows: {snapshot.total_rows}</p>\n"
            "</body>\n</html>\n",
            encoding="utf-8",
        )
        outputs.append(dash_path)

    return DashboardResult(dry_run_text=dry_text, snapshot=snapshot, outputs=outputs)
