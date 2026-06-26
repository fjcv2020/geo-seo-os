"""Competitor analysis subpackage.

Offline competitor sitemap inventory and monthly review planning. The brand's
own domain is blocked automatically (read from ``settings.project.brand_domain``)
and strategic signal terms use generic English defaults that work for any
software/SaaS project.
"""

from __future__ import annotations

from geo_seo_os.competitors.sitemap import (
    ALLOWED_SOURCE_KINDS,
    BLOCKED_DOMAINS,
    BLOCKED_HOST_FRAGMENTS,
    DEFAULT_SIGNAL_TERMS,
    MONTHLY_REVIEW_COLUMNS,
    MONTHLY_REVIEW_DATASET,
    PRIORITY_PAGE_TYPES,
    SITEMAP_DATASET,
    WORKFLOW,
    MonthlyCompetitorReviewResult,
    SitemapInventory,
    SourceComplianceError,
    build_blocked_domains,
    build_monthly_competitor_review,
    check_source_allowed,
    classify_url_indicators,
    load_sitemap_inventory,
    normalize_domain,
    render_dry_run_plan,
    render_monthly_report,
)

__all__ = [
    "ALLOWED_SOURCE_KINDS",
    "BLOCKED_DOMAINS",
    "BLOCKED_HOST_FRAGMENTS",
    "DEFAULT_SIGNAL_TERMS",
    "MONTHLY_REVIEW_COLUMNS",
    "MONTHLY_REVIEW_DATASET",
    "PRIORITY_PAGE_TYPES",
    "SITEMAP_DATASET",
    "WORKFLOW",
    "MonthlyCompetitorReviewResult",
    "SitemapInventory",
    "SourceComplianceError",
    "build_blocked_domains",
    "build_monthly_competitor_review",
    "check_source_allowed",
    "classify_url_indicators",
    "load_sitemap_inventory",
    "normalize_domain",
    "render_dry_run_plan",
    "render_monthly_report",
]
