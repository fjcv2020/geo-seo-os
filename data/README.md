# Data

Governed datasets for the GEO/SEO OS.

## Structure

| Directory | Purpose |
|---|---|
| `inputs/` | Raw external data feeds (versioned, approved) |
| `processed/` | Cleaned, normalized datasets ready for use |
| `schemas/` | Schema and lineage documentation for each dataset |
| `exports/` | Generated exports (approval packs, provider payloads) |
| `warehouse/` | Local DuckDB warehouse (not canonical by default) |
| `snapshots/` | Point-in-time snapshots of processed datasets |

## Rules

- Every data file in `processed/` must have a corresponding schema in `schemas/`.
- Run `python3 tools/geo_seo_os.py data catalog` to generate the catalog.
- Run `python3 tools/geo_seo_os.py source-check` to verify schemas exist.
- `warehouse.duckdb` is local/generated, not a versioned canonical source.
