# AGENTS.md - Generic GEO/SEO OS

Mandatory rules for any agent working in this repository.

## Required Entry

Before acting:

1. Read `docs/wiki/00-start-here.md`.
2. Check `project.config` for brand/market/language configuration.
3. Confirm if the task touches wiki, evidence, data, tools, web, or paid APIs.

## Source of Truth

- `docs/wiki/` is the active and final wiki.
- `evidence/` preserves historical analysis; it is not the final decision source.
- `data/` contains governed and reproducible datasets.
- `src/geo_seo_os/` contains maintainable logic.
- `project.config` holds brand/market/language/vertical configuration.

## Wiki Rules

- Do not create new pages in `docs/wiki/` without clear need.
- Update an existing page before creating a new one.
- Every `docs/wiki/` page requires mandatory frontmatter.
- Each recommendation must link to evidence or be marked `hypothesis`.
- If operational priority changes, update `docs/wiki/11-next-actions.md`.

## Claims and Legal

- Forbidden: absolute claims like `100%`, `guaranteed`, `tamper-proof`, `unhackable` without explicit approval.
- Separate current law from proposals/drafts.
- Product, price, geolocation, biometrics, offline, support, inspection, or compliance claims require approved status.
- Review `docs/wiki/07-legal-claims.md` before producing external content.

## Privacy

- Do not store names, usernames, profile URLs, or personal IDs of reviewers.
- Use minimal, anonymized review fragments.
- Do not copy `.env`, tokens, credentials, OAuth files, or secrets.

## Data

- `warehouse.duckdb` is not a versioned canonical source by default.
- Version approved inputs, schemas, lineage, and reproducible outputs.
- Any binary snapshot requires privacy review before sharing.

## Web

- Do not push directly to the web repo or protected branches.
- Web changes always via branch + PR.
- Before web PR: tests, build, claim scan, and summary for webmaster.

## Paid APIs

- Do not execute paid batches without cost estimate, scope, and approval.
- Log provider, prompt/query, estimated cost, date, and output.
- Automations can only run offline or dry-run routes unless a valid `--approval-file` exists.

## Automations

Allowed wrappers:

```bash
python3 workflows/daily_governance_health.py --date YYYY-MM-DD
python3 workflows/weekly_seo_geo_plan.py --date YYYY-MM-DD
python3 tools/geo_seo_os.py dashboard build --write --date YYYY-MM-DD
python3 tools/geo_seo_os.py test
```

Paid smoke tests require explicit user approval in the current thread:

```bash
python3 workflows/paid_provider_smoke.py --yes-paid --date YYYY-MM-DD
```

## Checks Before Closing

Run what applies:

```bash
PYTHONPATH=src python3 -m pytest
python3 tools/geo_seo_os.py wiki-check
python3 tools/geo_seo_os.py claim-check
python3 tools/geo_seo_os.py source-check
python3 tools/geo_seo_os.py freshness-check
python3 tools/geo_seo_os.py secret-scan
python3 tools/geo_seo_os.py test
```

Do not claim something is complete without fresh verification.
