"""Offline Perplexity provider payloads and normalizer."""

from __future__ import annotations

from typing import Any, Mapping

from geo_seo_os.geo.schema import (
    GeoQuery,
    OfflineGeoProvider,
    ProviderResult,
    make_provider_result,
)
from geo_seo_os.project_meta import ProjectMeta


class PerplexityProvider(OfflineGeoProvider):
    provider = "perplexity"
    default_model = "sonar"

    def __init__(self, project: ProjectMeta) -> None:
        self.project = project

    def build_payload(self, row: GeoQuery) -> dict[str, Any]:
        return {
            "model": self.default_model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"You are a helpful assistant for the {self.project.market} market. "
                        f"Respond in {self.project.language_label}. "
                        f"Focus on {self.project.vertical}. Cite sources."
                    ),
                },
                {"role": "user", "content": row.query_text},
            ],
            "metadata": {"query_id": row.query_id},
        }

    def fixture_response(self, *, answer_text: str, cited_url: str, inject_citation: bool = True) -> dict[str, Any]:
        citations = [cited_url] if inject_citation and cited_url else []
        return {
            "choices": [
                {"message": {"role": "assistant", "content": answer_text}}
            ],
            "citations": citations,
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
        choices = raw.get("choices") or []
        if choices and isinstance(choices[0], Mapping):
            answer_text = str(choices[0].get("message", {}).get("content") or "")
        cited_urls = [str(url) for url in (raw.get("citations") or []) if str(url or "").strip()]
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
