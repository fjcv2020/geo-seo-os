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

# GEO Sandbox Validation Runbook

## Purpose

Safely test how content changes affect GEO visibility before paid execution.

## Steps

1. **Prepare candidate content**: Write or modify the page you want to test.

2. **Build offline payload**: Generate the dry-run payload for your target provider.

   ```bash
   python3 tools/geo_seo_os.py providers perplexity --dry-run
   ```

3. **Review cost estimate**: Check the estimated cost of a paid run.

   ```bash
   python3 tools/geo_seo_os.py costs status
   ```

4. **Build approval pack**: Generate the approval CSV for review.

   ```bash
   python3 tools/geo_seo_os.py approvals build --date YYYY-MM-DD
   ```

5. **Review and approve**: Edit the CSV, set `approval_status` to `approved` for items to execute.

6. **Verify approval**: Validate the approval file before any paid execution.

   ```bash
   python3 tools/geo_seo_os.py approvals verify --approval-file PATH
   ```

7. **Execute (paid)**: Only with a valid approval file.

   ```bash
   python3 tools/geo_seo_os.py providers perplexity --run-approved --approval-file PATH
   ```

## Rules

- Never execute paid batches without cost estimate and approval.
- Log provider, prompt, cost, date, and output for every paid run.
