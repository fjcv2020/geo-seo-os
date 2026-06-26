"""GEO query panel loader (offline, reads local CSV only)."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from geo_seo_os.config import Settings
from geo_seo_os.geo.schema import GeoQuery


@dataclass(frozen=True)
class PanelRow:
    query_id: str
    provider: str
    query_text: str
    status: str
    source_dataset: str


def _panel_paths(settings: Settings) -> list[Path]:
    processed = settings.data_processed_dir
    candidates = [
        processed / "geo-query-panel.csv",
        processed / "seo-keywords-to-approve.csv",
    ]
    return [p for p in candidates if p.exists()]


def load_provider_panel(
    settings: Settings,
    provider: str,
    limit: int = 20,
    status: str = "active",
) -> list[GeoQuery]:
    """Load governed GEO query rows for a provider from local CSV files."""
    rows: list[GeoQuery] = []
    for path in _panel_paths(settings):
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for raw in reader:
                try:
                    query = GeoQuery.from_mapping(raw, source_dataset=str(path.relative_to(settings.repo_root)))
                except ValueError:
                    continue
                if provider and query.provider != provider:
                    continue
                if status and query.status != status:
                    continue
                rows.append(query)
                if len(rows) >= limit:
                    return rows
    if not rows:
        raise ValueError(
            f"No panel rows found for provider={provider} status={status}. "
            "Add rows to data/processed/geo-query-panel.csv."
        )
    return rows
