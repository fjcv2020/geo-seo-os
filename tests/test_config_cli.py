"""Tests for config, project metadata, and CLI routing."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.project_meta import ProjectMeta, load_project_meta, DEFAULTS
from geo_seo_os.config import Settings


class TestProjectMeta:
    def test_defaults(self):
        assert DEFAULTS.brand == "Your Brand"
        assert DEFAULTS.market == "US"
        assert DEFAULTS.language_code == "en"

    def test_loads_from_config_file(self, tmp_path):
        config = tmp_path / "project.config"
        config.write_text(
            "brand: TestCorp\n"
            "brand_domain: testcorp.io\n"
            "market: ES\n"
            "language_code: es\n"
            "language_label: Spanish\n"
            "vertical: time tracking\n"
        )
        meta = load_project_meta(tmp_path)
        assert meta.brand == "TestCorp"
        assert meta.brand_domain == "testcorp.io"
        assert meta.market == "ES"
        assert meta.language_code == "es"

    def test_falls_back_to_defaults(self, tmp_path):
        meta = load_project_meta(tmp_path)
        assert meta.brand == DEFAULTS.brand


class TestSettings:
    def test_settings_resolves_project_meta(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("[project]\nname='test'\n")
        (tmp_path / "AGENTS.md").write_text("# Rules")
        (tmp_path / "project.config").write_text("brand: MyBrand\nbrand_domain: mybrand.com\n")
        settings = Settings.from_repo_root(tmp_path)
        assert settings.project.brand == "MyBrand"
        assert settings.project.brand_domain == "mybrand.com"
        assert settings.data_processed_dir == tmp_path / "data" / "processed"
