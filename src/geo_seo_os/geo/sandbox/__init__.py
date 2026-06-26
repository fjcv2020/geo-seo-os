"""GeoSandbox evaluation subpackage.

Brand- and vertical-agnostic: the scoring service and signal configuration work
for any project driven by ``project.config`` metadata.
"""

from __future__ import annotations

from geo_seo_os.geo.sandbox.models import GeoSandboxRequest, GeoSandboxResult
from geo_seo_os.geo.sandbox.service import evaluate_geo_sandbox
from geo_seo_os.geo.sandbox.signals import (
    SignalsConfig,
    default_signals,
    from_project_meta,
    load_signals_config,
)

__all__ = [
    "GeoSandboxRequest",
    "GeoSandboxResult",
    "SignalsConfig",
    "default_signals",
    "evaluate_geo_sandbox",
    "from_project_meta",
    "load_signals_config",
]
