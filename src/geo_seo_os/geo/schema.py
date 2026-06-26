"""Shared GEO provider interfaces and normalized result schemas.

Brand-agnostic: the brand domain is injected at runtime from project config
rather than hard-coded. This lets the same code work for any project.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence
from urllib.parse import urlparse

from geo_seo_os.geo.cost_guard import ProviderCostEstimate, estimate_provider_costs, normalize_provider


@dataclass(frozen=True)
class GeoQuery:
    query_id: str
    query_text: str
    provider: str
    provider_group: str
    status: str = "active"
    query_type: str = "geo_prompt"
    topic_cluster: str = ""
    search_intent: str = ""
    vertical: str = ""
    market: str = "US"
    language_code: str = "en"
    location_name: str = "United States"
    priority: int = 0
    estimated_cost_usd: float = 0.0
    source_dataset: str = ""

    @classmethod
    def from_mapping(cls, row: Mapping[str, object], *, source_dataset: str = "") -> "GeoQuery":
        provider_group = str(row.get("provider_group") or row.get("provider") or "").strip()
        provider = normalize_provider(provider_group)
        return cls(
            query_id=str(row.get("query_id") or "").strip(),
            query_text=str(row.get("query_text") or row.get("keyword") or "").strip(),
            provider=provider,
            provider_group=provider_group,
            status=str(row.get("status") or row.get("approval_status") or "active").strip().lower(),
            query_type=str(row.get("query_type") or row.get("item_type") or "geo_prompt").strip(),
            topic_cluster=str(row.get("topic_cluster") or "").strip(),
            search_intent=str(row.get("search_intent") or "").strip(),
            vertical=str(row.get("vertical") or "").strip(),
            market=str(row.get("market") or "US").strip(),
            language_code=str(row.get("language_code") or "en").strip(),
            location_name=str(row.get("location_name") or "United States").strip(),
            priority=_safe_int(row.get("priority")),
            estimated_cost_usd=_safe_float(row.get("estimated_cost_usd")),
            source_dataset=source_dataset,
        )

    def to_row(self) -> dict[str, object]:
        return {
            "query_id": self.query_id,
            "query_text": self.query_text,
            "provider": self.provider,
            "provider_group": self.provider_group,
            "status": self.status,
            "query_type": self.query_type,
            "topic_cluster": self.topic_cluster,
            "search_intent": self.search_intent,
            "vertical": self.vertical,
            "market": self.market,
            "language_code": self.language_code,
            "location_name": self.location_name,
            "priority": self.priority,
            "estimated_cost_usd": self.estimated_cost_usd,
            "source_dataset": self.source_dataset,
        }


@dataclass(frozen=True)
class ProviderResult:
    provider: str
    query_id: str
    query_text: str
    answer_text: str
    cited_domains: list[str]
    cited_urls: list[str]
    brand_mentioned: bool
    brand_cited: bool
    estimated_cost_usd: float


PROVIDER_NORMALIZED_SCHEMA_VERSION = "v1"
PROVIDER_NORMALIZED_FIELDS = [
    "schema_version",
    "provider",
    "query_id",
    "query_text",
    "answer_text",
    "cited_domains",
    "cited_urls",
    "brand_mentioned",
    "brand_cited",
    "estimated_cost_usd",
]


@dataclass(frozen=True)
class DryRunPlan:
    provider: str
    rows: list[GeoQuery]
    payloads: list[dict[str, Any]]
    estimate: ProviderCostEstimate


class GeoProvider(Protocol):
    provider: str

    def estimate(self, rows: Sequence[GeoQuery]) -> ProviderCostEstimate: ...
    def build_payload(self, row: GeoQuery) -> dict[str, Any]: ...
    def dry_run(self, rows: Sequence[GeoQuery]) -> DryRunPlan: ...
    def normalize_result(
        self, raw: Mapping[str, Any], *, query_id: str, query_text: str,
        estimated_cost_usd: float = 0.0,
    ) -> ProviderResult: ...
    def run(self, rows: Sequence[GeoQuery]) -> None: ...
    def fixture_response(self, *, answer_text: str, cited_url: str, inject_citation: bool = True) -> dict[str, Any]: ...


class OfflineGeoProvider:
    """Base class for safe provider integrations; network execution is absent by design."""

    provider: str

    def estimate(self, rows: Sequence[GeoQuery]) -> ProviderCostEstimate:
        return estimate_provider_costs({self.provider: len(rows)}).providers[self.provider]

    def dry_run(self, rows: Sequence[GeoQuery]) -> DryRunPlan:
        query_rows = list(rows)
        return DryRunPlan(
            provider=self.provider,
            rows=query_rows,
            payloads=[self.build_payload(row) for row in query_rows],
            estimate=self.estimate(query_rows),
        )

    def run(self, rows: Sequence[GeoQuery]) -> None:
        raise RuntimeError("Provider network execution is not implemented; use dry_run or approval placeholder.")


def normalize_domain(url: str) -> str:
    value = str(url or "").strip()
    if not value:
        return ""
    parsed = urlparse(value if "://" in value else f"https://{value}")
    host = parsed.netloc.lower()
    return host[4:] if host.startswith("www.") else host


def make_provider_result(
    *,
    brand_domain: str,
    brand_name: str,
    provider: str,
    query_id: str,
    query_text: str,
    answer_text: str,
    cited_urls: Sequence[str],
    estimated_cost_usd: float,
) -> ProviderResult:
    """Build a normalized ProviderResult using the project's brand domain.

    The brand_domain and brand_name come from project.config, making this
    function reusable across any project.
    """
    urls = [str(url) for url in cited_urls if str(url or "").strip()]
    domains = []
    for url in urls:
        domain = normalize_domain(url)
        if domain and domain not in domains:
            domains.append(domain)
    answer_lower = answer_text.lower()
    brand_domain_lower = brand_domain.lower()
    brand_name_lower = brand_name.lower()
    return ProviderResult(
        provider=provider,
        query_id=query_id,
        query_text=query_text,
        answer_text=answer_text,
        cited_domains=domains,
        cited_urls=urls,
        brand_mentioned=brand_name_lower in answer_lower or brand_domain_lower in answer_lower,
        brand_cited=any(
            domain == brand_domain_lower or domain.endswith(f".{brand_domain_lower}")
            for domain in domains
        ),
        estimated_cost_usd=round(float(estimated_cost_usd or 0.0), 6),
    )


def provider_result_to_row(result: ProviderResult) -> dict[str, object]:
    return {
        "schema_version": PROVIDER_NORMALIZED_SCHEMA_VERSION,
        "provider": result.provider,
        "query_id": result.query_id,
        "query_text": result.query_text,
        "answer_text": result.answer_text,
        "cited_domains": "|".join(result.cited_domains),
        "cited_urls": "|".join(result.cited_urls),
        "brand_mentioned": str(result.brand_mentioned).lower(),
        "brand_cited": str(result.brand_cited).lower(),
        "estimated_cost_usd": f"{result.estimated_cost_usd:.6f}",
    }


def write_provider_results_csv(path: str | Path, results: Sequence[ProviderResult]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = output_path.exists()
    mode = "a" if file_exists else "w"
    with output_path.open(mode, newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=PROVIDER_NORMALIZED_FIELDS)
        if not file_exists:
            writer.writeheader()
        for result in results:
            writer.writerow(provider_result_to_row(result))


def _safe_int(value: object, default: int = 0) -> int:
    try:
        return default if value in (None, "") else int(float(str(value)))
    except (TypeError, ValueError):
        return default


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        return default if value in (None, "") else float(str(value))
    except (TypeError, ValueError):
        return default
