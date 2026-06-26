#!/usr/bin/env python3
"""Google Search Console data connector.

Fetches search analytics (clicks, impressions, CTR, position) from the
Google Search Console API and writes to CSV. Uses OAuth or service account
credentials stored locally.

Prerequisites:
    pip install google-auth google-auth-oauthlib google-api-python-client

Usage:
    # First-time authorization (opens browser OAuth flow):
    python3 workflows/ingest/collect_search_console.py --authorize --list-sites

    # Fetch data:
    python3 workflows/ingest/collect_search_console.py \\
        --site-url "sc-domain:example.com" \\
        --start-date 2026-01-01 \\
        --end-date 2026-01-31

Output:
    data/raw/search_console/gsc_<site>_web_<start>_<end>.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

OAUTH_TOKEN_PATH = ROOT / "config" / "google" / "oauth_token.json"
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
OUTPUT_FIELDS = ["date", "query", "page", "country", "device", "clicks", "impressions", "ctr", "position"]


def get_credentials():
    """Get Search Console credentials via OAuth."""
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("ERROR: Install dependencies: pip install google-auth google-auth-oauthlib google-api-python-client", file=sys.stderr)
        sys.exit(1)

    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET")
    if not client_id or not client_secret:
        print("ERROR: Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET", file=sys.stderr)
        sys.exit(1)

    if OAUTH_TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(OAUTH_TOKEN_PATH), SCOPES)
        if creds.valid:
            return creds

    flow = InstalledAppFlow.from_client_config(
        {
            "installed": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        },
        scopes=SCOPES,
    )
    creds = flow.run_local_server(port=0)
    OAUTH_TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    OAUTH_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return creds


def list_sites(creds):
    """List available Search Console properties."""
    from googleapiclient.discovery import build
    service = build("searchconsole", "v1", credentials=creds)
    sites = service.sites().list().execute()
    print("Available Search Console properties:")
    for site in sites.get("siteEntry", []):
        print(f"  {site['permissionLevel']:12s}  {site['siteUrl']}")


def fetch_data(creds, site_url: str, start: str, end: str) -> list[dict]:
    """Fetch search analytics data from GSC."""
    from googleapiclient.discovery import build
    service = build("searchconsole", "v1", credentials=creds)
    rows_data: list[dict] = []
    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    current = start_date
    while current <= end_date:
        batch_end = min(current + timedelta(days=90), end_date)
        response = (
            service.searchanalytics()
            .query(
                siteUrl=site_url,
                body={
                    "startDate": current.isoformat(),
                    "endDate": batch_end.isoformat(),
                    "dimensions": ["date", "query", "page", "country", "device"],
                    "rowLimit": 25000,
                },
            )
            .execute()
        )
        for row in response.get("rows", []):
            keys = row.get("keys", [])
            rows_data.append({
                "date": keys[0] if len(keys) > 0 else "",
                "query": keys[1] if len(keys) > 1 else "",
                "page": keys[2] if len(keys) > 2 else "",
                "country": keys[3] if len(keys) > 3 else "",
                "device": keys[4] if len(keys) > 4 else "",
                "clicks": row.get("clicks", 0),
                "impressions": row.get("impressions", 0),
                "ctr": round(row.get("ctr", 0), 6),
                "position": round(row.get("position", 0), 2),
            })
        current = batch_end + timedelta(days=1)
    return rows_data


def write_csv(rows: list[dict], site_url: str, start: str, end: str) -> Path:
    """Write GSC data to CSV."""
    safe_site = site_url.replace("://", "_").replace(":", "_").replace("/", "_")
    output_dir = ROOT / "data" / "raw" / "search_console"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"gsc_{safe_site}_web_{start}_{end}.csv"
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return output_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Google Search Console connector")
    parser.add_argument("--authorize", action="store_true", help="Run OAuth flow and list sites")
    parser.add_argument("--list-sites", action="store_true")
    parser.add_argument("--site-url", default=os.environ.get("GSC_SITE_URL", ""))
    parser.add_argument("--start-date", required=False)
    parser.add_argument("--end-date", required=False)
    args = parser.parse_args(argv)

    creds = get_credentials()

    if args.authorize or args.list_sites:
        list_sites(creds)
        return 0

    if not args.site_url:
        print("ERROR: --site-url required (or set GSC_SITE_URL)", file=sys.stderr)
        return 1
    if not args.start_date or not args.end_date:
        print("ERROR: --start-date and --end-date required", file=sys.stderr)
        return 1

    print(f"Fetching Search Console data: {args.site_url} ({args.start_date} to {args.end_date})")
    rows = fetch_data(creds, args.site_url, args.start_date, args.end_date)
    output = write_csv(rows, args.site_url, args.start_date, args.end_date)
    print(f"Wrote {len(rows)} rows to {output.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
