#!/usr/bin/env python3
"""Project initialization script.

Scaffolds a new GEO/SEO OS project from this template. Copies project.config,
fills in wiki placeholders, and creates empty data directories.

Usage:
    python3 scripts/init_project.py --brand "Acme Corp" --domain acme.com --market US
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PLACEHOLDER_MAP = {
    "{{BRAND}}": "brand",
    "{{BRAND_DOMAIN}}": "brand_domain",
    "{{MARKET}}": "market",
    "{{VERTICAL}}": "vertical",
    "{{LANGUAGE}}": "language_label",
}


def fill_wiki_placeholders(wiki_dir: Path, values: dict[str, str]) -> int:
    """Replace {{PLACEHOLDER}} tokens in wiki markdown files."""
    count = 0
    for md_file in wiki_dir.rglob("*.md"):
        text = md_file.read_text(encoding="utf-8")
        original = text
        for token, config_key in PLACEHOLDER_MAP.items():
            text = text.replace(token, values.get(config_key, token))
        if text != original:
            md_file.write_text(text, encoding="utf-8")
            count += 1
    return count


def create_project_config(root: Path, values: dict[str, str]) -> Path:
    """Create project.config from values."""
    config_path = root / "project.config"
    lines = [
        f"brand: {values.get('brand', 'Your Brand')}",
        f"brand_domain: {values.get('brand_domain', 'example.com')}",
        f"market: {values.get('market', 'US')}",
        f"language_code: {values.get('language_code', 'en')}",
        f"language_label: {values.get('language_label', 'English')}",
        f"vertical: {values.get('vertical', 'your industry')}",
        f"geo_scale: {values.get('geo_scale', 'global')}",
    ]
    config_path.write_text(
        "# Project configuration for the GEO/SEO OS\n"
        "# Edit these values to match your brand.\n\n"
        + "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    return config_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize a GEO/SEO OS project")
    parser.add_argument("--brand", required=True, help="Brand name")
    parser.add_argument("--domain", required=True, help="Brand domain (without https://)")
    parser.add_argument("--market", default="US", help="Target market (ISO code)")
    parser.add_argument("--language-code", default="en", help="Language code")
    parser.add_argument("--language-label", default="English", help="Language label")
    parser.add_argument("--vertical", default="your industry", help="Your vertical/industry")
    parser.add_argument("--geo-scale", default="global", choices=["global", "regional", "national", "local"])
    args = parser.parse_args(argv)

    values = {
        "brand": args.brand,
        "brand_domain": args.domain,
        "market": args.market,
        "language_code": args.language_code,
        "language_label": args.language_label,
        "vertical": args.vertical,
        "geo_scale": args.geo_scale,
    }

    print(f"Initializing GEO/SEO OS for: {args.brand}")
    print(f"Domain: {args.domain}")
    print(f"Market: {args.market}")
    print()

    # Create project.config
    config_path = create_project_config(ROOT, values)
    print(f"Created: {config_path.relative_to(ROOT)}")

    # Fill wiki placeholders
    wiki_dir = ROOT / "docs" / "wiki"
    count = fill_wiki_placeholders(wiki_dir, values)
    print(f"Updated {count} wiki pages with brand values")

    # Ensure data directories exist
    for subdir in ["inputs", "processed", "schemas", "exports", "warehouse", "snapshots"]:
        d = ROOT / "data" / subdir
        d.mkdir(parents=True, exist_ok=True)
        keep = d / ".gitkeep"
        if not keep.exists():
            keep.touch()

    print("\n=== Initialization complete ===")
    print("\nNext steps:")
    print("  1. Review docs/wiki/00-start-here.md")
    print("  2. Add competitors to docs/wiki/04-competitors.md")
    print("  3. Create data/processed/geo-query-panel.csv with your GEO prompts")
    print("  4. Run: python3 tools/geo_seo_os.py test")
    print("  5. Run: python3 tools/geo_seo_os.py init")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
