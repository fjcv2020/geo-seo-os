# Workflows

Thin operational wrappers for the GEO/SEO OS. All run offline by default.

## Available Workflows

| Workflow | Frequency | Mode | Description |
|---|---|---|---|
| `daily_governance_health.py` | Daily | Offline | Runs all governance checks |
| `weekly_seo_geo_plan.py` | Weekly | Offline | Builds weekly plan from local data |
| `paid_provider_smoke.py` | Monthly | Paid | Cost estimate + approval gate for paid runs |

## Usage

```bash
python3 workflows/daily_governance_health.py --date YYYY-MM-DD
python3 workflows/weekly_seo_geo_plan.py --date YYYY-MM-DD
python3 workflows/paid_provider_smoke.py --yes-paid --date YYYY-MM-DD
```

## Rules

- Automations can only run offline or dry-run routes.
- Paid operations require `--yes-paid` and a valid approval file.
- Every paid run must log provider, cost, date, and output.
