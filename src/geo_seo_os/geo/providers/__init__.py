"""Provider registry for safe offline GEO planning.

Providers are constructed with project metadata (brand, domain, market, language)
so the same code works for any project without hard-coded brand references.
"""

from __future__ import annotations

from geo_seo_os.geo.cost_guard import normalize_provider
from geo_seo_os.geo.schema import GeoProvider
from geo_seo_os.project_meta import ProjectMeta
from geo_seo_os.geo.providers.dataforseo import DataForSeoAIProvider, DataForSeoSerpProvider
from geo_seo_os.geo.providers.gemini import GeminiProvider
from geo_seo_os.geo.providers.openai_search import OpenAISearchProvider
from geo_seo_os.geo.providers.perplexity import PerplexityProvider


def build_providers(project: ProjectMeta) -> dict[str, GeoProvider]:
    """Build all providers configured for a specific project."""
    return {
        "openai_search": OpenAISearchProvider(project),
        "perplexity": PerplexityProvider(project),
        "gemini": GeminiProvider(project),
        "dataforseo_ai_mode": DataForSeoAIProvider(project),
        "dataforseo_serp": DataForSeoSerpProvider(project),
    }


def get_provider(provider: str, project: ProjectMeta) -> GeoProvider:
    normalized = normalize_provider(provider)
    providers = build_providers(project)
    if normalized not in providers:
        raise ValueError(f"Provider is not implemented for GEO dry-run: {provider}")
    return providers[normalized]
