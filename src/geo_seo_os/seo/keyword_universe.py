"""Keyword universe primitives for generic GEO/SEO OS datasets.

Generalized port of the marketing-OS-v3 ``keyword_universe`` module. The module
is intentionally offline-only: it reads governed CSVs already present in
``data/processed`` (or an optional DuckDB warehouse) and applies transparent
heuristics.

What changed vs. the v3 source:

* Vertical/cluster dictionaries are no longer hard-coded. Classification is
  delegated to :class:`geo_seo_os.seo.keyword_classifier.KeywordClassifier`,
  which accepts configurable dictionaries and derives brand terms from
  ``settings.project.brand`` / ``brand_domain``.
* Brand-specific output fields (``turno_present_geo``, ``turno_cited_geo``)
  were renamed to brand-agnostic ``brand_present_geo`` / ``brand_cited_geo``.
* Status / next-action labels were generalized to English verbs.
* The full scoring logic (demand, position gap, CTR gap, commercial intent,
  geo gap, conversion signal), cluster aggregation, status/next-action logic
  and optional DuckDB reading are preserved.
"""

from __future__ import annotations

import csv
import importlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

from geo_seo_os.config import Settings
from geo_seo_os.seo.keyword_classifier import (
    KeywordClassifier,
    normalize_text,
)


KEYWORD_FIELDS = [
    "query",
    "page",
    "page_path",
    "country",
    "device",
    "search_type",
    "clicks",
    "impressions",
    "ctr",
    "avg_position",
    "first_seen",
    "last_seen",
    "topic_cluster",
    "search_intent",
    "vertical",
    "funnel_stage",
    "ga4_sessions",
    "ga4_events",
    "geo_tracked",
    "brand_present_geo",
    "brand_cited_geo",
    "geo_competitors",
    "geo_gap",
    "opportunity_score",
    "status",
    "next_action",
]

CLUSTER_FIELDS = [
    "cluster_key",
    "topic_cluster",
    "search_intent",
    "vertical",
    "keyword_count",
    "impressions",
    "clicks",
    "ctr",
    "opportunity_score",
    "avg_opportunity_score",
    "top_query",
    "status",
    "next_action",
]


@dataclass(frozen=True)
class KeywordUniverseResult:
    keywords: list[dict[str, object]]
    clusters: list[dict[str, object]]
    inputs: list[str]
    outputs: list[str]


def normalize_query(value: object) -> str:
    """Backwards-compatible alias for the multilingual text normalizer."""
    return normalize_text(value)


def classify_query(
    query: object,
    classifier: KeywordClassifier | None = None,
) -> dict[str, str]:
    """Classify a query using ``classifier`` (defaults to generic defaults)."""
    if classifier is None:
        classifier = KeywordClassifier.default()
    return classifier.classify(query)


def safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        result = float(value)
        if math.isnan(result):
            return default
        return result
    except (TypeError, ValueError):
        return default


def safe_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    normalized = normalize_text(value)
    return normalized in {"1", "true", "yes", "y"}


def score_keyword(row: dict[str, object]) -> float:
    """Score SEO opportunity from owned signals and GEO gaps.

    Preserves the v3 scoring components: demand_score, position_gap_score,
    ctr_gap_score, commercial_intent_score, geo_gap_score and
    conversion_signal_score. Intent labels use generic English keys.
    """
    impressions = max(safe_float(row.get("impressions")), 0.0)
    ctr = max(safe_float(row.get("ctr")), 0.0)
    avg_position = max(safe_float(row.get("avg_position"), 100.0), 1.0)
    ga4_events = max(safe_float(row.get("ga4_events")), 0.0)
    search_intent = str(row.get("search_intent") or "")
    geo_gap = safe_bool(row.get("geo_gap"))

    demand_score = min(math.log10(impressions + 1) * 18, 60)
    if avg_position > 20:
        position_gap_score = 25
    elif avg_position > 10:
        position_gap_score = 20
    elif avg_position > 3:
        position_gap_score = 10
    else:
        position_gap_score = 0

    if impressions >= 50 and ctr < 0.01:
        ctr_gap_score = 15
    elif impressions >= 50 and ctr < 0.03:
        ctr_gap_score = 10
    elif impressions >= 50 and ctr < 0.05:
        ctr_gap_score = 5
    else:
        ctr_gap_score = 0

    commercial_intent_score = {
        "transactional": 18,
        "comparison": 16,
        "informational": 8,
        "navigational": 0,
    }.get(search_intent, 6)
    geo_gap_score = 12 if geo_gap else 0
    conversion_signal_score = min(ga4_events * 2, 8)

    return round(
        demand_score
        + position_gap_score
        + ctr_gap_score
        + commercial_intent_score
        + geo_gap_score
        + conversion_signal_score,
        2,
    )


