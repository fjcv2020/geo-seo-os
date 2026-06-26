---
type: policy
status: active
owner: equipo
last_reviewed: 2026-01-01
freshness: monthly
sources: []
claim_status_required: true
confidence: high
---

# Claim Policy

## Forbidden Claims (Without Explicit Approval)

- Absolute guarantees: "100%", "guaranteed", "tamper-proof", "unhackable"
- Inspection readiness guarantees

## Claims Requiring Approved Status

- Product features and capabilities
- Pricing
- Geolocation / location features
- Offline capabilities
- Biometrics
- Support levels
- Compliance / certification / inspection

## Process

1. Draft claim with evidence link.
2. Legal/product review.
3. Set status to `approved` or `rejected`.
4. Only `approved` claims may appear in external content.

## Rule

Run `python3 tools/geo_seo_os.py claim-check` before publishing.
