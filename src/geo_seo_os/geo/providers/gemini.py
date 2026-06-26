"""Offline Gemini Grounding provider payloads and normalizer."""

from __future__ import annotations

from typing import Any, Mapping

from geo_seo_os.geo.schema import (
    GeoQuery,
    OfflineGeoProvider,
    ProviderResult,
    make_provider_result,
)
from geo_seo_os.project_meta import ProjectMeta


class GeminiProvider(OfflineGeoProvider):
    provider = "gemini"
    default_model = "gemini-2.0-flash"

    def __init__(self, project: ProjectMeta) -> None:
        self.project = project

    def build_payload(self, row: GeoQuery) -> dict[str, Any]:
        return {
            "model": self.default_model,
            "contents": [{"role": "user", "parts": [{"text": row.query_text}]}],
            "system_instruction": {
                "parts": [
                    {
                        "text": (
                            f"Respond in {self.project.language_label} for the "
                            f"{self.project.market} market about {self.project.vertical}. "
                            "Cite sources when possible."
                        )
                    }
                ]
            },
            "tools": [{"google_search": {}}],
            "metadata": {"query_id": row.query_id},
        }

    def fixture_response(self, *, answer_text: str, cited_url: str, inject_citation: bool = True) -> dict[str, Any]:
        grounding_chunks = []
        if inject_citation and cited_url:
            grounding_chunks.append({"web": {"uri": cited_url, "title": self.project.brand}})
        return {
            "candidates": [
                {
                    "content": {"parts": [{"text": answer_text}]},
                    "groundingMetadata": {"groundingChunks": grounding_chunks},
                }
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
        candidates = raw.get("candidates") or []
        if candidates and isinstance(candidates[0], Mapping):
            parts = candidates[0].get("content", {}).get("parts") or []
            answer_text = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, Mapping))
        grounding = candidates[0].get("groundingMetadata", {}) if candidates else {}
        cited_urls = [
            str(chunk.get("web", {}).get("uri") or "")
            for chunk in (grounding.get("groundingChunks") or [])
            if isinstance(chunk, Mapping)
        ]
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
