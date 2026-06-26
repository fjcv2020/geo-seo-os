# Schema: geo-query-panel.csv

## Description

Governed GEO query panel. Contains prompts/queries to be executed across providers for visibility measurement.

## Columns

| Column | Type | Description |
|---|---|---|
| query_id | string | Unique identifier |
| query_text | string | The prompt/query text |
| provider | string | Normalized provider key |
| provider_group | string | Original provider group label |
| status | string | active, pending, approved, rejected |
| query_type | string | geo_prompt, serp, etc. |
| topic_cluster | string | Intent cluster |
| search_intent | string | informational, commercial, etc. |
| market | string | ISO market code |
| language_code | string | ISO language code |
| location_name | string | Geographic location |
| priority | int | 0-10 priority |
| estimated_cost_usd | float | Estimated cost per request |

## Lineage

- Source: manually curated
- Used by: `geo/panel.py`, `governance/approvals.py`
- Updated: weekly review cycle
