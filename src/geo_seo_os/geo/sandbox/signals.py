"""Configurable signal sets for GEO sandbox scoring.

Brand- and vertical-agnostic: the defaults work for any project out of the box,
and every signal set can be overridden per-project via a flat ``signals.config``
file (or extra keys in ``project.config``) using pipe-separated values.

The :class:`SignalsConfig` holds the token lists that the scorer uses to detect
pricing intent, product/vertical relevance, comparison intent, regulatory
intent, citation worthiness, brand prominence and placeholder blockers. None of
these signals are hard-coded for a single market or vertical any more.
"""

from __future__ import annotations

import dataclasses
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from geo_seo_os.project_meta import ProjectMeta


# --------------------------------------------------------------------------- #
# Shared text helpers (used by this module and by service.py)
# --------------------------------------------------------------------------- #
def normalize_text(value: str) -> str:
    """Lowercase and strip combining accents so signals match across markets."""
    normalized = unicodedata.normalize("NFKD", str(value or "").lower())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def truthy(value: str) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "si", "sí"}


# --------------------------------------------------------------------------- #
# Generic defaults (English-leaning, market-agnostic)
# --------------------------------------------------------------------------- #
DEFAULT_PRODUCT_SIGNALS = (
    "software", "platform", "solution", "tool", "tools", "app",
    "features", "service", "services",
)

DEFAULT_PRICING_SIGNALS = (
    "price", "pricing", "cost", "costs", "fee", "fees", "plan", "plans",
    "per month", "/mo", "$/mo", "subscription", "tier", "tiers", "quote",
)

DEFAULT_PRICING_QUERY_SIGNALS = (
    "how much", "price", "pricing", "cost", "costs", "fee", "fees",
    "rate", "rates", "quote", "budget",
)

DEFAULT_COMPARISON_QUERY_SIGNALS = (
    "alternative", "alternatives", "comparison", "compare", "vs", "versus",
    "best", "top", "review", "reviews",
)

DEFAULT_COMPARISON_ANSWER_SIGNALS = (
    "alternative", "alternatives", "comparison", "compare", "vs", "versus",
    "option", "options", "best", "top", "review", "reviews",
)

DEFAULT_LEGAL_QUERY_SIGNALS = (
    "legal", "compliance", "regulation", "regulations", "law", "laws",
    "mandatory", "required", "audit", "gdpr",
)

DEFAULT_LEGAL_ANSWER_SIGNALS = (
    "legal", "compliance", "regulation", "regulations", "law", "laws",
    "mandatory", "required", "statute", "act", "policy", "gdpr",
)

DEFAULT_CURRENCY_SIGNALS = (
    "usd", "$", "dollar", "dollars", "eur", "euros", "€", "gbp", "£",
    "/mo", "/month", "per month", "per user", "per seat",
)

DEFAULT_AUTHORITY_SIGNALS = (
    "gov", ".gov", "official", "regulation", "law", "statute", "act",
    "authority", "policy", "standard",
)

DEFAULT_FEATURE_SIGNALS = (
    "includes", "allows", "enables", "supports", "features", "benefits",
    "plan", "plans", "manages", "offers", "integrates",
)

# Common stopwords for query token extraction. English + Spanish are included
# so the scorer is functional for either language without extra configuration.
DEFAULT_QUERY_STOPWORDS = frozenset({
    # English
    "a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "is", "are",
    "with", "what", "how", "much", "does", "do", "can", "you", "your", "i",
    "we", "this", "that", "best", "top",
    # Spanish
    "un", "una", "unos", "unas", "de", "del", "para", "en", "el", "la", "los",
    "las", "con", "por", "que", "como", "cual", "cuales", "cuanto", "cuesta",
    "es", "son", "mejor", "mejores",
})

# Topic signal requirements: each entry is (query_signals, required_answer_signals).
# If any query signal is present, at least one required answer signal must be too.
DEFAULT_TOPIC_SIGNAL_REQUIREMENTS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("offline", "no internet", "without internet", "disconnected", "on-premise", "on premise"),
        ("offline", "no internet", "without internet", "disconnected", "local", "on-premise"),
    ),
    (
        ("mobile", "app", "ios", "android", "phone"),
        ("mobile", "app", "ios", "android", "phone"),
    ),
)

DEFAULT_PROVIDER_AFFINITY = {
    "perplexity": 10.0,
    "openai_search": 6.0,
    "gemini": 3.0,
    "dataforseo_ai_mode": 5.0,
    "dataforseo_serp": 5.0,
}

