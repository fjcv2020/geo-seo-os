"""Tests for the offline competitor sitemap inventory and monthly review."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.config import Settings
from geo_seo_os.competitors.sitemap import (
    ALLOWED_SOURCE_KINDS,
    DEFAULT_SIGNAL_TERMS,
    SourceComplianceError,
    build_blocked_domains,
    build_monthly_competitor_review,
    check_source_allowed,
    classify_url_indicators,
    load_sitemap_inventory,
    normalize_domain,
    render_dry_run_plan,
)


BRAND_DOMAIN = "acme.com"


def _make_settings(tmp_path: Path, brand_domain: str = BRAND_DOMAIN) -> Settings:
    """Build a Settings instance rooted at ``tmp_path`` with a project.config."""
    (tmp_path / "project.config").write_text(
        f"brand: Acme Corp\nbrand_domain: {brand_domain}\nmarket: US\n"
        "language_code: en\nlanguage_label: English\nvertical: project management\n"
    )
    return Settings.from_repo_root(tmp_path)


def _write_sitemap_csv(settings: Settings, rows: list[dict[str, str]]) -> Path:
    """Write a competitor-sitemap-urls.csv into the processed data dir."""
    path = settings.data_processed_dir / "competitor-sitemap-urls.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "url",
        "domain",
        "entity_name",
        "competitor_category",
        "page_type",
        "is_spanish",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})
    return path


class TestNormalizeDomain:
    def test_strips_scheme_and_www(self):
        assert normalize_domain("https://www.example.com/page") == "example.com"

    def test_handles_bare_host(self):
        assert normalize_domain("example.com") == "example.com"

    def test_empty_is_empty(self):
        assert normalize_domain("") == ""


class TestSourceCompliance:
    def test_brand_domain_is_blocked(self, tmp_path):
        # The brand's own domain must never be analyzed as a competitor.
        settings = _make_settings(tmp_path)
        blocked = build_blocked_domains(settings)
        assert BRAND_DOMAIN in blocked
        with pytest.raises(SourceComplianceError):
            check_source_allowed(
                BRAND_DOMAIN, source_kind="processed_competitor_sitemap", blocked_domains=blocked
            )

    def test_generic_blocked_domains_always_present(self, tmp_path):
        settings = _make_settings(tmp_path)
        blocked = build_blocked_domains(settings)
        # Generic infra domains remain blocked regardless of project.
        assert "google.com" in blocked
        assert "microsoft.com" in blocked

    def test_brand_subdomain_is_blocked(self, tmp_path):
        settings = _make_settings(tmp_path)
        blocked = build_blocked_domains(settings)
        with pytest.raises(SourceComplianceError):
            check_source_allowed(
                "docs.acme.com", source_kind="processed_competitor_sitemap", blocked_domains=blocked
            )

    def test_disallowed_source_kind_raises(self):
        with pytest.raises(SourceComplianceError):
            check_source_allowed("rival.io", source_kind="forbidden_kind")

    def test_allowed_external_domain_passes(self, tmp_path):
        settings = _make_settings(tmp_path)
        blocked = build_blocked_domains(settings)
        # Should not raise.
        check_source_allowed("rival.io", source_kind="processed_competitor_sitemap", blocked_domains=blocked)

    def test_allowed_source_kinds_contract(self):
        # Sanity: the allowed source kinds are the offline-safe set.
        assert "processed_competitor_sitemap" in ALLOWED_SOURCE_KINDS
        assert "public_competitor_sitemap" in ALLOWED_SOURCE_KINDS


class TestClassifyUrlIndicators:
    def test_generic_english_pricing_terms(self):
        indicators = classify_url_indicators("https://rival.io/pricing", "other")
        assert indicators["pricing"] is True

    def test_generic_english_comparison_terms(self):
        indicators = classify_url_indicators("https://rival.io/best-alternatives", "other")
        assert indicators["comparison"] is True

    def test_generic_english_legal_terms(self):
        indicators = classify_url_indicators("https://rival.io/gdpr-compliance", "other")
        assert indicators["legal"] is True

    def test_blog_path_detected(self):
        indicators = classify_url_indicators("https://rival.io/blog/getting-started", "other")
        assert indicators["blog"] is True

    def test_page_type_drives_indicator(self):
        # Explicit page type should flag even without matching URL terms.
        indicators = classify_url_indicators("https://rival.io/xyz", "pricing")
        assert indicators["pricing"] is True

    def test_custom_signal_terms_override(self):
        # A localized/vertical lexicon can be supplied.
        custom = {
            "pricing": ("tarifa",),
            "comparison": ("mejores",),
            "legal": ("normativa",),
            "sector": ("hosteler",),
            "blog": ("/noticias/",),
        }
        indicators = classify_url_indicators("https://rival.io/tarifa", "other", signal_terms=custom)
        assert indicators["pricing"] is True
        # Default English term should NOT match under the custom lexicon.
        assert indicators["comparison"] is False

    def test_default_terms_have_expected_keys(self):
        assert set(DEFAULT_SIGNAL_TERMS.keys()) == {
            "pricing",
            "comparison",
            "legal",
            "sector",
            "blog",
        }


class TestLoadSitemapInventory:
    def _sample_rows(self) -> list[dict[str, str]]:
        return [
            {
                "url": "https://rival.io/pricing",
                "domain": "rival.io",
                "entity_name": "Rival",
                "competitor_category": "direct_competitor",
                "page_type": "pricing",
                "is_spanish": "true",
            },
            {
                "url": "https://rival.io/blog/launch",
                "domain": "rival.io",
                "entity_name": "Rival",
                "competitor_category": "direct_competitor",
                "page_type": "blog",
                "is_spanish": "true",
            },
            {
                "url": "https://alttool.com/legal/gdpr",
                "domain": "alttool.com",
                "entity_name": "AltTool",
                "competitor_category": "indirect_competitor",
                "page_type": "legal_guide",
                "is_spanish": "false",
            },
        ]

    def test_classifies_domain_and_pages(self, tmp_path):
        settings = _make_settings(tmp_path)
        _write_sitemap_csv(settings, self._sample_rows())
        inventory = load_sitemap_inventory(settings)

        # Two competitor domains classified.
        domains = {row["domain"] for row in inventory.domain_rows}
        assert domains == {"rival.io", "alttool.com"}

        # Rows are sorted by descending priority score; direct competitor ranks first.
        assert inventory.domain_rows[0]["domain"] == "rival.io"
        rival = next(row for row in inventory.domain_rows if row["domain"] == "rival.io")
        assert rival["pricing_pages"] == 1
        assert rival["blog_pages"] == 1
        assert rival["total_urls"] == 2
        assert rival["spanish_ratio"] == 1.0
        assert rival["competitor_category"] == "direct_competitor"

        alt = next(row for row in inventory.domain_rows if row["domain"] == "alttool.com")
        assert alt["legal_pages"] == 1
        assert "missing_pricing" in str(alt["gaps"])

    def test_priority_pages_collected(self, tmp_path):
        settings = _make_settings(tmp_path)
        _write_sitemap_csv(settings, self._sample_rows())
        inventory = load_sitemap_inventory(settings)
        # All sample pages are strategic (pricing/blog/legal_guide).
        assert len(inventory.page_rows) == 3
        assert all(page["is_priority_page"] for page in inventory.page_rows)

    def test_missing_input_raises(self, tmp_path):
        settings = _make_settings(tmp_path)
        with pytest.raises(FileNotFoundError):
            load_sitemap_inventory(settings)

    def test_brand_domain_rows_rejected(self, tmp_path):
        settings = _make_settings(tmp_path)
        rows = self._sample_rows()
        rows.append(
            {
                "url": f"https://{BRAND_DOMAIN}/pricing",
                "domain": BRAND_DOMAIN,
                "entity_name": "Acme",
                "competitor_category": "direct_competitor",
                "page_type": "pricing",
                "is_spanish": "true",
            }
        )
        _write_sitemap_csv(settings, rows)
        with pytest.raises(SourceComplianceError):
            load_sitemap_inventory(settings)


class TestMonthlyReview:
    def _setup(self, tmp_path):
        settings = _make_settings(tmp_path)
        _write_sitemap_csv(
            settings,
            [
                {
                    "url": "https://rival.io/pricing",
                    "domain": "rival.io",
                    "entity_name": "Rival",
                    "competitor_category": "direct_competitor",
                    "page_type": "pricing",
                    "is_spanish": "true",
                },
                {
                    "url": "https://rival.io/compare",
                    "domain": "rival.io",
                    "entity_name": "Rival",
                    "competitor_category": "direct_competitor",
                    "page_type": "comparison",
                    "is_spanish": "true",
                },
            ],
        )
        return settings

    def test_dry_run_writes_nothing(self, tmp_path):
        settings = self._setup(tmp_path)
        result = build_monthly_competitor_review(settings, dry_run=True, run_date="2026-06-25")
        assert result.dry_run is True
        assert result.outputs == []
        assert result.network_calls == 0
        assert str(result.run_date) == "2026-06-25"
        # Summary rows carry run_date and required columns.
        assert result.summary_rows
        assert result.summary_rows[0]["run_date"] == "2026-06-25"
        plan = render_dry_run_plan(result)
        assert "No network calls were made" in plan

    def test_write_data_produces_outputs(self, tmp_path):
        settings = self._setup(tmp_path)
        result = build_monthly_competitor_review(
            settings, write_data=True, run_date="2026-06-25"
        )
        assert result.dry_run is False
        output_names = [path.name for path in result.outputs]
        # CSV dataset + schema doc + evidence manifest.
        assert "monthly-competitor-review.csv" in output_names
        assert "monthly-competitor-review.md" in output_names
        assert "manifest.md" in output_names

        csv_path = settings.data_processed_dir / "monthly-competitor-review.csv"
        assert csv_path.exists()
        with csv_path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        assert rows
        assert all(set(row.keys()) >= {"domain", "priority_score", "priority_tier"} for row in rows)

    def test_report_markdown_is_english(self, tmp_path):
        settings = self._setup(tmp_path)
        result = build_monthly_competitor_review(
            settings, report=True, write_data=True, run_date="2026-06-25"
        )
        report_path = next(
            path for path in result.outputs if path.name == "2026-06-25-competitor-review.md"
        )
        text = report_path.read_text(encoding="utf-8")
        # Generic English template must not emit the original Spanish prose.
        assert "Competitor Monthly Review" in text
        assert "Confidence level" in text
        assert "Priority pages" in text
