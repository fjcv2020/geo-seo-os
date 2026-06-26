"""Data catalog discovery and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from geo_seo_os.config import Settings


@dataclass(frozen=True)
class CatalogEntry:
    path: Path
    rel_path: str
    has_schema: bool
    schema_path: Path | None


def _has_schema(settings: Settings, data_path: Path) -> Path | None:
    direct = settings.data_schemas_dir / f"{data_path.stem}.md"
    if direct.exists():
        return direct
    date_stripped = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", data_path.stem)
    if date_stripped != data_path.stem:
        candidate = settings.data_schemas_dir / f"{date_stripped}.md"
        if candidate.exists():
            return candidate
    try:
        rel = data_path.relative_to(settings.repo_root / "data")
    except ValueError:
        return None
    for part in rel.parts[:-1]:
        candidate = settings.data_schemas_dir / f"{part}.md"
        if candidate.exists():
            return candidate
    return None


_SKIP_DATA_DIRS = {"exports", "snapshots", "warehouse", "app_state"}


def discover_catalog_entries(settings: Settings) -> list[CatalogEntry]:
    entries: list[CatalogEntry] = []
    data_dir = settings.repo_root / "data"
    for path in sorted(data_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            rel_to_data = path.relative_to(data_dir)
        except ValueError:
            continue
        if rel_to_data.parts and rel_to_data.parts[0] in _SKIP_DATA_DIRS:
            continue
        if path.suffix not in {".csv", ".json"}:
            continue
        schema = _has_schema(settings, path)
        entries.append(
            CatalogEntry(
                path=path,
                rel_path=str(path.relative_to(settings.repo_root)),
                has_schema=schema is not None,
                schema_path=schema,
            )
        )
    return entries


def validate_catalog_entries(entries: list[CatalogEntry]) -> list[str]:
    issues: list[str] = []
    for entry in entries:
        if not entry.has_schema:
            issues.append(f"missing schema/lineage for data file: {entry.rel_path}")
    return issues


def write_data_catalog(settings: Settings) -> Path:
    entries = discover_catalog_entries(settings)
    catalog_path = settings.repo_root / "data" / "catalog.md"
    lines = [
        "---",
        "type: data-catalog",
        f"brand: {settings.project.brand}",
        "status: auto-generated",
        "---",
        "",
        "# Data Catalog",
        "",
        "| File | Schema |",
        "|---|---|",
    ]
    for entry in entries:
        schema_link = f"`{entry.schema_path.name}`" if entry.schema_path else "MISSING"
        lines.append(f"| `{entry.rel_path}` | {schema_link} |")
    catalog_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return catalog_path
