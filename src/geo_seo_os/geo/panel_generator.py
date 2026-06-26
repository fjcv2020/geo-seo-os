"""Automatic GEO query panel generator.

Takes keywords from the keyword universe and generates GEO prompts suitable
for LLM providers. This is the process the v3 lacked: instead of manually
curating prompts, this module derives them from scored keywords.

The generator creates prompts by intent type:
  - commercial: "best {vertical} for {cluster}"
  - comparison: "{vertical} comparison" / "alternatives to {competitor}"
  - informational: "how to {intent} with {vertical}"
  - local: "{vertical} in {location}"

Each prompt is assigned to multiple providers for cross-provider comparison.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Iterable, Sequence

from geo_seo_os.config import Settings
from geo_seo_os.geo.cost_guard import estimate_provider_costs


GEO_PANEL_FIELDS = [
    "query_id",
    "query_text",
    "provider",
    "provider_group",
    "status",
    "query_type",
    "topic_cluster",
    "search_intent",
    "vertical",
    "market",
    "language_code",
    "location_name",
    "priority",
    "estimated_cost_usd",
    "source_keyword",
    "generation_method",
]

DEFAULT_PROVIDERS = ("openai_search", "perplexity", "gemini")

PROMPT_TEMPLATES = {
    "commercial": [
        "best {vertical} {year}",
        "top {vertical} tools",
        "{vertical} recommendations",
        "{vertical} for small business",
    ],
    "comparison": [
        "{vertical} comparison",
        "best {vertical} alternatives",
        "{vertical} vs competitors",
    ],
    "informational": [
        "how does {vertical} work",
        "what is {vertical}",
        "{vertical} guide",
    ],
    "pricing": [
        "how much does {vertical} cost",
        "{vertical} pricing",
        "cheapest {vertical}",
    ],
    "brand": [
        "is {brand} good for {vertical}",
        "{brand} review",
    ],
}


@dataclass(frozen=True)
class GeoPanelResult:
    prompts: list[dict[str, object]]
    outputs: list[Path] = field(default_factory=list)
    total_estimated_cost: float = 0.0


def _normalize_vertical(vertical: str) -> str:
    return vertical.strip().lower().replace("_", " ")


def generate_prompts(
    settings: Settings,
    keywords: Sequence[dict[str, object]] | None = None,
    *,
    providers: Sequence[str] = DEFAULT_PROVIDERS,
    max_per_intent: int = 10,
    year: str = str(date.today().year),
) -> list[dict[str, object]]:
    """Generate GEO prompts from keywords or project config defaults."""
    project = settings.project
    vertical = _normalize_vertical(project.vertical)

    # If no keywords provided, use default templates with the project vertical
    if not keywords:
        keywords = []

    # Group keywords by intent
    by_intent: dict[str, list[str]] = {}
    for kw in keywords:
        intent = str(kw.get("search_intent") or "informational")
        query = str(kw.get("query") or kw.get("query_text") or "").strip()
        if query and len(query) > 3:
            by_intent.setdefault(intent, []).append(query)

    # Also generate template-based prompts
    template_prompts: list[tuple[str, str]] = []
    for intent, templates in PROMPT_TEMPLATES.items():
        for template in templates:
            prompt_text = template.format(
                vertical=vertical,
                brand=project.brand,
                year=year,
            )
            template_prompts.append((intent, prompt_text))

    # Build unique prompt set
    seen: set[str] = set()
    all_prompts: list[tuple[str, str, str]] = []

    # Add keyword-derived prompts first (higher priority)
    for intent, queries in sorted(by_intent.items()):
        for query in queries[:max_per_intent]:
            normalized = query.strip().lower()
            if normalized not in seen:
                seen.add(normalized)
                cluster = ""
                for kw in keywords:
                    if str(kw.get("query") or "").strip().lower() == normalized:
                        cluster = str(kw.get("topic_cluster") or "")
                        break
                all_prompts.append((intent, query, cluster))

    # Add template prompts
    for intent, prompt_text in template_prompts:
        normalized = prompt_text.strip().lower()
        if normalized not in seen:
            seen.add(normalized)
            all_prompts.append((intent, prompt_text, "generated"))

    # Expand across providers
    prompts: list[dict[str, object]] = []
    for idx, (intent, prompt_text, cluster) in enumerate(all_prompts):
        prompt_id = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()[:12]
        for provider in providers:
            prompts.append({
                "query_id": f"geo-{prompt_id}-{provider}",
                "query_text": prompt_text,
                "provider": provider,
                "provider_group": provider,
                "status": "active",
                "query_type": "geo_prompt",
                "topic_cluster": cluster or intent,
                "search_intent": intent,
                "vertical": vertical,
                "market": project.market,
                "language_code": project.language_code,
                "location_name": project.market,
                "priority": 10 if intent in ("commercial", "pricing") else 5,
                "estimated_cost_usd": _provider_cost(provider),
                "source_keyword": "template" if cluster == "generated" else prompt_text,
                "generation_method": "auto_template" if cluster == "generated" else "keyword_derived",
            })

    return prompts


def _provider_cost(provider: str) -> str:
    costs = {"openai_search": "0.010000", "perplexity": "0.001000", "gemini": "0.000000"}
    return costs.get(provider, "0.001000")


def build_geo_panel(
    settings: Settings,
    keywords: Sequence[dict[str, object]] | None = None,
    *,
    write_data: bool = False,
    providers: Sequence[str] = DEFAULT_PROVIDERS,
    max_per_intent: int = 10,
) -> GeoPanelResult:
    """Generate GEO panel prompts and optionally write to CSV."""
    prompts = generate_prompts(
        settings, keywords, providers=providers, max_per_intent=max_per_intent
    )

    outputs: list[Path] = []
    if write_data:
        panel_path = settings.data_processed_dir / "geo-query-panel.csv"
        panel_path.parent.mkdir(parents=True, exist_ok=True)
        with panel_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=GEO_PANEL_FIELDS)
            writer.writeheader()
            writer.writerows(prompts)
        outputs.append(panel_path)

    # Estimate cost
    provider_counts: dict[str, int] = {}
    for p in prompts:
        provider = str(p["provider"])
        provider_counts[provider] = provider_counts.get(provider, 0) + 1
    estimate = estimate_provider_costs(provider_counts)

    return GeoPanelResult(
        prompts=prompts,
        outputs=outputs,
        total_estimated_cost=estimate.total_cost_usd,
    )
