"""Run manifest writer for evidence governance."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from geo_seo_os.config import Settings


def write_run_manifest(
    settings: Settings,
    workflow: str,
    run_id: str,
    inputs: Sequence[str | Path] | None = None,
    outputs: Sequence[str | Path] | None = None,
    costs: Mapping[str, Any] | None = None,
    privacy: Sequence[str] | None = None,
    compliance: Sequence[str] | None = None,
    generated_at: str | None = None,
    run_date: date | None = None,
) -> Path:
    """Write an evidence manifest for a workflow run."""
    if not workflow or not run_id:
        raise ValueError("workflow and run_id are required")

    run_dir = settings.evidence_runs_dir / workflow / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.md"

    ts = generated_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    date_str = (run_date or date.today()).isoformat()

    input_lines = "\n".join(f"- `{p}`" for p in (inputs or []))
    output_lines = "\n".join(f"- `{p}`" for p in (outputs or []))
    cost_lines = "\n".join(f"- {k}: `{v}`" for k, v in (costs or {}).items())
    privacy_lines = "\n".join(f"- {item}" for item in (privacy or []))
    compliance_lines = "\n".join(f"- {item}" for item in (compliance or []))

    manifest_path.write_text(
        "---\n"
        f"type: run-manifest\n"
        f"workflow: {workflow}\n"
        f"run_id: {run_id}\n"
        f"run_date: {date_str}\n"
        f"generated_at: {ts}\n"
        f"brand: {settings.project.brand}\n"
        "---\n\n"
        f"# Run Manifest: {workflow}\n\n"
        f"**Run ID:** `{run_id}`\n\n"
        f"## Inputs\n\n{input_lines or '_none_'}\n\n"
        f"## Outputs\n\n{output_lines or '_none_'}\n\n"
        f"## Costs\n\n{cost_lines or '_none_'}\n\n"
        f"## Privacy\n\n{privacy_lines or '_review needed_'}\n\n"
        f"## Compliance\n\n{compliance_lines or '_review needed_'}\n",
        encoding="utf-8",
    )
    return manifest_path
