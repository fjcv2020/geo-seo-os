"""Offline competitor sitemap inventory and monthly review planning.

This module is brand-agnostic: the brand's own domain is blocked automatically
(read from ``settings.project.brand_domain``) and the strategic signal terms are
configurable with generic English defaults that work for any software/SaaS
project.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Sequence
from urllib.parse import unquote, urlparse

from geo_seo_os.config import Settings
from geo_seo_os.reporting.manifests import write_run_manifest


SITEMAP_DATASET = "competitor-sitemap-urls.csv"
MONTHLY_REVIEW_DATASET = "monthly-competitor-review.csv"
WORKFLOW = "competitor_monthly_review"

ALLOWED_SOURCE_KINDS = {
    "processed_competitor_sitemap",
    "public_competitor_page",
    "public_competitor_sitemap",
    "public_robots_sitemap",
}

# Generic infrastructure domains blocked for every project. The brand's own
# domain is added dynamically via ``build_blocked_domains(settings)`` so it is
# never treated as a competitor.
BLOCKED_DOMAINS = {
    "google.com",
    "google.es",
    "amazon.es",
    "amazon.com",
    "microsoft.com",
    "apple.com",
}

BLOCKED_HOST_FRAGMENTS = (
    "vertexaisearch.cloud.google.com",
    "google.com/grounding-api-redirect",
)

PRIORITY_PAGE_TYPES = {"pricing", "comparison", "legal_guide", "sector", "landing", "blog", "faq"}

# Generic English signal terms that work for any software/SaaS project. These
# are the defaults; callers may pass their own ``signal_terms`` mapping to
# ``classify_url_indicators`` / ``load_sitemap_inventory`` for localized or
# vertical-specific lexicons.
DEFAULT_SIGNAL_TERMS: dict[str, tuple[str, ...]] = {
    "pricing": (
        "pricing",
        "price",
        "prices",
        "plan",
        "plans",
        "pricing-plan",
        "/pricing",
        "cost",
        "costs",
        "subscription",
        "billing",
    ),
    "comparison": (
        "comparison",
        "compare",
        "vs-",
        "versus",
        "alternative",
        "alternatives",
        "best",
        "top",
        "ranking",
        "review",
        "reviews",
    ),
    "legal": (
        "legal",
        "compliance",
        "regulation",
        "regulatory",
        "gdpr",
        "policy",
        "terms",
        "privacy",
        "security",
        "certification",
    ),
    "sector": (
        "industry",
        "enterprise",
        "startup",
        "saas",
        "b2b",
        "b2c",
        "ecommerce",
        "healthcare",
        "finance",
        "education",
        "retail",
    ),
    "blog": (
        "/blog/",
        "/articles/",
        "/news/",
        "/magazine/",
        "/resources/",
        "/insights/",
    ),
}

MONTHLY_REVIEW_COLUMNS = [
    "run_date",
    "domain",
    "entity_name",
    "competitor_category",
    "total_urls",
    "spanish_urls",
    "spanish_ratio",
    "pricing_pages",
    "comparison_pages",
    "legal_pages",
    "sector_pages",
    "blog_pages",
    "strategic_pages",
    "priority_score",
    "priority_tier",
    "top_page_types",
    "priority_urls",
    "gaps",
    "source_dataset",
    "claim_status",
    "confidence",
]


class SourceComplianceError(ValueError):
    """Raised when a competitor source is blocked by compliance policy."""


@dataclass(frozen=True)
class SitemapInventory:
    """Classified sitemap inventory derived from the processed CSV."""

    source_path: Path
    domain_rows: list[dict[str, object]]
    page_rows: list[dict[str, object]]


@dataclass(frozen=True)
class MonthlyCompetitorReviewResult:
    """Result for dry-run/report/write-data monthly competitor review."""

    run_date: date
    inventory: SitemapInventory
    summary_rows: list[dict[str, object]]
    priority_pages: list[dict[str, object]]
    outputs: list[Path]
    dry_run: bool
    network_calls: int = 0


def normalize_domain(value: str) -> str:
    """Normalize domains and URLs to a bare host without ``www``."""
    text = (value or "").strip().lower()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"//{text}")
    host = parsed.hostname or text.split("/", 1)[0].split(":", 1)[0]
    host = host.rstrip(".")
    while host.startswith("www."):
        host = host[4:]
    return host


def build_blocked_domains(settings: Settings) -> set[str]:
    """Return the set of blocked domains, including the brand's own domain.

    The brand domain is read from ``settings.project.brand_domain`` so the
    project never analyzes itself as a competitor.
    """
    blocked = set(BLOCKED_DOMAINS)
    brand_domain = normalize_domain(settings.project.brand_domain)
    if brand_domain:
        blocked.add(brand_domain)
    return blocked


def check_source_allowed(
    domain: str,
    *,
    source_kind: str,
    blocked_domains: set[str] | None = None,
) -> None:
    """Block domains or source types that are not explicitly allowed.

    ``blocked_domains`` defaults to the module-level :data:`BLOCKED_DOMAINS`.
    Callers analyzing a specific project should pass
    ``build_blocked_domains(settings)`` so the brand's own domain is excluded.
    """
    normalized = normalize_domain(domain)
    if source_kind not in ALLOWED_SOURCE_KINDS:
        raise SourceComplianceError(f"Source kind `{source_kind}` is not ALLOWED for competitor workflows.")
    blocked = blocked_domains if blocked_domains is not None else BLOCKED_DOMAINS
    blocked_domain = normalized in blocked or any(
        normalized.endswith(f".{blocked}") for blocked in blocked
    )
    if blocked_domain or any(fragment in normalized for fragment in BLOCKED_HOST_FRAGMENTS):
        raise SourceComplianceError(f"Domain `{normalized}` is BLOCKED for competitor workflows.")
    if not normalized:
        raise SourceComplianceError("Empty domain is not ALLOWED for competitor workflows.")


def load_sitemap_inventory(
    settings: Settings,
    source_path: Path | None = None,
    signal_terms: Mapping[str, Sequence[str]] | None = None,
) -> SitemapInventory:
    """Read and classify ``competitor-sitemap-urls.csv`` without network access."""
    path = source_path or settings.data_processed_dir / SITEMAP_DATASET
    rows = _read_required_csv(path)
    blocked_domains = build_blocked_domains(settings)
    terms = signal_terms if signal_terms is not None else DEFAULT_SIGNAL_TERMS
    domain_groups: dict[tuple[str, str, str], dict[str, object]] = {}
    page_rows: list[dict[str, object]] = []

    for raw in rows:
        url = str(raw.get("url") or "")
        domain = normalize_domain(str(raw.get("domain") or url or ""))
        url_domain = normalize_domain(url)
        check_source_allowed(domain, source_kind="processed_competitor_sitemap", blocked_domains=blocked_domains)
        if url_domain:
            check_source_allowed(
                url_domain, source_kind="processed_competitor_sitemap", blocked_domains=blocked_domains
            )
            if url_domain != domain and not url_domain.endswith(f".{domain}"):
                if _is_static_asset_url(url):
                    continue
                raise SourceComplianceError(
                    f"URL host `{url_domain}` does not match declared domain `{domain}`."
                )
        entity_name = str(raw.get("entity_name") or domain)
        category = str(raw.get("competitor_category") or raw.get("domain_category") or "needs_review")
        page_type = str(raw.get("page_type") or "other")
        spanish = _as_bool(raw.get("is_spanish"))
        indicators = classify_url_indicators(url, page_type, signal_terms=terms)
        key = (domain, entity_name, category)
        group = domain_groups.setdefault(
            key,
            {
                "domain": domain,
                "entity_name": entity_name,
                "competitor_category": category,
                "total_urls": 0,
                "spanish_urls": 0,
                "pricing_pages": 0,
                "comparison_pages": 0,
                "legal_pages": 0,
                "sector_pages": 0,
                "blog_pages": 0,
                "strategic_pages": 0,
                "_page_types": Counter(),
                "_priority_urls": [],
            },
        )
        group["total_urls"] = int(group["total_urls"]) + 1
        group["spanish_urls"] = int(group["spanish_urls"]) + (1 if spanish else 0)
        group["pricing_pages"] = int(group["pricing_pages"]) + (1 if indicators["pricing"] else 0)
        group["comparison_pages"] = int(group["comparison_pages"]) + (1 if indicators["comparison"] else 0)
        group["legal_pages"] = int(group["legal_pages"]) + (1 if indicators["legal"] else 0)
        group["sector_pages"] = int(group["sector_pages"]) + (1 if indicators["sector"] else 0)
        group["blog_pages"] = int(group["blog_pages"]) + (1 if indicators["blog"] else 0)
        group["strategic_pages"] = int(group["strategic_pages"]) + (1 if _is_priority_page(page_type, indicators) else 0)
        group["_page_types"][page_type] += 1

        page = {
            "domain": domain,
            "entity_name": entity_name,
            "competitor_category": category,
            "url": url,
            "page_type": page_type,
            "is_spanish": spanish,
            "pricing_indicator": indicators["pricing"],
            "comparison_indicator": indicators["comparison"],
            "legal_indicator": indicators["legal"],
            "sector_indicator": indicators["sector"],
            "blog_indicator": indicators["blog"],
            "is_priority_page": _is_priority_page(page_type, indicators),
            "page_priority_score": _page_priority_score(page_type, indicators, spanish),
        }
        page_rows.append(page)
        if page["is_priority_page"]:
            group["_priority_urls"].append((int(page["page_priority_score"]), url))

    domain_rows = [_finalize_domain_row(row) for row in domain_groups.values()]
    domain_rows.sort(key=lambda row: (-int(row["priority_score"]), str(row["domain"])))
    page_rows.sort(key=lambda row: (-int(row["page_priority_score"]), str(row["domain"]), str(row["url"])))
    return SitemapInventory(source_path=path, domain_rows=domain_rows, page_rows=page_rows)


def build_monthly_competitor_review(
    settings: Settings,
    *,
    dry_run: bool = False,
    report: bool = False,
    write_data: bool = False,
    run_date: str | date | None = None,
    limit: int | None = None,
    signal_terms: Mapping[str, Sequence[str]] | None = None,
) -> MonthlyCompetitorReviewResult:
    """Build the offline monthly competitor review and optionally write outputs."""
    parsed_date = _parse_run_date(run_date)
    inventory = load_sitemap_inventory(settings, signal_terms=signal_terms)
    all_summary_rows = [_with_run_date(row, parsed_date) for row in inventory.domain_rows]
    all_priority_pages = inventory.page_rows
    summary_rows = all_summary_rows
    priority_pages = all_priority_pages
    if limit is not None and limit > 0:
        summary_rows = summary_rows[:limit]
        priority_domains = {str(row["domain"]) for row in summary_rows}
        priority_pages = [row for row in priority_pages if str(row["domain"]) in priority_domains][: limit * 5]

    outputs: list[Path] = []
    if dry_run:
        return MonthlyCompetitorReviewResult(parsed_date, inventory, summary_rows, priority_pages, outputs, True)

    if report:
        report_path = settings.reports_dir / "monthly" / f"{parsed_date.isoformat()}-competitor-review.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            render_monthly_report(summary_rows, priority_pages, run_date=parsed_date, limit=limit),
            encoding="utf-8",
        )
        outputs.append(report_path)

    if write_data:
        output_csv = settings.data_processed_dir / MONTHLY_REVIEW_DATASET
        schema_path = settings.data_schemas_dir / "monthly-competitor-review.md"
        _write_monthly_review_csv(output_csv, all_summary_rows)
        _write_monthly_review_schema(schema_path)
        outputs.extend([output_csv, schema_path])

    if report or write_data:
        run_id_prefix = "write_data_report" if report and write_data else "write_data" if write_data else "report"
        manifest = write_run_manifest(
            settings=settings,
            workflow=WORKFLOW,
            run_id=f"{run_id_prefix}_{parsed_date.isoformat()}",
            inputs=[_rel(settings, inventory.source_path)],
            outputs=[_rel(settings, path) for path in outputs],
            costs={"network_calls": 0, "actual_cost_usd": "0.000000"},
            privacy=[
                "No reviewer identifiers stored.",
                "Only URL-level sitemap metadata and aggregate signals were written.",
            ],
            compliance=[
                "No network calls were made.",
                "All rows passed offline source compliance allow/block checks.",
                "Future crawler execution must call check_source_allowed before requesting any URL.",
            ],
            generated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            run_date=parsed_date,
        )
        outputs.append(manifest)

    return MonthlyCompetitorReviewResult(parsed_date, inventory, summary_rows, priority_pages, outputs, False)


def render_dry_run_plan(result: MonthlyCompetitorReviewResult, *, limit: int | None = None) -> str:
    """Render a concise CLI dry-run plan."""
    domain_count = len(result.inventory.domain_rows)
    page_count = len(result.inventory.page_rows)
    lines = [
        f"competitor_monthly dry_run domains={domain_count} pages={page_count} network_calls=0",
        "priority_domains:",
    ]
    for row in result.summary_rows[: limit or len(result.summary_rows)]:
        lines.append(
            f"- {row['domain']} score={row['priority_score']} tier={row['priority_tier']} "
            f"strategic_pages={row['strategic_pages']} gaps={row['gaps'] or 'none'}"
        )
    lines.append("priority_pages:")
    for row in result.priority_pages[: limit or 10]:
        lines.append(f"- {row['domain']} {row['page_type']} score={row['page_priority_score']} {row['url']}")
    lines.append("No network calls were made. No files were written.")
    return "\n".join(lines)


def render_monthly_report(
    summary_rows: Sequence[dict[str, object]],
    priority_pages: Sequence[dict[str, object]],
    *,
    run_date: date,
    limit: int | None = None,
) -> str:
    """Render the offline monthly competitor markdown report."""
    top_domains = summary_rows[: limit or 10]
    top_pages = priority_pages[: limit or 15]
    domain_lines = "\n".join(
        "| {domain} | {competitor_category} | {priority_score} | {strategic_pages} | {pricing_pages} | {comparison_pages} | {legal_pages} | {sector_pages} | {gaps} |".format(
            **row
        )
        for row in top_domains
    )
    page_lines = "\n".join(
        f"- `{row['domain']}` `{row['page_type']}` score `{row['page_priority_score']}`: {row['url']}"
        for row in top_pages
    )
    return (
        "---\n"
        "type: analysis\n"
        "status: draft\n"
        "owner: team\n"
        f"last_reviewed: {run_date.isoformat()}\n"
        "freshness: monthly\n"
        "sources:\n"
        f"  - data/processed/{SITEMAP_DATASET}\n"
        "claim_status_required: true\n"
        "confidence: medium\n"
        "---\n\n"
        f"# Competitor Monthly Review - {run_date.isoformat()}\n\n"
        f"Date: `{run_date.isoformat()}`\n\n"
        "Confidence level: `Medium`.\n"
        "Claim status: `draft`, internal use. Do not use externally without review.\n"
        f"Source attribution: `data/processed/{SITEMAP_DATASET}`.\n\n"
        "## Evidence\n\n"
        "Offline inventory derived from existing processed sitemaps. No network, scraping, or paid calls were made.\n\n"
        "| Domain | Category | Score | Strategic pages | Pricing | Comparison | Legal | Sector | Gaps |\n"
        "|---|---|---:|---:|---:|---:|---:|---:|---|\n"
        f"{domain_lines}\n\n"
        "### Priority pages\n\n"
        f"{page_lines or '- No priority pages found.'}\n\n"
        "## Interpretation\n\n"
        "- Recommendation: prioritize high-score, low-gap domains for editorial reverse engineering; confidence `Medium`; evidence: domain table.\n"
        "- Recommendation: close own gaps against recurring pricing, comparison, legal, and sector patterns; confidence `Medium`; evidence: per-page-type counters.\n"
        "- hypothesis: manually validate any competitive claim before turning it into a public brief.\n"
    )


def classify_url_indicators(
    url: str,
    page_type: str,
    signal_terms: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, bool]:
    """Classify strategic page signals from existing URL metadata.

    ``signal_terms`` defaults to :data:`DEFAULT_SIGNAL_TERMS`. Pass a custom
    mapping (with the same keys: pricing, comparison, legal, sector, blog) to
    localize or specialize detection for a given vertical.
    """
    terms = signal_terms if signal_terms is not None else DEFAULT_SIGNAL_TERMS
    lowered = f"{url} {page_type}".lower()
    return {
        "pricing": page_type == "pricing" or _contains_any(lowered, terms["pricing"]),
        "comparison": page_type == "comparison" or _contains_any(lowered, terms["comparison"]),
        "legal": page_type == "legal_guide" or _contains_any(lowered, terms["legal"]),
        "sector": page_type == "sector" or _contains_any(lowered, terms["sector"]),
        "blog": page_type == "blog" or _contains_any(lowered, terms["blog"]),
    }


def _read_required_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        raise FileNotFoundError(f"missing or empty input: {path.name}")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    if not reader.fieldnames or not rows:
        raise FileNotFoundError(f"missing or empty input: {path.name}")
    return rows


def _as_bool(value: object) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "si", "sí"}


def _contains_any(text: str, terms: Iterable[str]) -> bool:
    return any(term in text for term in terms)


def _is_static_asset_url(url: str) -> bool:
    path = unquote(urlparse(url).path.lower()).rstrip(").,;")
    return path.endswith(
        (
            ".avif",
            ".css",
            ".gif",
            ".ico",
            ".jpeg",
            ".jpg",
            ".js",
            ".pdf",
            ".png",
            ".svg",
            ".webp",
            ".woff",
            ".woff2",
        )
    )


def _is_priority_page(page_type: str, indicators: dict[str, bool]) -> bool:
    return page_type in PRIORITY_PAGE_TYPES or any(indicators.values())


def _page_priority_score(page_type: str, indicators: dict[str, bool], spanish: bool) -> int:
    score = 10
    if page_type in PRIORITY_PAGE_TYPES:
        score += 20
    score += 8 if spanish else 0
    score += 18 if indicators["pricing"] else 0
    score += 16 if indicators["comparison"] else 0
    score += 14 if indicators["legal"] else 0
    score += 12 if indicators["sector"] else 0
    score += 6 if indicators["blog"] else 0
    return score


def _finalize_domain_row(row: dict[str, object]) -> dict[str, object]:
    total = int(row["total_urls"])
    spanish = int(row["spanish_urls"])
    page_types = row.pop("_page_types")
    priority_urls = sorted(row.pop("_priority_urls"), key=lambda item: (-item[0], item[1]))
    spanish_ratio = round(spanish / total, 3) if total else 0
    priority_score = _domain_priority_score(row, spanish_ratio)
    finalized = {
        **row,
        "spanish_ratio": spanish_ratio,
        "priority_score": priority_score,
        "priority_tier": _priority_tier(priority_score),
        "top_page_types": " | ".join(f"{name}:{count}" for name, count in page_types.most_common(8)),
        "priority_urls": " | ".join(url for _score, url in priority_urls[:5]),
        "gaps": _domain_gaps(row, spanish_ratio),
        "source_dataset": f"data/processed/{SITEMAP_DATASET}",
        "claim_status": "draft",
        "confidence": "medium",
    }
    return finalized


def _domain_priority_score(row: dict[str, object], spanish_ratio: float) -> int:
    category = str(row["competitor_category"])
    category_score = {
        "direct_competitor": 200,
        "indirect_competitor": 140,
        "directory_comparator": 100,
        "publisher_media": 80,
        "government_authority": 70,
    }.get(category, 40)
    strategic = min(int(row["strategic_pages"]) * 8, 180)
    indicators = (
        min(int(row["pricing_pages"]), 5) * 10
        + min(int(row["comparison_pages"]), 5) * 9
        + min(int(row["legal_pages"]), 5) * 8
        + min(int(row["sector_pages"]), 5) * 7
        + min(int(row["blog_pages"]), 20) * 2
    )
    return int(category_score + strategic + indicators + round(spanish_ratio * 30))


def _priority_tier(score: int) -> str:
    if score >= 360:
        return "p0"
    if score >= 260:
        return "p1"
    if score >= 170:
        return "p2"
    return "p3"


def _domain_gaps(row: dict[str, object], spanish_ratio: float) -> str:
    gaps = []
    if int(row["pricing_pages"]) == 0:
        gaps.append("missing_pricing")
    if int(row["comparison_pages"]) == 0:
        gaps.append("missing_comparison")
    if int(row["legal_pages"]) == 0:
        gaps.append("missing_legal")
    if int(row["sector_pages"]) == 0:
        gaps.append("missing_sector")
    if spanish_ratio < 0.5:
        gaps.append("weak_spanish_coverage")
    return " | ".join(gaps)


def _with_run_date(row: dict[str, object], run_date: date) -> dict[str, object]:
    output = {"run_date": run_date.isoformat(), **row}
    return {column: output.get(column, "") for column in MONTHLY_REVIEW_COLUMNS}


def _write_monthly_review_csv(path: Path, rows: Sequence[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=MONTHLY_REVIEW_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in MONTHLY_REVIEW_COLUMNS})


def _write_monthly_review_schema(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = "\n".join(f"- `{column}`" for column in MONTHLY_REVIEW_COLUMNS)
    path.write_text(
        "---\n"
        "type: data-schema\n"
        "status: active\n"
        "owner: team\n"
        f"last_reviewed: {date.today().isoformat()}\n"
        "freshness: monthly\n"
        "sources:\n"
        f"  - data/processed/{SITEMAP_DATASET}\n"
        "claim_status_required: true\n"
        "confidence: medium\n"
        "---\n\n"
        "# Schema: monthly-competitor-review\n\n"
        f"- Data file: `data/processed/{MONTHLY_REVIEW_DATASET}`\n"
        f"- Source: derived offline from `data/processed/{SITEMAP_DATASET}`.\n"
        "- Canonical use: internal monthly competitor workflow planning, not public claims without review.\n\n"
        "## Columns\n\n"
        f"{columns}\n\n"
        "## Review Notes\n\n"
        "- No network calls are required to generate this dataset.\n"
        "- Rows contain domain and URL metadata only; no reviewer identifiers are stored.\n",
        encoding="utf-8",
    )


def _parse_run_date(value: str | date | None) -> date:
    if value is None:
        return date.today()
    if isinstance(value, date):
        return value
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("date must use YYYY-MM-DD")
    return date.fromisoformat(value)


def _rel(settings: Settings, path: Path) -> Path:
    try:
        return path.relative_to(settings.repo_root)
    except ValueError:
        return path
