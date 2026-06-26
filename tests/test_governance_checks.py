"""Tests for governance checks (wiki, claim, source, freshness, secret scan)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from geo_seo_os.cli import (
    parse_frontmatter,
    collect_secret_scan_issues,
    FORBIDDEN_CLAIMS,
)
import re


class TestFrontmatterParsing:
    def test_parses_valid_frontmatter(self):
        text = "---\ntype: overview\nstatus: active\n---\n\n# Title"
        fm = parse_frontmatter(text)
        assert fm["type"] == "overview"
        assert fm["status"] == "active"

    def test_returns_empty_for_no_frontmatter(self):
        text = "# No frontmatter here"
        fm = parse_frontmatter(text)
        assert fm == {}

    def test_parses_list_values(self):
        text = "---\nsources:\n- a.md\n- b.md\n---\n"
        fm = parse_frontmatter(text)
        assert fm["sources"] == ["a.md", "b.md"]


class TestSecretScan:
    def test_detects_openai_key(self, tmp_path):
        fake_file = tmp_path / "config.py"
        # Build the fake key dynamically so the literal pattern does not
        # appear in this test file (which would trip the real secret-scan).
        fake_key = "sk-" + "proj-" + "x" * 30
        fake_file.write_text(f'KEY = "{fake_key}"')
        issues = collect_secret_scan_issues(tmp_path)
        assert any("config.py" in i for i in issues)

    def test_ignores_placeholder(self, tmp_path):
        fake_file = tmp_path / "config.py"
        fake_file.write_text('OPENAI_API_KEY = "YOUR_KEY_HERE"')
        issues = collect_secret_scan_issues(tmp_path)
        assert not any("config.py" in i for i in issues)

    def test_detects_secret_filename(self, tmp_path):
        (tmp_path / "secret.key").write_text("dummy")
        issues = collect_secret_scan_issues(tmp_path)
        assert any("secret.key" in i for i in issues)


class TestClaimPatterns:
    def test_forbidden_claims_match(self):
        test_cases = [
            "100% guaranteed results",
            "guaranteed ranking improvements",
            "tamper-proof security",
            "unhackable system",
        ]
        for case in test_cases:
            matched = any(re.search(p, case.lower()) for p in FORBIDDEN_CLAIMS)
            assert matched, f"Expected forbidden claim to match: {case}"
