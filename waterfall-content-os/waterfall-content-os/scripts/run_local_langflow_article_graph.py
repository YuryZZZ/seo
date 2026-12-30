#!/usr/bin/env python3
"""
Zero-dependency local PC DAG executor for the Langflow v2 Article Masterpiece Generator flow.

Loads `data/imports/enterprise_v2/langflow_v2_article_masterpiece_flow.json` directly from disk,
sorts its 6-node DAG topologically, executes every node's embedded Python component locally
(supporting `--dry-run` offline execution or `--runner-url http://127.0.0.1:8088`), prints
per-node timings and status, and writes the compiled output bundle to `--output-dir`.

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
import types
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_FLOW_PATH = (
    APP_ROOT / "data" / "imports" / "enterprise_v2" / "langflow_v2_article_masterpiece_flow.json"
)


class _LocalLangflowData:
    """Minimal Langflow Data container shim."""

    def __init__(self, data: Any = None, **kwargs: Any) -> None:
        self.data = data if data is not None else kwargs


class _LocalLangflowComponent:
    """Minimal Langflow Component base class shim."""


class _LocalLangflowIO:
    """Minimal Langflow IO descriptor shim."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


@contextmanager
def _langflow_runtime_shims() -> Iterator[None]:
    """Temporarily provide minimal langflow.* modules so flow components execute with stdlib only."""
    lf = types.ModuleType("langflow")
    lf_custom = types.ModuleType("langflow.custom")
    lf_io = types.ModuleType("langflow.io")
    lf_schema = types.ModuleType("langflow.schema")

    lf_custom.Component = _LocalLangflowComponent
    for cls_name in (
        "BoolInput",
        "DataInput",
        "DropdownInput",
        "FloatInput",
        "IntInput",
        "MultilineInput",
        "Output",
        "SecretStrInput",
        "StrInput",
    ):
        setattr(lf_io, cls_name, _LocalLangflowIO)
    lf_schema.Data = _LocalLangflowData

    lf.custom = lf_custom
    lf.io = lf_io
    lf.schema = lf_schema

    shims = {
        "langflow": lf,
        "langflow.custom": lf_custom,
        "langflow.io": lf_io,
        "langflow.schema": lf_schema,
    }
    saved = {k: sys.modules.get(k) for k in shims}
    sys.modules.update(shims)
    try:
        yield
    finally:
        for k, orig in saved.items():
            if orig is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = orig


def _decode_handle(raw_handle: Any) -> dict[str, Any]:
    if isinstance(raw_handle, dict):
        return raw_handle
    return json.loads(str(raw_handle).replace("œ", '"'))


def load_flow_json(flow_path: Path | str | None = None) -> dict[str, Any]:
    """Load and lightly validate a Langflow v2 flow JSON file from disk."""
    path = Path(flow_path) if flow_path is not None else DEFAULT_FLOW_PATH
    if not path.exists():
        raise FileNotFoundError(f"Langflow v2 flow JSON not found: {path}")
    flow = json.loads(path.read_text(encoding="utf-8"))
    data = flow.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        raise ValueError(f"Invalid Langflow v2 flow JSON structure in {path}")
    return flow


def topological_sort_flow(flow: dict[str, Any]) -> list[str]:
    """Return node IDs in deterministic topological execution order (Kahn's algorithm)."""
    nodes = flow["data"]["nodes"]
    edges = flow["data"].get("edges") or []
    node_ids = [str(n["id"]) for n in nodes]
    node_set = set(node_ids)
    order_index = {nid: idx for idx, nid in enumerate(node_ids)}

    in_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}

    for edge in edges:
        src = str(edge["source"])
        tgt = str(edge["target"])
        if src not in node_set or tgt not in node_set:
            raise ValueError(f"Edge {edge.get('id')!r} references unknown node ({src!r} -> {tgt!r})")
        adj[src].append(tgt)
        in_degree[tgt] += 1

    ready = deque(sorted([nid for nid, deg in in_degree.items() if deg == 0], key=lambda x: order_index[x]))
    ordered: list[str] = []
    while ready:
        cur = ready.popleft()
        ordered.append(cur)
        newly_ready: list[str] = []
        for nxt in adj[cur]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                newly_ready.append(nxt)
        for nxt in sorted(newly_ready, key=lambda x: order_index[x]):
            ready.append(nxt)

    if len(ordered) != len(node_ids):
        raise ValueError("Cycle detected in Langflow DAG; topological execution is impossible.")
    return ordered


