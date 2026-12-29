"""Build implementation-ready exports from framework + full-scale artifacts."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
from typing import Any, Dict, Iterable, List


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class ArtifactValidationError(ValueError):
    """Raised when required framework/full-scale artifacts are missing or invalid."""


def _require_file(path: Path, label: str) -> Path:
    if not path.exists():
        raise ArtifactValidationError(f"Missing required {label}: {path}")
    if not path.is_file():
        raise ArtifactValidationError(f"Expected {label} to be a file: {path}")
    return path


def _load_json(path: Path) -> Dict[str, Any]:
    _require_file(path, "JSON artifact")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ArtifactValidationError(f"Invalid JSON in {path}: {exc.msg} (line {exc.lineno}, column {exc.colno})") from exc
    if not isinstance(payload, dict):
        raise ArtifactValidationError(f"Expected JSON object in {path}, found {type(payload).__name__}")
    return payload


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: Iterable[Dict[str, Any]], fieldnames: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _join_list(items: List[Any], sep: str = " | ") -> str:
    return sep.join(str(item) for item in items)


def build_implementation_exports(
    framework_json: Path,
    full_scale_dir: Path,
    output_dir: Path | None = None,
    keyword_batch_size: int = 5000,
) -> Dict[str, Any]:
    framework = _load_json(framework_json)
    service_map = _load_json(full_scale_dir / "service_structure_map.json")
    crosslinks = _load_json(full_scale_dir / "crosslink_architecture.json")
    page_blueprints = _load_json(full_scale_dir / "production_exports" / "page_blueprints.json")
    summary = _load_json(full_scale_dir / "summary.json")

    output_dir = output_dir or (full_scale_dir / "implementation_exports")
    output_dir.mkdir(parents=True, exist_ok=True)

    keywords = framework.get("keyword_universe", [])
    topics = framework.get("research_dossier", {}).get("topics", [])
    services = service_map.get("services", [])
    pages = page_blueprints.get("pages", [])
    links = crosslinks.get("links", [])

    # service_page_matrix.csv
    service_rows = []
    for row in services:
        service_rows.append(
            {
                "service_name": row.get("service_name"),
                "display_name": row.get("display_name"),
                "tier": row.get("tier"),
                "owner": row.get("owner"),
                "module": row.get("module"),
                "auth_mode": row.get("auth_mode"),
                "budget_usd": row.get("budget_usd"),
                "billable": row.get("billable"),
                "service_page_slug": row.get("service_page_slug"),
                "child_page_count": len(row.get("child_pages", [])),
                "child_pages": _join_list([item.get("slug") for item in row.get("child_pages", [])]),
                "topic_route_count": len(row.get("topic_routes", [])),
                "all_topic_count": row.get("all_topic_count", 0),
                "keyword_count": len(row.get("keywords", [])),
                "required_env": _join_list(row.get("required_env", [])),
                "dependencies": _join_list(row.get("dependencies", [])),
            }
        )
    _write_csv(
        output_dir / "service_page_matrix.csv",
        service_rows,
        [
            "service_name",
            "display_name",
            "tier",
            "owner",
            "module",
            "auth_mode",
            "budget_usd",
            "billable",
            "service_page_slug",
            "child_page_count",
            "child_pages",
            "topic_route_count",
            "all_topic_count",
            "keyword_count",
            "required_env",
            "dependencies",
        ],
    )

    # topic_subtopic_map.csv
    topic_rows = []
    for topic in topics:
        subtopics = topic.get("subtopics", [])
        if not subtopics:
            topic_rows.append(
                {
                    "topic_id": topic.get("topic_id"),
                    "topic_name": topic.get("topic_name"),
                    "topic_keyword_count": topic.get("keyword_count", 0),
                    "topic_priority_keywords": _join_list(topic.get("priority_keywords", [])),
                    "subtopic_id": "",
                    "subtopic_name": "",
                    "subtopic_keyword_count": 0,
                    "subtopic_priority_keywords": "",
                    "mapped_pages": "",
                }
            )
            continue
        for sub in subtopics:
            topic_rows.append(
                {
                    "topic_id": topic.get("topic_id"),
                    "topic_name": topic.get("topic_name"),
                    "topic_keyword_count": topic.get("keyword_count", 0),
                    "topic_priority_keywords": _join_list(topic.get("priority_keywords", [])),
                    "subtopic_id": sub.get("subtopic_id"),
                    "subtopic_name": sub.get("subtopic_name"),
                    "subtopic_keyword_count": sub.get("keyword_count", 0),
                    "subtopic_priority_keywords": _join_list(sub.get("priority_keywords", [])),
                    "mapped_pages": _join_list(sub.get("mapped_pages", [])),
                }
            )
    _write_csv(
        output_dir / "topic_subtopic_map.csv",
        topic_rows,
        [
            "topic_id",
            "topic_name",
            "topic_keyword_count",
            "topic_priority_keywords",
            "subtopic_id",
            "subtopic_name",
            "subtopic_keyword_count",
            "subtopic_priority_keywords",
            "mapped_pages",
        ],
    )

    # keyword_universe.csv
    keyword_rows = []
    for row in keywords:
        keyword_rows.append(
            {
                "keyword": row.get("keyword"),
                "intent": row.get("intent"),
                "search_volume": row.get("search_volume"),
                "competition": row.get("competition"),
                "difficulty": row.get("difficulty"),
                "cpc": row.get("cpc"),
                "trend": row.get("trend"),
                "opportunity_score": row.get("opportunity_score"),
            }
        )
    _write_csv(
        output_dir / "keyword_universe.csv",
        keyword_rows,
        [
            "keyword",
            "intent",
            "search_volume",
            "competition",
            "difficulty",
            "cpc",
            "trend",
            "opportunity_score",
        ],
    )

    # keyword_batches/*.jsonl
    batch_dir = output_dir / "keyword_batches"
    batch_dir.mkdir(parents=True, exist_ok=True)
    batch_files = []
    if keyword_batch_size <= 0:
        keyword_batch_size = 5000
    for idx in range(0, len(keywords), keyword_batch_size):
        batch = keywords[idx : idx + keyword_batch_size]
        batch_num = (idx // keyword_batch_size) + 1
        path = batch_dir / f"keywords_batch_{batch_num:04d}.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for k_idx, row in enumerate(batch):
                payload = {
                    "keyword_id": idx + k_idx + 1,
                    "keyword": row.get("keyword"),
                    "intent": row.get("intent"),
                    "search_volume": row.get("search_volume"),
                    "competition": row.get("competition"),
                    "difficulty": row.get("difficulty"),
                    "cpc": row.get("cpc"),
                    "trend": row.get("trend"),
                    "opportunity_score": row.get("opportunity_score"),
                }
                f.write(json.dumps(payload, ensure_ascii=True) + "\n")
        resolved = path.resolve()
        try:
            batch_files.append(str(resolved.relative_to(ROOT.resolve())).replace("\\", "/"))
        except ValueError:
            batch_files.append(str(resolved).replace("\\", "/"))

    _write_json(
        output_dir / "keyword_batches_index.json",
        {
            "batch_size": keyword_batch_size,
            "batch_count": len(batch_files),
            "keywords_total": len(keywords),
            "batch_files": batch_files,
        },
    )

    # link matrix + queue
    outgoing: Dict[str, List[Dict[str, Any]]] = {}
    incoming: Dict[str, List[Dict[str, Any]]] = {}
    for link in links:
        src = link.get("from", "")
        dst = link.get("to", "")
        outgoing.setdefault(src, []).append(link)
        incoming.setdefault(dst, []).append(link)

    _write_csv(
        output_dir / "internal_link_matrix.csv",
        [
            {
                "from": link.get("from"),
                "to": link.get("to"),
                "type": link.get("type"),
            }
            for link in links
        ],
        ["from", "to", "type"],
    )

    queue_path = output_dir / "page_generation_queue.jsonl"
    with queue_path.open("w", encoding="utf-8") as f:
        for page in pages:
            slug = page.get("slug", "")
            record = {
                "slug": slug,
                "title": page.get("title"),
                "type": page.get("type"),
                "target_word_count": page.get("target_word_count"),
                "primary_keyword": page.get("primary_keyword"),
                "secondary_keywords": page.get("secondary_keywords", []),
                "required_sections": page.get("required_sections", []),
                "assigned_services": page.get("assigned_services", []),
                "assigned_topics": page.get("assigned_topics", []),
                "outgoing_links": outgoing.get(slug, []),
                "incoming_links": incoming.get(slug, []),
            }
            f.write(json.dumps(record, ensure_ascii=True) + "\n")

    # rollup
    rollup_services = []
    for service in services:
        routes = service.get("topic_routes", [])
        topic_rollups = []
        for route in routes:
            topic_rollups.append(
                {
                    "topic_id": route.get("topic_id"),
                    "topic_name": route.get("topic_name"),
                    "keyword_count": len(route.get("keywords", [])),
                    "subtopic_count": len(route.get("subtopics", [])),
                    "keywords": route.get("keywords", [])[:10],
                }
            )
        rollup_services.append(
            {
                "service_name": service.get("service_name"),
                "service_page_slug": service.get("service_page_slug"),
                "topic_route_count": len(routes),
                "topic_routes": topic_rollups,
                "keyword_count": len(service.get("keywords", [])),
                "keywords": service.get("keywords", []),
                "child_page_count": len(service.get("child_pages", [])),
                "child_pages": service.get("child_pages", []),
            }
        )

    _write_json(
        output_dir / "service_topic_subtopic_keyword_rollup.json",
        {
            "services": rollup_services,
            "service_count": len(rollup_services),
        },
    )

    exports_summary = {
        "framework_json": str(framework_json),
        "full_scale_dir": str(full_scale_dir),
        "output_dir": str(output_dir),
        "counts": {
            "services": len(services),
            "topics": len(topics),
            "keywords": len(keywords),
            "pages": len(pages),
            "links": len(links),
            "keyword_batches": len(batch_files),
        },
        "source_summary_counts": summary.get("counts", {}),
        "artifacts": {
            "service_page_matrix_csv": str(output_dir / "service_page_matrix.csv"),
            "topic_subtopic_map_csv": str(output_dir / "topic_subtopic_map.csv"),
            "keyword_universe_csv": str(output_dir / "keyword_universe.csv"),
            "keyword_batches_index_json": str(output_dir / "keyword_batches_index.json"),
            "page_generation_queue_jsonl": str(output_dir / "page_generation_queue.jsonl"),
            "internal_link_matrix_csv": str(output_dir / "internal_link_matrix.csv"),
            "service_rollup_json": str(output_dir / "service_topic_subtopic_keyword_rollup.json"),
        },
    }
    _write_json(output_dir / "implementation_exports_summary.json", exports_summary)
    return exports_summary


def main() -> int:
    framework_json = ROOT / "output" / "costs_contracts_framework_100k.json"
    full_scale_dir = ROOT / "output" / "full_scale"
    output_dir = full_scale_dir / "implementation_exports"
    summary = build_implementation_exports(
        framework_json=framework_json,
        full_scale_dir=full_scale_dir,
        output_dir=output_dir,
        keyword_batch_size=5000,
    )
    print(f"Wrote: {output_dir / 'implementation_exports_summary.json'}")
    print(json.dumps(summary.get("counts", {}), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
