#!/usr/bin/env python3
"""
Zero-dependency local PC DAG executor for the Langflow v2 5-Model Self-Improving Council flow.

Loads `data/imports/enterprise_v2/langflow_v2_5model_council_flow.json` directly from disk,
sorts its DAG topologically (supporting both the 10-node `C0 -> C1..C5 -> C6 -> C7 -> C8 -> C9`
export and 12-node `ChatInput -> C0 -> C1..C5 -> C6 -> C7 -> C8 -> C9 -> ChatOutput` wrappers),
executes every node locally on this PC (`--field-id L2-101`, `--dry-run`, `--output-dir`),
prints per-node timings and promotion verdict, and writes the council bundle to `--output-dir`.

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
import types
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_DATA_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"
DEFAULT_FLOW_PATH = DEFAULT_DATA_DIR / "langflow_v2_5model_council_flow.json"
DEFAULT_FIELD_LIBRARY_PATH = DEFAULT_DATA_DIR / "field_library_v2.json"


class _LocalLangflowData:
    """Minimal Langflow Data container shim."""

    def __init__(self, data: Any = None, **kwargs: Any) -> None:
        self.data = data if data is not None else kwargs


class _LocalLangflowMessage:
    """Minimal Langflow Message container shim for ChatInput/ChatOutput nodes."""

    def __init__(self, text: Any = "", data: Any = None, **kwargs: Any) -> None:
        self.text = str(text) if text is not None else ""
        self.data = data if data is not None else {"text": self.text, **kwargs}


class _LocalLangflowComponent:
    """Minimal Langflow Component base class shim."""


class _LocalLangflowIO:
    """Minimal Langflow IO descriptor shim."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


