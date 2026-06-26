"""GeoSandbox service with offline and request-only paid modes.

Brand- and vertical-agnostic: every hard-coded brand reference ("Turno Digital",
"turnodigital.es") and every Spain-specific signal ("control horario", Spanish
stopwords, EUR markers) has been replaced by configurable values that come from
the project's :class:`ProjectMeta` (brand, brand_domain, vertical) and from the
:class:`SignalsConfig` (signal token sets). The full v2 scoring system is
preserved exactly: intent coverage, structural quality, citation worthiness,
placeholder penalty, brand prominence and provider affinity.
"""

from __future__ import annotations

import csv
import hashlib
import re
from pathlib import Path

from geo_seo_os.config import Settings
from geo_seo_os.geo.providers import get_provider
from geo_seo_os.geo.sandbox.models import GeoSandboxRequest, GeoSandboxResult
from geo_seo_os.geo.sandbox.signals import (
    SignalsConfig,
    load_signals_config,
    normalize_text,
    truthy,
)
from geo_seo_os.geo.schema import provider_result_to_row
from geo_seo_os.project_meta import ProjectMeta

PROVIDER_RESULTS_DATASET = "provider-normalized-results.csv"
LOCAL_MODES = {"offline", "dry_run", "simulation"}
PAID_MODES = {"paid", "live"}
HEAVY_PLACEHOLDER_MARKER_THRESHOLD = 50
HEAVY_PLACEHOLDER_HEADING_RATIO = 0.30
PLACEHOLDER_PATTERN = re.compile(r"\b(pendiente|pendientes|needs_review|tbd|todo|placeholder)\b", re.IGNORECASE)


def evaluate_geo_sandbox(settings: Settings, request: GeoSandboxRequest) -> GeoSandboxResult:
    """Evaluate a GEO experiment without network access.

    Paid/live mode is intentionally request-only: it returns an approval packet
    and never calls a provider.
    """
    mode = request.mode.strip().lower() or "offline"
    if mode in PAID_MODES:
        return _approval_required_result(settings, request, mode)
    if mode not in LOCAL_MODES:
        raise ValueError(f"Unsupported GeoSandbox mode: {request.mode}")

    project = settings.project
    signals = load_signals_config(settings.repo_root, project)

    if mode == "simulation":
        return _simulation_result(settings, project, signals, request)

    dataset_path = settings.data_processed_dir / PROVIDER_RESULTS_DATASET
    rows = _matching_rows(dataset_path, request)
    score_before = _visibility_score(rows, project)
    score_after = min(100.0, score_before + _candidate_lift(request.candidate_content, signals))
    gate_passed = score_after >= 60.0
    if rows:
        reason = f"Local snapshot matched {len(rows)} provider result(s); score {score_after:.1f}."
    else:
        reason = "No matching local provider snapshot; create a paid refresh request before live validation."

    return GeoSandboxResult(
        mode=mode,
        status="completed",
        prompt_id=request.prompt_id,
        query_text=request.query_text,
        provider=request.provider,
        score_before=round(score_before, 2),
        score_after=round(score_after, 2),
        gate_passed=gate_passed,
        gate_reason=reason,
        source_paths=[f"data/processed/{PROVIDER_RESULTS_DATASET}"] if dataset_path.exists() else [],
    )


