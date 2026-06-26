"""Command-line interface for the GEO/SEO OS.

Provides governance checks (wiki, claims, sources, freshness, secrets) and
route groups for offline planning (costs, approvals, providers, reports,
dashboard, competitors, score).

All operations are offline by default. Paid provider execution requires
an explicit approval file.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from geo_seo_os.config import Settings
from geo_seo_os.geo.cost_guard import (
    ApprovalRequired,
    estimate_provider_costs,
    render_cost_estimate,
    require_valid_approval,
)
from geo_seo_os.geo.panel import load_provider_panel
from geo_seo_os.geo.providers import get_provider
from geo_seo_os.governance.approvals import (
    build_approval_pack,
    deduplicate_approval_rows,
    estimate_counts_from_rows,
    load_approval_rows_from_datasets,
)
from geo_seo_os.governance.data_catalog import (
    discover_catalog_entries,
    validate_catalog_entries,
    write_data_catalog,
)
from geo_seo_os.reporting.dashboard import build_dashboard
from geo_seo_os.reporting.manifests import write_run_manifest
from geo_seo_os.reporting.weekly import build_weekly_report
from geo_seo_os.geo.panel_generator import build_geo_panel
from geo_seo_os.seo.audit import audit_html, fetch_html, render_audit_report


_SETTINGS: Settings | None = None

REQUIRED_WIKI = [
    "index.md",
    "00-start-here.md",
    "01-current-state.md",
    "02-seo-geo-strategy.md",
    "03-keywords-intents.md",
    "04-competitors.md",
    "05-content-plan.md",
    "06-web-priorities.md",
    "07-legal-claims.md",
    "08-monitoring.md",
    "09-non-content-actions.md",
    "10-product-truth.md",
    "11-next-actions.md",
]

REQUIRED_FRONTMATTER = [
    "type",
    "status",
    "owner",
    "last_reviewed",
    "freshness",
    "sources",
    "claim_status_required",
    "confidence",
]

FORBIDDEN_CLAIMS = [
    r"100%\s+(?:legal|compliant|guaranteed|free)",
    r"guaranteed\s+(?:results|ranking|compliance)",
    r"ready\s+for\s+(?:inspection|audit)\s+guaranteed",
    r"tamper-proof",
    r"unhackable",
]

SECRET_PATTERNS = [".env", "token", "credential", "credentials", "secret", ".pem", ".key", ".p12", ".p8"]
SECRET_CONTENT_PATTERNS = [
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{20,}\b", re.IGNORECASE),
    re.compile(
        r"\b(?:OPENAI_API_KEY|PERPLEXITY_API_KEY|GEMINI_API_KEY|ANTHROPIC_API_KEY|"
        r"DATAFORSEO_PASSWORD|DATAFORSEO_LOGIN)\s*[:=]\s*['\"]?"
        r"(?!YOUR_|REPLACE|REDACTED|redacted|<|xxxx|SET\b|UNSET\b)[A-Za-z0-9_./+=:@-]{12,}",
        re.IGNORECASE,
    ),
]
SECRET_FILENAME_ALLOWLIST = {".env.example", "secret_scan.py"}

ROUTE_GROUPS = (
    "costs",
    "approvals",
    "providers",
    "reports",
    "dashboard",
    "competitors",
    "evidence",
    "data",
    "score",
    "seo",
    "init",
)


def get_settings() -> Settings:
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = Settings.load(Path.cwd())
    return _SETTINGS


def get_settings_no_env() -> Settings:
    return Settings.load(Path.cwd(), load_env=False)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def parse_frontmatter(text: str) -> dict[str, object]:
    if not text.startswith("---\n"):
        return {}
    try:
        raw = text.split("---\n", 2)[1]
    except IndexError:
        return {}
    data: dict[str, object] = {}
    current: str | None = None
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("- ") and current:
            data.setdefault(current, [])
            if isinstance(data[current], list):
                data[current].append(stripped[2:].strip())
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        current = key.strip()
        data[current] = value.strip() or []
    return data


# ---------------------------------------------------------------------------
# Governance checks
# ---------------------------------------------------------------------------

def wiki_check() -> int:
    issues: list[str] = []
    settings = get_settings()
    wiki_dir = settings.wiki_dir
    for rel in REQUIRED_WIKI:
        path = wiki_dir / rel
        if not path.exists():
            issues.append(f"missing wiki page: docs/wiki/{rel}")
            continue
        frontmatter = parse_frontmatter(read_text(path))
        for key in REQUIRED_FRONTMATTER:
            if key not in frontmatter:
                issues.append(f"missing frontmatter {key}: docs/wiki/{rel}")
    md_pages = list(wiki_dir.rglob("*.md"))
    if len(md_pages) > 40:
        issues.append(f"too many active wiki pages: {len(md_pages)} > 40")
    for issue in issues:
        print(issue)
    return 1 if issues else 0


def claim_check() -> int:
    issues: list[str] = []
    settings = get_settings()
    wiki_dir = settings.wiki_dir
    for path in wiki_dir.rglob("*.md"):
        rel = path.relative_to(wiki_dir).as_posix()
        if rel in {"07-legal-claims.md", "governance/claim-policy.md"}:
            continue
        text = read_text(path).lower()
        for pattern in FORBIDDEN_CLAIMS:
            if re.search(pattern, text):
                issues.append(f"forbidden claim pattern '{pattern}': {path.relative_to(settings.repo_root)}")
    for issue in issues:
        print(issue)
    return 1 if issues else 0


def secret_scan() -> int:
    repo_root = get_settings().repo_root
    issues = collect_secret_scan_issues(repo_root)
    for issue in issues:
        print(issue)
    return 1 if issues else 0


def collect_secret_scan_issues(repo_root: Path) -> list[str]:
    skip_dirs = {".git", "node_modules", "dist", ".pytest_cache", "__pycache__", "app_state", ".venv"}
    issues: list[str] = []
    for path in repo_root.rglob("*"):
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.is_dir():
            continue
        rel = path.relative_to(repo_root).as_posix()
        if path.name in SECRET_FILENAME_ALLOWLIST:
            continue
        lowered = path.name.lower()
        if any(pattern in lowered for pattern in SECRET_PATTERNS):
            issues.append(f"suspicious secret-like file: {rel}")
        try:
            if path.stat().st_size > 2_000_000:
                continue
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for pattern in SECRET_CONTENT_PATTERNS:
            if pattern.search(text):
                issues.append(f"suspicious secret-like content: {rel}")
                break
    return issues


def source_check() -> int:
    issues: list[str] = []
    settings = get_settings()
    entries = discover_catalog_entries(settings)
    issues = validate_catalog_entries(entries)
    for issue in issues:
        print(issue)
    return 1 if issues else 0


def freshness_check() -> int:
    issues: list[str] = []
    settings = get_settings()
    for path in settings.wiki_dir.rglob("*.md"):
        frontmatter = parse_frontmatter(read_text(path))
        if frontmatter.get("status") == "active" and not frontmatter.get("last_reviewed"):
            issues.append(f"active page missing last_reviewed: {path.relative_to(settings.repo_root)}")
    for issue in issues:
        print(issue)
    return 1 if issues else 0


def run_all() -> int:
    checks = [wiki_check, claim_check, source_check, freshness_check, secret_scan]
    status = 0
    for check in checks:
        status = status or check()
    return status


LEGACY_COMMANDS = {
    "wiki-check": wiki_check,
    "claim-check": claim_check,
    "source-check": source_check,
    "freshness-check": freshness_check,
    "secret-scan": secret_scan,
    "test": run_all,
}


# ---------------------------------------------------------------------------
# Route handlers
# ---------------------------------------------------------------------------

def _run_seo_route(remainder: list[str]) -> int | None:
    if not remainder or remainder[0] != "audit":
        return None

    parser = argparse.ArgumentParser(prog="geo-seo-os seo audit")
    parser.add_argument("--url")
    parser.add_argument("--html-file")
    try:
        args = parser.parse_args(remainder[1:])
    except SystemExit as exc:
        return int(exc.code)

    if not args.url and not args.html_file:
        print("seo audit requires --url or --html-file.", file=sys.stderr)
        return 2

    settings = get_settings()
    if args.html_file:
        html = Path(args.html_file).read_text(encoding="utf-8")
        url = args.html_file
    else:
        try:
            html = fetch_html(args.url)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        url = args.url

    result = audit_html(html, url=url)
    print(render_audit_report(result))
    print(f"\nScore: {result.score}/100")
    return 0 if result.score >= 60 else 1


def _run_score_route(remainder: list[str]) -> int | None:
    if not remainder:
        return None

    if remainder[0] == "panel-generate":
        parser = argparse.ArgumentParser(prog="geo-seo-os score panel-generate")
        parser.add_argument("--write-data", action="store_true")
        parser.add_argument("--max-per-intent", type=int, default=10)
        try:
            args = parser.parse_args(remainder[1:])
        except SystemExit as exc:
            return int(exc.code)

        settings = get_settings_no_env()
        result = build_geo_panel(
            settings,
            write_data=args.write_data,
            max_per_intent=args.max_per_intent,
        )
        print(f"panel_generate prompts={len(result.prompts)} estimated_cost_usd={result.total_estimated_cost:.6f}")
        for prompt in result.prompts[:10]:
            print(f"  {prompt['query_id']}\t{prompt['provider']}\t{prompt['query_text']}")
        if len(result.prompts) > 10:
            print(f"  ... and {len(result.prompts) - 10} more")
        for output in result.outputs:
            print(output.relative_to(settings.repo_root).as_posix())
        print("No provider APIs were called.")
        return 0

    return None


def _run_init_route(remainder: list[str]) -> int | None:
    """Show project configuration status."""
    settings = get_settings_no_env()
    project = settings.project
    print(f"Project: {project.brand}")
    print(f"Domain:  {project.brand_domain}")
    print(f"Market:  {project.market}")
    print(f"Language: {project.language_code} ({project.language_label})")
    print(f"Vertical: {project.vertical}")
    print(f"Geo scale: {project.geo_scale}")
    config_path = settings.repo_root / "project.config"
    if config_path.exists():
        print(f"\nConfig: {config_path.relative_to(settings.repo_root)}")
    else:
        print(f"\nNo project.config found. Copy project.config.example and edit it.")
    return 0


def _run_costs_route(remainder: list[str]) -> int | None:
    if not remainder:
        return None
    if remainder[0] == "status":
        rows, missing = load_approval_rows_from_datasets(get_settings_no_env())
        estimate = estimate_provider_costs(estimate_counts_from_rows(deduplicate_approval_rows(rows)))
        print("Cost guard status\n")
        if missing:
            print(f"Missing datasets ignored: {', '.join(missing)}\n")
        print(render_cost_estimate(estimate))
        return 0

    if remainder[0] != "estimate":
        return None

    parser = argparse.ArgumentParser(prog="geo-seo-os costs estimate")
    parser.add_argument("--dataforseo-serp", type=int, default=0)
    parser.add_argument("--dataforseo-ai-mode", type=int, default=0)
    parser.add_argument("--openai-search", type=int, default=0)
    parser.add_argument("--perplexity", type=int, default=0)
    parser.add_argument("--gemini", type=int, default=0)
    parser.add_argument("--from-datasets", action="store_true")
    try:
        args = parser.parse_args(remainder[1:])
    except SystemExit as exc:
        return int(exc.code)

    counts = {
        "dataforseo_serp": args.dataforseo_serp,
        "dataforseo_ai_mode": args.dataforseo_ai_mode,
        "openai_search": args.openai_search,
        "perplexity": args.perplexity,
        "gemini": args.gemini,
    }
    if args.from_datasets or not any(counts.values()):
        rows, missing = load_approval_rows_from_datasets(get_settings_no_env())
        counts.update(estimate_counts_from_rows(deduplicate_approval_rows(rows)))
        if missing:
            print(f"Missing datasets ignored: {', '.join(missing)}")
    print(render_cost_estimate(estimate_provider_costs(counts)))
    return 0


def _run_approvals_route(remainder: list[str]) -> int | None:
    if not remainder:
        return None
    if remainder[0] == "build":
        parser = argparse.ArgumentParser(prog="geo-seo-os approvals build")
        parser.add_argument("--week")
        parser.add_argument("--date", dest="run_date")
        try:
            args = parser.parse_args(remainder[1:])
        except SystemExit as exc:
            return int(exc.code)
        try:
            parsed_date = date.fromisoformat(args.run_date) if args.run_date else None
            settings = get_settings_no_env()
            result = build_approval_pack(settings=settings, week=args.week, run_date=parsed_date)
        except (ApprovalRequired, FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(result.pack_csv.relative_to(settings.repo_root).as_posix())
        print(result.report_md.relative_to(settings.repo_root).as_posix())
        print(result.manifest_md.relative_to(settings.repo_root).as_posix())
        print(f"rows={result.row_count} estimated_cost_usd={result.total_estimated_cost_usd:.6f}")
        return 0

    if remainder[0] == "verify":
        parser = argparse.ArgumentParser(prog="geo-seo-os approvals verify")
        parser.add_argument("--approval-file", required=True)
        parser.add_argument("--provider", dest="providers", action="append", default=[])
        try:
            args = parser.parse_args(remainder[1:])
        except SystemExit as exc:
            return int(exc.code)
        verification = require_valid_approval(args.approval_file, providers=args.providers or None)
        print(
            "approval_valid "
            f"rows={verification.approved_rows} estimated_cost_usd={verification.estimated_cost_usd:.6f}"
        )
        return 0
    return None


def _run_providers_route(remainder: list[str]) -> int | None:
    if not remainder:
        return None
    settings = get_settings_no_env()
    project = settings.project

    if remainder[0] == "panel":
        parser = argparse.ArgumentParser(prog="geo-seo-os providers panel")
        parser.add_argument("--provider", required=True)
        parser.add_argument("--limit", type=int, default=20)
        parser.add_argument("--status", default="active")
        try:
            args = parser.parse_args(remainder[1:])
        except SystemExit as exc:
            return int(exc.code)
        try:
            rows = load_provider_panel(settings, provider=args.provider, limit=args.limit, status=args.status)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"provider_panel provider={args.provider} rows={len(rows)} status={args.status}")
        for row in rows:
            print(f"{row.query_id}\t{row.provider}\t{row.query_text}")
        return 0

    parser = argparse.ArgumentParser(prog="geo-seo-os providers", add_help=False)
    parser.add_argument("provider")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--run-approved", action="store_true")
    parser.add_argument("--approval-file")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--status", default="active")
    try:
        args, _unknown = parser.parse_known_args(remainder)
    except SystemExit as exc:
        return int(exc.code)

    if args.dry_run:
        try:
            provider = get_provider(args.provider, project)
            rows = load_provider_panel(settings, provider=args.provider, limit=args.limit, status=args.status)
            plan = provider.dry_run(rows)
        except (ApprovalRequired, FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print("Plan-only placeholder: provider network execution remains disabled.")
        print(
            "dry_run "
            f"provider={provider.provider} rows={len(rows)} "
            f"estimated_cost_usd={plan.estimate.estimated_cost_usd:.6f}"
        )
        for payload in plan.payloads[:5]:
            print(json.dumps(payload, ensure_ascii=False))
        print("No provider APIs were called.")
        return 0

    if not args.run_approved or not args.approval_file:
        print("Provider routes require --dry-run or --run-approved --approval-file <path>.", file=sys.stderr)
        return 1

    try:
        verification = require_valid_approval(args.approval_file, providers=[args.provider])
    except (ApprovalRequired, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(
        "approval_valid "
        f"provider={args.provider} rows={verification.approved_rows} "
        f"estimated_cost_usd={verification.estimated_cost_usd:.6f}"
    )
    print(f"approved_placeholder provider={args.provider}")
    print("No provider APIs were called.")
    return 0


def _run_reports_route(remainder: list[str]) -> int | None:
    if not remainder or remainder[0] != "weekly":
        return None
    parser = argparse.ArgumentParser(prog="geo-seo-os reports weekly")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--date", dest="run_date")
    parser.add_argument("--limit", type=int)
    try:
        args = parser.parse_args(remainder[1:])
    except SystemExit as exc:
        return int(exc.code)
    if args.dry_run and args.report:
        print("Use --dry-run without --report, or --report without --dry-run.", file=sys.stderr)
        return 2
    if not args.dry_run and not args.report:
        args.dry_run = True
    try:
        result = build_weekly_report(get_settings_no_env(), run_date=args.run_date, dry_run=args.dry_run, report=args.report, limit=args.limit)
    except (ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.dry_run:
        print(result.dry_run_text)
        return 0
    print(f"weekly_report report rows={result.snapshot.total_rows} network_calls=0 actual_cost_usd=0")
    for output in result.outputs:
        print(output.relative_to(get_settings_no_env().repo_root).as_posix())
    print("No provider/API calls were made.")
    return 0


def _run_dashboard_route(remainder: list[str]) -> int | None:
    if not remainder or remainder[0] != "build":
        return None
    parser = argparse.ArgumentParser(prog="geo-seo-os dashboard build")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--date", dest="run_date")
    parser.add_argument("--limit", type=int)
    try:
        args = parser.parse_args(remainder[1:])
    except SystemExit as exc:
        return int(exc.code)
    if args.dry_run and args.write:
        print("Use --dry-run without --write, or --write without --dry-run.", file=sys.stderr)
        return 2
    if not args.dry_run and not args.write:
        args.dry_run = True
    try:
        result = build_dashboard(get_settings_no_env(), run_date=args.run_date, dry_run=args.dry_run, write=args.write, limit=args.limit)
    except (ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.dry_run:
        print(result.dry_run_text)
        return 0
    print(f"dashboard write rows={result.snapshot.total_rows} network_calls=0 actual_cost_usd=0")
    for output in result.outputs:
        print(output.relative_to(get_settings_no_env().repo_root).as_posix())
    print("No provider/API calls were made.")
    return 0


def _run_evidence_route(remainder: list[str]) -> int | None:
    if not remainder or remainder[0] != "manifest":
        return None
    parser = argparse.ArgumentParser(prog="geo-seo-os evidence manifest")
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", dest="inputs", action="append", default=[])
    parser.add_argument("--output", dest="outputs", action="append", default=[])
    try:
        args = parser.parse_args(remainder[1:])
    except SystemExit as exc:
        return int(exc.code)
    try:
        path = write_run_manifest(settings=get_settings(), workflow=args.workflow, run_id=args.run_id, inputs=args.inputs, outputs=args.outputs)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(path.relative_to(get_settings().repo_root).as_posix())
    return 0


def _run_data_route(remainder: list[str]) -> int | None:
    if remainder != ["catalog"]:
        return None
    settings = get_settings()
    issues = validate_catalog_entries(discover_catalog_entries(settings))
    path = write_data_catalog(settings)
    print(path.relative_to(settings.repo_root).as_posix())
    for issue in issues:
        print(issue, file=sys.stderr)
    return 1 if issues else 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="geo-seo-os", description="GEO/SEO OS command runner.")
    parser.add_argument("command", nargs="?", help="Governance command or route group.")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    return parser


def _print_root_help() -> None:
    legacy = ", ".join(LEGACY_COMMANDS)
    groups = ", ".join(ROUTE_GROUPS)
    print("geo-seo-os command runner\n")
    print(f"Governance commands: {legacy}")
    print(f"Route groups: {groups}\n")
    print("Examples:")
    print("  geo-seo-os wiki-check")
    print("  geo-seo-os test")
    print("  geo-seo-os init")
    print("  geo-seo-os costs status")
    print("  geo-seo-os approvals build --date 2026-01-01")
    print("  geo-seo-os providers openai_search --dry-run")
    print("  geo-seo-os dashboard build --write --date 2026-01-01")


def _print_group_help(group: str) -> None:
    help_map = {
        "costs": "geo-seo-os costs status | estimate [--from-datasets | --openai-search N ...]",
        "approvals": "geo-seo-os approvals build [--date YYYY-MM-DD] | verify --approval-file PATH [--provider NAME]",
        "providers": "geo-seo-os providers <name> --dry-run | --run-approved --approval-file PATH",
        "reports": "geo-seo-os reports weekly --dry-run | --report --date YYYY-MM-DD",
        "dashboard": "geo-seo-os dashboard build --dry-run | --write --date YYYY-MM-DD",
        "evidence": "geo-seo-os evidence manifest --workflow NAME --run-id ID [--input P --output P]",
        "data": "geo-seo-os data catalog",
        "init": "geo-seo-os init  (show project config)",
        "seo": "geo-seo-os seo audit --url URL | --html-file PATH",
        "score": "geo-seo-os score panel-generate [--write-data] [--max-per-intent N]",
    }
    print(help_map.get(group, f"geo-seo-os {group}: route group"))


def main(argv: list[str] | None = None) -> int:
    tokens = list(sys.argv[1:] if argv is None else argv)
    if not tokens or tokens[0] in {"-h", "--help"}:
        _print_root_help()
        return 0 if tokens else 2

    args = _build_parser().parse_args(tokens)
    command = args.command
    remainder = args.args

    if command in LEGACY_COMMANDS:
        if remainder:
            print(f"Unexpected arguments for {command}: {' '.join(remainder)}", file=sys.stderr)
            return 2
        return LEGACY_COMMANDS[command]()

    if command in ROUTE_GROUPS:
        if any(item in {"-h", "--help"} for item in remainder):
            _print_group_help(command)
            return 0
        handlers = {
            "init": _run_init_route,
            "costs": _run_costs_route,
            "approvals": _run_approvals_route,
            "providers": _run_providers_route,
            "reports": _run_reports_route,
            "dashboard": _run_dashboard_route,
            "evidence": _run_evidence_route,
            "data": _run_data_route,
            "seo": _run_seo_route,
            "score": _run_score_route,
        }
        handler = handlers.get(command)
        if handler:
            result = handler(remainder)
            if result is not None:
                return result
        print(f"Route not implemented: geo-seo-os {command} {' '.join(remainder)}", file=sys.stderr)
        return 2

    print(f"Unknown command or route group: {command}", file=sys.stderr)
    print("Run `geo-seo-os --help` for available commands.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
