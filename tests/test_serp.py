"""Tests for the offline SERP planning and result parsing module."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.config import Settings
from geo_seo_os.project_meta import ProjectMeta
from geo_seo_os.seo.serp import (
    DATAFORSEO_SERP_ENDPOINT,
    ReviewPolicy,
    SerpDefaults,
    SerpPlanningResult,
    build_dataforseo_serp_tasks,
    build_serp_planning,
    parse_dataforseo_regular_results,
    render_serp_plan_json,
    requires_human_review_keyword,
    serp_defaults_from_settings,
    summarize_serp_results,
)


def _make_settings(repo: Path, project: ProjectMeta) -> Settings:
    """Persist a project.config + data dirs and load Settings from a repo root."""
    (repo / "data" / "processed").mkdir(parents=True, exist_ok=True)
    (repo / "project.config").write_text(
        "brand: {brand}\n"
        "brand_domain: {brand_domain}\n"
        "market: {market}\n"
        "language_code: {language_code}\n"
        "language_label: {language_label}\n"
        "vertical: {vertical}\n".format(
            brand=project.brand,
            brand_domain=project.brand_domain,
            market=project.market,
            language_code=project.language_code,
            language_label=project.language_label,
            vertical=project.vertical,
        )
    )
    return Settings.from_repo_root(repo)


PROJECT_US = ProjectMeta(
    brand="Acme",
    brand_domain="acme.com",
    market="US",
    language_code="en",
    language_label="English",
    vertical="crm",
)
PROJECT_ES = ProjectMeta(
    brand="Turno",
    brand_domain="turnodigital.es",
    market="ES",
    language_code="es",
    language_label="Spanish",
    vertical="control horario",
)


DATAFORSEO_PAYLOAD = {
    "tasks": [
        {
            "data": {"keyword": "best crm", "device": "desktop"},
            "result": [
                {
                    "keyword": "best crm",
                    "device": "desktop",
                    "location_name": "United States",
                    "items": [
                        {
                            "type": "organic",
                            "rank_group": 1,
                            "rank_absolute": 1,
                            "domain": "acme.com",
                            "url": "https://acme.com/crm",
                            "title": "Acme CRM",
                            "description": "The best CRM",
                        },
                        {
                            "type": "organic",
                            "rank_group": 2,
                            "rank_absolute": 2,
                            "domain": "rival.io",
                            "url": "https://rival.io",
                            "title": "Rival",
                            "description": "Another CRM",
                        },
                    ],
                }
            ],
        }
    ]
}


class TestSerpDefaults:
    def test_defaults_us_project(self, tmp_path):
        settings = _make_settings(tmp_path / "repo", PROJECT_US)
        defaults = serp_defaults_from_settings(settings)
        assert defaults.language_code == "en"
        assert defaults.location_name == "United States"
        assert defaults.se_domain == "google.com"
        assert defaults.device == "desktop"

    def test_defaults_es_project(self, tmp_path):
        settings = _make_settings(tmp_path / "repo", PROJECT_ES)
        defaults = serp_defaults_from_settings(settings)
        assert defaults.language_code == "es"
        assert defaults.location_name == "Spain"
        assert defaults.se_domain == "google.es"

    def test_unknown_market_falls_back(self, tmp_path):
        project = ProjectMeta(
            brand="Other",
            brand_domain="other.io",
            market="ZZ",
            language_code="fr",
            language_label="French",
            vertical="misc",
        )
        settings = _make_settings(tmp_path / "repo", project)
        defaults = serp_defaults_from_settings(settings)
        assert defaults.language_code == "fr"
        assert defaults.location_name == "ZZ"  # unknown market falls back to raw label
        assert defaults.se_domain == "google.com"


class TestBuildTasks:
    def test_build_tasks_applies_defaults_and_tag(self):
        rows = [{"keyword": "best crm", "tracking_priority": "1", "topic_cluster": "core"}]
        defaults = SerpDefaults(language_code="en", location_name="United States", se_domain="google.com")
        tasks = build_dataforseo_serp_tasks(rows, depth=10, defaults=defaults)
        assert len(tasks) == 1
        task = tasks[0]
        assert task["keyword"] == "best crm"
        assert task["language_code"] == "en"
        assert task["location_name"] == "United States"
        assert task["se_domain"] == "google.com"
        assert task["depth"] == 10
        assert "priority=1" in task["tag"]
        assert "cluster=core" in task["tag"]
        assert "review=human" not in task["tag"]

    def test_build_tasks_row_overrides_defaults(self):
        rows = [{"keyword": "k", "language_code": "de", "location_name": "Germany", "se_domain": "google.de"}]
        defaults = SerpDefaults()
        tasks = build_dataforseo_serp_tasks(rows, defaults=defaults)
        assert tasks[0]["language_code"] == "de"
        assert tasks[0]["location_name"] == "Germany"
        assert tasks[0]["se_domain"] == "google.de"

    def test_build_tasks_skips_empty_keywords_and_falls_back_to_query_text(self):
        rows = [{"keyword": ""}, {"keyword": "   "}, {"query_text": "fallback"}]
        tasks = build_dataforseo_serp_tasks(rows)
        assert [t["keyword"] for t in tasks] == ["fallback"]

    def test_build_tasks_flags_review_via_policy_markers(self):
        rows = [{"keyword": "best crm london"}]
        policy = ReviewPolicy(markers=("london",))
        tasks = build_dataforseo_serp_tasks(rows, review_policy=policy)
        assert "review=human" in tasks[0]["tag"]

    def test_build_tasks_flags_review_via_exact_keyword(self):
        rows = [{"keyword": "precios software"}]
        policy = ReviewPolicy(exact_keywords=frozenset({"precios software"}))
        tasks = build_dataforseo_serp_tasks(rows, review_policy=policy)
        assert "review=human" in tasks[0]["tag"]

    def test_requires_human_review_default_policy_is_empty(self):
        assert requires_human_review_keyword("anything") is False
        assert requires_human_review_keyword("") is False


class TestParseResults:
    def test_brand_and_competitor_detected_with_target_domain(self):
        rows = parse_dataforseo_regular_results(
            DATAFORSEO_PAYLOAD, competitors={"rival.io": "Rival"}, target_domain="acme.com"
        )
        assert len(rows) == 2
        brand = next(r for r in rows if r["domain"] == "acme.com")
        rival = next(r for r in rows if r["domain"] == "rival.io")
        assert brand["is_brand"] is True
        assert brand["is_competitor"] is False
        assert brand["rank_absolute"] == 1
        assert brand["collected_at"].endswith("Z")
        assert rival["is_brand"] is False
        assert rival["is_competitor"] is True
        assert rival["competitor_name"] == "Rival"

    def test_brand_subdomain_detected(self):
        payload = {
            "tasks": [
                {
                    "result": [
                        {
                            "keyword": "k",
                            "device": "desktop",
                            "items": [
                                {"type": "organic", "rank_group": 1, "rank_absolute": 1,
                                 "domain": "blog.acme.com", "url": "https://blog.acme.com"},
                            ],
                        }
                    ],
                }
            ]
        }
        rows = parse_dataforseo_regular_results(payload, target_domain="acme.com")
        assert rows[0]["is_brand"] is True

    def test_brand_resolved_from_settings(self, tmp_path):
        settings = _make_settings(tmp_path / "repo", PROJECT_US)
        rows = parse_dataforseo_regular_results(DATAFORSEO_PAYLOAD, settings=settings)
        brand = next(r for r in rows if r["domain"] == "acme.com")
        assert brand["is_brand"] is True

    def test_no_brand_target_means_no_brand_rows(self, tmp_path):
        # Project points at a different brand domain than the payload.
        settings = _make_settings(tmp_path / "repo", PROJECT_ES)
        rows = parse_dataforseo_regular_results(DATAFORSEO_PAYLOAD, settings=settings)
        assert all(r["is_brand"] is False for r in rows)


class TestSummarize:
    def test_brand_best_rank_and_fields(self):
        rows = parse_dataforseo_regular_results(
            DATAFORSEO_PAYLOAD, competitors={"rival.io": "Rival"}, target_domain="acme.com"
        )
        summaries = summarize_serp_results(rows)
        assert len(summaries) == 1
        summary = summaries[0]
        assert summary["keyword"] == "best crm"
        assert summary["brand_best_rank"] == 1
        assert summary["brand_url"] == "https://acme.com/crm"
        assert "rival.io" in summary["top_domains"]
        assert "Rival" in summary["competitors_top10"]
        assert summary["result_count"] == 2

    def test_missing_brand_row_yields_none(self):
        rows = [
            {"keyword": "solo", "domain": "x.com", "rank_absolute": 3,
             "is_brand": False, "is_competitor": False, "competitor_name": "", "url": "https://x.com"},
        ]
        summaries = summarize_serp_results(rows)
        assert summaries[0]["brand_best_rank"] is None
        assert summaries[0]["brand_url"] == ""

    def test_keywords_without_brand_rank_last(self):
        rows = [
            {"keyword": "withbrand", "domain": "acme.com", "rank_absolute": 9,
             "is_brand": True, "is_competitor": False, "competitor_name": "", "url": "https://acme.com"},
            {"keyword": "nobrand", "domain": "x.com", "rank_absolute": 1,
             "is_brand": False, "is_competitor": False, "competitor_name": "", "url": "https://x.com"},
        ]
        summaries = summarize_serp_results(rows)
        assert [s["keyword"] for s in summaries] == ["withbrand", "nobrand"]


class TestBuildSerpPlanning:
    def test_plan_from_processed_csv_uses_project_defaults(self, tmp_path):
        repo = tmp_path / "repo"
        settings = _make_settings(repo, PROJECT_US)
        plan_csv = settings.data_processed_dir / "serp-keyword-plan.csv"
        plan_csv.write_text(
            "keyword,topic_cluster,search_intent,vertical,tracking_priority,device\n"
            "best crm,core,commercial,crm,1,desktop\n"
            ",empty,,,\n"
            "cheap crm,value,commercial,crm,2,desktop\n"
        )
        result = build_serp_planning(settings, limit=10)
        assert result.source_path == plan_csv
        assert result.network_calls == 0
        assert [r["keyword"] for r in result.rows] == ["best crm", "cheap crm"]
        assert result.rows[0]["location_name"] == "United States"
        assert result.rows[0]["language_code"] == "en"
        assert result.rows[0]["se_domain"] == "google.com"
        assert len(result.payloads) == 2
        assert result.payloads[0]["se_domain"] == "google.com"
        assert "review=human" not in result.payloads[0]["tag"]

    def test_missing_source_raises(self, tmp_path):
        repo = tmp_path / "repo"
        settings = _make_settings(repo, PROJECT_US)
        with pytest.raises(FileNotFoundError):
            build_serp_planning(settings)

    def test_review_policy_propagates_to_planning(self, tmp_path):
        repo = tmp_path / "repo"
        settings = _make_settings(repo, PROJECT_US)
        plan_csv = settings.data_processed_dir / "serp-keyword-plan.csv"
        plan_csv.write_text("keyword,topic_cluster\nbest crm chicago,core\n")
        policy = ReviewPolicy(markers=("chicago",))
        result = build_serp_planning(settings, review_policy=policy)
        assert "review=human" in result.payloads[0]["tag"]


class TestRenderPlan:
    def test_render_json_structure(self):
        plan = SerpPlanningResult(
            source_path=Path("/tmp/plan.csv"),
            rows=[],
            payloads=[{"keyword": "x"}],
        )
        rendered = render_serp_plan_json(plan, run_date="2026-06-25")
        data = json.loads(rendered)
        assert data["workflow"] == "serp_plan"
        assert data["provider"] == "dataforseo_serp"
        assert data["endpoint"] == DATAFORSEO_SERP_ENDPOINT
        assert data["mode"] == "dry_run"
        assert data["network_calls"] == 0
        assert data["run_date"] == "2026-06-25"
        assert data["source_path"] == "/tmp/plan.csv"
        assert data["tasks"] == [{"keyword": "x"}]
