"""Offline OpenAI Search provider payloads and normalizer."""

from __future__ import annotations

from typing import Any, Mapping

from geo_seo_os.geo.schema import (
    GeoQuery,
    OfflineGeoProvider,
    ProviderResult,
    make_provider_result,
)
from geo_seo_os.project_meta import ProjectMeta


class OpenAISearchProvider(OfflineGeoProvider):
    provider = "openai_search"
    default_model = "gpt-4o-mini-search-preview"

    def __init__(self, project: ProjectMeta) -> None:
        self.project = project

    def build_payload(self, row: GeoQuery) -> dict[str, Any]:
        return {
            "model": self.default_model,
            "tools": [{"type": "web_search_preview"}],
            "input": (
                f"Respond in {self.project.language_label} for the "
                f"{self.project.market} market about {self.project.vertical}. "
                f"Cite sources when possible. Prompt: {row.query_text}"
            ),
            "metadata": {"query_id": row.query_id, "market": row.market},
        }

    def fixture_response(self, *, answer_text: str, cited_url: str, inject_citation: bool = True) -> dict[str, Any]:
        citation_url = str(cited_url or "").strip()
        annotations = []
        if inject_citation and citation_url:
            annotations.append({"type": "url_citation", "url": citation_url, "title": self.project.brand})
        return {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": answer_text,
                            "annotations": annotations,
                        }
                    ],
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
        text_parts: list[Mapping[str, Any]] = []
        for item in raw.get("output", []) or []:
            if not isinstance(item, Mapping) or item.get("type") != "message":
                continue
            for content in item.get("content", []) or []:
                if isinstance(content, Mapping) and content.get("type") in {"output_text", "text"}:
                    text_parts.append(content)
        answer_text = "\n".join(str(part.get("text") or "") for part in text_parts).strip()
        cited_urls: list[str] = []
        for part in text_parts:
            for annotation in part.get("annotations", []) or []:
                if isinstance(annotation, Mapping) and annotation.get("type") == "url_citation":
                    cited_urls.append(str(annotation.get("url") or ""))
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
