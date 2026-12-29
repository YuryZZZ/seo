"""Create a standalone implementation-ready subfolder for costs/contracts."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from typing import Dict, List, Tuple


ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _copy_file(src: Path, dst: Path) -> Dict[str, object]:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return {
        "src": str(src.relative_to(ROOT)).replace("\\", "/"),
        "dst": str(dst.relative_to(ROOT)).replace("\\", "/"),
        "bytes": dst.stat().st_size,
        "sha256": _sha256(dst),
    }


def _copy_dir(src: Path, dst: Path) -> Dict[str, object]:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    file_count = sum(1 for p in dst.rglob("*") if p.is_file())
    return {
        "src": str(src.relative_to(ROOT)).replace("\\", "/"),
        "dst": str(dst.relative_to(ROOT)).replace("\\", "/"),
        "files": file_count,
    }


def _load_json(path: Path) -> Dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def create_subfolder(
    target_dir: Path,
    framework_json: Path | None = None,
    framework_md: Path | None = None,
    full_scale_dir: Path | None = None,
    drafts_dir: Path | None = None,
    roadmap_log: Path | None = None,
    bundle_zip: Path | None = None,
) -> Dict[str, object]:
    framework_json = framework_json or (ROOT / "output" / "costs_contracts_framework_100k.json")
    framework_md = framework_md or (ROOT / "docs" / "COSTS_CONTRACTS_SITE_STRUCTURE_100k.md")
    full_scale_dir = full_scale_dir or (ROOT / "output" / "full_scale")
    implementation_exports_dir = full_scale_dir / "implementation_exports"
    drafts_dir = drafts_dir or (ROOT / "output" / "site_100k")
    roadmap_log = roadmap_log or (ROOT / "docs" / "FULL_SCALE_COSTS_CONTRACTS_RESEARCH_LOG.md")
    bundle_zip = bundle_zip or (ROOT / "output" / "full_scale_reuse_bundle.zip")

    required_paths = [framework_json, framework_md, full_scale_dir, drafts_dir, roadmap_log]
    missing = [str(path) for path in required_paths if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing required artifacts: {missing}")

    target_dir.mkdir(parents=True, exist_ok=True)
    copied_files: List[Dict[str, object]] = []
    copied_dirs: List[Dict[str, object]] = []

    file_map: List[Tuple[Path, Path]] = [
        (framework_json, target_dir / "data" / "framework" / framework_json.name),
        (framework_md, target_dir / "data" / "framework" / framework_md.name),
        (roadmap_log, target_dir / "handoff" / roadmap_log.name),
        (full_scale_dir / "summary.json", target_dir / "data" / "full_scale" / "summary.json"),
        (full_scale_dir / "knowledge_graph.json", target_dir / "data" / "full_scale" / "knowledge_graph.json"),
        (full_scale_dir / "service_structure_map.json", target_dir / "data" / "full_scale" / "service_structure_map.json"),
        (full_scale_dir / "topic_subtopic_keyword_index.json", target_dir / "data" / "full_scale" / "topic_subtopic_keyword_index.json"),
        (full_scale_dir / "contract_clause_research_pack.json", target_dir / "data" / "full_scale" / "contract_clause_research_pack.json"),
        (full_scale_dir / "cost_intelligence_model.json", target_dir / "data" / "full_scale" / "cost_intelligence_model.json"),
        (full_scale_dir / "crosslink_architecture.json", target_dir / "data" / "full_scale" / "crosslink_architecture.json"),
        (full_scale_dir / "coverage_gap_report.json", target_dir / "data" / "full_scale" / "coverage_gap_report.json"),
        (full_scale_dir / "production_exports" / "site_map.json", target_dir / "exports" / "site_map.json"),
        (full_scale_dir / "production_exports" / "service_topic_keyword_map.json", target_dir / "exports" / "service_topic_keyword_map.json"),
        (full_scale_dir / "production_exports" / "page_blueprints.json", target_dir / "exports" / "page_blueprints.json"),
        (implementation_exports_dir / "implementation_exports_summary.json", target_dir / "exports" / "implementation" / "implementation_exports_summary.json"),
        (implementation_exports_dir / "service_page_matrix.csv", target_dir / "exports" / "implementation" / "service_page_matrix.csv"),
        (implementation_exports_dir / "topic_subtopic_map.csv", target_dir / "exports" / "implementation" / "topic_subtopic_map.csv"),
        (implementation_exports_dir / "keyword_universe.csv", target_dir / "exports" / "implementation" / "keyword_universe.csv"),
        (implementation_exports_dir / "keyword_batches_index.json", target_dir / "exports" / "implementation" / "keyword_batches_index.json"),
        (implementation_exports_dir / "page_generation_queue.jsonl", target_dir / "exports" / "implementation" / "page_generation_queue.jsonl"),
        (implementation_exports_dir / "internal_link_matrix.csv", target_dir / "exports" / "implementation" / "internal_link_matrix.csv"),
        (implementation_exports_dir / "service_topic_subtopic_keyword_rollup.json", target_dir / "exports" / "implementation" / "service_topic_subtopic_keyword_rollup.json"),
        (implementation_exports_dir / "rollout_plan.json", target_dir / "exports" / "implementation" / "rollout_plan.json"),
        (implementation_exports_dir / "rollout_sprint_backlog.csv", target_dir / "exports" / "implementation" / "rollout_sprint_backlog.csv"),
        (implementation_exports_dir / "service_release_waves.csv", target_dir / "exports" / "implementation" / "service_release_waves.csv"),
        (implementation_exports_dir / "weekly_content_calendar.csv", target_dir / "exports" / "implementation" / "weekly_content_calendar.csv"),
        (full_scale_dir / "reuse_manifest.json", target_dir / "handoff" / "reuse_manifest.json"),
        (full_scale_dir / "START_HERE.md", target_dir / "handoff" / "START_HERE.md"),
        (full_scale_dir / "ENGINEER_QUICKSTART.md", target_dir / "handoff" / "ENGINEER_QUICKSTART.md"),
        (full_scale_dir / "LLM_HANDOFF_PROMPT.md", target_dir / "handoff" / "LLM_HANDOFF_PROMPT.md"),
    ]
    if bundle_zip.exists():
        file_map.append((bundle_zip, target_dir / "handoff" / bundle_zip.name))

    for src, dst in file_map:
        if src.exists():
            copied_files.append(_copy_file(src, dst))

    copied_dirs.append(_copy_dir(drafts_dir, target_dir / "drafts" / "site_100k"))
    if implementation_exports_dir.exists():
        copied_dirs.append(_copy_dir(implementation_exports_dir / "keyword_batches", target_dir / "exports" / "implementation" / "keyword_batches"))

    framework = _load_json(framework_json)
    summary = _load_json(full_scale_dir / "summary.json")
    drafts_manifest = _load_json(drafts_dir / "_manifest.json")

    manifest = {
        "name": "costs-contracts-implementation-subfolder",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "target_dir": str(target_dir.relative_to(ROOT)).replace("\\", "/"),
        "counts": {
            "keywords": len(framework.get("keyword_universe", [])),
            "topics": len(framework.get("research_dossier", {}).get("topics", [])),
            "spokes": len(framework.get("site_structure", {}).get("spokes", [])),
            "service_map_entries": len(
                framework.get("research_dossier", {}).get("service_page_topic_keyword_map", [])
            ),
            "full_scale_pages": summary.get("counts", {}).get("pages", 0),
            "draft_pages": drafts_manifest.get("draft_count", 0),
        },
        "copied_files": copied_files,
        "copied_directories": copied_dirs,
    }
    manifest_path = target_dir / "IMPLEMENTATION_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    readme_lines = [
        "# Costs/Contracts Implementation Subfolder",
        "",
        "This folder is a standalone handoff for immediate implementation.",
        "",
        "## Included",
        "- Full framework package (100k keywords, 10k topics).",
        "- Full-scale research artifacts (knowledge graph, clauses, costs, cross-links, gaps).",
        "- Production exports (site map, service-topic-keyword map, page blueprints).",
        "- Draft pages bundle for implementation.",
        "- Engineer + LLM handoff docs and manifests.",
        "",
        "## Start",
        "1. Read `IMPLEMENTATION_MANIFEST.json`.",
        "2. Read `handoff/START_HERE.md`.",
        "3. Implement from `exports/site_map.json` + `exports/page_blueprints.json`.",
        "",
    ]
    (target_dir / "README.md").write_text("\n".join(readme_lines), encoding="utf-8")

    return manifest


def main() -> int:
    target_dir = ROOT / "implementations" / "costs-contracts"
    manifest = create_subfolder(target_dir=target_dir)
    print(f"Wrote: {target_dir}")
    print(json.dumps(manifest["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
