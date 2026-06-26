"""Unified SEO/GEO opportunity scoring from governed CSV datasets.

This is a brand-agnostic port of the opportunity scorer. The brand domain and
the list of sensitive (e.g. legal/compliance) terms are read from the project
configuration (``settings.project.brand_domain`` and
``settings.project.sensitive_terms``) instead of being hard-coded, so the same
algorithm serves any brand, market or vertical.

All scoring here is offline: it reads curated CSV inputs under
``data/processed/`` and writes opportunity/cluster outputs plus an evidence
manifest. No paid provider APIs are called.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from geo_seo_os.config import Settings
from geo_seo_os.reporting.manifests import write_run_manifest
from geo_seo_os.seo.serp import (
    normalize_domain,
    requires_human_review_keyword,
    safe_float,
    safe_int,
)


REQUIRED_SCORING_INPUTS = (
    "serp-keyword-plan.csv",
    "serp-results.csv",
    "serp-domain-review.csv",
    "keyword-universe.csv",
    "geo-query-panel.csv",
    "llm-aio-domain-overlap.csv",
)

OPPORTUNITY_FIELDNAMES = [
    "keyword_or_prompt",
    "topic_cluster",
    "search_intent",
    "vertical",
    "impressions",
    "seo_score",
    "brand_best_rank",
    "brand_url",
    "competitor_count_top10",
    "seo_recommended_action",
    "brand_mentioned",
    "brand_cited",
    "geo_provider_count",
    "geo_providers",
    "competitor_citation_domains",
    "competitor_citation_count",
    "brand_citation_count",
    "geo_score",
    "competitor_pressure_score",
    "pain_relevance_score",
    "product_fit_score",
    "risk_penalty",
    "unified_score",
    "recommended_action",
]

CLUSTER_FIELDNAMES = [
    "cluster_key",
    "keyword_count",
    "avg_unified_score",
    "top_keyword",
    "recommended_actions",
]


@dataclass(frozen=True)
class OpportunityScoringResult:
    rows: list[dict[str, object]]
    clusters: list[dict[str, object]]
    outputs: list[Path]
    manifest: Path | None = None


def normalize_text(value: object) -> str:
    return " ".join(str(value or "").lower().split())


def truthy(value: object) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "si", "sí"}


def _serp_join_key(keyword: object, device: object, location_name: object) -> tuple[str, str, str]:
    return (
        normalize_text(keyword),
        normalize_text(device or "desktop"),
        normalize_text(location_name or "Spain"),
    )


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict[str, object]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def validate_required_scoring_inputs(settings: Settings) -> None:
    missing = [
        f"data/processed/{name}"
        for name in REQUIRED_SCORING_INPUTS
        if not (settings.data_processed_dir / name).exists()
    ]
    if missing:
        raise FileNotFoundError(f"missing required scoring inputs: {', '.join(missing)}")


def _is_brand_domain(domain: object, brand_domain: str) -> bool:
    target = normalize_domain(brand_domain)
    if not target:
        return False
    normalized = normalize_domain(domain)
    return normalized == target or normalized.endswith("." + target)


def _is_sensitive_risk(row: Mapping[str, object], sensitive_terms: Sequence[str]) -> bool:
    if not sensitive_terms:
        return False
    haystack = normalize_text(
        f"{row.get('keyword_or_prompt', '')} {row.get('topic_cluster', '')} {row.get('vertical', '')}"
    )
    return any(normalize_text(term) in haystack for term in sensitive_terms)


def _domain_review(settings: Settings) -> dict[str, dict[str, object]]:
    review: dict[str, dict[str, object]] = {}
    for row in _read_csv(settings.data_processed_dir / "serp-domain-review.csv"):
        domain = normalize_domain(row.get("domain"))
        if not domain:
            continue
        review[domain] = {
            "entity_name": row.get("entity_name") or "",
            "is_priority_competitor": truthy(row.get("is_priority_competitor")),
            "serp_category": row.get("serp_category") or "",
        }
    return review


def _keyword_universe(settings: Settings) -> dict[str, dict[str, object]]:
    universe: dict[str, dict[str, object]] = {}
    for row in _read_csv(settings.data_processed_dir / "keyword-universe.csv"):
        key = normalize_text(row.get("query"))
        if not key:
            continue
        existing = universe.get(key, {})
        if safe_float(row.get("impressions")) >= safe_float(existing.get("impressions")):
            universe[key] = {
                "page": row.get("page") or "",
                "page_path": row.get("page_path") or "",
                "brand_mentioned": truthy(row.get("brand_present_geo")),
                "brand_cited": truthy(row.get("brand_cited_geo")),
                "geo_gap": truthy(row.get("geo_gap")),
                "geo_competitors": row.get("geo_competitors") or "",
                "impressions": safe_float(row.get("impressions")),
            }
    return universe


def _geo_panel(settings: Settings) -> dict[str, dict[str, object]]:
    panel: dict[str, dict[str, object]] = {}
    for row in _read_csv(settings.data_processed_dir / "geo-query-panel.csv"):
        if row.get("status") and row.get("status") != "active":
            continue
        key = normalize_text(row.get("query_text"))
        if not key:
            continue
        item = panel.setdefault(key, {"providers": set(), "topic_cluster": "", "search_intent": "", "vertical": ""})
        provider = row.get("provider_group") or ""
        if provider:
            item["providers"].add(provider)  # type: ignore[union-attr]
        for field in ("topic_cluster", "search_intent", "vertical"):
            if row.get(field) and not item.get(field):
                item[field] = row.get(field) or ""
    return panel


def _citation_totals(settings: Settings) -> dict[str, int]:
    totals: dict[str, int] = {}
    for row in _read_csv(settings.data_processed_dir / "llm-aio-domain-overlap.csv"):
        domain = normalize_domain(row.get("domain"))
        if domain:
            totals[domain] = safe_int(row.get("llm_citations_total"))
    return totals


def _serp_stats(settings: Settings) -> dict[tuple[str, str, str], dict[str, object]]:
    review = _domain_review(settings)
    brand_domain = settings.project.brand_domain
    stats: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in _read_csv(settings.data_processed_dir / "serp-results.csv"):
        if not normalize_text(row.get("keyword")):
            continue
        key = _serp_join_key(row.get("keyword"), row.get("device"), row.get("location_name"))
        item = stats.setdefault(
            key,
            {
                "brand_best_rank": None,
                "brand_url": "",
                "competitor_domains_top10": set(),
                "competitor_names_top10": set(),
                "top_domains": set(),
            },
        )
        rank = safe_int(row.get("rank_absolute"), 9999)
        domain = normalize_domain(row.get("domain"))
        if rank <= 10 and domain:
            item["top_domains"].add(domain)  # type: ignore[union-attr]

        if truthy(row.get("is_brand")) or _is_brand_domain(domain, brand_domain):
            current = item.get("brand_best_rank")
            if current in (None, "") or rank < safe_int(current, 9999):
                item["brand_best_rank"] = rank
                item["brand_url"] = row.get("url") or ""
            continue

        review_item = review.get(domain, {})
        is_competitor = truthy(row.get("is_competitor")) or bool(review_item.get("is_priority_competitor"))
        if rank <= 10 and is_competitor:
            item["competitor_domains_top10"].add(domain)  # type: ignore[union-attr]
            competitor_name = row.get("competitor_name") or review_item.get("entity_name") or domain
            item["competitor_names_top10"].add(str(competitor_name))  # type: ignore[union-attr]
    return stats


def _score_seo(row: Mapping[str, object]) -> float:
    impressions = max(safe_float(row.get("impressions")), 0.0)
    brand_rank = row.get("brand_best_rank")
    competitor_count = max(safe_int(row.get("competitor_count_top10")), 0)
    intent = str(row.get("search_intent") or "")
    v1_score = max(safe_float(row.get("opportunity_score_v1")), 0.0)

    demand_score = min(math.log10(impressions + 1) * 12, 35)
    if brand_rank in (None, ""):
        serp_gap_score = 30
        quick_win_score = 0
    else:
        rank = safe_float(brand_rank, 100.0)
        if rank <= 3:
            serp_gap_score = 0
            quick_win_score = 0
        elif rank <= 10:
            serp_gap_score = 12
            quick_win_score = 12
        elif rank <= 20:
            serp_gap_score = 22
            quick_win_score = 8
        else:
            serp_gap_score = 28
            quick_win_score = 0

    intent_score = {
        "transaccional": 18,
        "comparativa": 16,
        "informacional": 9,
        "navegacional": 0,
    }.get(intent, 7)
    pressure_score = min(competitor_count * 4, 16)
    return round(demand_score + serp_gap_score + intent_score + pressure_score + quick_win_score + min(v1_score / 10, 10), 2)


def _seo_action(row: Mapping[str, object]) -> str:
    brand_rank = row.get("brand_best_rank")
    brand_url = str(row.get("brand_url") or "")
    topic_cluster = str(row.get("topic_cluster") or "")
    search_intent = str(row.get("search_intent") or "")
    if topic_cluster == "legal" and brand_rank not in (None, "") and safe_float(brand_rank) > 10:
        return "reforzar_contenido_legal"
    if brand_rank not in (None, "") and 4 <= safe_float(brand_rank) <= 15:
        return "optimizar_quick_win"
    if not brand_url:
        return "crear_pagina_o_cluster" if search_intent == "transaccional" else "crear_o_reforzar_contenido"
    return "mantener_y_monitorizar"


def _score_unified(
    row: dict[str, object],
    *,
    owned_url: str,
    sensitive_terms: Sequence[str],
) -> dict[str, object]:
    seo_score = min(safe_float(row.get("seo_score")), 100.0)
    competitor_citations = safe_int(row.get("competitor_citation_count"))
    competitor_top10 = safe_int(row.get("competitor_count_top10"))
    brand_best_rank = row.get("brand_best_rank")

    geo_gap = 0
    if not bool(row.get("brand_mentioned")):
        geo_gap += 18
    if not bool(row.get("brand_cited")):
        geo_gap += 18
    geo_gap += min(competitor_citations * 4, 18)

    if brand_best_rank in (None, ""):
        seo_gap = 16
    elif safe_float(brand_best_rank) <= 3:
        seo_gap = 0
    elif safe_float(brand_best_rank) <= 10:
        seo_gap = 6
    else:
        seo_gap = 12

    competitor_pressure = min((competitor_top10 * 5) + (competitor_citations * 6), 40)
    pain_relevance = {
        "transaccional": 18,
        "comparativa": 17,
        "informacional": 10,
        "navegacional": 2,
    }.get(str(row.get("search_intent") or ""), 9)

    if str(row.get("topic_cluster") or "") == "marca":
        product_fit = 4
    elif not row.get("brand_url") and not owned_url:
        product_fit = 16
    elif not row.get("brand_url") and owned_url:
        product_fit = 12
    elif safe_float(brand_best_rank, 99) > 10:
        product_fit = 10
    else:
        product_fit = 6

    needs_human_review = requires_human_review_keyword(row.get("keyword_or_prompt"))
    risk_penalty = 12 if _is_sensitive_risk(row, sensitive_terms) else 0
    if needs_human_review:
        risk_penalty = max(risk_penalty, 60)
    unified = (
        seo_score * 0.35
        + geo_gap * 0.9
        + seo_gap
        + competitor_pressure * 0.7
        + pain_relevance
        + product_fit
        - risk_penalty
    )
    row.update(
        {
            "geo_score": round(geo_gap, 2),
            "competitor_pressure_score": round(competitor_pressure, 2),
            "pain_relevance_score": round(pain_relevance, 2),
            "product_fit_score": round(product_fit, 2),
            "risk_penalty": round(risk_penalty, 2),
            "unified_score": round(min(max(unified, 0.0), 35.0 if needs_human_review else 100.0), 2),
        }
    )
    row["recommended_action"] = "pausar_revision_humana" if needs_human_review else _recommend_unified(row, sensitive_terms)
    return row


def _recommend_unified(row: Mapping[str, object], sensitive_terms: Sequence[str]) -> str:
    if _is_sensitive_risk(row, sensitive_terms):
        return "crear_asset_citable" if not bool(row.get("brand_cited")) else "validar_claim_producto"
    if not bool(row.get("brand_cited")) and safe_int(row.get("competitor_citation_count")):
        return "crear_asset_citable"
    if row.get("brand_best_rank") in (None, "") or safe_float(row.get("brand_best_rank"), 99) > 10:
        return "crear_o_reforzar_cluster_seo"
    if safe_float(row.get("brand_best_rank"), 99) <= 10 and not bool(row.get("brand_cited")):
        return "optimizar_para_citas_llm"
    return "monitorizar"


def build_unified_rows(settings: Settings) -> list[dict[str, object]]:
    serp = _serp_stats(settings)
    universe = _keyword_universe(settings)
    panel = _geo_panel(settings)
    citations = _citation_totals(settings)
    sensitive_terms = settings.project.sensitive_terms
    keys_seen: set[str] = set()
    rows: list[dict[str, object]] = []

    for plan_row in _read_csv(settings.data_processed_dir / "serp-keyword-plan.csv"):
        key = normalize_text(plan_row.get("keyword"))
        if not key:
            continue
        keys_seen.add(key)
        serp_item = serp.get(_serp_join_key(plan_row.get("keyword"), plan_row.get("device"), plan_row.get("location_name")), {})
        universe_item = universe.get(key, {})
        panel_item = panel.get(key, {})
        competitor_domains = sorted(serp_item.get("competitor_domains_top10", set()))  # type: ignore[arg-type]
        cited_domains = [domain for domain in competitor_domains if safe_int(citations.get(domain))]  # type: ignore[arg-type]
        competitor_citation_count = sum(safe_int(citations.get(domain)) for domain in cited_domains)  # type: ignore[arg-type]
        providers = sorted(panel_item.get("providers", set()))  # type: ignore[arg-type]

        base: dict[str, object] = {
            "keyword_or_prompt": plan_row.get("keyword") or key,
            "topic_cluster": plan_row.get("topic_cluster") or panel_item.get("topic_cluster") or "",
            "search_intent": plan_row.get("search_intent") or panel_item.get("search_intent") or "",
            "vertical": plan_row.get("vertical") or panel_item.get("vertical") or "",
            "impressions": safe_float(plan_row.get("impressions") or universe_item.get("impressions")),
            "brand_best_rank": serp_item.get("brand_best_rank"),
            "brand_url": serp_item.get("brand_url") or "",
            "competitor_count_top10": len(competitor_domains),
            "brand_mentioned": bool(universe_item.get("brand_mentioned", False)),
            "brand_cited": bool(universe_item.get("brand_cited", False)),
            "geo_provider_count": len(providers),
            "geo_providers": "; ".join(providers),
            "competitor_citation_domains": "; ".join(cited_domains),
            "competitor_citation_count": competitor_citation_count,
            "brand_citation_count": 0,
            "opportunity_score_v1": safe_float(plan_row.get("opportunity_score")),
        }
        base["seo_score"] = _score_seo(base)
        base["seo_recommended_action"] = _seo_action(base)
        rows.append(
            _score_unified(
                base,
                owned_url=str(universe_item.get("page") or universe_item.get("page_path") or ""),
                sensitive_terms=sensitive_terms,
            )
        )

    for key, panel_item in panel.items():
        if key in keys_seen:
            continue
        providers = sorted(panel_item.get("providers", set()))  # type: ignore[arg-type]
        base = {
            "keyword_or_prompt": key,
            "topic_cluster": panel_item.get("topic_cluster") or "",
            "search_intent": panel_item.get("search_intent") or "",
            "vertical": panel_item.get("vertical") or "",
            "impressions": 0.0,
            "seo_score": 0.0,
            "brand_best_rank": None,
            "brand_url": "",
            "competitor_count_top10": 0,
            "seo_recommended_action": "",
            "brand_mentioned": False,
            "brand_cited": False,
            "geo_provider_count": len(providers),
            "geo_providers": "; ".join(providers),
            "competitor_citation_domains": "",
            "competitor_citation_count": 0,
            "brand_citation_count": 0,
        }
        rows.append(_score_unified(base, owned_url="", sensitive_terms=sensitive_terms))

    return sorted(rows, key=lambda row: (-safe_float(row.get("unified_score")), str(row.get("keyword_or_prompt") or "")))


def aggregate_unified_clusters(rows: Iterable[Mapping[str, object]]) -> list[dict[str, object]]:
    groups: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    for row in rows:
        key = "|".join(
            [
                str(row.get("topic_cluster") or "sin_cluster"),
                str(row.get("search_intent") or "sin_intent"),
                str(row.get("vertical") or "sin_vertical"),
            ]
        )
        groups[key].append(row)

    clusters: list[dict[str, object]] = []
    for key, items in groups.items():
        ordered = sorted(items, key=lambda row: -safe_float(row.get("unified_score")))
        actions = sorted({str(row.get("recommended_action") or "") for row in ordered if row.get("recommended_action")})
        clusters.append(
            {
                "cluster_key": key,
                "keyword_count": len(items),
                "avg_unified_score": round(
                    sum(safe_float(row.get("unified_score")) for row in items) / max(len(items), 1),
                    2,
                ),
                "top_keyword": str(ordered[0].get("keyword_or_prompt") or ""),
                "recommended_actions": "; ".join(actions),
            }
        )
    return sorted(clusters, key=lambda row: (-safe_float(row.get("avg_unified_score")), row.get("cluster_key") or ""))


def build_unified_opportunity_scoring(
    settings: Settings,
    *,
    write_data: bool = False,
    run_date: date | None = None,
    generated_at: datetime | str | None = None,
) -> OpportunityScoringResult:
    validate_required_scoring_inputs(settings)
    rows = build_unified_rows(settings)
    clusters = aggregate_unified_clusters(rows)
    outputs: list[Path] = []
    manifest: Path | None = None
    if not rows:
        raise ValueError("no opportunity rows produced from scoring inputs")
    if write_data:
        opportunities_path = settings.data_processed_dir / "unified-seo-geo-opportunities.csv"
        clusters_path = settings.data_processed_dir / "unified-seo-geo-clusters.csv"
        _write_csv(opportunities_path, rows, OPPORTUNITY_FIELDNAMES)
        _write_csv(clusters_path, clusters, CLUSTER_FIELDNAMES)
        outputs.extend([opportunities_path, clusters_path])

        parsed_date = run_date or date.today()
        manifest = write_run_manifest(
            settings=settings,
            workflow="seo_opportunity_scoring",
            run_id=f"write_data_{parsed_date.isoformat()}",
            inputs=[f"data/processed/{name}" for name in REQUIRED_SCORING_INPUTS],
            outputs=[path.relative_to(settings.repo_root) for path in outputs],
            costs={"network_calls": 0, "estimated_cost_usd": "0.000000"},
            privacy=["No reviewer identifiers stored.", "Curated aggregate CSV inputs only."],
            compliance=["No provider APIs were called.", "Offline scoring from governed datasets."],
            generated_at=generated_at,
            run_date=parsed_date,
        )
        outputs.append(manifest)
    return OpportunityScoringResult(rows=rows, clusters=clusters, outputs=outputs, manifest=manifest)
