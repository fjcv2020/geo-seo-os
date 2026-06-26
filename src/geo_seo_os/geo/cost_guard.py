"""Offline provider cost estimates and approval guardrails.

Brand-agnostic: works for any project/market. Network execution is intentionally
absent - all estimates are computed offline from local data.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping


DEFAULT_PROVIDER_UNIT_COST_USD = {
    "dataforseo_serp": 0.0006,
    "dataforseo_ai_mode": 0.0012,
    "openai_search": 0.01,
    "perplexity": 0.001,
    "gemini": 0.0,
}

PROVIDER_ALIASES = {
    "organic": "dataforseo_serp",
    "dataforseo": "dataforseo_serp",
    "dataforseo_serp": "dataforseo_serp",
    "serp": "dataforseo_serp",
    "google_ai_mode": "dataforseo_ai_mode",
    "ai_mode": "dataforseo_ai_mode",
    "dataforseo_ai_mode": "dataforseo_ai_mode",
    "openai": "openai_search",
    "web_search": "openai_search",
    "openai_search": "openai_search",
    "perplexity": "perplexity",
    "low_context": "perplexity",
    "gemini": "gemini",
    "gemini_proxy": "gemini",
    "gemini_grounding": "gemini",
    "grounding": "gemini",
    "dataforseo_organic": "dataforseo_serp",
}

PRICING_BASIS = "per_request_default_offline_estimate"


@dataclass(frozen=True)
class ProviderCostEstimate:
    provider: str
    request_count: int
    unit_cost_usd: float
    estimated_cost_usd: float
    pricing_basis: str = PRICING_BASIS


@dataclass(frozen=True)
class CostEstimate:
    providers: dict[str, ProviderCostEstimate]
    total_requests: int
    total_cost_usd: float
    currency: str = "USD"


@dataclass(frozen=True)
class ApprovalVerification:
    path: Path
    valid: bool
    issues: list[str]
    approved_rows: int
    estimated_cost_usd: float


class ApprovalRequired(RuntimeError):
    """Raised when a paid/provider run lacks a valid approval file."""


def normalize_query_text(value: str) -> str:
    """Normalize query text for duplicate checks without changing output text."""
    return " ".join(str(value or "").strip().lower().split())


def normalize_provider(provider: str) -> str:
    key = str(provider or "").strip().lower().replace("-", "_")
    if key not in PROVIDER_ALIASES:
        raise ValueError(f"Unknown provider for offline cost estimate: {provider}")
    return PROVIDER_ALIASES[key]


def estimate_provider_costs(
    request_counts: Mapping[str, int | str | float],
    *,
    unit_costs: Mapping[str, float] | None = None,
) -> CostEstimate:
    """Estimate provider costs without network access or credential reads."""
    costs = dict(DEFAULT_PROVIDER_UNIT_COST_USD)
    if unit_costs:
        costs.update({normalize_provider(key): float(value) for key, value in unit_costs.items()})

    normalized_counts: dict[str, int] = {provider: 0 for provider in costs}
    for provider, raw_count in request_counts.items():
        normalized = normalize_provider(provider)
        normalized_counts[normalized] = normalized_counts.get(normalized, 0) + max(int(raw_count or 0), 0)

    estimates: dict[str, ProviderCostEstimate] = {}
    for provider in sorted(costs):
        count = normalized_counts.get(provider, 0)
        unit_cost = float(costs[provider])
        estimates[provider] = ProviderCostEstimate(
            provider=provider,
            request_count=count,
            unit_cost_usd=unit_cost,
            estimated_cost_usd=round(count * unit_cost, 6),
        )

    return CostEstimate(
        providers=estimates,
        total_requests=sum(item.request_count for item in estimates.values()),
        total_cost_usd=round(sum(item.estimated_cost_usd for item in estimates.values()), 6),
    )


def render_cost_estimate(estimate: CostEstimate) -> str:
    lines = [
        "Estimated provider costs (offline)",
        "",
        "| Provider | Requests | Unit cost USD | Estimated cost USD | Basis |",
        "|---|---:|---:|---:|---|",
    ]
    for item in estimate.providers.values():
        lines.append(
            "| "
            f"{item.provider} | {item.request_count} | {item.unit_cost_usd:.6f} | "
            f"{item.estimated_cost_usd:.6f} | {item.pricing_basis} |"
        )
    lines.extend(
        [
            f"| **TOTAL** | **{estimate.total_requests}** |  | **{estimate.total_cost_usd:.6f}** |  |",
            "",
            "No provider APIs were called.",
        ]
    )
    return "\n".join(lines)


def verify_approval_rows(path: Path | str, providers: Iterable[str] | None = None) -> ApprovalVerification:
    """Validate approval CSV shape and approved row safety."""
    path = Path(path)
    provider_filter = {normalize_provider(provider) for provider in providers} if providers else None
    issues: list[str] = []
    approved_rows = 0
    estimated_cost = 0.0
    approved_seen: dict[tuple[str, str], str] = {}

    if not path.exists():
        return ApprovalVerification(
            path=path, valid=False, issues=[f"approval file not found: {path}"],
            approved_rows=0, estimated_cost_usd=0.0,
        )

    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = set(reader.fieldnames or [])
        required = {"item_type", "query_id", "query_text", "approval_status", "estimated_cost_usd"}
        if "provider" not in fieldnames and "provider_group" not in fieldnames:
            required.add("provider")
        missing = sorted(required - fieldnames)
        if missing:
            return ApprovalVerification(
                path=path, valid=False, issues=[f"missing required columns: {', '.join(missing)}"],
                approved_rows=0, estimated_cost_usd=0.0,
            )
        rows = list(reader)

    if not rows:
        issues.append("approval file has no rows")

    matched_rows = 0
    pending_rows = 0
    for row in rows:
        provider_value = row.get("provider") or row.get("provider_group") or ""
        try:
            provider = normalize_provider(provider_value)
        except ValueError:
            issues.append(f"unknown provider: {provider_value}")
            continue
        if provider_filter and provider not in provider_filter:
            continue

        matched_rows += 1
        status = str(row.get("approval_status") or "").strip().lower()
        if status != "approved":
            pending_rows += 1
            continue
        for field in ("item_type", "query_id", "query_text"):
            if not str(row.get(field) or "").strip():
                issues.append(f"approved row missing {field}")
        normalized_query = normalize_query_text(str(row.get("query_text") or ""))
        duplicate_key = (provider, normalized_query)
        if normalized_query and duplicate_key in approved_seen:
            issues.append(
                "duplicate approved rows for "
                f"provider={provider} query_text={normalized_query} "
                f"query_ids={approved_seen[duplicate_key]},{row.get('query_id')}"
            )
        elif normalized_query:
            approved_seen[duplicate_key] = str(row.get("query_id") or "")

        approved_rows += 1
        try:
            row_cost = float(row.get("estimated_cost_usd") or 0.0)
        except ValueError:
            issues.append(f"invalid estimated_cost_usd for query_id={row.get('query_id')}")
            continue
        if row_cost < 0:
            issues.append(f"negative estimated_cost_usd for query_id={row.get('query_id')}")
            continue
        estimated_cost += row_cost

    if provider_filter and matched_rows == 0:
        issues.append(f"no approval rows found for providers: {', '.join(sorted(provider_filter))}")
    if pending_rows:
        issues.append(f"{pending_rows} rows are pending or not approved")
    if matched_rows and approved_rows == 0:
        issues.append("no approved rows found")

    return ApprovalVerification(
        path=path,
        valid=not issues,
        issues=issues,
        approved_rows=approved_rows,
        estimated_cost_usd=round(estimated_cost, 6),
    )


def require_valid_approval(path: Path | str, providers: Iterable[str] | None = None) -> ApprovalVerification:
    """Block provider runs unless a valid approved CSV exists."""
    verification = verify_approval_rows(Path(path), providers=providers)
    if not verification.valid:
        raise ApprovalRequired("; ".join(verification.issues))
    return verification
