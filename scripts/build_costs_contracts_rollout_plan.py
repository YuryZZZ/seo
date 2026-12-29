"""Build rollout and sprint planning artifacts from implementation exports."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
from typing import Any, Dict, List


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class ArtifactValidationError(ValueError):
    """Raised when rollout inputs are missing or malformed."""


def _require_file(path: Path, label: str) -> Path:
    if not path.exists():
        raise ArtifactValidationError(f"Missing required {label}: {path}")
    if not path.is_file():
        raise ArtifactValidationError(f"Expected {label} to be a file: {path}")
    return path


def _read_json(path: Path) -> Dict[str, Any]:
    _require_file(path, "JSON artifact")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ArtifactValidationError(f"Invalid JSON in {path}: {exc.msg} (line {exc.lineno}, column {exc.colno})") from exc
    if not isinstance(payload, dict):
        raise ArtifactValidationError(f"Expected JSON object in {path}, found {type(payload).__name__}")
    return payload


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    _require_file(path, "JSONL artifact")
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            line = line.strip()
            if line:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ArtifactValidationError(
                        f"Invalid JSONL in {path} at line {line_number}: {exc.msg} "
                        f"(line {exc.lineno}, column {exc.colno})"
                    ) from exc
                if not isinstance(payload, dict):
                    raise ArtifactValidationError(
                        f"Expected JSON object in {path} at line {line_number}, found {type(payload).__name__}"
                    )
                rows.append(payload)
    return rows


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _build_weekly_batches(scored: List[Dict[str, Any]], weeks: int) -> List[List[Dict[str, Any]]]:
    if weeks <= 0:
        return []
    if not scored:
        return [[] for _ in range(weeks)]

    base_size, remainder = divmod(len(scored), weeks)
    batches: List[List[Dict[str, Any]]] = []
    start = 0
    for week in range(weeks):
        batch_size = base_size + (1 if week < remainder else 0)
        end = start + batch_size
        batches.append(scored[start:end])
        start = end
    return batches


def _score_page(record: Dict[str, Any], keyword_map: Dict[str, Dict[str, Any]]) -> float:
    slug = record.get("slug", "")
    page_type = record.get("type", "")
    primary_kw = record.get("primary_keyword", "")
    kw = keyword_map.get(primary_kw, {})
    opportunity = float(kw.get("opportunity_score", 0.0))
    search_volume = float(kw.get("search_volume", 0.0))

    score = opportunity + (search_volume / 1000.0)
    score += len(record.get("assigned_services", [])) * 2.5
    score += len(record.get("assigned_topics", [])) * 1.3
    score += len(record.get("required_sections", [])) * 0.4

    if slug == "/resources/costs-contracts/":
        score += 40
    if "/services/" in slug:
        score += 20
    if "/topics/" in slug:
        score += 8
    if page_type == "pillar":
        score += 15
    return round(score, 2)


def build_rollout_plan(
    framework_json: Path,
    full_scale_dir: Path,
    implementation_exports_dir: Path | None = None,
    sprint_size: int = 80,
) -> Dict[str, Any]:
    framework = _read_json(framework_json)
    summary = _read_json(full_scale_dir / "summary.json")
    service_map = _read_json(full_scale_dir / "service_structure_map.json")

    implementation_exports_dir = implementation_exports_dir or (full_scale_dir / "implementation_exports")
    queue_path = implementation_exports_dir / "page_generation_queue.jsonl"
    queue = _read_jsonl(queue_path)

    keyword_rows = framework.get("keyword_universe", [])
    keyword_map = {row.get("keyword"): row for row in keyword_rows}

    scored = []
    for record in queue:
        scored.append(
            {
                **record,
                "priority_score": _score_page(record, keyword_map),
            }
        )
    scored.sort(key=lambda row: row["priority_score"], reverse=True)

    # Wave model
    wave_1 = [row for row in scored if row.get("slug") == "/resources/costs-contracts/" or "/services/" in row.get("slug", "")]
    wave_2 = [row for row in scored if row not in wave_1 and "/topics/" in row.get("slug", "")]
    wave_3 = [row for row in scored if row not in wave_1 and row not in wave_2]

    waves = [
        {"wave": 1, "name": "Core Authority", "pages": len(wave_1), "goal": "Publish pillar + service coverage pages first."},
        {"wave": 2, "name": "Topic Expansion", "pages": len(wave_2), "goal": "Publish topic hubs and connected subtopic pages."},
        {"wave": 3, "name": "Long-Tail Scale", "pages": len(wave_3), "goal": "Scale remaining keyword-target pages."},
    ]

    # Sprint backlog
    if sprint_size <= 0:
        sprint_size = 80
    sprint_rows = []
    for idx, row in enumerate(scored):
        sprint_id = (idx // sprint_size) + 1
        sprint_rows.append(
            {
                "sprint_id": sprint_id,
                "queue_position": idx + 1,
                "slug": row.get("slug"),
                "title": row.get("title"),
                "type": row.get("type"),
                "primary_keyword": row.get("primary_keyword"),
                "priority_score": row.get("priority_score"),
                "target_word_count": row.get("target_word_count"),
            }
        )

    # Service release waves
    service_rows = []
    for idx, service in enumerate(service_map.get("services", [])):
        service_rows.append(
            {
                "service_name": service.get("service_name"),
                "service_page_slug": service.get("service_page_slug"),
                "release_wave": 1 if idx < 3 else 2,
                "topic_route_count": len(service.get("topic_routes", [])),
                "all_topic_count": service.get("all_topic_count", 0),
                "keyword_count": len(service.get("keywords", [])),
            }
        )

    # Weekly content calendar (12 weeks projection)
    weeks = 12
    calendar_rows = []
    for week, batch in enumerate(_build_weekly_batches(scored, weeks), start=1):
        calendar_rows.append(
            {
                "week": week,
                "planned_pages": len(batch),
                "planned_words": int(sum(int(item.get("target_word_count", 0) or 0) for item in batch)),
                "first_slug": batch[0].get("slug") if batch else "",
                "last_slug": batch[-1].get("slug") if batch else "",
            }
        )

    # Write files
    _write_csv(
        implementation_exports_dir / "rollout_sprint_backlog.csv",
        ["sprint_id", "queue_position", "slug", "title", "type", "primary_keyword", "priority_score", "target_word_count"],
        sprint_rows,
    )
    _write_csv(
        implementation_exports_dir / "service_release_waves.csv",
        ["service_name", "service_page_slug", "release_wave", "topic_route_count", "all_topic_count", "keyword_count"],
        service_rows,
    )
    _write_csv(
        implementation_exports_dir / "weekly_content_calendar.csv",
        ["week", "planned_pages", "planned_words", "first_slug", "last_slug"],
        calendar_rows,
    )

    plan = {
        "counts": {
            "total_pages": len(scored),
            "wave_1_pages": len(wave_1),
            "wave_2_pages": len(wave_2),
            "wave_3_pages": len(wave_3),
            "sprint_count": sprint_rows[-1]["sprint_id"] if sprint_rows else 0,
            "services": len(service_rows),
        },
        "waves": waves,
        "top_100_queue": scored[:100],
        "source_summary_counts": summary.get("counts", {}),
        "artifacts": {
            "rollout_sprint_backlog_csv": str(implementation_exports_dir / "rollout_sprint_backlog.csv"),
            "service_release_waves_csv": str(implementation_exports_dir / "service_release_waves.csv"),
            "weekly_content_calendar_csv": str(implementation_exports_dir / "weekly_content_calendar.csv"),
        },
    }
    _write_json(implementation_exports_dir / "rollout_plan.json", plan)
    return plan


def main() -> int:
    framework_json = ROOT / "output" / "costs_contracts_framework_100k.json"
    full_scale_dir = ROOT / "output" / "full_scale"
    implementation_exports_dir = full_scale_dir / "implementation_exports"
    plan = build_rollout_plan(
        framework_json=framework_json,
        full_scale_dir=full_scale_dir,
        implementation_exports_dir=implementation_exports_dir,
        sprint_size=80,
    )
    print(f"Wrote: {implementation_exports_dir / 'rollout_plan.json'}")
    print(json.dumps(plan.get("counts", {}), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
