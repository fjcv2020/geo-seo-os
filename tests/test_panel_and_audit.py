"""Tests for GEO panel generator and SEO audit."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.config import Settings
from geo_seo_os.project_meta import ProjectMeta
from geo_seo_os.geo.panel_generator import generate_prompts, build_geo_panel
from geo_seo_os.seo.audit import audit_html, AuditIssue


TEST_PROJECT = ProjectMeta(
    brand="TestBrand",
    brand_domain="testbrand.com",
    market="US",
    language_code="en",
    language_label="English",
    vertical="project management software",
)


class TestPanelGenerator:
    def test_generates_prompts_from_defaults(self):
        from geo_seo_os.geo.panel_generator import generate_prompts
        settings = Settings.from_repo_root(Path(__file__).resolve().parent.parent)
        settings = Settings(
            repo_root=settings.repo_root,
            project=TEST_PROJECT,
            data_inputs_dir=settings.data_inputs_dir,
            data_processed_dir=settings.data_processed_dir,
            data_schemas_dir=settings.data_schemas_dir,
            data_exports_dir=settings.data_exports_dir,
            warehouse_dir=settings.warehouse_dir,
            reports_dir=settings.reports_dir,
            dashboards_dir=settings.dashboards_dir,
            evidence_runs_dir=settings.evidence_runs_dir,
            wiki_dir=settings.wiki_dir,
            docs_dir=settings.docs_dir,
        )
        prompts = generate_prompts(settings)
        assert len(prompts) > 0
        # Should have prompts for multiple providers
        providers = {p["provider"] for p in prompts}
        assert "openai_search" in providers
        assert "perplexity" in providers
        # Prompts should contain the vertical
        texts = [p["query_text"] for p in prompts]
        assert any("project management" in t.lower() for t in texts)

    def test_generates_from_keywords(self):
        from geo_seo_os.geo.panel_generator import generate_prompts
        settings = Settings.from_repo_root(Path(__file__).resolve().parent.parent)
        settings = Settings(
            repo_root=settings.repo_root,
            project=TEST_PROJECT,
            data_inputs_dir=settings.data_inputs_dir,
            data_processed_dir=settings.data_processed_dir,
            data_schemas_dir=settings.data_schemas_dir,
            data_exports_dir=settings.data_exports_dir,
            warehouse_dir=settings.warehouse_dir,
            reports_dir=settings.reports_dir,
            dashboards_dir=settings.dashboards_dir,
            evidence_runs_dir=settings.evidence_runs_dir,
            wiki_dir=settings.wiki_dir,
            docs_dir=settings.docs_dir,
        )
        keywords = [
            {"query": "best pm software", "search_intent": "commercial", "topic_cluster": "core"},
            {"query": "pm software pricing", "search_intent": "pricing", "topic_cluster": "pricing"},
        ]
        prompts = generate_prompts(settings, keywords=keywords)
        texts = [p["query_text"] for p in prompts]
        assert "best pm software" in texts
        assert "pm software pricing" in texts

    def test_no_hardcoded_brand(self):
        """Ensure generated prompts do NOT contain 'turno digital' or 'turnodigital'."""
        from geo_seo_os.geo.panel_generator import generate_prompts
        settings = Settings.from_repo_root(Path(__file__).resolve().parent.parent)
        settings = Settings(
            repo_root=settings.repo_root,
            project=TEST_PROJECT,
            data_inputs_dir=settings.data_inputs_dir,
            data_processed_dir=settings.data_processed_dir,
            data_schemas_dir=settings.data_schemas_dir,
            data_exports_dir=settings.data_exports_dir,
            warehouse_dir=settings.warehouse_dir,
            reports_dir=settings.reports_dir,
            dashboards_dir=settings.dashboards_dir,
            evidence_runs_dir=settings.evidence_runs_dir,
            wiki_dir=settings.wiki_dir,
            docs_dir=settings.docs_dir,
        )
        prompts = generate_prompts(settings)
        for p in prompts:
            assert "turno" not in str(p["query_text"]).lower()
            assert "turnodigital" not in str(p["query_text"]).lower()


class TestSEOAudit:
    def test_good_html_scores_well(self):
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Best Project Management Software 2026</title>
            <meta name="description" content="Compare the top project management tools for teams. Find the best PM software with features, pricing, and reviews.">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <link rel="canonical" href="https://example.com/pm-software">
            <meta property="og:title" content="Best PM Software">
            <script type="application/ld+json">{"@type":"Product"}</script>
        </head>
        <body>
            <h1>Best Project Management Software</h1>
            <h2>Top Picks</h2>
            <h2>Comparison</h2>
            <img src="logo.png" alt="Company logo">
            <img src="screenshot.png" alt="Dashboard screenshot">
        </body>
        </html>
        """
        result = audit_html(html, url="https://example.com")
        assert result.score >= 80
        assert len(result.issues) <= 2

    def test_missing_title_is_critical(self):
        html = "<html><head></head><body><h1>Test</h1></body></html>"
        result = audit_html(html)
        criticals = [i for i in result.issues if i.severity == "critical"]
        assert any("title" in i.message.lower() for i in criticals)

    def test_missing_h1_is_critical(self):
        html = "<html><head><title>Test</title><meta name='viewport' content='width=device-width'></head><body></body></html>"
        result = audit_html(html)
        criticals = [i for i in result.issues if i.severity == "critical"]
        assert any("h1" in i.message.lower() for i in criticals)

    def test_missing_viewport_is_critical(self):
        html = "<html><head><title>Test</title></head><body><h1>Hi</h1></body></html>"
        result = audit_html(html)
        criticals = [i for i in result.issues if i.severity == "critical"]
        assert any("viewport" in i.message.lower() for i in criticals)

    def test_noindex_flagged(self):
        html = '<html><head><title>T</title><meta name="robots" content="noindex"><meta name="viewport" content="width=device-width"></head><body><h1>Hi</h1></body></html>'
        result = audit_html(html)
        assert any("noindex" in i.message.lower() for i in result.issues)
