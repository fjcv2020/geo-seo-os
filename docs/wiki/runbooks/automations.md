---
type: runbook
status: active
owner: equipo
last_reviewed: 2026-01-01
freshness: monthly
sources: []
claim_status_required: false
confidence: medium
---

# Automations Runbook

## Purpose

Guidelines for creating and modifying scheduled automations.

## Allowed Offline Wrappers

```bash
python3 workflows/daily_governance_health.py --date YYYY-MM-DD
python3 workflows/weekly_seo_geo_plan.py --date YYYY-MM-DD
python3 tools/geo_seo_os.py dashboard build --write --date YYYY-MM-DD
python3 tools/geo_seo_os.py test
```

## Paid Operations (Require Approval)

```bash
python3 workflows/paid_provider_smoke.py --yes-paid --date YYYY-MM-DD
python3 tools/geo_seo_os.py providers <name> --run-approved --approval-file PATH
```

## Rules

- Automations can only run offline or dry-run routes unless a valid approval file exists.
- Every paid run must log provider, cost, date, and output.
- Consult this page before creating or modifying an automation.