def _simulation_result(
    settings: Settings,
    project: ProjectMeta,
    signals: SignalsConfig,
    request: GeoSandboxRequest,
) -> GeoSandboxResult:
    dataset_path = settings.data_processed_dir / PROVIDER_RESULTS_DATASET
    rows = _matching_rows(dataset_path, request)
    score_before = _visibility_score(rows, project)
    provider = get_provider(request.provider, project)
    inject_citation = _should_simulate_candidate_citation(project, signals, request)
    raw = provider.fixture_response(
        answer_text=request.candidate_content,
        cited_url=request.candidate_url,
        inject_citation=inject_citation,
    )
    simulated_result = provider.normalize_result(
        raw,
        query_id=request.prompt_id or f"simulation-{provider.provider}",
        query_text=request.query_text,
        estimated_cost_usd=0.0,
    )
    simulated_row = provider_result_to_row(simulated_result)
    score_after = _simulation_quality_score_v2(simulated_row, project, signals, request)
    cited = truthy(str(simulated_row.get("brand_cited", "")))
    intent_score = _score_intent_coverage(
        normalize_text(str(simulated_row.get("answer_text") or "")),
        request.query_text,
        signals,
    )
    gate_passed = score_after >= 70.0 and cited and intent_score >= 12.0
    placeholder_blocked = _has_placeholder_blocker(str(simulated_row.get("answer_text") or ""))
    gate_passed = gate_passed and not placeholder_blocked
    source_paths = []
    if dataset_path.exists():
        source_paths.append(f"data/processed/{PROVIDER_RESULTS_DATASET}")
    source_paths.append(f"src/geo_seo_os/geo/providers/{provider.provider}.py")
    citation_status = "yes" if cited else "no"
    reason = (
        f"Simulated {provider.provider} citation={citation_status} intent={intent_score:.0f}/25 "
        f"for {request.candidate_url}; quality score {score_after:.1f}; "
        f"{'placeholder_blocked=yes; ' if placeholder_blocked else ''}"
        f"{'passes' if gate_passed else 'fails'} v2 gate (>=70 + cited + intent>=12 + no heavy placeholders)."
    )
    return GeoSandboxResult(
        mode="simulation",
        status="completed",
        prompt_id=request.prompt_id,
        query_text=request.query_text,
        provider=provider.provider,
        score_before=round(score_before, 2),
        score_after=round(score_after, 2),
        gate_passed=gate_passed,
        gate_reason=reason,
        source_paths=source_paths,
        simulated_provider_result=simulated_row,
    )


def _approval_required_result(settings: Settings, request: GeoSandboxRequest, mode: str) -> GeoSandboxResult:
    scope = {
        "prompt_id": request.prompt_id,
        "query_text": request.query_text,
        "provider": request.provider,
        "mode": mode,
        "source_dataset": f"data/processed/{PROVIDER_RESULTS_DATASET}",
    }
    scope_hash = hashlib.sha256(repr(sorted(scope.items())).encode("utf-8")).hexdigest()[:16]
    request_id = f"paid-refresh:{scope_hash}"
    return GeoSandboxResult(
        mode=mode,
        status="approval_required",
        prompt_id=request.prompt_id,
        query_text=request.query_text,
        provider=request.provider,
        score_before=0.0,
        score_after=0.0,
        gate_passed=False,
        gate_reason="Paid GeoSandbox validation requires an explicit approval before provider execution.",
        source_paths=[f"data/processed/{PROVIDER_RESULTS_DATASET}"] if (settings.data_processed_dir / PROVIDER_RESULTS_DATASET).exists() else [],
        approval_required=True,
        approval_request={
            "request_id": request_id,
            "provider": request.provider,
            "scope": scope,
            "scope_hash": scope_hash,
            "reason": "GeoSandbox paid validation request",
            "max_cost_usd": request.max_cost_usd,
            "estimated_cost_usd": request.max_cost_usd,
            "requested_by": request.requested_by,
            "status": "requested",
            "expires_at": "",
        },
    )


def _matching_rows(path: Path, request: GeoSandboxRequest) -> list[dict[str, str]]:
    if not path.exists():
        return []
    prompt_id = request.prompt_id.strip().lower()
    query_text = request.query_text.strip().lower()
    provider = request.provider.strip().lower()
    matches: list[dict[str, str]] = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            row_query_id = row.get("query_id", "").strip().lower()
            row_query = row.get("query_text", "").strip().lower()
            row_provider = row.get("provider", "").strip().lower()
            if prompt_id and row_query_id != prompt_id:
                continue
            if query_text and query_text not in row_query:
                continue
            if provider and row_provider != provider:
                continue
            matches.append(row)
    return matches


