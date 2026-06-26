"""Repository path helpers for the GEO/SEO OS."""

from __future__ import annotations

from pathlib import Path


ROOT_MARKERS = ("pyproject.toml", "AGENTS.md")


def find_repo_root(start: Path | str | None = None) -> Path:
    """Find the repository root by walking upward from ``start``."""
    current = Path(start or __file__).resolve()
    if current.is_file():
        current = current.parent

    for candidate in (current, *current.parents):
        if all((candidate / marker).exists() for marker in ROOT_MARKERS):
            return candidate

    raise RuntimeError(f"Could not find repository root from {current}")