@contextmanager
def _langflow_runtime_shims() -> Iterator[None]:
    """Temporarily inject stdlib-only langflow.* shims and restore sys.modules on exit."""
    lf = types.ModuleType("langflow")
    lf_custom = types.ModuleType("langflow.custom")
    lf_io = types.ModuleType("langflow.io")
    lf_schema = types.ModuleType("langflow.schema")
    lf_schema_msg = types.ModuleType("langflow.schema.message")

    lf_custom.Component = _LocalLangflowComponent
    for cls_name in (
        "BoolInput",
        "DataInput",
        "DropdownInput",
        "FloatInput",
        "HandleInput",
        "IntInput",
        "MessageTextInput",
        "MultilineInput",
        "Output",
        "SecretStrInput",
        "StrInput",
    ):
        setattr(lf_io, cls_name, _LocalLangflowIO)
    lf_schema.Data = _LocalLangflowData
    lf_schema.Message = _LocalLangflowMessage
    lf_schema_msg.Message = _LocalLangflowMessage

    lf.custom = lf_custom
    lf.io = lf_io
    lf.schema = lf_schema

    shims = {
        "langflow": lf,
        "langflow.custom": lf_custom,
        "langflow.io": lf_io,
        "langflow.schema": lf_schema,
        "langflow.schema.message": lf_schema_msg,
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


def load_council_flow_json(flow_path: Path | str | None = None) -> dict[str, Any]:
    """Load a Langflow v2 5-model council flow JSON from disk."""
    path = Path(flow_path) if flow_path is not None else DEFAULT_FLOW_PATH
    if not path.exists():
        raise FileNotFoundError(f"Council flow JSON not found: {path}")
    flow = json.loads(path.read_text(encoding="utf-8"))
    data = flow.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        raise ValueError(f"Invalid Langflow v2 flow JSON structure in {path}")
    return flow


def topological_sort_council_flow(flow: dict[str, Any]) -> list[str]:
    """Return node IDs in deterministic topological order (Kahn's algorithm)."""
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
        raise ValueError("Cycle detected in Council Langflow DAG; topological execution is impossible.")
    return ordered


def _unwrap_data(obj: Any) -> Any:
    if hasattr(obj, "data"):
        return obj.data
    if hasattr(obj, "text"):
        return obj.text
    return obj


def execute_council_graph(
    *,
    flow_path: Path | str | None = None,
    field_id: str = "L2-101",
    field_library_path: Path | str | None = None,
    dry_run: bool = True,
    proxy_url: str | None = None,
    proxy_api_key: str | None = None,
    output_dir: Path | str | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    """Load the 5-model council Langflow JSON from disk and execute its DAG topologically."""
    flow = load_council_flow_json(flow_path)
    topo_order = topological_sort_council_flow(flow)
    nodes_by_id = {str(n["id"]): n for n in flow["data"]["nodes"]}
    edges = flow["data"].get("edges") or []

    incoming_edges: dict[str, list[dict[str, Any]]] = {nid: [] for nid in topo_order}
    for edge in edges:
        incoming_edges[str(edge["target"])].append(edge)

    resolved_lib = Path(field_library_path) if field_library_path is not None else DEFAULT_FIELD_LIBRARY_PATH
    saved_lib_env = os.environ.get("FIELD_LIBRARY_PATH")
    node_outputs: dict[str, Any] = {}
    node_timings: list[dict[str, Any]] = []
    t_total_start = time.perf_counter()

    try:
        if resolved_lib.exists():
            os.environ["FIELD_LIBRARY_PATH"] = str(resolved_lib)

        with _langflow_runtime_shims():
            for nid in topo_order:
                node = nodes_by_id[nid]
                node_data = node["data"]
                node_type = str(node_data["type"])
                inner = node_data["node"]
                template = inner.get("template") or {}
                code_spec = template.get("code")
                code = code_spec.get("value") if isinstance(code_spec, dict) else None

                t0 = time.perf_counter()

                # Native lightweight handling for built-in ChatInput / ChatOutput wrapper nodes
                if node_type == "ChatInput" and not code:
                    out_obj: Any = _LocalLangflowMessage(text=field_id, data={"field_id": field_id})
                    method_name = "message_response"
                elif node_type == "ChatOutput" and not code:
                    upstream_vals = [node_outputs[str(e["source"])] for e in incoming_edges[nid]]
                    payload = _unwrap_data(upstream_vals[-1]) if upstream_vals else {}
                    out_obj = _LocalLangflowMessage(
                        text=json.dumps(payload, ensure_ascii=False, allow_nan=False) if isinstance(payload, dict) else str(payload),
                        data=payload if isinstance(payload, dict) else {"value": payload},
                    )
                    method_name = "message_response"
                else:
                    if not code:
                        raise RuntimeError(f"Node {nid!r} ({node_type}) has no embedded component code.")
                    ns: dict[str, Any] = {}
                    exec(compile(code, f"<{nid}>", "exec"), ns)  # noqa: S102
                    if node_type not in ns:
                        raise RuntimeError(f"Component class {node_type!r} not found in node {nid!r}")
                    inst = ns[node_type]()

                    for field_name, field_spec in template.items():
                        if field_name == "code":
                            continue
                        if isinstance(field_spec, dict) and "value" in field_spec:
                            setattr(inst, field_name, copy.deepcopy(field_spec["value"]))

                    # Wire incoming edges into target HandleInput / StrInput fields
                    for edge in incoming_edges[nid]:
                        src_id = str(edge["source"])
                        tgt_handle = _decode_handle(edge.get("data", {}).get("targetHandle") or edge["targetHandle"])
                        tgt_field = str(tgt_handle["fieldName"])
                        src_val = node_outputs[src_id]
                        if tgt_field == "input_value" and hasattr(src_val, "text"):
                            setattr(inst, tgt_field, src_val.text)
                        else:
                            setattr(inst, tgt_field, src_val)

                    # Apply CLI runtime overrides
                    if nid == "C0_Field_Spec_Schema_Sampler" or node_type == "WaterfallV2CouncilFieldSpecNode":
                        inst.field_id = field_id
                        if hasattr(inst, "field_library_path") and resolved_lib.exists():
                            inst.field_library_path = str(resolved_lib)
                    if hasattr(inst, "dry_run"):
                        inst.dry_run = bool(dry_run)
                    if proxy_url is not None and hasattr(inst, "proxy_url"):
                        inst.proxy_url = proxy_url
                    if proxy_api_key is not None and hasattr(inst, "proxy_api_key"):
                        inst.proxy_api_key = proxy_api_key

                    outputs_meta = inner.get("outputs") or []
                    if not outputs_meta:
                        raise RuntimeError(f"Node {nid!r} declares no outputs")
                    method_name = str(outputs_meta[0]["method"])
                    method = getattr(inst, method_name)
                    out_obj = method()

                node_outputs[nid] = out_obj
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                rec = {
                    "node_id": nid,
                    "node_type": node_type,
                    "display_name": inner.get("display_name", nid),
                    "method": method_name,
                    "status": "OK",
                    "elapsed_ms": elapsed_ms,
                }
                node_timings.append(rec)
                if verbose:
                    print(f"[OK] {nid:<32} {method_name:<26} {elapsed_ms:7.2f} ms")
    finally:
        if saved_lib_env is None:
            os.environ.pop("FIELD_LIBRARY_PATH", None)
        else:
            os.environ["FIELD_LIBRARY_PATH"] = saved_lib_env

    total_elapsed_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)

    # Extract key stage records (works for both 10-node and 12-node flows)
    c9_raw = _unwrap_data(node_outputs.get("C9_Langfuse_SelfCheck_Promote")) or _unwrap_data(node_outputs[topo_order[-1]])
    c8_raw = _unwrap_data(node_outputs.get("C8_Self_Healing_Repair")) or {}
    c7_raw = _unwrap_data(node_outputs.get("C7_Schema_Dag_Audit")) or {}
    c6_raw = _unwrap_data(node_outputs.get("C6_Consensus_Merge")) or {}

    promotion_record = c9_raw if isinstance(c9_raw, dict) else {"value": c9_raw}
    promotion_verdict = {
        "field_id": promotion_record.get("field_id", field_id),
        "promoted": bool(promotion_record.get("promoted", False)),
        "promotion_label": str(promotion_record.get("promotion_label", "unknown")),
        "selfcheck_score": float(promotion_record.get("selfcheck_score", 0.0) or 0.0),
        "defer_media": bool(promotion_record.get("defer_media", True)),
        "text_only": bool(promotion_record.get("text_only", True)),
    }

    report: dict[str, Any] = {
        "status": "ok",
        "flow_id": flow.get("id"),
        "flow_name": flow.get("name"),
        "field_id": field_id,
        "dry_run": bool(dry_run),
        "execution_order": topo_order,
        "node_count": len(topo_order),
        "total_elapsed_ms": total_elapsed_ms,
        "node_timings": node_timings,
        "promotion_verdict": promotion_verdict,
        "stage_outputs": {
            "merged_proposal": c6_raw if isinstance(c6_raw, dict) else {},
            "audit_report": c7_raw if isinstance(c7_raw, dict) else {},
            "repaired_package": c8_raw if isinstance(c8_raw, dict) else {},
            "promotion_record": promotion_record,
        },
    }

    if output_dir is not None:
        written = write_council_bundle(report, Path(output_dir))
        report["output_dir"] = str(Path(output_dir).resolve())
        report["written_files"] = written

    return report


def write_council_bundle(report: dict[str, Any], output_dir: Path) -> list[str]:
    """Write council promotion verdict, stage packages, and execution timings to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stages = report.get("stage_outputs") or {}
    files: dict[str, Any] = {
        "promotion_verdict.json": stages.get("promotion_record") or report.get("promotion_verdict") or {},
        "repaired_package.json": stages.get("repaired_package") or {},
        "audit_report.json": stages.get("audit_report") or {},
        "merged_proposal.json": stages.get("merged_proposal") or {},
        "council_execution_report.json": {
            k: v for k, v in report.items() if k != "stage_outputs"
        },
    }
    written: list[str] = []
    for fname, payload in files.items():
        fpath = output_dir / fname
        fpath.write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        written.append(str(fpath))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Execute the Langflow v2 5-Model Self-Improving Council DAG locally on PC."
    )
    parser.add_argument(
        "--flow-path",
        type=Path,
        default=DEFAULT_FLOW_PATH,
        help="Path to langflow_v2_5model_council_flow.json.",
    )
    parser.add_argument(
        "--field-id",
        default="L2-101",
        help="Target active field ID from field_library_v2.json (default: L2-101).",
    )
    parser.add_argument(
        "--field-library-path",
        type=Path,
        default=DEFAULT_FIELD_LIBRARY_PATH,
        help="Path to authoritative field_library_v2.json.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run deterministically offline without live LLM calls (default unless --live is passed).",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Execute live council vendor slots using configured env/proxy.",
    )
    parser.add_argument("--proxy-url", default=None, help="Optional LLM proxy base URL override.")
    parser.add_argument("--proxy-api-key", default=None, help="Optional LLM proxy API key override.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory to write promotion_verdict.json and council_execution_report.json.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="emit_json",
        help="Print compact JSON summary to stdout.",
    )
    args = parser.parse_args(argv)

    effective_dry_run = True if args.dry_run or not args.live else False
    report = execute_council_graph(
        flow_path=args.flow_path,
        field_id=args.field_id,
        field_library_path=args.field_library_path,
        dry_run=effective_dry_run,
        proxy_url=args.proxy_url,
        proxy_api_key=args.proxy_api_key,
        output_dir=args.output_dir,
        verbose=not args.emit_json,
    )

    if args.emit_json:
        summary_out = {
            "status": report["status"],
            "flow_id": report["flow_id"],
            "field_id": report["field_id"],
            "node_count": report["node_count"],
            "execution_order": report["execution_order"],
            "total_elapsed_ms": report["total_elapsed_ms"],
            "node_timings": report["node_timings"],
            "promotion_verdict": report["promotion_verdict"],
            "output_dir": report.get("output_dir"),
            "written_files": report.get("written_files", []),
        }
        print(json.dumps(summary_out, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        v = report["promotion_verdict"]
        print(
            f"\nCompleted {report['node_count']} council nodes for {v['field_id']} "
            f"in {report['total_elapsed_ms']:.2f} ms | promoted={v['promoted']} "
            f"| score={v['selfcheck_score']} | label={v['promotion_label']}"
        )
        if report.get("output_dir"):
            print(f"Council bundle written to: {report['output_dir']} ({len(report.get('written_files', []))} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
