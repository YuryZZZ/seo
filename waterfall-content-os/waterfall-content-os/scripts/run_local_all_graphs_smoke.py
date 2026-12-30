#!/usr/bin/env python3
"""
1-command local smoke runner executing BOTH local Langflow v2 graphs via
`local_graph_endpoints.dispatch_local_graph_request`:
  1. GET  /v2/local-graphs                    (inventory & readiness check)
  2. POST /v2/local-graphs/run-article        (6-node Article Masterpiece DAG, dry_run=True)
  3. POST /v2/local-graphs/run-council        (10-node 5-Model Council DAG on L1-000, dry_run=True)
  4. POST /v2/local-graphs/run-council        (10-node 5-Model Council DAG on L2-101, dry_run=True)

Verifies all node timings and contracts and writes `graphs_smoke_report.json`.
Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_REPORT_PATH = APP_ROOT / "tmp" / "local_graphs_smoke" / "graphs_smoke_report.json"


def _load_endpoints() -> Any:
    path = SCRIPT_DIR / "local_graph_endpoints.py"
    spec = importlib.util.spec_from_file_location("wf2_local_graph_endpoints_smoke", str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["wf2_local_graph_endpoints_smoke"] = mod
    spec.loader.exec_module(mod)
    return mod


def run_all_graphs_smoke(
    *,
    keyword: str = "distributed telemetry pipelines",
    location: str = "Global",
    council_field_ids: tuple[str, ...] = ("L1-000", "L2-101"),
    output_path: Path | str | None = None,
) -> dict[str, Any]:
    """Execute all local Langflow v2 graphs through dispatch_local_graph_request and verify contracts."""
    endpoints = _load_endpoints()
    dispatch = endpoints.dispatch_local_graph_request

    t_start = time.perf_counter()
    failures: list[str] = []

    # 1. Inventory check
    inv_code, inv_resp = dispatch("GET", "/v2/local-graphs")
    if inv_code != 200 or not inv_resp.get("all_ready") or inv_resp.get("graph_count") != 2:
        failures.append(f"GET /v2/local-graphs failed: status={inv_code}, resp={inv_resp}")

    # 2. Article Masterpiece 6-node DAG
    art_code, art_resp = dispatch(
        "POST",
        "/v2/local-graphs/run-article",
        {
            "keyword": keyword,
            "location": location,
            "content_type_profile": "technical_deep_dive",
            "site_base_url": "https://engineering.example.org",
            "dry_run": True,
        },
    )
    art_timings = art_resp.get("node_timings") or []
    art_final = art_resp.get("final_output") or {}
    art_summary = art_final.get("summary") or {}
    art_gate = art_final.get("pre_publish_gate") or {}
    if (
        art_code != 200
        or art_resp.get("node_count") != 6
        or len(art_timings) != 6
        or not all(t.get("status") == "OK" and float(t.get("elapsed_ms", -1)) >= 0.0 for t in art_timings)
        or not art_summary.get("audit_passed")
        or art_gate.get("publish_status") != "AWAITING_HUMAN_REVIEW"
    ):
        failures.append(f"POST /v2/local-graphs/run-article contract failed: status={art_code}")

    # 3. 5-Model Council 10-node DAG across target field IDs (L1-000, L2-101)
    council_results: dict[str, dict[str, Any]] = {}
    for fid in council_field_ids:
        c_code, c_resp = dispatch(
            "POST",
            "/v2/local-graphs/run-council",
            {"field_id": fid, "dry_run": True},
        )
        c_timings = c_resp.get("node_timings") or []
        verdict = c_resp.get("promotion_verdict") or {}
        ok = (
            c_code == 200
            and c_resp.get("node_count") == 10
            and len(c_timings) == 10
            and all(t.get("status") == "OK" and float(t.get("elapsed_ms", -1)) >= 0.0 for t in c_timings)
            and bool(verdict.get("promoted"))
            and float(verdict.get("selfcheck_score", 0.0)) >= 0.9
            and bool(verdict.get("defer_media"))
            and bool(verdict.get("text_only"))
        )
        if not ok:
            failures.append(f"POST /v2/local-graphs/run-council ({fid}) contract failed: status={c_code}")
        council_results[fid] = {
            "http_status": c_code,
            "node_count": c_resp.get("node_count"),
            "total_elapsed_ms": c_resp.get("total_elapsed_ms"),
            "node_timings": c_timings,
            "promotion_verdict": verdict,
            "passed": ok,
        }

    total_elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    report: dict[str, Any] = {
        "status": "PASS" if not failures else "FAIL",
        "all_passed": len(failures) == 0,
        "total_elapsed_ms": total_elapsed_ms,
        "failures": failures,
        "inventory": {
            "http_status": inv_code,
            "graph_count": inv_resp.get("graph_count"),
            "all_ready": inv_resp.get("all_ready"),
            "graphs": inv_resp.get("graphs"),
        },
        "article_masterpiece": {
            "http_status": art_code,
            "keyword": keyword,
            "node_count": art_resp.get("node_count"),
            "total_elapsed_ms": art_resp.get("total_elapsed_ms"),
            "node_timings": art_timings,
            "summary": art_summary,
            "publish_status": art_gate.get("publish_status"),
        },
        "five_model_council": council_results,
    }

    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        report["report_path"] = str(target.resolve())

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="1-command local smoke runner for all Langflow v2 graphs (Article + 5-Model Council)."
    )
    parser.add_argument(
        "--keyword",
        default="distributed telemetry pipelines",
        help="Primary keyword for the Article Masterpiece smoke run.",
    )
    parser.add_argument("--location", default="Global", help="Target location.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory where graphs_smoke_report.json will be written.",
    )
    parser.add_argument(
        "--output-file",
        type=Path,
        default=None,
        help="Exact file path for graphs_smoke_report.json.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="emit_json",
        help="Print full JSON smoke report to stdout.",
    )
    args = parser.parse_args(argv)

    if args.output_file is not None:
        out_path = args.output_file
    elif args.output_dir is not None:
        out_path = args.output_dir / "graphs_smoke_report.json"
    else:
        out_path = DEFAULT_REPORT_PATH

    report = run_all_graphs_smoke(
        keyword=args.keyword,
        location=args.location,
        output_path=out_path,
    )
    if args.emit_json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(
            f"[{report['status']}] Local All-Graphs Smoke ({report['total_elapsed_ms']:.2f} ms) | "
            f"article_nodes={report['article_masterpiece']['node_count']} | "
            f"council_fields={list(report['five_model_council'].keys())} | "
            f"report={report.get('report_path')}"
        )
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
