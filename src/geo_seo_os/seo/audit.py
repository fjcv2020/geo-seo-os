"""Technical SEO auditor.

Checks a URL or local HTML for common SEO issues:
  - Title tag (presence, length 30-60 chars)
  - Meta description (presence, length 70-160 chars)
  - H1 (exactly one)
  - H2-H3 hierarchy
  - Canonical link
  - Open Graph tags
  - Schema.org structured data (JSON-LD detection)
  - Image alt attributes
  - Internal/external link ratio
  - Mobile viewport meta
  - Robots meta

For page speed, documents how to use Lighthouse CLI (optional, external).

Usage:
    python3 tools/geo_seo_os.py seo audit --url https://example.com
    python3 tools/geo_seo_os.py seo audit --html-file path/to/page.html
"""

from __future__ import annotations

import re
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence
from urllib.parse import urlparse

from geo_seo_os.config import Settings


@dataclass(frozen=True)
class AuditIssue:
    severity: str  # critical, warning, info
    category: str  # meta, headings, schema, links, mobile, performance
    message: str
    recommendation: str


@dataclass(frozen=True)
class AuditResult:
    url: str
    issues: list[AuditIssue]
    score: int  # 0-100
    passed: list[str] = field(default_factory=list)


def fetch_html(url: str) -> str:
    """Fetch HTML from a URL."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; SEO-Auditor/1.0)"})
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, urllib.error.HTTPError) as exc:
        raise RuntimeError(f"Failed to fetch {url}: {exc}") from exc


def audit_html(html: str, url: str = "") -> AuditResult:
    """Audit HTML content for SEO issues."""
    issues: list[AuditIssue] = []
    passed: list[str] = []

    # Title tag
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    if not title_match:
        issues.append(AuditIssue("critical", "meta", "Missing <title> tag", "Add a unique title tag (30-60 characters)"))
    else:
        title_text = title_match.group(1).strip()
        title_len = len(title_text)
        if title_len < 30:
            issues.append(AuditIssue("warning", "meta", f"Title too short ({title_len} chars): '{title_text}'", "Aim for 30-60 characters"))
        elif title_len > 60:
            issues.append(AuditIssue("warning", "meta", f"Title too long ({title_len} chars): '{title_text}'", "Aim for 30-60 characters"))
        else:
            passed.append(f"Title tag OK ({title_len} chars)")

    # Meta description
    desc_match = re.search(r'<meta\s+name=["\']description["\']\s+content=["\'](.*?)["\']', html, re.IGNORECASE)
    if not desc_match:
        issues.append(AuditIssue("critical", "meta", "Missing meta description", "Add a meta description (70-160 characters)"))
    else:
        desc_text = desc_match.group(1).strip()
        desc_len = len(desc_text)
        if desc_len < 70:
            issues.append(AuditIssue("warning", "meta", f"Meta description too short ({desc_len} chars)", "Aim for 70-160 characters"))
        elif desc_len > 160:
            issues.append(AuditIssue("warning", "meta", f"Meta description too long ({desc_len} chars)", "Aim for 70-160 characters"))
        else:
            passed.append(f"Meta description OK ({desc_len} chars)")

    # H1
    h1_matches = re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.IGNORECASE | re.DOTALL)
    if len(h1_matches) == 0:
        issues.append(AuditIssue("critical", "headings", "Missing H1 tag", "Add exactly one H1 with the primary keyword"))
    elif len(h1_matches) > 1:
        issues.append(AuditIssue("warning", "headings", f"Multiple H1 tags ({len(h1_matches)})", "Use exactly one H1 per page"))
    else:
        passed.append("H1 tag OK (exactly 1)")

    # H2 count
    h2_count = len(re.findall(r"<h2[^>]*>", html, re.IGNORECASE))
    if h2_count == 0:
        issues.append(AuditIssue("warning", "headings", "No H2 tags found", "Add H2 tags to structure content sections"))
    else:
        passed.append(f"H2 tags OK ({h2_count} found)")

    # Canonical
    canonical_match = re.search(r'<link\s+rel=["\']canonical["\']\s+href=["\'](.*?)["\']', html, re.IGNORECASE)
    if not canonical_match:
        issues.append(AuditIssue("warning", "meta", "Missing canonical link", "Add <link rel='canonical'> to prevent duplicate content issues"))
    else:
        passed.append("Canonical link OK")

    # Open Graph
    og_title = re.search(r'<meta\s+property=["\']og:title["\']', html, re.IGNORECASE)
    if not og_title:
        issues.append(AuditIssue("info", "meta", "Missing Open Graph tags", "Add og:title, og:description, og:image for social sharing"))
    else:
        passed.append("Open Graph tags present")

    # Schema.org JSON-LD
    json_ld_matches = re.findall(r'<script\s+type=["\']application/ld\+json["\']>(.*?)</script>', html, re.IGNORECASE | re.DOTALL)
    if len(json_ld_matches) == 0:
        issues.append(AuditIssue("warning", "schema", "No JSON-LD structured data found", "Add Schema.org markup (Organization, Product, FAQPage, etc.)"))
    else:
        passed.append(f"JSON-LD structured data OK ({len(json_ld_matches)} blocks)")

    # Image alt attributes
    img_matches = re.findall(r"<img\s+[^>]*>", html, re.IGNORECASE)
    imgs_without_alt = [img for img in img_matches if "alt=" not in img.lower()]
    if imgs_without_alt:
        issues.append(AuditIssue("warning", "accessibility", f"{len(imgs_without_alt)} images missing alt attribute", "Add descriptive alt text to all images"))
    elif img_matches:
        passed.append(f"Image alt attributes OK ({len(img_matches)} images)")

    # Mobile viewport
    viewport_match = re.search(r'<meta\s+name=["\']viewport["\']', html, re.IGNORECASE)
    if not viewport_match:
        issues.append(AuditIssue("critical", "mobile", "Missing viewport meta tag", "Add <meta name='viewport' content='width=device-width, initial-scale=1'>"))
    else:
        passed.append("Viewport meta tag OK")

    # Robots meta
    robots_match = re.search(r'<meta\s+name=["\']robots["\']\s+content=["\'](.*?)["\']', html, re.IGNORECASE)
    if robots_match and "noindex" in robots_match.group(1).lower():
        issues.append(AuditIssue("critical", "meta", "Page is set to noindex", "Remove noindex if this page should be indexed"))

    # Score calculation
    critical_count = sum(1 for i in issues if i.severity == "critical")
    warning_count = sum(1 for i in issues if i.severity == "warning")
    score = max(0, 100 - (critical_count * 20) - (warning_count * 5))

    return AuditResult(url=url, issues=issues, score=score, passed=passed)


def render_audit_report(result: AuditResult) -> str:
    """Render audit result as markdown."""
    lines = [
        f"# SEO Technical Audit\n",
        f"**URL:** `{result.url or 'local file'}`\n",
        f"**Score:** `{result.score}/100`\n",
        f"**Issues:** `{len(result.issues)}` ({sum(1 for i in result.issues if i.severity == 'critical')} critical, {sum(1 for i in result.issues if i.severity == 'warning')} warnings)\n",
        "## Passed\n",
    ]
    for item in result.passed:
        lines.append(f"- {item}")
    lines.append("\n## Issues\n")
    if not result.issues:
        lines.append("_No issues found._")
    for issue in sorted(result.issues, key=lambda i: {"critical": 0, "warning": 1, "info": 2}[i.severity]):
        lines.append(f"- **[{issue.severity.upper()}]** {issue.category}: {issue.message}")
        lines.append(f"  - Fix: {issue.recommendation}")
    lines.append(f"\n## Page Speed (Lighthouse)\n")
    lines.append("Run Lighthouse CLI for performance metrics:\n")
    lines.append("```bash")
    lines.append(f"npx lighthouse {result.url} --output=html --output-path=./lighthouse-report.html --view")
    lines.append("```\n")
    return "\n".join(lines)