def execute_article_graph(
    *,
    flow_path: Path | str | None = None,
    keyword: str = "enterprise content architecture guide",
    location: str = "Global",
    site_base_url: str = "",
    overall_site_description: str = "",
    content_type_profile: str = "informational_blog",
    page_topics_and_outcome: str = "",
    excel_base_brief: str = "",
    defer_media: bool = True,
    dry_run: bool = True,
    runner_url: str | None = None,
    auth_token: str | None = None,
    cms_targets: str | None = None,
    call_runner_in_dry_run: bool = False,
    include_raw_pipeline_state: bool = False,
    output_dir: Path | str | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    """Load the 6-node Langflow JSON from disk, run its DAG topologically, and optionally write bundle."""
    flow = load_flow_json(flow_path)
    topo_order = topological_sort_flow(flow)
    nodes_by_id = {str(n["id"]): n for n in flow["data"]["nodes"]}
    edges = flow["data"].get("edges") or []

    incoming_edges: dict[str, list[dict[str, Any]]] = {nid: [] for nid in topo_order}
    for edge in edges:
        incoming_edges[str(edge["target"])].append(edge)

    node_outputs: dict[str, Any] = {}
    node_timings: list[dict[str, Any]] = []
    t_total_start = time.perf_counter()

    with _langflow_runtime_shims():
        for nid in topo_order:
            node = nodes_by_id[nid]
            node_data = node["data"]
            node_type = str(node_data["type"])
            inner = node_data["node"]
            template = inner["template"]
            code = template["code"]["value"]

            ns: dict[str, Any] = {}
            exec(compile(code, f"<{nid}>", "exec"), ns)  # noqa: S102
            if node_type not in ns:
                raise RuntimeError(f"Component class {node_type!r} not found in node {nid!r}")
            inst = ns[node_type]()

            # Populate defaults from template
            for field_name, field_spec in template.items():
                if field_name == "code":
                    continue
                if isinstance(field_spec, dict) and "value" in field_spec:
                    setattr(inst, field_name, copy.deepcopy(field_spec["value"]))

            # Apply runtime overrides
            if nid == "Brief_Input":
                inst.keyword = keyword
                inst.location = location
                inst.site_base_url = site_base_url
                inst.overall_site_description = overall_site_description
                inst.content_type_profile = content_type_profile
                inst.page_topics_and_outcome = page_topics_and_outcome
                inst.excel_base_brief = excel_base_brief
                inst.defer_media = bool(defer_media)
                inst.dry_run = bool(dry_run)
            else:
                if hasattr(inst, "dry_run"):
                    inst.dry_run = bool(dry_run)
                if hasattr(inst, "defer_media"):
                    inst.defer_media = bool(defer_media)
                if runner_url is not None and hasattr(inst, "runner_url"):
                    inst.runner_url = runner_url
                if auth_token is not None and hasattr(inst, "auth_token"):
                    inst.auth_token = auth_token
                if cms_targets is not None and hasattr(inst, "cms_targets"):
                    inst.cms_targets = cms_targets
                if hasattr(inst, "call_runner_in_dry_run"):
                    inst.call_runner_in_dry_run = bool(call_runner_in_dry_run)
                if hasattr(inst, "include_raw_pipeline_state"):
                    inst.include_raw_pipeline_state = bool(include_raw_pipeline_state)

            # Wire incoming edge outputs into target HandleInput attributes
            for edge in incoming_edges[nid]:
                src_id = str(edge["source"])
                tgt_handle = _decode_handle(edge.get("data", {}).get("targetHandle") or edge["targetHandle"])
                tgt_field = str(tgt_handle["fieldName"])
                setattr(inst, tgt_field, node_outputs[src_id])

            outputs_meta = inner.get("outputs") or []
            if not outputs_meta:
                raise RuntimeError(f"Node {nid!r} declares no outputs")
            method_name = str(outputs_meta[0]["method"])
            method = getattr(inst, method_name)

            t0 = time.perf_counter()
            status = "OK"
            error_msg = ""
            try:
                out_obj = method()
                node_outputs[nid] = out_obj
            except Exception as exc:
                status = "ERROR"
                error_msg = f"{type(exc).__name__}: {exc}"
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                node_timings.append(
                    {
                        "node_id": nid,
                        "node_type": node_type,
                        "display_name": inner.get("display_name", nid),
                        "method": method_name,
                        "status": status,
                        "elapsed_ms": elapsed_ms,
                        "error": error_msg,
                    }
                )
                if verbose:
                    print(f"[{status}] {nid} ({method_name}) - {elapsed_ms:.2f} ms - {error_msg}")
                raise

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            out_data = out_obj.data if hasattr(out_obj, "data") and isinstance(out_obj.data, dict) else {}
            exec_mode = str(out_data.get("execution_mode") or ("deterministic_dry_run" if dry_run else "live_runner"))
            rec = {
                "node_id": nid,
                "node_type": node_type,
                "display_name": inner.get("display_name", nid),
                "method": method_name,
                "status": status,
                "execution_mode": exec_mode,
                "elapsed_ms": elapsed_ms,
            }
            node_timings.append(rec)
            if verbose:
                print(f"[{status}] {nid:<32} {method_name:<26} {exec_mode:<22} {elapsed_ms:7.2f} ms")

    total_elapsed_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
    terminal_id = topo_order[-1]
    terminal_out = node_outputs[terminal_id]
    final_payload = (
        terminal_out.data
        if hasattr(terminal_out, "data") and isinstance(terminal_out.data, dict)
        else {}
    )

    report: dict[str, Any] = {
        "status": final_payload.get("status", "ok"),
        "flow_id": flow.get("id"),
        "flow_name": flow.get("name"),
        "execution_order": topo_order,
        "node_count": len(topo_order),
        "total_elapsed_ms": total_elapsed_ms,
        "dry_run": bool(dry_run),
        "runner_url": runner_url or "${WATERFALL_RUNNER_URL}",
        "node_timings": node_timings,
        "final_output": final_payload,
    }

    if output_dir is not None:
        written_files = write_output_bundle(report, Path(output_dir))
        report["output_dir"] = str(Path(output_dir).resolve())
        report["written_files"] = written_files

    return report


def write_output_bundle(report: dict[str, Any], output_dir: Path) -> list[str]:
    """Write compiled article deliverables and DAG execution telemetry to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    final_out = report.get("final_output") if isinstance(report.get("final_output"), dict) else {}
    deliverables = final_out.get("deliverables") if isinstance(final_out.get("deliverables"), dict) else {}

    markdown_text = str(
        deliverables.get("masterpiece_article_markdown")
        or deliverables.get("masterpiece_page_markdown")
        or ""
    )
    html_text = str(deliverables.get("masterpiece_page_ssr_html") or "")
    json_ld = deliverables.get("entity_schema_json_ld") or deliverables.get("json_ld_graph") or {}

    files: dict[str, str] = {
        "article.md": markdown_text + ("\n" if markdown_text and not markdown_text.endswith("\n") else ""),
        "article.html": html_text + ("\n" if html_text and not html_text.endswith("\n") else ""),
        "schema_graph.json": json.dumps(json_ld, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        "cms_import_pack.json": json.dumps(final_out.get("cms_import_pack") or {}, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        "pre_publish_gate.json": json.dumps(final_out.get("pre_publish_gate") or {}, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        "final_article_bundle.json": json.dumps(final_out, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        "execution_report.json": json.dumps(
            {k: v for k, v in report.items() if k != "final_output"},
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
    }
    written: list[str] = []
    for fname, content in files.items():
        fpath = output_dir / fname
        fpath.write_text(content, encoding="utf-8")
        written.append(str(fpath))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Execute the 6-node Langflow v2 Article Masterpiece DAG locally on PC."
    )
    parser.add_argument(
        "--flow-path",
        type=Path,
        default=DEFAULT_FLOW_PATH,
        help="Path to langflow_v2_article_masterpiece_flow.json.",
    )
    parser.add_argument(
        "--keyword",
        default="enterprise content architecture guide",
        help="Primary keyword or article subject.",
    )
    parser.add_argument("--location", default="Global", help="Target geography/market.")
    parser.add_argument("--site-base-url", default="", help="Canonical site origin URL.")
    parser.add_argument(
        "--site-description",
        "--overall-site-description",
        dest="overall_site_description",
        default="",
        help="Overall site description and editorial voice.",
    )
    parser.add_argument(
        "--content-type",
        "--content-type-profile",
        dest="content_type_profile",
        default="informational_blog",
        choices=[
            "informational_blog",
            "landing_page_sales",
            "main_service_page",
            "technical_deep_dive",
        ],
        help="Content type archetype profile.",
    )
    parser.add_argument(
        "--topics",
        "--page-topics-and-outcome",
        dest="page_topics_and_outcome",
        default="",
        help="Optional subtopics and desired reader outcome.",
    )
    parser.add_argument("--excel-base-brief", default="", help="Optional single-cell base brief.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run deterministically offline without live LLM calls (default when --runner-url is omitted).",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Execute live against --runner-url (or default local runner on port 8088).",
    )
    parser.add_argument(
        "--runner-url",
        default=None,
        help="Waterfall v2 runner base URL (e.g. http://127.0.0.1:8088).",
    )
    parser.add_argument("--auth-token", default=None, help="Optional Bearer/OIDC auth token.")
    parser.add_argument("--cms-targets", default=None, help="Comma-separated CMS targets.")
    parser.add_argument(
        "--include-media",
        action="store_true",
        help="Include L5 media stage instead of deferring media (default defers media).",
    )
    parser.add_argument(
        "--include-raw-state",
        action="store_true",
        help="Include raw L1-L7 pipeline_result state in final output.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory to write compiled article deliverables and execution_report.json.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="emit_json",
        help="Print compact JSON execution summary to stdout.",
    )
    args = parser.parse_args(argv)

    if args.dry_run:
        effective_dry_run = True
        call_runner_in_dry_run = bool(args.runner_url)
    elif args.live or args.runner_url:
        effective_dry_run = False
        call_runner_in_dry_run = False
    else:
        effective_dry_run = True
        call_runner_in_dry_run = False

    report = execute_article_graph(
        flow_path=args.flow_path,
        keyword=args.keyword,
        location=args.location,
        site_base_url=args.site_base_url,
        overall_site_description=args.overall_site_description,
        content_type_profile=args.content_type_profile,
        page_topics_and_outcome=args.page_topics_and_outcome,
        excel_base_brief=args.excel_base_brief,
        defer_media=not args.include_media,
        dry_run=effective_dry_run,
        runner_url=args.runner_url,
        auth_token=args.auth_token,
        cms_targets=args.cms_targets,
        call_runner_in_dry_run=call_runner_in_dry_run,
        include_raw_pipeline_state=args.include_raw_state,
        output_dir=args.output_dir,
        verbose=not args.emit_json,
    )

    if args.emit_json:
        summary_out = {
            "status": report["status"],
            "flow_id": report["flow_id"],
            "execution_order": report["execution_order"],
            "total_elapsed_ms": report["total_elapsed_ms"],
            "node_timings": report["node_timings"],
            "summary": (report.get("final_output") or {}).get("summary"),
            "output_dir": report.get("output_dir"),
            "written_files": report.get("written_files", []),
        }
        print(json.dumps(summary_out, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        summary = (report.get("final_output") or {}).get("summary") or {}
        print(
            f"\nCompleted {report['node_count']} nodes in {report['total_elapsed_ms']:.2f} ms "
            f"| audit_passed={summary.get('audit_passed')} "
            f"| words={summary.get('word_count')} "
            f"| publish_status={summary.get('publish_status')}"
        )
        if report.get("output_dir"):
            print(f"Bundle written to: {report['output_dir']} ({len(report.get('written_files', []))} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
