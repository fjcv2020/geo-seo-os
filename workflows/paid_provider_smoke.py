#!/usr/bin/env python3
"""Paid provider smoke test with REAL API calls.

Performs actual API calls to LLM providers and DataForSEO. Requires --yes-paid
and valid API keys in .env.

Usage:
    python3 workflows/paid_provider_smoke.py --yes-paid --date YYYY-MM-DD
    python3 workflows/paid_provider_smoke.py --yes-paid --provider perplexity --query "your query"
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from geo_seo_os.config import Settings, load_env_file
from geo_seo_os.geo.schema import make_provider_result, provider_result_to_row, write_provider_results_csv
from geo_seo_os.reporting.manifests import write_run_manifest

DEFAULT_PROVIDERS = ("openai_search", "perplexity", "gemini", "dataforseo_serp")


@dataclass(frozen=True)
class SmokeCallResult:
    provider: str
    status: str
    http_status: int
    error: str
    raw_path: Path | None
    row: dict[str, object]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="paid_provider_smoke")
    parser.add_argument("--date", dest="run_date")
    parser.add_argument("--query", default=None)
    parser.add_argument("--provider", action="append", choices=DEFAULT_PROVIDERS)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes-paid", action="store_true")
    args = parser.parse_args(argv)

    settings = Settings.load(ROOT, load_env=True)
    run_date = date.fromisoformat(args.run_date) if args.run_date else date.today()
    providers = tuple(args.provider or DEFAULT_PROVIDERS)
    default_query = f"best {settings.project.vertical} in {settings.project.market}"
    query = args.query or default_query

    if args.dry_run:
        print(f"paid_provider_smoke dry_run")
        print(f"query={query}")
        print(f"providers={','.join(providers)}")
        print(f"estimated_actual_cost_usd=<0.02 for one bounded smoke run")
        print(f"env_keys_loaded={','.join(redacted_key_list())}")
        print("No API calls were made.")
        return 0

    if not args.yes_paid:
        print("Refusing paid API calls without --yes-paid.", file=sys.stderr)
        return 2

    results: list[SmokeCallResult] = []
    for provider in providers:
        print(f"Calling {provider}...")
        results.append(run_provider(settings, provider=provider, query=query, run_date=run_date))

    outputs = write_outputs(settings, run_date=run_date, query=query, results=results)
    for output in outputs:
        print(output.relative_to(settings.repo_root).as_posix())
    failures = [r for r in results if r.status != "ok"]
    return 1 if failures else 0


def redacted_key_list() -> list[str]:
    allow = {"OPENAI_API_KEY", "PERPLEXITY_API_KEY", "GEMINI_API_KEY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"}
    return [k for k in allow if os.environ.get(k)]


def run_provider(settings: Settings, *, provider: str, query: str, run_date: date) -> SmokeCallResult:
    query_id = f"paid-smoke-{provider}-{run_date.isoformat()}"
    raw_dir = settings.data_inputs_dir / "provider-smoke" / run_date.isoformat() / provider
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / "raw.json"
    try:
        raw, http_status = call_provider(provider, query)
        raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
        result = normalize_raw(settings, provider, raw, query_id=query_id, query=query)
        return SmokeCallResult(
            provider=provider, status="ok", http_status=http_status, error="", raw_path=raw_path,
            row={"run_date": run_date.isoformat(), "status": "ok", "http_status": http_status, "error": "",
                 "raw_path": raw_path.relative_to(settings.repo_root).as_posix(),
                 **provider_result_to_row(result)},
        )
    except Exception as exc:
        error_payload = {"error": str(exc), "provider": provider, "query": query}
        raw_path.write_text(json.dumps(error_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return SmokeCallResult(
            provider=provider, status="error", http_status=getattr(exc, "code", 0) or 0, error=str(exc),
            raw_path=raw_path,
            row={"run_date": run_date.isoformat(), "status": "error", "http_status": getattr(exc, "code", 0) or 0,
                 "error": str(exc), "raw_path": raw_path.relative_to(settings.repo_root).as_posix(),
                 **provider_result_to_row(make_provider_result(
                     brand_domain=settings.project.brand_domain, brand_name=settings.project.brand,
                     provider=provider, query_id=query_id, query_text=query, answer_text="",
                     cited_urls=[], estimated_cost_usd=0.0))},
        )


def call_provider(provider: str, query: str) -> tuple[dict[str, Any], int]:
    if provider == "openai_search":
        return call_openai(query)
    if provider == "perplexity":
        return call_perplexity(query)
    if provider == "gemini":
        return call_gemini(query)
    if provider == "dataforseo_serp":
        return call_dataforseo(query)
    raise ValueError(f"unsupported provider: {provider}")


def call_openai(query: str) -> tuple[dict, int]:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("missing OPENAI_API_KEY")
    payload = {
        "model": os.environ.get("OPENAI_SEARCH_MODEL", "gpt-4o-mini-search-preview"),
        "web_search_options": {},
        "messages": [{"role": "user", "content": query}],
    }
    return post_json("https://api.openai.com/v1/chat/completions", payload, {"Authorization": f"Bearer {key}"})


def call_perplexity(query: str) -> tuple[dict, int]:
    key = os.environ.get("PERPLEXITY_API_KEY")
    if not key:
        raise RuntimeError("missing PERPLEXITY_API_KEY")
    payload = {
        "model": os.environ.get("PERPLEXITY_MODEL", "sonar"),
        "messages": [{"role": "user", "content": query}],
        "temperature": 0.2,
    }
    return post_json("https://api.perplexity.ai/chat/completions", payload, {"Authorization": f"Bearer {key}"})


def call_gemini(query: str) -> tuple[dict, int]:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("missing GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    payload = {"contents": [{"parts": [{"text": query}]}], "tools": [{"google_search": {}}], "generationConfig": {"temperature": 0.2}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    return post_json(url, payload, {})


def call_dataforseo(query: str) -> tuple[dict, int]:
    import base64
    login = os.environ.get("DATAFORSEO_LOGIN")
    password = os.environ.get("DATAFORSEO_PASSWORD")
    if not login or not password:
        raise RuntimeError("missing DATAFORSEO_LOGIN/PASSWORD")
    token = base64.b64encode(f"{login}:{password}".encode("utf-8")).decode("ascii")
    payload = [{"keyword": query, "location_name": "Spain", "language_code": "es", "device": "desktop", "depth": 10, "tag": "paid_smoke"}]
    return post_json("https://api.dataforseo.com/v3/serp/google/organic/live/advanced", payload, {"Authorization": f"Basic {token}"})


def post_json(url: str, payload: object, headers: dict[str, str]) -> tuple[dict, int]:
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return json.loads(response.read().decode("utf-8")), response.status
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body[:1000]}") from exc


def normalize_raw(settings: Settings, provider: str, raw: dict, *, query_id: str, query: str):
    """Normalize provider raw responses using project brand config."""
    p = settings.project
    if provider == "openai_search":
        text = ""
        choices = raw.get("choices") or []
        if choices:
            text = str((choices[0].get("message") or {}).get("content") or "")
        return make_provider_result(brand_domain=p.brand_domain, brand_name=p.brand, provider=provider,
                                    query_id=query_id, query_text=query, answer_text=text, cited_urls=[], estimated_cost_usd=0.01)
    if provider == "perplexity":
        text = ""
        choices = raw.get("choices") or []
        if choices:
            text = str((choices[0].get("message") or {}).get("content") or "")
        cited = [str(u) for u in raw.get("citations", []) or []]
        return make_provider_result(brand_domain=p.brand_domain, brand_name=p.brand, provider=provider,
                                    query_id=query_id, query_text=query, answer_text=text, cited_urls=cited, estimated_cost_usd=0.001)
    if provider == "gemini":
        text = ""
        cited: list[str] = []
        candidates = raw.get("candidates") or []
        if candidates:
            parts = candidates[0].get("content", {}).get("parts") or []
            text = " ".join(str(p.get("text") or "") for p in parts)
            grounding = candidates[0].get("groundingMetadata", {})
            cited = [str(c.get("web", {}).get("uri", "")) for c in grounding.get("groundingChunks", []) if c.get("web", {}).get("uri")]
        return make_provider_result(brand_domain=p.brand_domain, brand_name=p.brand, provider=provider,
                                    query_id=query_id, query_text=query, answer_text=text, cited_urls=cited, estimated_cost_usd=0.0)
    if provider == "dataforseo_serp":
        cited_urls: list[str] = []
        for task in raw.get("tasks") or []:
            for result in task.get("result") or []:
                for item in result.get("result", {}).get("items", []) or []:
                    if item.get("url"):
                        cited_urls.append(str(item["url"]))
        return make_provider_result(brand_domain=p.brand_domain, brand_name=p.brand, provider=provider,
                                    query_id=query_id, query_text=query, answer_text=f"SERP results for: {query}",
                                    cited_urls=cited_urls, estimated_cost_usd=0.0006)
    return make_provider_result(brand_domain=p.brand_domain, brand_name=p.brand, provider=provider,
                                query_id=query_id, query_text=query, answer_text="", cited_urls=[], estimated_cost_usd=0.0)


def write_outputs(settings: Settings, *, run_date: date, query: str, results: list[SmokeCallResult]) -> list[Path]:
    """Write results CSV and report."""
    results_csv = settings.data_processed_dir / "provider-smoke-results.csv"
    fields = ["run_date", "status", "http_status", "error", "raw_path"] + list(results[0].row.keys())[5:] if results else []
    # Write CSV
    rows_data = [r.row for r in results]
    results_csv.parent.mkdir(parents=True, exist_ok=True)
    with results_csv.open("w", newline="", encoding="utf-8") as f:
        if rows_data:
            writer = csv.DictWriter(f, fieldnames=list(rows_data[0].keys()))
            writer.writeheader()
            writer.writerows(rows_data)
    # Write report
    report_dir = settings.reports_dir / "paid-smoke"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{run_date.isoformat()}-provider-smoke.md"
    lines = [
        f"# Paid Provider Smoke Test - {run_date.isoformat()}\n",
        f"**Query:** `{query}`\n",
        f"**Brand:** {settings.project.brand}\n\n",
        "| Provider | Status | HTTP | Brand mentioned | Brand cited | Error |",
        "|---|---|---:|---|---|---|",
    ]
    for r in results:
        row = r.row
        lines.append(f"| {r.provider} | {r.status} | {r.http_status} | {row.get('brand_mentioned', '')} | {row.get('brand_cited', '')} | {r.error[:80]} |")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Write manifest
    manifest = write_run_manifest(settings, workflow="paid_provider_smoke",
                                  run_id=f"paid_smoke_{run_date.isoformat()}",
                                  inputs=[query], outputs=[results_csv, report_path],
                                  costs={"mode": "paid", "providers": ",".join(r.provider for r in results)},
                                  compliance=["Real paid API calls were made."])
    return [results_csv, report_path, manifest]


if __name__ == "__main__":
    raise SystemExit(main())
