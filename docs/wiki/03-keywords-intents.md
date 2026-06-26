---
type: strategy
status: active
owner: equipo
last_reviewed: 2026-01-01
freshness: weekly
sources:
  - data/processed/geo-query-panel.csv
  - data/processed/unified-seo-geo-opportunities.csv
claim_status_required: false
confidence: high
---

# Keywords and Intents

## Summary

The unit of work is not an isolated keyword, but a monitorable intent in both SEO and GEO.

## P0 Clusters

| Cluster | Strategic role | Status |
|---|---|---|
| Core project management | Capture main demand and category entity. | P0 |
| Comparison / alternatives | Capture provider decision and GEO citations. | P0 |
| Pricing / cost | Convert commercial and comparative intent. | P0 |
| Pain points / reviews | Convert review pains into citable assets. | P1 |
| Features / capabilities | Capture feature-specific demand. | P1 |

> Replace these clusters with your actual priority topics. Each cluster groups keywords and prompts by intent.

## GEO P0 Intents

The base panel uses comparable intents across providers. Each intent must be executed with the same base prompt in each provider to compare results.

Priority providers:

- Google organic.
- Google AI Mode/AIO when viable.
- Gemini Grounding.
- Perplexity.
- OpenAI Search.

## Rules

- Do not approve broad batches without cost review.
- Do not mix brand prompts with spontaneous visibility.
- Do not create a URL per semantic variant.
- Group by intent and cluster.

## System Commands

```bash
python3 tools/geo_seo_os.py costs status
python3 tools/geo_seo_os.py approvals build --date YYYY-MM-DD
python3 tools/geo_seo_os.py providers openai_search --dry-run
```

## Approval Gate

Before executing paid queries, review:

- intent and cluster
- estimated cost
- provider
- whether the query measures spontaneous visibility or brand
- whether the output can trigger content, reverse engineering, or only monitoring