def normalize_path(url_or_path: object) -> str:
    if not url_or_path:
        return "/"
    raw = str(url_or_path)
    parsed = urlparse(raw)
    path = parsed.path if parsed.scheme else raw.split("?", 1)[0]
    if not path:
        return "/"
    if not path.startswith("/"):
        path = "/" + path
    return path.rstrip("/") + "/" if path != "/" else "/"


def keyword_status(row: dict[str, object]) -> str:
    if safe_float(row.get("avg_position"), 100.0) <= 3 and safe_float(row.get("clicks")) > 0:
        return "owned_visible"
    if safe_bool(row.get("geo_gap")) or safe_float(row.get("avg_position"), 100.0) > 10:
        return "owned_gap"
    if safe_float(row.get("impressions")) >= 50 and safe_float(row.get("ctr")) < 0.03:
        return "ctr_gap"
    return "monitor"


def next_action(row: dict[str, object]) -> str:
    status = str(row.get("status") or keyword_status(row))
    if status == "owned_visible":
        return "maintain_and_monitor"
    if row.get("topic_cluster") == "brand":
        return "protect_brand_demand"
    if safe_float(row.get("avg_position"), 100.0) > 20 and not row.get("page_path"):
        return "create_citable_asset"
    if status in {"owned_gap", "ctr_gap"}:
        return "optimize_existing_asset"
    return "monitor"


def cluster_next_action(row: dict[str, object]) -> str:
    if safe_float(row.get("avg_opportunity_score")) >= 30:
        return "create_or_reinforce_seo_cluster"
    return "monitor_cluster"


def _source_path(settings: Settings, source_path: Path | str | None) -> Path:
    return Path(source_path) if source_path else settings.data_processed_dir / "keyword-universe.csv"


