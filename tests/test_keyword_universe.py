"""Tests for the generalized keyword universe + keyword classifier modules.

Covers:
* Configurable classification (clusters, verticals, intent, funnel).
* Full scoring logic (demand, position gap, ctr gap, commercial intent, geo gap,
  conversion signal).
* Cluster aggregation.
* Brand references are derived from settings (NOT hard-coded).
* project.config overrides.
* End-to-end build from a CSV.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.config import Settings
from geo_seo_os.seo import (
    DEFAULT_CLUSTER_KEYWORDS,
    DEFAULT_VERTICAL_KEYWORDS,
    KeywordClassifier,
    aggregate_cluster_rows,
    build_brand_terms,
    build_keyword_universe,
    classify_query,
    normalize_keyword_row,
    score_keyword,
)


class TestClassification:
    def test_default_clusters_and_intents(self):
        clf = KeywordClassifier.default(brand="Acme", brand_domain="acme.com")

        # pricing cluster (no vertical term present)
        pricing = clf.classify("project management pricing")
        assert pricing["topic_cluster"] == "pricing"
        assert pricing["search_intent"] == "transactional"
        assert pricing["funnel_stage"] == "BOFU"

        # informational / MOFU cluster (avoids vertical/feature terms)
        docs = clf.classify("what is project management")
        assert docs["topic_cluster"] == "use_cases"
        assert docs["search_intent"] == "informational"
        assert docs["funnel_stage"] == "MOFU"

    def test_vertical_detection_buckets_to_sectors(self):
        clf = KeywordClassifier.default()
        result = clf.classify("marketing analytics platform")
        assert result["vertical"] == "marketing"
        # vertical hits map to the generic "sectors" cluster (transactional/BOFU)
        assert result["topic_cluster"] == "sectors"
        assert result["search_intent"] == "transactional"

    def test_generic_fallback(self):
        clf = KeywordClassifier.default()
        result = clf.classify("something totally unrelated")
        assert result["topic_cluster"] == "generic"
        assert result["vertical"] == "general"
        assert result["funnel_stage"] == "TOFU"


class TestBrandNotHardcoded:
    """The single most important guarantee: brand detection is derived from
    project settings, never hard-coded to a specific brand."""

    def test_brand_terms_derived_from_brand_and_domain(self):
        terms = build_brand_terms("Acme Corp", "acme.com")
        assert "acme corp" in terms
        assert "acmecorp" in terms
        assert "acme.com" in terms
        # legacy hard-coded tokens must NOT appear
        assert "turno digital" not in terms
        assert "turnodigital" not in terms

    def test_configured_brand_classifies_as_brand(self):
        clf = KeywordClassifier.default(brand="Acme", brand_domain="acme.com")
        assert clf.classify("acme login")["topic_cluster"] == "brand"
        assert clf.classify("acme")["search_intent"] == "navigational"

    def test_legacy_brand_does_not_classify_for_other_project(self):
        """A query containing the *old* brand must NOT classify as brand once
        the classifier is configured for a different project."""
        clf = KeywordClassifier.default(brand="Acme", brand_domain="acme.com")
        result = clf.classify("turno digital")
        assert result["topic_cluster"] != "brand"

    def test_from_settings_uses_project_config_brand(self, tmp_path):
        (tmp_path / "project.config").write_text(
            "brand: Globex\nbrand_domain: globex.io\n", encoding="utf-8"
        )
        settings = Settings.from_repo_root(tmp_path)
        clf = KeywordClassifier.from_settings(settings)
        assert "globex" in clf.cluster_keywords["brand"]
        assert clf.classify("globex dashboard")["topic_cluster"] == "brand"

    def test_defaults_contain_no_spanish_brand_or_sector_tokens(self):
        legacy_brand = {"turno digital", "turnodigital"}
        all_terms: set[str] = set()
        for terms in DEFAULT_VERTICAL_KEYWORDS.values():
            all_terms.update(terms)
        for terms in DEFAULT_CLUSTER_KEYWORDS.values():
            all_terms.update(terms)
        assert not (all_terms & legacy_brand)
        # Spanish verticals from v3 must be gone
        assert "hosteleria" not in DEFAULT_VERTICAL_KEYWORDS
        assert "construccion" not in DEFAULT_VERTICAL_KEYWORDS
        # "brand" cluster is built dynamically, not in the static defaults
        assert "brand" not in DEFAULT_CLUSTER_KEYWORDS
        assert "marca" not in DEFAULT_CLUSTER_KEYWORDS


class TestScoring:
    def test_score_components(self):
        row = {
            "impressions": 100,
            "ctr": 0.005,
            "avg_position": 15,
            "ga4_events": 0,
            "search_intent": "transactional",
            "geo_gap": True,
        }
        # demand (~36.08) + position_gap(20) + ctr_gap(15) + intent(18) + geo(12)
        assert score_keyword(row) == pytest.approx(101.08, abs=0.01)

    def test_transactional_scores_higher_than_informational(self):
        base = {"impressions": 100, "ctr": 0.02, "avg_position": 15, "geo_gap": False}
        transactional = score_keyword({**base, "search_intent": "transactional"})
        informational = score_keyword({**base, "search_intent": "informational"})
        assert transactional > informational

    def test_owned_visible_row_has_zero_position_gap(self):
        # position <= 3 -> position_gap_score == 0
        row = {
            "impressions": 10,
            "ctr": 0.2,
            "avg_position": 2,
            "ga4_events": 0,
            "search_intent": "navigational",
            "geo_gap": False,
        }
        assert score_keyword(row) == pytest.approx(
            round(min(__import__("math").log10(11) * 18, 60) + 0 + 0 + 0 + 0 + 0, 2),
            abs=0.01,
        )


class TestClustering:
    def test_aggregate_sums_impressions_and_counts(self):
        rows = [
            {"topic_cluster": "pricing", "search_intent": "transactional", "vertical": "general",
             "impressions": 100, "clicks": 5, "opportunity_score": 40.0, "query": "q1"},
            {"topic_cluster": "pricing", "search_intent": "transactional", "vertical": "general",
             "impressions": 50, "clicks": 0, "opportunity_score": 30.0, "query": "q2"},
            {"topic_cluster": "docs", "search_intent": "informational", "vertical": "general",
             "impressions": 10, "clicks": 1, "opportunity_score": 5.0, "query": "q3"},
        ]
        clusters = aggregate_cluster_rows(rows)
        by_cluster = {c["topic_cluster"]: c for c in clusters}
        pricing = by_cluster["pricing"]
        assert pricing["keyword_count"] == 2
        assert pricing["impressions"] == 150.0
        assert pricing["clicks"] == 5.0
        assert pricing["ctr"] == round(5 / 150, 4)
        assert pricing["opportunity_score"] == 70.0
        assert pricing["avg_opportunity_score"] == 35.0
        assert pricing["top_query"] == "q1"
        # high avg score -> reinforce action
        assert pricing["next_action"] == "create_or_reinforce_seo_cluster"
        # sorted desc by opportunity_score
        assert clusters[0]["topic_cluster"] == "pricing"


class TestNormalizeAndStatus:
    def test_normalize_row_classifies_and_scores(self):
        clf = KeywordClassifier.default()
        raw = {
            "query": "best project management software pricing",
            "impressions": "200",
            "clicks": "5",
            "avg_position": "12",
            "geo_gap": "true",
        }
        row = normalize_keyword_row(raw, classifier=clf)
        # no vertical term present -> "pricing" cluster, transactional
        assert row["vertical"] == "general"
        assert row["topic_cluster"] == "pricing"
        assert row["status"] == "owned_gap"
        assert row["next_action"] == "optimize_existing_asset"
        assert row["opportunity_score"] > 0
        # brand-agnostic field names present, legacy ones absent
        assert "brand_present_geo" in row
        assert "brand_cited_geo" in row
        assert "turno_present_geo" not in row

    def test_owned_visible_status_and_action(self):
        clf = KeywordClassifier.default()
        raw = {"query": "pricing", "clicks": "10", "avg_position": "2", "impressions": "100"}
        row = normalize_keyword_row(raw, classifier=clf)
        assert row["status"] == "owned_visible"
        assert row["next_action"] == "maintain_and_monitor"


class TestBuildFromCsv:
    def test_build_keyword_universe_end_to_end(self, tmp_path):
        # write a curated CSV input
        csv_path = tmp_path / "keyword-universe.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["query", "impressions", "clicks", "avg_position", "ctr"])
            writer.writeheader()
            writer.writerow({"query": "acme pricing", "impressions": "300", "clicks": "3", "avg_position": "14", "ctr": "0.01"})
            writer.writerow({"query": "how to use the api", "impressions": "80", "clicks": "0", "avg_position": "25", "ctr": "0"})

        # project config configures the brand so "acme" classifies as brand
        (tmp_path / "project.config").write_text(
            "brand: Acme\nbrand_domain: acme.com\n", encoding="utf-8"
        )
        settings = Settings.from_repo_root(tmp_path)

        result = build_keyword_universe(settings=settings, source_path=csv_path, write_data=True)
        assert len(result.keywords) == 2
        # brand classification is derived from project.config (Acme), not hard-coded
        brand_row = next(r for r in result.keywords if r["query"] == "acme pricing")
        assert brand_row["topic_cluster"] == "brand"
        assert brand_row["vertical"] == "general"
        # keywords are sorted by descending opportunity score
        assert result.keywords[0]["opportunity_score"] >= result.keywords[1]["opportunity_score"]
        # clusters aggregated
        assert len(result.clusters) >= 1
        # outputs written relative to repo root
        assert any(p.endswith("owned-signal-keywords.csv") for p in result.outputs)
        assert any(p.endswith("owned-signal-clusters.csv") for p in result.outputs)
        assert (tmp_path / "data" / "processed" / "owned-signal-keywords.csv").exists()


class TestProjectConfigOverrides:
    def test_overrides_merge_into_classifier(self, tmp_path):
        (tmp_path / "project.config").write_text(
            "\n".join(
                [
                    "brand: Test Brand",
                    "brand_domain: testbrand.io",
                    "keywords_cluster_pricing: cost, budget, quote",
                    "keywords_vertical_fintech: banking, fintech, ledger",
                ]
            ),
            encoding="utf-8",
        )
        settings = Settings.from_repo_root(tmp_path)
        clf = KeywordClassifier.from_settings(settings)
        assert clf.cluster_keywords["pricing"] == ["cost", "budget", "quote"]
        assert clf.vertical_keywords["fintech"] == ["banking", "fintech", "ledger"]
        assert clf.classify("banking ledger")["vertical"] == "fintech"
        assert clf.classify("test brand")["topic_cluster"] == "brand"
