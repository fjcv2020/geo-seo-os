"""Project metadata loader.

Reads brand, market, language, and vertical configuration from a flat
``project.config`` file at the repository root. Zero external dependencies.

Expected format (key: value, one per line)::

    brand: Acme Corp
    brand_domain: acme.com
    market: US
    language_code: en
    language_label: English
    vertical: project management software
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProjectMeta:
    brand: str
    brand_domain: str
    market: str
    language_code: str
    language_label: str
    vertical: str
    geo_scale: str = "global"
    # Comma-separated list of terms (in ``project.config``) that flag a
    # keyword/cluster as sensitive (e.g. legal, compliance, regulated) so the
    # opportunity scorer can apply a risk penalty. Empty by default.
    sensitive_terms: tuple[str, ...] = ()


DEFAULTS = ProjectMeta(
    brand="Your Brand",
    brand_domain="example.com",
    market="US",
    language_code="en",
    language_label="English",
    vertical="your industry",
    geo_scale="global",
    sensitive_terms=(),
)


def load_project_meta(repo_root: Path) -> ProjectMeta:
    """Load project metadata from ``project.config`` with fallback defaults."""
    config_path = repo_root / "project.config"
    if not config_path.exists():
        return DEFAULTS

    raw: dict[str, str] = {}
    for line in config_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        raw[key.strip()] = value.strip()

    sensitive_raw = raw.get("sensitive_terms", "")
    sensitive_terms = tuple(t.strip() for t in sensitive_raw.split(",") if t.strip())

    return ProjectMeta(
        brand=raw.get("brand", DEFAULTS.brand),
        brand_domain=raw.get("brand_domain", DEFAULTS.brand_domain),
        market=raw.get("market", DEFAULTS.market),
        language_code=raw.get("language_code", DEFAULTS.language_code),
        language_label=raw.get("language_label", DEFAULTS.language_label),
        vertical=raw.get("vertical", DEFAULTS.vertical),
        geo_scale=raw.get("geo_scale", DEFAULTS.geo_scale),
        sensitive_terms=sensitive_terms or DEFAULTS.sensitive_terms,
    )
