"""Generate page draft markdown files from costs/contracts framework package."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Dict, Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generate_costs_contracts_framework import generate_framework_artifacts


def _slug_to_output_path(slug: str, output_root: Path) -> Path:
    clean = slug.strip("/")
    if not clean:
        return output_root / "index.md"
    return output_root.joinpath(*clean.split("/")) / "index.md"


def _render_page_markdown(brief: Dict[str, Any]) -> str:
    lines = []
    lines.append("---")
    lines.append(f"title: \"{brief.get('title', '')}\"")
    lines.append(f"slug: \"{brief.get('slug', '')}\"")
    lines.append(f"seo_title: \"{brief.get('seo_title', '')}\"")
    lines.append(f"meta_description: \"{brief.get('meta_description', '')}\"")
    lines.append(f"schema_type: \"{brief.get('schema_type', 'Article')}\"")
    lines.append(f"template: \"{brief.get('template', 'article')}\"")
    lines.append(f"target_word_count: {brief.get('target_word_count', 1500)}")
    lines.append(f"primary_keyword: \"{brief.get('primary_keyword', '')}\"")
    lines.append("---")
    lines.append("")
    lines.append(f"# {brief.get('title', 'Untitled')}")
    lines.append("")
    lines.append("## Executive Summary")
    lines.append("Draft a concise summary of contract scope, cost drivers, and recommended action.")
    lines.append("")
    lines.append("## Pricing Breakdown")
    lines.append("Document fixed costs, variable costs, licensing tiers, and implementation costs.")
    lines.append("")
    lines.append("## Contract Risk Notes")
    lines.append("Cover liability, renewal terms, termination clauses, and compliance obligations.")
    lines.append("")
    lines.append("## Vendor Comparison or Checklist")
    lines.append("Provide decision criteria, scoring rubric, and due diligence checklist.")
    lines.append("")
    lines.append("## FAQ")
    for h2 in brief.get("h2_outline", []):
        lines.append(f"- {h2}")
    lines.append("")
    lines.append("## Internal Linking Plan")
    for link in brief.get("internal_links_from_this_page", []):
        lines.append(f"- Link to `{link.get('to')}` ({link.get('type')})")
    lines.append("")
    lines.append("## Recommended Anchors")
    for anchor in brief.get("recommended_anchors", []):
        lines.append(f"- {anchor}")
    lines.append("")
    lines.append("## CTA")
    lines.append(brief.get("cta", "Request a structured cost and contract assessment."))
    lines.append("")
    return "\n".join(lines)


def generate_content_drafts(package: Dict[str, Any], output_root: Path) -> Dict[str, Any]:
    site = package.get("site_structure", {})
    briefs: Dict[str, Dict[str, Any]] = {}
    briefs.update(site.get("page_briefs", {}))
    briefs.update(site.get("coverage_page_briefs", {}))

    output_root.mkdir(parents=True, exist_ok=True)
    written = []
    for slug, brief in briefs.items():
        path = _slug_to_output_path(slug, output_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_render_page_markdown(brief), encoding="utf-8")
        written.append(str(path))

    manifest = {
        "topic": package.get("topic"),
        "generated_at": package.get("generated_at"),
        "draft_count": len(written),
        "output_root": str(output_root),
        "files": written,
    }
    manifest_path = output_root / "_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def generate_drafts_from_package_file(
    package_json: Path,
    output_root: Path,
    base_url: str = "https://example.com",
    enable_live: bool = True,
) -> Dict[str, Any]:
    if package_json.exists():
        package = json.loads(package_json.read_text(encoding="utf-8"))
    else:
        package = generate_framework_artifacts(
            base_url=base_url,
            json_path=package_json,
            md_path=ROOT / "docs" / "COSTS_CONTRACTS_SITE_STRUCTURE.md",
            enable_live=enable_live,
        )
    return generate_content_drafts(package=package, output_root=output_root)


def main() -> int:
    package_json = ROOT / "output" / "costs_contracts_framework.json"
    output_root = ROOT / "output" / "site"
    manifest = generate_drafts_from_package_file(
        package_json=package_json,
        output_root=output_root,
        base_url="https://example.com",
        enable_live=True,
    )
    print(f"Wrote {manifest['draft_count']} draft files into {output_root}")
    print(f"Wrote manifest: {output_root / '_manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
