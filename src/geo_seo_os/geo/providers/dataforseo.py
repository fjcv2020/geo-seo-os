"""Offline DataForSEO SERP and AI Mode provider payloads and normalizers.

Two provider classes:
  - DataForSeoSerpProvider: organic SERP payload planning
  - DataForSeoAIProvider: Google AI Mode / AI Overview payload planning
"""

from __future__ import annotations

from typing import Any, Mapping

from geo_seo_os.geo.schema import (
    GeoQuery,
    OfflineGeoProvider,
    ProviderResult,
    make_provider_result,
)
from geo_seo_os.project_meta import ProjectMeta


class DataForSeoSerpProvider(OfflineGeoProvider):
    provider = "dataforseo_serp"

    def __init__(self, project: ProjectMeta) -> None:
        self.project = project

    def build_payload(self, row: GeoQuery) -> dict[str, Any]:
        return {
            "keyword": row.query_text,
            "location_name": row.location_name or self.project.market,
            "language_code": row.language_code or self.project.language_code,
            "device": "desktop",
            "se_domain": "google.com",
            "tag": row.query_id,
        }

    def fixture_response(self, *, answer_text: str, cited_url: str, inject_citation: bool = True) -> dict[str, Any]:
        organic = []
        if inject_citation and cited_url:
            organic.append({"type": "organic", "url": cited_url, "domain": self.project.brand_domain})
        return {"tasks": [{"result": [{"items": organic}]}]}

    def normalize_result(
        self,
        raw: Mapping[str, Any],
        *,
        query_id: str,
        query_text: str,
        estimated_cost_usd: float = 0.0,
    ) -> ProviderResult:
        cited_urls: list[str] = []
        for task in raw.get("tasks") or []:
            for result in task.get("result") or []:
                for item in result.get("items") or []:
                    if isinstance(item, Mapping) and item.get("url"):
                        cited_urls.append(str(item["url"]))
        return make_provider_result(
            brand_domain=self.project.brand_domain,
            brand_name=self.project.brand,
            provider=self.provider,
            query_id=query_id,
            query_text=query_text,
            answer_text=f"SERP results for: {query_text}",
            cited_urls=cited_urls,
            estimated_cost_usd=estimated_cost_usd,
        )


class DataForSeoAIProvider(OfflineGeoProvider):
    provider = "dataforseo_ai_mode"

    def __init__(self, project: ProjectMeta) -> None:
        self.project = project

    def build_payload(self, row: GeoQuery) -> dict[str, Any]:
        return {
            "prompt": row.query_text,
            "location_name": row.location_name or self.project.market,
            "language_code": row.language_code or self.project.language_code,
            "tag": row.query_id,
        }

    def fixture_response(self, *, answer_text: str, cited_url: str, inject_citation: bool = True) -> dict[str, Any]:
        citations = []
        if inject_citation and cited_url:
            citations.append({"url": cited_url, "title": self.project.brand})
        return {
            "tasks": [
                {"result": [{"ai_overview": {"text": answer_text, "citations": citations}}]}
            ]
        }

    def normalize_result(
        self,
        raw: Mapping[str, Any],
        *,
        query_id: str,
        query_text: str,
        estimated_cost_usd: float = 0.0,
    ) -> ProviderResult:
        answer_text = ""
        cited_urls: list[str] = []
        for task in raw.get("tasks") or []:
            for result in task.get("result") or []:
                overview = result.get("ai_overview") or {}
                answer_text = str(overview.get("text") or "")
                for citation in overview.get("citations") or []:
                    if isinstance(citation, Mapping) and citation.get("url"):
                        cited_urls.append(str(citation["url"]))
        return make_provider_result(
            brand_domain=self.project.brand_domain,
            brand_name=self.project.brand,
            provider=self.provider,
            query_id=query_id,
            query_text=query_text,
            answer_text=answer_text,
            cited_urls=cited_urls,
            estimated_cost_usd=estimated_cost_usd,
        )
