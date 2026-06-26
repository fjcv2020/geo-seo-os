"""Tests for GEO providers, cost guard, and schema."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.project_meta import ProjectMeta
from geo_seo_os.geo.cost_guard import (
    estimate_provider_costs,
    normalize_provider,
    verify_approval_rows,
    ApprovalRequired,
    require_valid_approval,
)
from geo_seo_os.geo.schema import GeoQuery, make_provider_result, normalize_domain
from geo_seo_os.geo.providers import build_providers, get_provider


TEST_PROJECT = ProjectMeta(
    brand="TestBrand",
    brand_domain="testbrand.com",
    market="US",
    language_code="en",
    language_label="English",
    vertical="testing tools",
)


class TestCostGuard:
    def test_estimate_known_provider(self):
        estimate = estimate_provider_costs({"openai_search": 100})
        assert estimate.providers["openai_search"].request_count == 100
        assert estimate.providers["openai_search"].estimated_cost_usd == 1.0
        assert estimate.total_requests == 100

    def test_normalize_alias(self):
        assert normalize_provider("openai") == "openai_search"
        assert normalize_provider("organic") == "dataforseo_serp"

    def test_unknown_provider_raises(self):
        with pytest.raises(ValueError):
            normalize_provider("nonexistent")

    def test_total_aggregates(self):
        estimate = estimate_provider_costs({"openai_search": 50, "perplexity": 100})
        assert estimate.total_requests == 150


class TestProviderResults:
    def test_brand_cited_detected(self):
        result = make_provider_result(
            brand_domain="testbrand.com",
            brand_name="TestBrand",
            provider="openai_search",
            query_id="q1",
            query_text="test",
            answer_text="TestBrand is great",
            cited_urls=["https://www.testbrand.com/page"],
            estimated_cost_usd=0.01,
        )
        assert result.brand_mentioned is True
        assert result.brand_cited is True
        assert "testbrand.com" in result.cited_domains

    def test_brand_not_cited(self):
        result = make_provider_result(
            brand_domain="testbrand.com",
            brand_name="TestBrand",
            provider="perplexity",
            query_id="q2",
            query_text="test",
            answer_text="Some other brand is great",
            cited_urls=["https://competitor.com"],
            estimated_cost_usd=0.001,
        )
        assert result.brand_mentioned is False
        assert result.brand_cited is False

    def test_normalize_domain(self):
        assert normalize_domain("https://www.example.com/page") == "example.com"
        assert normalize_domain("example.com") == "example.com"
        assert normalize_domain("") == ""


class TestApprovalVerification:
    def test_valid_approval_csv(self, tmp_path):
        csv_path = tmp_path / "approval.csv"
        csv_path.write_text(
            "item_type,provider,query_id,query_text,approval_status,estimated_cost_usd\n"
            "geo_prompt,openai_search,q1,test query,approved,0.010000\n"
        )
        verification = verify_approval_rows(csv_path)
        assert verification.valid is True
        assert verification.approved_rows == 1

    def test_missing_file(self, tmp_path):
        verification = verify_approval_rows(tmp_path / "nonexistent.csv")
        assert verification.valid is False

    def test_pending_rows_flagged(self, tmp_path):
        csv_path = tmp_path / "approval.csv"
        csv_path.write_text(
            "item_type,provider,query_id,query_text,approval_status,estimated_cost_usd\n"
            "geo_prompt,openai_search,q1,test query,pending,0.010000\n"
        )
        verification = verify_approval_rows(csv_path)
        assert verification.valid is False
        assert "pending" in " ".join(verification.issues).lower()

    def test_require_valid_raises(self, tmp_path):
        with pytest.raises(ApprovalRequired):
            require_valid_approval(tmp_path / "nonexistent.csv")


class TestProviders:
    def test_all_providers_built(self):
        providers = build_providers(TEST_PROJECT)
        assert "openai_search" in providers
        assert "perplexity" in providers
        assert "gemini" in providers
        assert "dataforseo_serp" in providers
        assert "dataforseo_ai_mode" in providers

    def test_openai_payload(self):
        provider = get_provider("openai_search", TEST_PROJECT)
        query = GeoQuery(
            query_id="q1",
            query_text="best testing tools",
            provider="openai_search",
            provider_group="openai_search",
        )
        payload = provider.build_payload(query)
        assert payload["model"] is not None
        assert "testing tools" in payload["input"]

    def test_dry_run(self):
        provider = get_provider("perplexity", TEST_PROJECT)
        queries = [
            GeoQuery(query_id="q1", query_text="test 1", provider="perplexity", provider_group="perplexity"),
            GeoQuery(query_id="q2", query_text="test 2", provider="perplexity", provider_group="perplexity"),
        ]
        plan = provider.dry_run(queries)
        assert plan.provider == "perplexity"
        assert len(plan.payloads) == 2
        assert plan.estimate.request_count == 2

    def test_normalize_fixture(self):
        provider = get_provider("openai_search", TEST_PROJECT)
        fixture = provider.fixture_response(answer_text="TestBrand rocks", cited_url="https://testbrand.com")
        result = provider.normalize_result(fixture, query_id="q1", query_text="test")
        assert result.brand_cited is True
        assert result.brand_mentioned is True
