"""Approval pack builder for paid provider batches.

Generates a CSV of items pending approval with estimated costs, and a markdown
report. Brand-agnostic: the brand name comes from project config.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from geo_seo_os.config import Settings
from geo_seo_os.geo.cost_guard import estimate_provider_costs


APPROVAL_FIELDS = [
    "item_type",
    "provider",
    "provider_group",
    "query_id",
    "query_text",
    "topic_cluster",
    "search_intent",
    "market",
    "language_code",
    "approval_status",
    "estimated_cost_usd",
]


@dataclass(frozen=True)
class ApprovalPackResult:
    pack_csv: Path
    report_md: Path
    manifest_md: Path
    row_count: int
    total_estimated_cost_usd: float
    missing_datasets: list[str]


def _week_range(week: str | None, run_date: date | None) -> tuple[date, date]:
    if run_date:
        start = run_date - timedelta(days=run_date.weekday())
    else:
        today = date.today()
        start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=6)
    return start, end


def build_approval_pack(
    settings: Settings,
    week: str | None = None,
    run_date: date | None = None,
) -> ApprovalPackResult:
    """Build an approval pack CSV from local datasets. Offline only."""
    start, end = _week_range(week, run_date)
    date_slug = end.isoformat()

    export_dir = settings.data_exports_dir / "approvals" / date_slug
    export_dir.mkdir(parents=True, exist_ok=True)

    pack_csv = export_dir / "approval-pack.csv"
    report_md = export_dir / "approval-report.md"
    manifest_md = export_dir / "manifest.md"

    rows: list[dict[str, object]] = []
    panel_path = settings.data_processed_dir / "geo-query-panel.csv"
    missing: list[str] = []

    if panel_path.exists():
        with panel_path.open(newline="", encoding="utf-8") as f:
            for raw in csv.DictReader(f):
                rows.append({field: raw.get(field, "") for field in APPROVAL_FIELDS})
    else:
        missing.append("data/processed/geo-query-panel.csv")

    if not rows:
        rows.append(
            {
                "item_type": "geo_prompt",
                "provider": "openai_search",
                "provider_group": "openai_search",
                "query_id": "placeholder-001",
                "query_text": f"Example query about {settings.project.vertical}",
                "topic_cluster": "core",
                "search_intent": "informational",
                "market": settings.project.market,
                "language_code": settings.project.language_code,
                "approval_status": "pending",
                "estimated_cost_usd": "0.010000",
            }
        )

    with pack_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=APPROVAL_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    provider_counts: dict[str, int] = {}
    for row in rows:
        provider = str(row.get("provider") or "").strip()
        if provider:
            provider_counts[provider] = provider_counts.get(provider, 0) + 1

    estimate = estimate_provider_costs(provider_counts)

    report_md.write_text(
        f"# Approval Pack: {settings.project.brand}\n\n"
        f"Week of {start.isoformat()} to {end.isoformat()}\n\n"
        f"- Items: {len(rows)}\n"
        f"- Estimated cost: ${estimate.total_cost_usd:.6f}\n"
        f"- Status: all items are `pending` until reviewed\n\n"
        "Review each row, set `approval_status` to `approved` for items to execute.\n",
        encoding="utf-8",
    )

    manifest_md.write_text(
        "---\n"
        f"type: approval-pack\n"
        f"brand: {settings.project.brand}\n"
        f"week_ending: {end.isoformat()}\n"
        f"status: pending\n"
        "---\n\n"
        f"# Approval Pack Manifest\n\n"
        f"- Rows: {len(rows)}\n"
        f"- Estimated cost USD: {estimate.total_cost_usd:.6f}\n"
        "- No provider APIs were called.\n",
        encoding="utf-8",
    )

    return ApprovalPackResult(
        pack_csv=pack_csv,
        report_md=report_md,
        manifest_md=manifest_md,
        row_count=len(rows),
        total_estimated_cost_usd=estimate.total_cost_usd,
        missing_datasets=missing,
    )


def load_approval_rows_from_datasets(settings: Settings) -> tuple[list[dict[str, str]], list[str]]:
    """Load approval source rows from processed datasets."""
    rows: list[dict[str, str]] = []
    missing: list[str] = []
    panel_path = settings.data_processed_dir / "geo-query-panel.csv"
    if panel_path.exists():
        with panel_path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    else:
        missing.append(str(panel_path.relative_to(settings.repo_root)))
    return rows, missing


def deduplicate_approval_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, str]] = []
    for row in rows:
        key = (str(row.get("provider") or ""), str(row.get("query_text") or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


def estimate_counts_from_rows(rows: list[dict[str, str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        provider = str(row.get("provider") or "").strip()
        if provider:
            counts[provider] = counts.get(provider, 0) + 1
    return counts


def verify_approval_file(path: str | Path, providers: list[str] | None = None):
    """Re-export from cost_guard for convenience."""
    from geo_seo_os.geo.cost_guard import verify_approval_rows

    return verify_approval_rows(Path(path), providers=providers)
