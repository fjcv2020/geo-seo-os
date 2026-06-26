---
type: plan
status: active
owner: equipo
last_reviewed: 2026-01-01
freshness: weekly
sources:
  - data/processed/geo-query-panel.csv
claim_status_required: false
confidence: high
---

# Monitoring

## Summary

What to monitor weekly for **Acme Corp**.

## SEO Monitoring

- Organic ranking for P0 clusters
- SERP feature coverage (featured snippets, PAA, etc.)
- Crawl errors and indexation status

## GEO Monitoring

- Citation rate per provider (Gemini, Perplexity, OpenAI, Google AIO)
- Mention rate vs citation rate
- Competitor citation overlap

## Cadence

| Task | Frequency | Mode |
|---|---|---|
| Owned signal review | Daily | Offline |
| GEO provider dry-run | Weekly | Offline (dry-run) |
| Cost guard review | Weekly | Offline |
| Paid GEO smoke test | Monthly | Paid (requires approval) |

```bash
python3 tools/geo_seo_os.py costs status
python3 tools/geo_seo_os.py providers gemini --dry-run
```
