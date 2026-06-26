"""Configurable keyword classification for generic SaaS/software projects.

This module replaces the hard-coded Spanish vertical/cluster dictionaries of
the original marketing-OS-v3 source with a configurable system:

* Default keywords are generic English terms that work for any SaaS/software
  project (no vertical baked in).
* Brand terms are derived dynamically from ``settings.project.brand`` and
  ``settings.project.brand_domain`` instead of being hard-coded.
* Vertical and cluster dictionaries can be overridden through the flat
  ``project.config`` file using ``keywords_vertical_<name>`` /
  ``keywords_cluster_<name>`` keys (comma separated terms).

The classifier returns the same classification shape consumed by the keyword
universe scoring pipeline: ``topic_cluster``, ``search_intent``,
``vertical`` and ``funnel_stage``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - import only for type checkers
    from geo_seo_os.config import Settings


# Default generic vertical (industry/sector) keywords (English). These are
# intentionally distinct sector terms so they do not shadow the cluster
# (search-intent) taxonomy. Generic software terms such as "software",
# "platform", "tool", "app" and "api" live in the cluster dictionaries below,
# not here. Override or extend via project.config.
DEFAULT_VERTICAL_KEYWORDS: dict[str, list[str]] = {
    "enterprise": ["enterprise", "corporate", "mid-market"],
    "startup": ["startup", "founder", "venture", "indie", "bootstrapped"],
    "ecommerce": ["ecommerce", "e-commerce", "online store", "shopify"],
    "developer": ["developer", "engineer", "devops", "sdk", "open source"],
    "finance": ["finance", "accounting", "billing", "invoice", "payment", "bookkeeping"],
    "marketing": ["marketing", "advertising", "growth", "campaign"],
    "hr": ["human resources", "payroll", "recruiting", "onboarding", "workforce"],
    "education": ["education", "course", "learning", "training", "lms", "school"],
    "healthcare": ["healthcare", "clinic", "hospital", "medical", "patient"],
}

# Default generic cluster keywords (English). The "brand" cluster is built
# dynamically from project.brand / brand_domain and prepended at runtime.
DEFAULT_CLUSTER_KEYWORDS: dict[str, list[str]] = {
    "pricing": [
        "pricing", "price", "cost", "plans", "subscription",
        "free trial", "discount", "coupon", "lifetime deal",
    ],
    "alternatives": [
        "best", "top", "alternative", "alternatives", "comparison", "compare",
        "vs", "versus", "review", "reviews", "ratings",
    ],
    "competitors": [],
    "features": [
        "features", "integrations", "api", "dashboard", "automation",
        "workflow", "functionality", "capabilities", "use case", "use cases",
    ],
    "software_app": [
        "software", "app", "application", "platform", "system", "solution", "tool",
    ],
    "login": [
        "login", "log in", "sign in", "signin", "signup", "sign up",
        "register", "account",
    ],
    "docs": [
        "docs", "documentation", "api reference", "help center", "support",
        "guide", "guides", "tutorial", "tutorials",
    ],
    "use_cases": [
        "how to", "what is", "why", "example", "examples", "template",
        "templates", "checklist",
    ],
}

# cluster name -> (search_intent, funnel_stage).
DEFAULT_INTENT_MAP: dict[str, tuple[str, str]] = {
    "brand": ("navigational", "BOFU"),
    "login": ("navigational", "BOFU"),
    "pricing": ("transactional", "BOFU"),
    "alternatives": ("transactional", "BOFU"),
    "software_app": ("transactional", "BOFU"),
    "competitors": ("transactional", "BOFU"),
    "sectors": ("transactional", "BOFU"),
    "features": ("informational", "MOFU"),
    "docs": ("informational", "MOFU"),
    "use_cases": ("informational", "MOFU"),
}


def normalize_text(value: object) -> str:
    """Multilingual normalization for matching.

    Folds diacritics/accents via NFKD decomposition (works for any Latin-script
    language), lowercases, collapses whitespace and folds ``ñ`` to ``n``.
    """
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.strip().lower().replace("ñ", "n")
    text = re.sub(r"\s+", " ", text)
    return text


def build_brand_terms(brand: str, brand_domain: str) -> list[str]:
    """Derive brand search-term variations from the project's brand identity.

    Replaces the hard-coded ``["turno digital", "turnodigital"]`` list. Order
    is preserved and duplicates removed.
    """
    terms: list[str] = []
    brand_norm = normalize_text(brand)
    domain_norm = normalize_text(brand_domain)

    if brand_norm:
        terms.append(brand_norm)
        compact = re.sub(r"[^a-z0-9]+", "", brand_norm)
        if compact and compact not in terms:
            terms.append(compact)
        tokens = brand_norm.split()
        if tokens and tokens[0] not in terms:
            terms.append(tokens[0])

    if domain_norm:
        if domain_norm not in terms:
            terms.append(domain_norm)
        spaced = domain_norm.replace(".", " ").replace("-", " ")
        spaced = re.sub(r"\s+", " ", spaced).strip()
        if spaced and spaced not in terms:
            terms.append(spaced)
        root = domain_norm.split(".")[0]
        if root and root not in terms:
            terms.append(root)

    seen: set[str] = set()
    unique: list[str] = []
    for term in terms:
        if term and term not in seen:
            seen.add(term)
            unique.append(term)
    return unique


@dataclass
class KeywordClassifier:
    """Configurable keyword classifier.

    Parameters mirror the dictionaries that were hard-coded in the v3 source.
    Pass custom ``cluster_keywords`` / ``vertical_keywords`` to adapt the
    classifier to any project, or use :meth:`default` /
    :meth:`from_settings` for sensible defaults.
    """

    cluster_keywords: dict[str, list[str]]
    vertical_keywords: dict[str, list[str]]
    brand: str = ""
    brand_domain: str = ""
    intent_map: dict[str, tuple[str, str]] = field(
        default_factory=lambda: dict(DEFAULT_INTENT_MAP)
    )

    @classmethod
    def default(
        cls,
        brand: str = "",
        brand_domain: str = "",
        cluster_keywords: dict[str, list[str]] | None = None,
        vertical_keywords: dict[str, list[str]] | None = None,
    ) -> "KeywordClassifier":
        """Build a classifier with generic English defaults.

        The ``brand`` cluster is derived from ``brand`` / ``brand_domain``.
        """
        clusters = dict(DEFAULT_CLUSTER_KEYWORDS)
        if cluster_keywords:
            clusters.update(cluster_keywords)
        brand_terms = build_brand_terms(brand, brand_domain)
        if brand_terms:
            clusters = {"brand": brand_terms, **clusters}

        vertical = dict(DEFAULT_VERTICAL_KEYWORDS)
        if vertical_keywords:
            vertical.update(vertical_keywords)

        return cls(
            cluster_keywords=clusters,
            vertical_keywords=vertical,
            brand=brand,
            brand_domain=brand_domain,
        )

    @classmethod
    def from_settings(cls, settings: "Settings") -> "KeywordClassifier":
        """Build a classifier from template :class:`Settings`.

        Reads brand/brand_domain from ``settings.project`` and merges any
        ``keywords_vertical_*`` / ``keywords_cluster_*`` overrides found in the
        flat ``project.config`` file.
        """
        overrides = load_keyword_overrides(settings.repo_root)
        return cls.default(
            brand=settings.project.brand,
            brand_domain=settings.project.brand_domain,
            cluster_keywords=overrides["cluster"],
            vertical_keywords=overrides["vertical"],
        )

    def classify(self, query: object) -> dict[str, str]:
        """Classify a query into cluster, intent, vertical and funnel stage."""
        normalized = normalize_text(query)

        vertical = "general"
        for candidate, terms in self.vertical_keywords.items():
            if any(term and term in normalized for term in terms):
                vertical = candidate
                break

        topic_cluster = "generic"
        if vertical != "general":
            # When a vertical is detected, bucket under the generic "sectors"
            # cluster (matches the v3 behaviour where verticals mapped to it).
            topic_cluster = "sectors"
        else:
            for candidate, terms in self.cluster_keywords.items():
                normalized_terms = [normalize_text(term) for term in terms if term]
                if any(term in normalized for term in normalized_terms):
                    topic_cluster = candidate
                    break

        search_intent, funnel_stage = self.intent_map.get(
            topic_cluster, ("informational", "TOFU")
        )
        return {
            "topic_cluster": topic_cluster,
            "search_intent": search_intent,
            "vertical": vertical,
            "funnel_stage": funnel_stage,
        }


def load_keyword_overrides(repo_root: Path | str) -> dict[str, dict[str, list[str]]]:
    """Read keyword overrides from the flat ``project.config`` file.

    Supported keys (comma separated values)::

        keywords_vertical_saas: software, platform, tool
        keywords_cluster_pricing: pricing, cost, plans
    """
    config_path = Path(repo_root) / "project.config"
    result: dict[str, dict[str, list[str]]] = {"vertical": {}, "cluster": {}}
    if not config_path.exists():
        return result

    for raw_line in config_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key.startswith("keywords_vertical_"):
            name = key[len("keywords_vertical_"):].strip()
            if name:
                result["vertical"][name] = _split_terms(value)
        elif key.startswith("keywords_cluster_"):
            name = key[len("keywords_cluster_"):].strip()
            if name:
                result["cluster"][name] = _split_terms(value)
    return result


def _split_terms(value: str) -> list[str]:
    return [term.strip().lower() for term in value.split(",") if term.strip()]
