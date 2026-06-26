#!/usr/bin/env python3
"""Google Analytics 4 data connector.

Fetches data from the GA4 Data API and writes to CSV. Supports page-acquisition
and events presets.

Prerequisites:
    pip install google-analytics-data

Usage:
    python3 workflows/ingest/collect_ga4.py \\
        --property-id 123456 \\
        --preset page-acquisition \\
        --start-date 2026-01-01 \\
        --end-date 2026-01-31

Output:
    data/raw/ga4/ga4_<property>_<preset>_<start>_<end>.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

OAUTH_TOKEN_PATH = ROOT / "config" / "google" / "oauth_token.json"


def get_credentials():
    """Get GA4 credentials via OAuth."""
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("ERROR: Install: pip install google-auth google-auth-oauthlib google-analytics-data", file=sys.stderr)
        sys.exit(1)

    scopes = ["https://www.googleapis.com/auth/analytics.readonly"]
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET")

    if OAUTH_TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(OAUTH_TOKEN_PATH), scopes)
        if creds.valid:
            return creds

    if not client_id or not client_secret:
        print("ERROR: Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET", file=sys.stderr)
        sys.exit(1)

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
        scopes=scopes,
    )
    creds = flow.run_local_server(port=0)
    OAUTH_TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    OAUTH_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return creds


PRESETS = {
    "page-acquisition": {
        "dimensions": ["date", "landingPagePlusQueryString", "sessionSource", "sessionMedium"],
        "metrics": ["sessions", "engagedSessions", "engagementRate", "keyEvents", "totalUsers"],
        "fields": ["date", "landing_page", "source", "medium", "sessions", "engaged_sessions", "engagement_rate", "key_events", "users"],
    },
    "events": {
        "dimensions": ["date", "landingPagePlusQueryString", "sessionSource", "sessionMedium", "eventName"],
        "metrics": ["eventCount", "keyEvents", "totalUsers"],
        "fields": ["date", "landing_page", "source", "medium", "event_name", "event_count", "key_events", "users"],
    },
}


def fetch_ga4(creds, property_id: str, preset: str, start: str, end: str, event_names: str = "") -> list[dict]:
    """Fetch data from GA4 Data API."""
    try:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient
        from google.analytics.data_v1beta.types import (
            DateRange, Dimension, Metric, RunReportRequest, GetMetadataRequest,
        )
    except ImportError:
        print("ERROR: pip install google-analytics-data", file=sys.stderr)
        sys.exit(1)

    config = PRESETS.get(preset)
    if not config:
        print(f"ERROR: Unknown preset '{preset}'. Available: {', '.join(PRESETS)}", file=sys.stderr)
        sys.exit(1)

    client = BetaAnalyticsDataClient(credentials=creds)
    request = RunReportRequest(
        property=f"properties/{property_id}",
        date_ranges=[DateRange(start_date=start, end_date=end)],
        dimensions=[Dimension(name=d) for d in config["dimensions"]],
        metrics=[Metric(name=m) for m in config["metrics"]],
    )
    response = client.run_report(request)

    rows: list[dict] = []
    for row in response.rows:
        values = {config["fields"][i]: row.dimension_values[i].value for i in range(len(config["dimensions"]))}
        for j, metric in enumerate(config["metrics"]):
            field_name = config["fields"][len(config["dimensions"]) + j]
            values[field_name] = row.metric_values[j].value
        if event_names:
            allowed = [e.strip() for e in event_names.split(",")]
            if values.get("event_name", "") not in allowed:
                continue
        rows.append(values)
    return rows


def write_csv(rows: list[dict], property_id: str, preset: str, start: str, end: str) -> Path:
    """Write GA4 data to CSV."""
    output_dir = ROOT / "data" / "raw" / "ga4"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"ga4_{property_id}_{preset}_{start}_{end}.csv"
    if not rows:
        output_path.write_text("No data returned\n", encoding="utf-8")
        return output_path
    fields = list(rows[0].keys())
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return output_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GA4 data connector")
    parser.add_argument("--property-id", default=os.environ.get("GA4_PROPERTY_ID", ""))
    parser.add_argument("--preset", choices=list(PRESETS), default="page-acquisition")
    parser.add_argument("--event-names", default="")
    parser.add_argument("--start-date", required=False)
    parser.add_argument("--end-date", required=False)
    args = parser.parse_args(argv)

    if not args.property_id:
        print("ERROR: --property-id required (or set GA4_PROPERTY_ID)", file=sys.stderr)
        return 1
    if not args.start_date or not args.end_date:
        print("ERROR: --start-date and --end-date required", file=sys.stderr)
        return 1

    creds = get_credentials()
    print(f"Fetching GA4 data: property={args.property_id} preset={args.preset} ({args.start_date} to {args.end_date})")
    rows = fetch_ga4(creds, args.property_id, args.preset, args.start_date, args.end_date, args.event_names)
    output = write_csv(rows, args.property_id, args.preset, args.start_date, args.end_date)
    print(f"Wrote {len(rows)} rows to {output.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
