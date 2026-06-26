"""Data contracts for GeoSandbox evaluations.

Brand-agnostic: works for any project/market/vertical.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class GeoSandboxRequest:
    prompt_id: str = ""
    query_text: str = ""
    provider: str = ""
    mode: str = "offline"
    candidate_content: str = ""
    candidate_url: str = ""
    max_cost_usd: float = 0.0
    requested_by: str = "geo-sandbox"

    def __post_init__(self) -> None:
        if self.max_cost_usd < 0:
            raise ValueError("max_cost_usd must be >= 0")
        if not self.prompt_id.strip() and not self.query_text.strip():
            raise ValueError("prompt_id or query_text is required")
        if self.mode.strip().lower() in {"paid", "live"} and not self.provider.strip():
            raise ValueError("provider is required for paid/live requests")
        if self.mode.strip().lower() == "simulation" and not self.provider.strip():
            raise ValueError("provider is required for simulation")
        if self.mode.strip().lower() == "simulation" and not self.candidate_url.strip():
            raise ValueError("candidate_url is required for simulation")


@dataclass(frozen=True)
class GeoSandboxResult:
    mode: str
    status: str
    prompt_id: str
    query_text: str
    provider: str
    score_before: float
    score_after: float
    gate_passed: bool
    gate_reason: str
    source_paths: list[str] = field(default_factory=list)
    approval_required: bool = False
    approval_request: dict[str, Any] | None = None
    simulated_provider_result: dict[str, Any] | None = None
    network_calls: int = 0
    actual_cost_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