def _visibility_score(rows: list[dict[str, str]], project: ProjectMeta) -> float:
    if not rows:
        return 0.0
    brand_domain = (project.brand_domain or "").strip().lower()
    total = 0.0
    for row in rows:
        score = 0.0
        if truthy(row.get("brand_mentioned", "")):
            score += 40.0
        if truthy(row.get("brand_cited", "")):
            score += 40.0
        cited_blob = f"{row.get('cited_domains', '')} {row.get('cited_urls', '')}".lower()
        if brand_domain and brand_domain in cited_blob:
            score += 20.0
        total += min(score, 100.0)
    return total / len(rows)


def _simulation_quality_score_v2(
    row: dict[str, object],
    project: ProjectMeta,
    signals: SignalsConfig,
    request: GeoSandboxRequest,
) -> float:
    answer_text = str(row.get("answer_text") or "")
    answer_lower = normalize_text(answer_text)
    provider_key = request.provider.strip().lower()
    brand_name_norm = normalize_text(project.brand)
    brand_domain_norm = (project.brand_domain or "").strip().lower()

    d1 = _score_intent_coverage(answer_lower, request.query_text, signals)
    d2 = _score_structural_quality(answer_text)
    d3 = _score_citation_worthiness(answer_lower, signals)
    d4 = signals.provider_affinity.get(provider_key, 5.0)
    d5 = _score_brand_prominence(answer_lower, brand_name_norm, brand_domain_norm)
    d6 = 15.0 if truthy(str(row.get("brand_cited", ""))) else 0.0
    d7 = 10.0 if truthy(str(row.get("brand_mentioned", ""))) else 0.0

    return max(0.0, d1 + d2 + d3 + d4 + d5 + d6 + d7 - _score_placeholder_penalty(answer_text))


def _score_intent_coverage(answer_lower: str, query_text: str, signals: SignalsConfig) -> float:
    query_lower = normalize_text(query_text)

    if any(s in query_lower for s in signals.pricing_query_signals):
        if _has_pricing_signal(answer_lower, signals) and _has_product_signal(answer_lower, signals):
            return 25.0
        if _has_product_signal(answer_lower, signals):
            return 12.0
        return 0.0

    if any(s in query_lower for s in signals.comparison_query_signals):
        if any(s in answer_lower for s in signals.comparison_answer_signals):
            return 25.0
        if _has_product_signal(answer_lower, signals):
            return 12.0
        return 0.0

    if any(s in query_lower for s in signals.legal_query_signals):
        if any(s in answer_lower for s in signals.legal_answer_signals):
            return 25.0
        if _has_product_signal(answer_lower, signals):
            return 12.0
        return 0.0

    if not _matches_topic_requirements(answer_lower, query_lower, signals):
        return 0.0

    if _has_product_signal(answer_lower, signals):
        return 25.0
    return 12.0


def _score_structural_quality(answer_text: str) -> float:
    score = 0.0
    heading_count = sum(1 for _ in re.finditer(r"^#{1,3}\s", answer_text, re.MULTILINE))
    if heading_count >= 3:
        score += 5.0
    if any(marker in answer_text for marker in ("| ", "vs ", "1.", "2.", "3.")):
        score += 5.0
    if re.search(r"(\?.*\?)|(P:)|(Pregunta)|(Q:)", answer_text):
        score += 5.0
    return score


def _score_citation_worthiness(answer_lower: str, signals: SignalsConfig) -> float:
    score = 0.0
    if re.search(r"\d+", answer_lower) and any(x in answer_lower for x in signals.currency_signals):
        score += 5.0
    if any(x in answer_lower for x in signals.authority_signals):
        score += 5.0
    if sum(1 for s in signals.feature_signals if s in answer_lower) >= 2:
        score += 5.0
    return score