# Vertical words that are too generic to be useful as individual signals.
_GENERIC_VERTICAL_WORDS = frozenset({
    "software", "tool", "tools", "platform", "solution", "system", "app",
    "application", "service", "services", "online", "the", "for", "and",
    "of", "with", "best", "top",
})


@dataclasses.dataclass(frozen=True)
class SignalsConfig:
    """Container for all configurable signal sets used by the sandbox scorer."""

    product_signals: tuple[str, ...]
    pricing_signals: tuple[str, ...]
    pricing_query_signals: tuple[str, ...]
    comparison_query_signals: tuple[str, ...]
    comparison_answer_signals: tuple[str, ...]
    legal_query_signals: tuple[str, ...]
    legal_answer_signals: tuple[str, ...]
    currency_signals: tuple[str, ...]
    authority_signals: tuple[str, ...]
    feature_signals: tuple[str, ...]
    query_stopwords: frozenset[str]
    topic_signal_requirements: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...]
    candidate_lift_signals: tuple[str, ...]
    provider_affinity: dict[str, float]

    def with_overrides(self, raw: dict[str, str]) -> "SignalsConfig":
        """Return a copy with any signal set overridden from a flat config map."""
        overrides: dict[str, Any] = {}

        list_fields = (
            "product_signals", "pricing_signals", "pricing_query_signals",
            "comparison_query_signals", "comparison_answer_signals",
            "legal_query_signals", "legal_answer_signals", "currency_signals",
            "authority_signals", "feature_signals", "candidate_lift_signals",
        )
        for key in list_fields:
            value = raw.get(key, "").strip()
            if value:
                overrides[key] = tuple(_parse_pipe_list(value))

        value = raw.get("query_stopwords", "").strip()
        if value:
            overrides["query_stopwords"] = frozenset(_parse_pipe_list(value))

        value = raw.get("provider_affinity", "").strip()
        if value:
            parsed = _parse_provider_affinity(value)
            overrides["provider_affinity"] = {**self.provider_affinity, **parsed}

        value = raw.get("topic_signal_requirements", "").strip()
        if value:
            parsed = _parse_topic_requirements(value)
            if parsed:
                overrides["topic_signal_requirements"] = parsed

        if not overrides:
            return self
        return dataclasses.replace(self, **overrides)


def default_signals() -> SignalsConfig:
    """Build a SignalsConfig with generic, market-agnostic defaults."""
    return SignalsConfig(
        product_signals=DEFAULT_PRODUCT_SIGNALS,
        pricing_signals=DEFAULT_PRICING_SIGNALS,
        pricing_query_signals=DEFAULT_PRICING_QUERY_SIGNALS,
        comparison_query_signals=DEFAULT_COMPARISON_QUERY_SIGNALS,
        comparison_answer_signals=DEFAULT_COMPARISON_ANSWER_SIGNALS,
        legal_query_signals=DEFAULT_LEGAL_QUERY_SIGNALS,
        legal_answer_signals=DEFAULT_LEGAL_ANSWER_SIGNALS,
        currency_signals=DEFAULT_CURRENCY_SIGNALS,
        authority_signals=DEFAULT_AUTHORITY_SIGNALS,
        feature_signals=DEFAULT_FEATURE_SIGNALS,
        query_stopwords=DEFAULT_QUERY_STOPWORDS,
        topic_signal_requirements=DEFAULT_TOPIC_SIGNAL_REQUIREMENTS,
        candidate_lift_signals=DEFAULT_PRODUCT_SIGNALS,
        provider_affinity=dict(DEFAULT_PROVIDER_AFFINITY),
    )


def _brand_tokens(brand: str, brand_domain: str) -> tuple[str, ...]:
    tokens: list[str] = []
    brand_norm = normalize_text(brand)
    domain_norm = (brand_domain or "").strip().lower()
    if brand_norm:
        tokens.append(brand_norm)
    if domain_norm:
        tokens.append(domain_norm)
    return _dedupe(tokens)


def _vertical_tokens(vertical: str) -> tuple[str, ...]:
    """Extract significant (>=4 chars, non-generic) words from the vertical."""
    norm = normalize_text(vertical)
    if not norm:
        return ()
    tokens = [
        word
        for word in norm.split()
        if len(word) >= 4 and word not in _GENERIC_VERTICAL_WORDS
    ]
    return _dedupe(tokens)