def _relative(settings: Settings, path: Path) -> str:
    try:
        return path.relative_to(settings.repo_root).as_posix()
    except ValueError:
        return path.as_posix()


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing curated keyword universe CSV: {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _warehouse_candidates(settings: Settings) -> list[Path]:
    candidates = sorted(settings.warehouse_dir.glob("*.duckdb")) if settings.warehouse_dir.exists() else []
    legacy_path = settings.repo_root / "data" / "warehouse.duckdb"
    if legacy_path.exists():
        candidates.append(legacy_path)
    return candidates


def _cursor_rows_as_dicts(cursor: object) -> list[dict[str, object]]:
    description = getattr(cursor, "description", None) or []
    columns = [str(item[0]) for item in description]
    if not columns:
        return []
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _read_duckdb_rows(db_path: Path) -> list[dict[str, object]] | None:
    try:
        duckdb = importlib.import_module("duckdb")
    except (ImportError, ModuleNotFoundError):
        return None

    con = None
    try:
        con = duckdb.connect(str(db_path))
        tables = {str(row[0]) for row in con.execute("SHOW TABLES").fetchall()}
        for table in ("seo_keyword_universe", "keyword_universe"):
            if table in tables:
                return _cursor_rows_as_dicts(con.execute(f"SELECT * FROM {table}"))

        if "search_console_daily" not in tables:
            return None

        return _cursor_rows_as_dicts(
            con.execute(
                """
                SELECT
                    query,
                    page,
                    country,
                    device,
                    search_type,
                    sum(clicks) AS clicks,
                    sum(impressions) AS impressions,
                    CASE WHEN sum(impressions) > 0 THEN sum(clicks) / sum(impressions) ELSE 0 END AS ctr,
                    avg(position) AS avg_position,
                    min(date) AS first_seen,
                    max(date) AS last_seen
                FROM search_console_daily
                WHERE query IS NOT NULL AND query != ''
                GROUP BY query, page, country, device, search_type
                """
            )
        )
    except Exception:
        return None
    finally:
        if con is not None:
            con.close()


def _load_source_rows(
    *,
    settings: Settings,
    source_path: Path | str | None,
) -> tuple[list[dict[str, object]], Path]:
    if source_path is not None:
        path = _source_path(settings, source_path)
        return _read_csv_rows(path), path

    for db_path in _warehouse_candidates(settings):
        rows = _read_duckdb_rows(db_path)
        if rows:
            return rows, db_path

    csv_path = _source_path(settings, None)
    return _read_csv_rows(csv_path), csv_path


def normalize_keyword_row(
    row: dict[str, object],
    classifier: KeywordClassifier | None = None,
) -> dict[str, object]:
    """Normalize a raw keyword row using brand-agnostic field names."""
    if classifier is None:
        classifier = KeywordClassifier.default()

    query = str(
        row.get("query")
        or row.get("keyword")
        or row.get("search_term")
        or row.get("query_text")
        or ""
    ).strip()
    page = str(row.get("page") or row.get("brand_url") or row.get("url") or "").strip()
    raw_page_path = row.get("page_path")
    if raw_page_path not in {None, ""}:
        page_path = normalize_path(raw_page_path)
    elif page:
        page_path = normalize_path(page)
    else:
        page_path = ""
    classification = classifier.classify(query)
    for key in ("topic_cluster", "search_intent", "vertical", "funnel_stage"):
        if row.get(key):
            classification[key] = str(row[key])

    clicks = safe_float(row.get("clicks"))
    impressions = safe_float(row.get("impressions"))
    ctr = safe_float(row.get("ctr"))
    if impressions and not ctr:
        ctr = clicks / impressions

    normalized = {
        "query": query,
        "page": page,
        "page_path": page_path,
        "country": str(row.get("country") or ""),
        "device": str(row.get("device") or ""),
        "search_type": str(row.get("search_type") or ""),
        "clicks": clicks,
        "impressions": impressions,
        "ctr": round(ctr, 6),
        "avg_position": safe_float(row.get("avg_position") or row.get("best_rank"), 100.0),
        "first_seen": str(row.get("first_seen") or ""),
        "last_seen": str(row.get("last_seen") or ""),
        "ga4_sessions": safe_float(row.get("ga4_sessions")),
        "ga4_events": safe_float(row.get("ga4_events")),
        "geo_tracked": safe_bool(row.get("geo_tracked") or row.get("brand_mentioned")),
        "brand_present_geo": safe_bool(
            row.get("brand_present_geo") or row.get("brand_present") or row.get("brand_mentioned")
        ),
        "brand_cited_geo": safe_bool(row.get("brand_cited_geo") or row.get("brand_cited")),
        "geo_competitors": str(row.get("geo_competitors") or row.get("competitor_citation_domains") or ""),
        "geo_gap": safe_bool(row.get("geo_gap")) or safe_float(row.get("competitor_citation_count")) > 0,
        **classification,
    }
    existing_score = row.get("opportunity_score") or row.get("seo_score")
    normalized["opportunity_score"] = (
        round(safe_float(existing_score), 2)
        if existing_score not in {None, ""}
        else score_keyword(normalized)
    )
    normalized["status"] = keyword_status(normalized)
    normalized["next_action"] = next_action(normalized)
    return normalized


def aggregate_cluster_rows(rows: Iterable[dict[str, object]]) -> list[dict[str, object]]:
    grouped: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in rows:
        key = (
            str(row.get("topic_cluster") or "generic"),
            str(row.get("search_intent") or "informational"),
            str(row.get("vertical") or "general"),
        )
        item = grouped.setdefault(
            key,
            {
                "cluster_key": "|".join(key),
                "topic_cluster": key[0],
                "search_intent": key[1],
                "vertical": key[2],
                "keyword_count": 0,
                "impressions": 0.0,
                "clicks": 0.0,
                "opportunity_score": 0.0,
                "top_query": "",
                "_top_score": -1.0,
            },
        )
        score = safe_float(row.get("opportunity_score"))
        item["keyword_count"] = int(item["keyword_count"]) + 1
        item["impressions"] = safe_float(item["impressions"]) + safe_float(row.get("impressions"))
        item["clicks"] = safe_float(item["clicks"]) + safe_float(row.get("clicks"))
        item["opportunity_score"] = safe_float(item["opportunity_score"]) + score
        if score > safe_float(item["_top_score"], -1.0):
            item["top_query"] = str(row.get("query") or "")
            item["_top_score"] = score

    clusters: list[dict[str, object]] = []
    for item in grouped.values():
        item.pop("_top_score", None)
        impressions = safe_float(item["impressions"])
        clicks = safe_float(item["clicks"])
        keyword_count = int(item["keyword_count"])
        item["impressions"] = round(impressions, 2)
        item["clicks"] = round(clicks, 2)
        item["ctr"] = round(clicks / impressions, 4) if impressions else 0.0
        item["opportunity_score"] = round(safe_float(item["opportunity_score"]), 2)
        item["avg_opportunity_score"] = (
            round(safe_float(item["opportunity_score"]) / keyword_count, 2) if keyword_count else 0.0
        )
        item["status"] = "owned_gap" if item["avg_opportunity_score"] >= 30 else "monitor"
        item["next_action"] = cluster_next_action(item)
        clusters.append(item)

    return sorted(clusters, key=lambda row: (-safe_float(row["opportunity_score"]), str(row["cluster_key"])))


def _write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_keyword_universe(
    *,
    settings: Settings,
    source_path: Path | str | None = None,
    write_data: bool = False,
    classifier: KeywordClassifier | None = None,
) -> KeywordUniverseResult:
    """Read curated keyword data and return prioritized keywords and clusters.

    A :class:`KeywordClassifier` is derived from ``settings`` (brand + project
    config overrides) when ``classifier`` is not provided.
    """
    if classifier is None:
        classifier = KeywordClassifier.from_settings(settings)

    raw_rows, path = _load_source_rows(settings=settings, source_path=source_path)
    keyword_rows = []
    for raw_row in raw_rows:
        row = normalize_keyword_row(raw_row, classifier=classifier)
        if row["query"]:
            keyword_rows.append(row)
    keyword_rows = sorted(
        keyword_rows,
        key=lambda row: (
            -safe_float(row["opportunity_score"]),
            -safe_float(row["impressions"]),
            str(row["query"]),
        ),
    )
    cluster_rows = aggregate_cluster_rows(keyword_rows)

    outputs: list[str] = []
    if write_data:
        keyword_path = settings.data_processed_dir / "owned-signal-keywords.csv"
        cluster_path = settings.data_processed_dir / "owned-signal-clusters.csv"
        _write_csv(keyword_path, keyword_rows, KEYWORD_FIELDS)
        _write_csv(cluster_path, cluster_rows, CLUSTER_FIELDS)
        outputs.extend([_relative(settings, keyword_path), _relative(settings, cluster_path)])

    return KeywordUniverseResult(
        keywords=keyword_rows,
        clusters=cluster_rows,
        inputs=[_relative(settings, path)],
        outputs=outputs,
    )
