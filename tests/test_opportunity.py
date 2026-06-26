"""Tests for the brand-agnostic opportunity scoring port."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.config import Settings
from geo_seo_os.seo import opportunity as opp


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _seed_scoring_repo(tmp_path: Path) -> Settings:
    """Create a minimal repo with the six required CSV inputs and return Settings."""
    (tmp_path / "project.config").write_text(
        "brand: Acme\n"
        "brand_domain: acme.com\n"
        "market: US\n"
        "language_code: en\n"
        "language_label: English\n"
        "vertical: saas\n"
        "sensitive_terms: legal, compliance\n",
        encoding="utf-8",
    )
    processed = tmp_path / "data" / "processed"

    _write_csv(
        processed / "serp-keyword-plan.csv",
        ["keyword", "topic_cluster", "search_intent", "vertical", "impressions", "device", "location_name", "opportunity_score"],
        [
            {"keyword": "best crm software", "topic_cluster": "crm", "search_intent": "comparativa", "vertical": "saas", "impressions": "1000", "device": "desktop", "location_name": "Spain", "opportunity_score": "50"},
        ],
    )
    # Brand ranks #5, a competitor ranks #2 and is cited by LLMs.
    _write_csv(
        processed / "serp-results.csv",
        ["keyword", "device", "location_name", "rank_absolute", "domain", "url", "is_brand", "is_competitor", "competitor_name"],
        [
            {"keyword": "best crm software", "device": "desktop", "location_name": "Spain", "rank_absolute": "2", "domain": "competitor1.com", "url": "https://competitor1.com/crm", "is_brand": "", "is_competitor": "1", "competitor_name": "RivalCRM"},
            {"keyword": "best crm software", "device": "desktop", "location_name": "Spain", "rank_absolute": "5", "domain": "acme.com", "url": "https://acme.com/crm", "is_brand": "1", "is_competitor": "", "competitor_name": ""},
        ],
    )
    _write_csv(
        processed / "serp-domain-review.csv",
        ["domain", "entity_name", "is_priority_competitor", "serp_category"],
        [{"domain": "competitor1.com", "entity_name": "RivalCRM", "is_priority_competitor": "1", "serp_category": "review"}],
    )
    _write_csv(
        processed / "keyword-universe.csv",
        ["query", "page", "page_path", "brand_present_geo", "brand_cited_geo", "geo_gap", "geo_competitors", "impressions"],
        [{"query": "best crm software", "page": "CrmPage", "page_path": "/crm", "brand_present_geo": "1", "brand_cited_geo": "1", "geo_gap": "", "geo_competitors": "Competitor", "impressions": "1000"}],
    )
    _write_csv(
        processed / "geo-query-panel.csv",
        ["status", "query_text", "provider_group", "topic_cluster", "search_intent", "vertical"],
        [{"status": "active", "query_text": "best crm software", "provider_group": "openai", "topic_cluster": "crm", "search_intent": "comparativa", "vertical": "saas"}],
    )
    _write_csv(
        processed / "llm-aio-domain-overlap.csv",
        ["domain", "llm_citations_total"],
        [{"domain": "competitor1.com", "llm_citations_total": "7"}],
    )

    return Settings.from_repo_root(tmp_path)


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

class TestBrandDomainMatching:
    def test_matches_exact_apex_and_subdomain(self):
        assert opp._is_brand_domain("acme.com", "acme.com") is True
        assert opp._is_brand_domain("https://www.acme.com", "acme.com") is True
        assert opp._is_brand_domain("sub.acme.com", "acme.com") is True

    def test_rejects_unrelated_domain(self):
        assert opp._is_brand_domain("rival.com", "acme.com") is False
        assert opp._is_brand_domain("notacme.com", "acme.com") is False

    def test_empty_brand_domain_is_safe(self):
        assert opp._is_brand_domain("acme.com", "") is False


class TestSensitiveRisk:
    def test_flags_configured_terms_case_insensitive(self):
        row = {"keyword_or_prompt": "GDPR Compliance Guide", "topic_cluster": "legal", "vertical": "saas"}
        assert opp._is_sensitive_risk(row, ("legal", "compliance")) is True

    def test_empty_terms_never_flag(self):
        row = {"keyword_or_prompt": "legal disclaimer", "topic_cluster": "legal", "vertical": "x"}
        assert opp._is_sensitive_risk(row, ()) is False
        assert opp._is_sensitive_risk(row, ()) is False


class TestScoreSeo:
    def test_components_and_bounds(self):
        # comparativa intent, rank 5 (quick-win band), 1 competitor, impressions 1000, v1 50.
        row = {
            "impressions": 1000,
            "brand_best_rank": 5,
            "competitor_count_top10": 1,
            "search_intent": "comparativa",
            "opportunity_score_v1": 50,
        }
        score = opp._score_seo(row)
        # demand(35) + serp_gap(12) + intent(16) + pressure(4) + quickwin(12) + v1(5) = 84
        assert score == 84.0

    def test_missing_rank_treats_as_gap(self):
        row = {"impressions": 1, "brand_best_rank": None, "competitor_count_top10": 0, "search_intent": "informacional", "opportunity_score_v1": 0}
        score = opp._score_seo(row)
        # demand(log10(2)*12~=3.6) + serp_gap(30) + intent(9) + 0 + 0 + 0 ~= 42.6
        assert 40.0 <= score <= 44.0
        assert score == round(score, 2)


class TestClusterAggregation:
    def test_groups_by_cluster_and_averages(self):
        rows = [
            {"topic_cluster": "crm", "search_intent": "comparativa", "vertical": "saas", "unified_score": 90, "keyword_or_prompt": "a", "recommended_action": "monitorizar"},
            {"topic_cluster": "crm", "search_intent": "comparativa", "vertical": "saas", "unified_score": 80, "keyword_or_prompt": "b", "recommended_action": "monitorizar"},
            {"topic_cluster": "seo", "search_intent": "informacional", "vertical": "saas", "unified_score": 50, "keyword_or_prompt": "c", "recommended_action": "crear"},
        ]
        clusters = opp.aggregate_unified_clusters(rows)
        assert len(clusters) == 2
        # Highest average cluster first.
        top = clusters[0]
        assert top["cluster_key"] == "crm|comparativa|saas"
        assert top["keyword_count"] == 2
        assert top["avg_unified_score"] == 85.0
        assert top["top_keyword"] == "a"
        assert top["recommended_actions"] == "monitorizar"


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------

class TestBuildUnifiedRows:
    def test_seeds_brand_domain_citations_and_scores(self, tmp_path):
        settings = _seed_scoring_repo(tmp_path)
        assert settings.project.brand_domain == "acme.com"
        assert settings.project.sensitive_terms == ("legal", "compliance")

        rows = opp.build_unified_rows(settings)
        assert len(rows) == 1
        row = rows[0]

        # Brand domain detected from project config (rank + url), not a hard-coded domain.
        assert row["brand_best_rank"] == 5
        assert row["brand_url"] == "https://acme.com/crm"
        assert row["competitor_count_top10"] == 1
        # Brand presence lifted from the keyword universe (renamed columns).
        assert row["brand_mentioned"] is True
        assert row["brand_cited"] is True
        # Competitor citation totals from the LLM overlap dataset.
        assert row["competitor_citation_count"] == 7
        assert row["competitor_citation_domains"] == "competitor1.com"
        # Geo provider from the panel.
        assert row["geo_provider_count"] == 1
        assert row["geo_providers"] == "openai"

        # Unified scoring produced a full sub-score breakdown.
        for field in (
            "seo_score",
            "geo_score",
            "competitor_pressure_score",
            "pain_relevance_score",
            "product_fit_score",
            "risk_penalty",
            "unified_score",
            "recommended_action",
        ):
            assert field in row
        # No sensitive terms matched this keyword, so no penalty.
        assert row["risk_penalty"] == 0.0
        assert row["recommended_action"] == "monitorizar"


class TestFullScoringRun:
    def test_writes_outputs_and_manifest(self, tmp_path):
        settings = _seed_scoring_repo(tmp_path)
        result = opp.build_unified_opportunity_scoring(settings, write_data=True, run_date=__import__("datetime").date(2026, 1, 1))
        assert len(result.rows) == 1
        assert len(result.clusters) == 1

        # Two CSV outputs + one manifest.
        output_names = {p.name for p in result.outputs}
        assert "unified-seo-geo-opportunities.csv" in output_names
        assert "unified-seo-geo-clusters.csv" in output_names
        assert result.manifest is not None and result.manifest.exists()

        # The opportunities CSV exposes brand_* columns (not turno_*).
        opportunities_csv = settings.data_processed_dir / "unified-seo-geo-opportunities.csv"
        with opportunities_csv.open(encoding="utf-8") as f:
            header = next(csv.reader(f))
        assert "brand_best_rank" in header
        assert "brand_mentioned" in header
        assert not any(col.startswith("turno_") for col in header)

    def test_missing_inputs_raise(self, tmp_path):
        (tmp_path / "project.config").write_text("brand: Acme\nbrand_domain: acme.com\n", encoding="utf-8")
        settings = Settings.from_repo_root(tmp_path)
        with pytest.raises(FileNotFoundError):
            opp.build_unified_opportunity_scoring(settings)
