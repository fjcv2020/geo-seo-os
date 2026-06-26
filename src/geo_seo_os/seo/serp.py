"""Offline SERP planning and DataForSEO result parsing.

Brand-agnostic: the target domain, market defaults, and human-review triggers
are injected from ``settings.project`` (see :mod:`geo_seo_os.config`) or passed
explicitly, rather than hard-coded. This lets the same code drive SERP planning
for any project/market.

Backward-compatible helpers (``safe_int``, ``safe_float``, ``normalize_domain``,
``normalize_lookup_text``, ``requires_human_review_keyword`` and
``read_csv_rows``) are preserved so existing consumers such as
:mod:`geo_seo_os.seo.opportunity` keep working unchanged.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping

from geo_seo_os.config import Settings
from geo_seo_os.geo.cost_guard import require_valid_approval


DATAFORSEO_SERP_ENDPOINT = "https://api.dataforseo.com/v3/serp/google/organic/task_post"

# Common ISO-3166-1 market -> DataForSEO ``location_name`` mapping.
# Markets not listed here fall back to the raw ``market`` label; override
# per-row in your keyword plan when finer control is required.
MARKET_LOCATION_NAMES = {
    "US": "United States",
    "ES": "Spain",
    "GB": "United Kingdom",
    "UK": "United Kingdom",
    "DE": "Germany",
    "FR": "France",
    "IT": "Italy",
    "PT": "Portugal",
    "NL": "Netherlands",
    "CA": "Canada",
    "MX": "Mexico",
    "AR": "Argentina",
    "CO": "Colombia",
    "CL": "Chile",
    "PE": "Peru",
    "BR": "Brazil",
    "AU": "Australia",
}

# Common market -> Google search domain mapping used as the default
# ``se_domain``. Falls back to ``google.com`` for unknown markets.
MARKET_SE_DOMAINS = {
    "US": "google.com",
    "ES": "google.es",
    "GB": "google.co.uk",
    "UK": "google.co.uk",
    "DE": "google.de",
    "FR": "google.fr",
    "IT": "google.it",
    "PT": "google.pt",
    "NL": "google.nl",
    "CA": "google.ca",
    "MX": "google.com.mx",
    "AR": "google.com.ar",
    "CO": "google.com.co",
    "CL": "google.cl",
    "PE": "google.com.pe",
    "BR": "google.com.br",
    "AU": "google.com.au",
}


@dataclass(frozen=True)
class ReviewPolicy:
    """Configurable human-review triggers for SERP keywords.

    Defaults to empty so the template is brand/market neutral: no keyword is
    flagged for human review automatically. Populate ``exact_keywords`` (matched
    against the full normalized query) and ``markers`` (matched against
    individual query tokens) to restore project-specific review behaviour.
    """

    exact_keywords: frozenset[str] = frozenset()
    markers: tuple[str, ...] = ()


DEFAULT_REVIEW_POLICY = ReviewPolicy()


@dataclass(frozen=True)
class SerpDefaults:
    """Default SERP task parameters, derived from project metadata.

    Per-row values in a keyword plan always override these defaults.
    """

    language_code: str = "en"
    location_name: str = "United States"
    se_domain: str = "google.com"
    device: str = "desktop"


def serp_defaults_from_settings(settings: Settings) -> SerpDefaults:
    """Derive SERP task defaults from ``settings.project``."""
    project = settings.project
    market = (project.market or "").strip().upper()
    return SerpDefaults(
        language_code=project.language_code or "en",
        location_name=MARKET_LOCATION_NAMES.get(market, project.market or "United States"),
        se_domain=MARKET_SE_DOMAINS.get(market, "google.com"),
        device="desktop",
    )


@dataclass(frozen=True)
class SerpPlanningResult:
    source_path: Path
    rows: list[dict[str, object]]
    payloads: list[dict[str, object]]
    network_calls: int = 0
    outputs: list[Path] | None = None


def safe_int(value: object, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(str(value))
    except (TypeError, ValueError):
        return default


def normalize_domain(domain: object) -> str:
    value = str(domain or "").lower().strip()
    for prefix in ("https://", "http://"):
        if value.startswith(prefix):
            value = value[len(prefix) :]
    if value.startswith("www."):
        value = value[4:]
    return value.split("/", 1)[0]


def normalize_text(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def normalize_lookup_text(value: object) -> str:
    return " ".join(str(value or "").lower().split())


def requires_human_review_keyword(
    keyword: object,
    *,
    policy: ReviewPolicy | None = None,
) -> bool:
    """Return True when ``keyword`` matches the configured review policy.

    Without a ``policy`` argument this uses :data:`DEFAULT_REVIEW_POLICY`, which
    is empty, so the template is inert unless a policy is supplied. The optional
    keyword-only ``policy`` argument is ignored by callers that pass only the
    keyword (e.g. :mod:`geo_seo_os.seo.opportunity`).
    """
    active = policy or DEFAULT_REVIEW_POLICY
    normalized = normalize_lookup_text(keyword)
    if normalized in active.exact_keywords:
        return True
    return any(marker in normalized.split() for marker in active.markers)


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_dataforseo_serp_tasks(
    keyword_rows: Iterable[Mapping[str, object]],
    *,
    depth: int = 10,
    defaults: SerpDefaults | None = None,
    review_policy: ReviewPolicy | None = None,
) -> list[dict[str, object]]:
    """Build DataForSEO Google Organic task payloads without network calls."""
    base = defaults or SerpDefaults()
    tasks: list[dict[str, object]] = []
    for row in keyword_rows:
        keyword = normalize_text(row.get("keyword") or row.get("query_text"))
        if not keyword:
            continue
        priority = row.get("tracking_priority") or row.get("priority") or ""
        cluster = row.get("topic_cluster") or ""
        review_marker = "|review=human" if requires_human_review_keyword(keyword, policy=review_policy) else ""
        tasks.append(
            {
                "keyword": keyword,
                "language_code": str(row.get("language_code") or base.language_code),
                "location_name": str(row.get("location_name") or base.location_name),
                "se_domain": str(row.get("se_domain") or base.se_domain),
                "device": str(row.get("device") or base.device),
                "depth": int(depth),
                "tag": f"priority={priority}|cluster={cluster}{review_marker}",
            }
        )
    return tasks


def _plan_rows_from_serp_keyword_plan(path: Path, limit: int, defaults: SerpDefaults) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index, row in enumerate(read_csv_rows(path), start=1):
        if len(rows) >= limit:
            break
        keyword = normalize_text(row.get("keyword"))
        if not keyword:
            continue
        rows.append(
            {
                "keyword": keyword,
                "topic_cluster": row.get("topic_cluster") or "",
                "search_intent": row.get("search_intent") or "",
                "vertical": row.get("vertical") or "",
                "impressions": safe_float(row.get("impressions")),
                "clicks": safe_float(row.get("clicks")),
                "avg_position": safe_float(row.get("avg_position")),
                "opportunity_score": safe_float(row.get("opportunity_score")),
                "tracking_priority": safe_int(row.get("tracking_priority"), index),
                "device": row.get("device") or defaults.device,
                "location_name": row.get("location_name") or defaults.location_name,
                "language_code": row.get("language_code") or defaults.language_code,
                "se_domain": row.get("se_domain") or defaults.se_domain,
            }
        )
    return rows


def _plan_rows_from_approval_pack(path: Path, limit: int, defaults: SerpDefaults) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index, row in enumerate(read_csv_rows(path), start=1):
        if len(rows) >= limit:
            break
        provider = row.get("provider") or row.get("provider_group") or ""
        if provider not in {"dataforseo_serp", "organic"}:
            continue
        status = (row.get("approval_status") or "").lower()
        if status != "approved":
            continue
        keyword = normalize_text(row.get("keyword") or row.get("query_text"))
        if not keyword:
            continue
        rows.append(
            {
                "keyword": keyword,
                "topic_cluster": row.get("topic_cluster") or "",
                "search_intent": row.get("search_intent") or "",
                "vertical": row.get("vertical") or "",
                "impressions": safe_float(row.get("impressions")),
                "clicks": safe_float(row.get("clicks")),
                "avg_position": safe_float(row.get("avg_position")),
                "opportunity_score": safe_float(row.get("opportunity_score")),
                "tracking_priority": safe_int(row.get("tracking_priority") or row.get("priority"), index),
                "device": row.get("device") or defaults.device,
                "location_name": row.get("location_name") or defaults.location_name,
                "language_code": row.get("language_code") or defaults.language_code,
                "se_domain": row.get("se_domain") or defaults.se_domain,
            }
        )
    return rows


def build_serp_planning(
    settings: Settings,
    *,
    approval_pack: Path | str | None = None,
    limit: int = 50,
    depth: int = 10,
    review_policy: ReviewPolicy | None = None,
) -> SerpPlanningResult:
    """Build SERP task plan from local processed data or an approval pack."""
    defaults = serp_defaults_from_settings(settings)
    source_path = Path(approval_pack) if approval_pack else settings.data_processed_dir / "serp-keyword-plan.csv"
    if approval_pack:
        repo_root = settings.repo_root.resolve()
        resolved_source = source_path.resolve()
        if repo_root != resolved_source and repo_root not in resolved_source.parents:
            raise ValueError("approval_pack must stay under repo root")
        require_valid_approval(source_path, providers=["dataforseo_serp"])
    if not source_path.exists():
        raise FileNotFoundError(f"missing SERP planning source: {source_path}")

    rows = (
        _plan_rows_from_approval_pack(source_path, limit, defaults)
        if approval_pack
        else _plan_rows_from_serp_keyword_plan(source_path, limit, defaults)
    )
    payloads = build_dataforseo_serp_tasks(rows, depth=depth, defaults=defaults, review_policy=review_policy)
    return SerpPlanningResult(source_path=source_path, rows=rows, payloads=payloads, outputs=[])


def parse_dataforseo_regular_results(
    payload: Mapping[str, object],
    *,
    competitors: Mapping[str, str] | None = None,
    target_domain: str | None = None,
    settings: Settings | None = None,
    collected_at: str | None = None,
) -> list[dict[str, object]]:
    """Parse DataForSEO task_get/regular payloads into ``serp-results`` rows.

    The brand domain is resolved from ``target_domain`` when provided, otherwise
    from ``settings.project.brand_domain``. A row's ``is_brand`` flag is True
    when its domain equals or is a subdomain of the resolved brand domain.
    """
    competitor_lookup = {normalize_domain(domain): name for domain, name in (competitors or {}).items()}
    target = normalize_domain(target_domain or (settings.project.brand_domain if settings else ""))
    timestamp = collected_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    rows: list[dict[str, object]] = []

    for task in payload.get("tasks", []) or []:  # type: ignore[union-attr]
        task_data = task.get("data", {}) if isinstance(task, Mapping) else {}
        for result in task.get("result", []) or []:  # type: ignore[union-attr]
            keyword = result.get("keyword") or task_data.get("keyword") or ""
            device = result.get("device") or task_data.get("device") or ""
            location_name = result.get("location_name") or task_data.get("location_name") or ""
            for item in result.get("items", []) or []:
                domain = normalize_domain(item.get("domain"))
                competitor_name = competitor_lookup.get(domain, "")
                rows.append(
                    {
                        "keyword": str(keyword),
                        "device": str(device),
                        "location_name": str(location_name),
                        "result_type": str(item.get("type") or ""),
                        "rank_group": safe_int(item.get("rank_group")),
                        "rank_absolute": safe_int(item.get("rank_absolute")),
                        "domain": domain,
                        "url": str(item.get("url") or ""),
                        "title": str(item.get("title") or ""),
                        "description": str(item.get("description") or ""),
                        "is_brand": bool(target) and (domain == target or domain.endswith("." + target)),
                        "is_competitor": bool(competitor_name),
                        "competitor_name": competitor_name,
                        "collected_at": timestamp,
                    }
                )
    return rows


def summarize_serp_results(rows: Iterable[Mapping[str, object]]) -> list[dict[str, object]]:
    grouped: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    for row in rows:
        keyword = str(row.get("keyword") or "")
        if keyword:
            grouped[keyword].append(row)

    summaries: list[dict[str, object]] = []
    collected_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    for keyword, keyword_rows in grouped.items():
        ordered = sorted(keyword_rows, key=lambda row: safe_int(row.get("rank_absolute"), 9999))
        brand_rows = [row for row in ordered if bool(row.get("is_brand"))]
        top10 = [row for row in ordered if safe_int(row.get("rank_absolute"), 9999) <= 10]
        competitors: list[str] = []
        domains: list[str] = []
        for row in top10:
            domain = str(row.get("domain") or "")
            if domain and domain not in domains:
                domains.append(domain)
            competitor = str(row.get("competitor_name") or "")
            if competitor and competitor not in competitors:
                competitors.append(competitor)
        summaries.append(
            {
                "keyword": keyword,
                "brand_best_rank": safe_int(brand_rows[0].get("rank_absolute")) if brand_rows else None,
                "brand_url": str(brand_rows[0].get("url") or "") if brand_rows else "",
                "competitors_top10": "; ".join(competitors),
                "top_domains": "; ".join(domains),
                "result_count": len(ordered),
                "collected_at": collected_at,
            }
        )
    return sorted(
        summaries,
        key=lambda row: (row["brand_best_rank"] is None, row["brand_best_rank"] or 9999, row["keyword"]),
    )


def render_serp_plan_json(plan: SerpPlanningResult, *, run_date: str, generated_at: str | None = None) -> str:
    generated = generated_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return json.dumps(
        {
            "schema_version": "v1",
            "workflow": "serp_plan",
            "provider": "dataforseo_serp",
            "endpoint": DATAFORSEO_SERP_ENDPOINT,
            "run_date": run_date,
            "generated_at": generated,
            "mode": "dry_run",
            "network_calls": 0,
            "source_path": plan.source_path.as_posix(),
            "tasks": plan.payloads,
        },
        ensure_ascii=False,
        indent=2,
    )