def from_project_meta(project: ProjectMeta) -> SignalsConfig:
    """Derive a SignalsConfig from project metadata.

    The brand name/domain and the vertical are folded into the product and
    candidate-lift signal sets so a freshly configured project gets a working,
    brand-aware scorer without manual signal tuning.
    """
    base = default_signals()
    brand_tokens = _brand_tokens(project.brand, project.brand_domain)
    vertical_norm = normalize_text(project.vertical)
    vertical_tokens = _vertical_tokens(project.vertical)

    extra_product = _dedupe([*vertical_tokens, vertical_norm])
    product_signals = _dedupe([*base.product_signals, *extra_product])

    candidate_lift_signals = _dedupe([*brand_tokens, *extra_product])

    return dataclasses.replace(
        base,
        product_signals=tuple(product_signals),
        candidate_lift_signals=tuple(candidate_lift_signals),
    )


def load_signals_config(repo_root: Path, project: ProjectMeta) -> SignalsConfig:
    """Load signals, deriving defaults from the project and applying overrides.

    Overrides are read from a dedicated ``signals.config`` file if present,
    otherwise from extra keys in the shared ``project.config`` file. Both use
    the same flat ``key: value`` format with pipe-separated lists.
    """
    config = from_project_meta(project)

    signals_path = repo_root / "signals.config"
    path = signals_path if signals_path.exists() else repo_root / "project.config"
    if not path.exists():
        return config

    raw = _read_flat_config(path)
    return config.with_overrides(raw)


# --------------------------------------------------------------------------- #
# Config parsing helpers
# --------------------------------------------------------------------------- #
def _read_flat_config(path: Path) -> dict[str, str]:
    raw: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        raw[key.strip()] = value.strip()
    return raw


def _parse_pipe_list(value: str) -> tuple[str, ...]:
    items: list[str] = []
    for raw_item in value.split("|"):
        item = normalize_text(raw_item.strip())
        if item:
            items.append(item)
    return tuple(items)


def _parse_provider_affinity(value: str) -> dict[str, float]:
    parsed: dict[str, float] = {}
    for raw_pair in value.split("|"):
        pair = raw_pair.strip()
        if ":" not in pair:
            continue
        name, amount = pair.split(":", 1)
        name = name.strip().lower()
        try:
            parsed[name] = float(amount.strip())
        except ValueError:
            continue
    return parsed


_TOPIC_REQUIREMENT_RE = re.compile(r"=>|->|::")


def _parse_topic_requirements(value: str) -> tuple[tuple[tuple[str, ...], tuple[str, ...]], ...]:
    """Parse topic signal requirements.

    Two accepted forms:

    * JSON array of objects, e.g. ``[{"query": ["a","b"], "answer": ["c"]}]``
    * Compact text: requirements separated by ``;;`` and query/answer split by
      ``=>`` with individual signals comma-separated, e.g.
      ``offline,no internet=>offline,local;; legal,law=>legal,law``
    """
    stripped = value.strip()
    if stripped.startswith("["):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            return ()
        result: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
        for entry in data:
            if not isinstance(entry, dict):
                continue
            query = tuple(_parse_inline_list(entry.get("query")))
            answer = tuple(_parse_inline_list(entry.get("answer")))
            if query:
                result.append((query, answer))
        return tuple(result)

    result = []
    for chunk in stripped.split(";;"):
        chunk = chunk.strip()
        if not chunk:
            continue
        if _TOPIC_REQUIREMENT_RE.search(chunk):
            parts = _TOPIC_REQUIREMENT_RE.split(chunk, maxsplit=1)
        else:
            parts = chunk.split("|", 1) if "|" in chunk else [chunk]
        if len(parts) != 2:
            continue
        query = tuple(_parse_inline_list(parts[0]))
        answer = tuple(_parse_inline_list(parts[1]))
        if query:
            result.append((query, answer))
    return tuple(result)


def _parse_inline_list(value: Any) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)):
        items = value
    else:
        items = str(value or "").split(",")
    parsed: list[str] = []
    for raw_item in items:
        item = normalize_text(str(raw_item).strip())
        if item:
            parsed.append(item)
    return tuple(parsed)


def _dedupe(items: list[str]) -> tuple[str, ...]:
    """Preserve order while removing empty/duplicate strings."""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        item = (item or "").strip()
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return tuple(result)
