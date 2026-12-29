"""Generate generic SEO template/app framework package and site structure."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.keyword_researcher import KeywordResearcher


def _to_markdown(package: dict) -> str:
    site = package["site_structure"]
    pillar = site["pillar"]
    spokes = site["spokes"]
    keywords = package["keyword_universe"][:20]
    page_briefs = site.get("page_briefs", {})
    app_briefs = site.get("coverage_page_briefs", {})
    app_matrix = package.get("coverage_matrix", [])
    dossier = package.get("research_dossier", {})
    topics = dossier.get("topics", [])
    keyword_framework = dossier.get("keyword_framework", {})
    app_map = dossier.get("app_page_topic_keyword_map", [])
    structure_tree = dossier.get("website_structure_tree", {})
    scan_inventory = package.get("repository_scan_inventory", {})
    quality = package.get("quality_gates", {})
    template_library = package.get("template_library", [])
    app_flows = package.get("app_flows", [])

    lines = []
    lines.append("# SEO Template + App Framework")
    lines.append("")
    lines.append(f"Generated: {package['generated_at']}")
    lines.append("")
    lines.append("## Scope")
    lines.append(f"- Topic: {package.get('topic')}")
    lines.append(f"- Root slug: `{pillar.get('slug')}`")
    lines.append(f"- Framework type: `{package.get('framework_type')}`")
    lines.append(f"- Live providers: `{package.get('live_provider_status', {})}`")
    if scan_inventory:
        lines.append(
            f"- Repository scan: considered={scan_inventory.get('considered_files', 0)}, "
            f"scanned={scan_inventory.get('scanned_files', 0)}, extracted_terms={scan_inventory.get('extracted_terms_count', 0)}"
        )
    lines.append("")
    lines.append("## Pillar")
    lines.append(f"- Title: {pillar['title']}")
    lines.append(f"- Slug: `{pillar['slug']}`")
    lines.append(f"- Primary keyword: `{pillar['primary_keyword']}`")
    lines.append(f"- Target words: {pillar['target_word_count']}")
    lines.append("")
    lines.append("## Spokes")
    lines.append("| Slug | Primary Keyword | Intent | Template | Cluster | Words |")
    lines.append("|---|---|---|---|---|---|")
    for spoke in spokes:
        lines.append(
            f"| `{spoke['slug']}` | {spoke['primary_keyword']} | {spoke['intent']} | {spoke['template']} | {spoke['cluster']} | {spoke['target_word_count']} |"
        )
    lines.append("")
    lines.append("## Top Keyword Opportunities")
    lines.append("| Keyword | Volume | Competition | Difficulty | Intent | Opportunity Score |")
    lines.append("|---|---:|---:|---:|---|---:|")
    for kw in keywords:
        lines.append(
            f"| {kw['keyword']} | {kw['search_volume']} | {kw['competition']} | {kw['difficulty']} | {kw['intent']} | {kw['opportunity_score']} |"
        )
    lines.append("")
    lines.append("## Topic and Subtopic Map")
    lines.append("| Topic | Subtopic | Keyword Count | Priority Keywords | Mapped Pages |")
    lines.append("|---|---|---:|---|---|")
    max_topic_rows = 300
    rendered_rows = 0
    for topic in topics:
        if rendered_rows >= max_topic_rows:
            break
        topic_name = topic.get("topic_name", topic.get("topic_id", ""))
        subtopics = topic.get("subtopics", [])
        if not subtopics:
            lines.append(f"| {topic_name} | n/a | 0 | n/a | n/a |")
            rendered_rows += 1
            continue
        for subtopic in subtopics:
            if rendered_rows >= max_topic_rows:
                break
            priority = ", ".join(subtopic.get("priority_keywords", [])[:3]) or "n/a"
            mapped = ", ".join(subtopic.get("mapped_pages", [])[:3]) or "n/a"
            lines.append(
                f"| {topic_name} | {subtopic.get('subtopic_name', subtopic.get('subtopic_id', ''))} | {subtopic.get('keyword_count', 0)} | {priority} | {mapped} |"
            )
            rendered_rows += 1
    if rendered_rows < sum(max(1, len(t.get("subtopics", []))) for t in topics):
        lines.append(
            f"| ...truncated... | ... | ... | showing first {rendered_rows} rows | use JSON for full map |"
        )
    lines.append("")
    lines.append("## App Pages")
    lines.append("| App | Page | Required Sections |")
    lines.append("|---|---|---|")
    for row in app_matrix:
        sections = ", ".join(row.get("dedicated_sections", []))
        lines.append(
            f"| {row.get('service_name', '')} | `{row.get('dedicated_page_slug', '')}` | {sections} |"
        )
    lines.append("")
    lines.append("## Template Library")
    lines.append("| Template | Page Type | Required Blocks | Best For |")
    lines.append("|---|---|---|---|")
    for template in template_library:
        blocks = ", ".join(template.get("required_blocks", []))
        lines.append(
            f"| {template.get('template_id')} | {template.get('page_type')} | {blocks} | {template.get('best_for')} |"
        )
    lines.append("")
    lines.append("## App Flows")
    lines.append("| Flow | Owner App | Steps | Primary KPIs |")
    lines.append("|---|---|---|---|")
    for flow in app_flows:
        steps = ", ".join(flow.get("steps", []))
        kpis = ", ".join(flow.get("primary_kpis", []))
        lines.append(
            f"| {flow.get('name')} | {flow.get('owner_app')} | {steps} | {kpis} |"
        )
    lines.append("")
    lines.append("## Keyword Framework")
    lines.append(f"- Head terms: {len(keyword_framework.get('head_terms', []))}")
    lines.append(f"- Mid-tail terms: {len(keyword_framework.get('mid_tail_terms', []))}")
    lines.append(f"- Long-tail terms: {len(keyword_framework.get('long_tail_terms', []))}")
    lines.append(f"- Question terms: {len(keyword_framework.get('question_terms', []))}")
    lines.append(f"- Intent buckets: `{list(keyword_framework.get('intent_buckets', {}).keys())}`")
    lines.append("")
    lines.append("## App to Topic Map")
    lines.append("| App | Page | Topic Routes | Linked Pages | Keyword Sample |")
    lines.append("|---|---|---:|---:|---|")
    for row in app_map:
        sample = ", ".join(row.get("keywords", [])[:4]) or "n/a"
        lines.append(
            f"| {row.get('service_name', '')} | `{row.get('service_page_slug', '')}` | {len(row.get('topic_routes', []))} | {len(row.get('linked_pages', []))} | {sample} |"
        )
    lines.append("")
    inventory = structure_tree.get("page_inventory", {})
    if inventory:
        lines.append("## Website Structure Inventory")
        lines.append(f"- Pillar pages: {inventory.get('pillar_pages', 0)}")
        lines.append(f"- Spoke pages: {inventory.get('spoke_pages', 0)}")
        lines.append(f"- App pages: {inventory.get('service_pages', 0)}")
        lines.append(f"- Topic hub pages: {inventory.get('topic_hub_pages', 0)}")
        lines.append(f"- Total pages: {inventory.get('total_pages', 0)}")
        lines.append("")
    lines.append("## Publish-Ready Brief Checks")
    lines.append("| Slug | SEO Title Len | Meta Description Len | H2 Count |")
    lines.append("|---|---:|---:|---:|")
    for slug, brief in {**page_briefs, **app_briefs}.items():
        lines.append(
            f"| `{slug}` | {len(brief.get('seo_title', ''))} | {len(brief.get('meta_description', ''))} | {len(brief.get('h2_outline', []))} |"
        )
    lines.append("")
    lines.append("## Quality Gates")
    lines.append(f"- Passed: `{quality.get('passed')}`")
    lines.append(f"- Errors: `{quality.get('error_count')}`")
    lines.append(f"- Warnings: `{quality.get('warning_count')}`")
    if quality.get("errors"):
        lines.append("- Error details:")
        for err in quality["errors"]:
            lines.append(f"  - {err}")
    if quality.get("warnings"):
        lines.append("- Warning details:")
        for warn in quality["warnings"]:
            lines.append(f"  - {warn}")
    lines.append("")
    return "\n".join(lines)


def generate_framework_artifacts(
    seed_topic: str,
    base_url: str = "https://example.com",
    json_path: Path | None = None,
    md_path: Path | None = None,
    enable_live: bool = True,
    target_keyword_count: int = 600,
    target_topic_count: int = 48,
    max_spokes_per_cluster: int = 6,
    max_repository_terms: int = 800,
) -> dict:
    planner = KeywordResearcher(enable_live=enable_live)
    package = planner.build_seo_template_framework(
        seed_topic=seed_topic,
        base_url=base_url,
        target_keyword_count=target_keyword_count,
        target_topic_count=target_topic_count,
        max_spokes_per_cluster=max_spokes_per_cluster,
        max_repository_terms=max_repository_terms,
    )

    root = ROOT
    output_dir = root / "output"
    docs_dir = root / "docs"
    output_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    json_path = json_path or (output_dir / "seo_framework.json")
    md_path = md_path or (docs_dir / "SEO_SITE_STRUCTURE.md")
    json_path.write_text(json.dumps(package, indent=2), encoding="utf-8")
    md_path.write_text(_to_markdown(package), encoding="utf-8")
    return package


def main() -> int:
    json_path = ROOT / "output" / "seo_framework.json"
    md_path = ROOT / "docs" / "SEO_SITE_STRUCTURE.md"
    generate_framework_artifacts(
        seed_topic="seo strategy",
        base_url="https://example.com",
        json_path=json_path,
        md_path=md_path,
        enable_live=True,
        target_keyword_count=600,
        target_topic_count=48,
    )

    print(f"Wrote: {json_path}")
    print(f"Wrote: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