def _score_brand_prominence(answer_lower: str, brand_name_norm: str, brand_domain_norm: str) -> float:
    if not brand_name_norm and not brand_domain_norm:
        return 0.0
    name_idx = answer_lower.find(brand_name_norm) if brand_name_norm else -1
    domain_idx = answer_lower.find(brand_domain_norm) if brand_domain_norm else -1
    candidates = [idx for idx in (name_idx, domain_idx) if idx >= 0]
    if not candidates:
        return 0.0
    first_idx = min(candidates)
    if first_idx < 60:
        return 10.0
    if first_idx < 200:
        return 5.0
    return 2.0


def _score_placeholder_penalty(answer_text: str) -> float:
    return 20.0 if _has_placeholder_blocker(answer_text) else 0.0


def _has_placeholder_blocker(answer_text: str) -> bool:
    if len(PLACEHOLDER_PATTERN.findall(answer_text)) >= HEAVY_PLACEHOLDER_MARKER_THRESHOLD:
        return True
    headings = [line for line in answer_text.splitlines() if re.match(r"^#{1,3}\s", line)]
    if not headings:
        return False
    placeholder_headings = [line for line in headings if PLACEHOLDER_PATTERN.search(line)]
    return len(placeholder_headings) / len(headings) >= HEAVY_PLACEHOLDER_HEADING_RATIO


def _answers_query_intent(answer_lower: str, query_text: str, signals: SignalsConfig) -> bool:
    query_lower = normalize_text(query_text)
    if not _matches_topic_requirements(answer_lower, query_lower, signals):
        return False
    # Vertical guard: if the query names a product/vertical signal that the
    # answer lacks entirely, the answer does not address the query intent.
    if any(s and s in query_lower for s in signals.product_signals) and not _has_product_signal(answer_lower, signals):
        return False
    if any(signal in query_lower for signal in signals.pricing_query_signals):
        return _has_pricing_signal(answer_lower, signals)
    return any(token in answer_lower for token in _query_tokens(query_lower, signals))


def _should_simulate_candidate_citation(
    project: ProjectMeta,
    signals: SignalsConfig,
    request: GeoSandboxRequest,
) -> bool:
    answer_lower = normalize_text(request.candidate_content)
    if not request.candidate_url.strip() or not answer_lower:
        return False
    if not _mentions_brand(answer_lower, project):
        return False
    if not _has_product_signal(answer_lower, signals):
        return False
    return _answers_query_intent(answer_lower, request.query_text, signals)


def _matches_topic_requirements(answer_lower: str, query_lower: str, signals: SignalsConfig) -> bool:
    for query_signals, required_answer_signals in signals.topic_signal_requirements:
        if any(signal in query_lower for signal in query_signals) and not any(
            signal in answer_lower for signal in required_answer_signals
        ):
            return False
    return True


def _query_tokens(query_lower: str, signals: SignalsConfig) -> list[str]:
    return [
        token.strip(" .,;:¿?()[]")
        for token in query_lower.split()
        if token.strip(" .,;:¿?()[]") and token.strip(" .,;:¿?()[]") not in signals.query_stopwords
    ]


def _has_pricing_signal(answer_lower: str, signals: SignalsConfig) -> bool:
    return any(signal and signal in answer_lower for signal in signals.pricing_signals)


def _has_product_signal(answer_lower: str, signals: SignalsConfig) -> bool:
    return any(signal and signal in answer_lower for signal in signals.product_signals)


def _mentions_brand(answer_lower: str, project: ProjectMeta) -> bool:
    brand_name_norm = normalize_text(project.brand)
    brand_domain_norm = (project.brand_domain or "").strip().lower()
    if brand_name_norm and brand_name_norm in answer_lower:
        return True
    if brand_domain_norm and brand_domain_norm in answer_lower:
        return True
    return False


def _candidate_lift(candidate_content: str, signals: SignalsConfig) -> float:
    text = candidate_content.lower()
    if not text.strip():
        return 0.0
    return min(20.0, sum(4.0 for signal in signals.candidate_lift_signals if signal and signal in text))
