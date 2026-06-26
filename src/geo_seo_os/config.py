"""Configuration and environment loading for the GEO/SEO OS."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from geo_seo_os.paths import find_repo_root
from geo_seo_os.project_meta import ProjectMeta, load_project_meta


PROVIDER_COST_USD_PER_1K = {
    "openai_search": 5.00,
    "perplexity": 5.00,
    "gemini": 2.50,
    "dataforseo_serp": 2.00,
}

DEFAULT_PROVIDER_CAPS_USD = {
    "daily": 15.00,
    "weekly": 50.00,
    "monthly": 150.00,
}


def _clean_env_value(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def load_env_file(path: Path | str) -> dict[str, str]:
    """Load dotenv-style key/value pairs without overriding existing env vars."""
    env_path = Path(path)
    loaded: dict[str, str] = {}
    if not env_path.exists():
        return loaded

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue

        loaded[key] = _clean_env_value(value)
        os.environ[key] = loaded[key]

    return loaded


@dataclass(frozen=True)
class Settings:
    repo_root: Path
    project: ProjectMeta
    data_inputs_dir: Path
    data_processed_dir: Path
    data_schemas_dir: Path
    data_exports_dir: Path
    warehouse_dir: Path
    reports_dir: Path
    dashboards_dir: Path
    evidence_runs_dir: Path
    wiki_dir: Path
    docs_dir: Path

    @classmethod
    def from_repo_root(cls, repo_root: Path | str) -> "Settings":
        root = Path(repo_root).resolve()
        project = load_project_meta(root)
        return cls(
            repo_root=root,
            project=project,
            data_inputs_dir=root / "data" / "inputs",
            data_processed_dir=root / "data" / "processed",
            data_schemas_dir=root / "data" / "schemas",
            data_exports_dir=root / "data" / "exports",
            warehouse_dir=root / "data" / "warehouse",
            reports_dir=root / "reports",
            dashboards_dir=root / "dashboards",
            evidence_runs_dir=root / "evidence" / "runs",
            wiki_dir=root / "docs" / "wiki",
            docs_dir=root / "docs",
        )

    @classmethod
    def load(cls, start: Path | str | None = None, load_env: bool = True) -> "Settings":
        root = find_repo_root(start)
        if load_env:
            load_env_file(root / ".env")
        return cls.from_repo_root(root)
