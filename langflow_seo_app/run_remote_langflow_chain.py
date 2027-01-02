#!/usr/bin/env python3
"""Sequential 10-flow remote chain runner against live langflow-v2 Cloud Run (/api/v1/run/{flow_id})."""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
from collections import deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.deploy_to_langflow_v2 import DEFAULT_LANGFLOW_URL, _headers, _req
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER, FLOW_SPECS

FLOWS_DIR = Path(__file__).resolve().parent / "flows"
DEFAULT_OUT_PATH = Path(__file__).resolve().parent / "output" / "remote_langflow_10flow_chain.json"

DEFAULT_BRIEF_TWEAKS: dict[str, Any] = {
    "webpage_kind": "Main Service & Pricing Page",
    "keyword": "UK construction adjudication and contract advisory",
    "location": "United Kingdom",
    "site_base_url": "https://costsandcontracts.co.uk",
    "brand_name": "Costs & Contracts",
    "site_description": "Specialist UK construction adjudication and JCT 2016/2024 contract advisory.",
    "topic": "adjudication support, JCT 2016/2024 contract audits, payment notice packs",
    "desired_outcome": "Request a free confidential initial enquiry and written fee proposal",
    "source_text": "JCT 2016/2024 and HGCRA 1996 advisory only (no NEC). Quote-driven fixed-scope tiers.",
    "engagement_flow_rule": "Initial confidential enquiry and written fee proposal are provided free of charge before any paid Tier 1 work begins.",
    "analysis_date": "2027-01-01",
    "include_faq_schema": True,
}


def _topo_order(flow: dict[str, Any]) -> list[dict[str, Any]]:
    """Return nodes of a Langflow JSON flow in topological order."""
    nodes = {n["id"]: n for n in flow["data"]["nodes"]}
    indeg = {nid: 0 for nid in nodes}
    adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    for edge in flow["data"].get("edges") or []:
        adj[edge["source"]].append(edge["target"])
        indeg[edge["target"]] += 1
    q = deque(nid for nid, deg in indeg.items() if deg == 0)
    ordered: list[dict[str, Any]] = []
    while q:
        cur = q.popleft()
        ordered.append(nodes[cur])
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    if len(ordered) != len(nodes):
        raise ValueError("Cycle detected in Langflow flow DAG.")
    return ordered


def resolve_flow_endpoints(flow_key: str, flows_dir: Path = FLOWS_DIR) -> dict[str, str]:
    """Read flows/<flow_key>.json and resolve title, entry node, and terminal output_component."""
    flow_path = flows_dir / f"{flow_key}.json"
    flow_obj = json.loads(flow_path.read_text(encoding="utf-8"))
    ordered = _topo_order(flow_obj)
    if not ordered:
        raise ValueError(f"Empty node list in {flow_path}")
    return {
        "flow_key": flow_key,
        "flow_title": str(flow_obj.get("name") or ""),
        "entry_node": str(ordered[0]["id"]),
        "output_component": str(ordered[-1]["id"]),
    }


def _extract_state(obj: Any) -> dict[str, Any]:
    """Recursively locate the most complete flow state dict from a Langflow /api/v1/run response."""
    best: dict[str, Any] = {}
    best_rank: tuple[int, int, int] = (-1, -1, -1)

    def _walk(x: Any) -> None:
        nonlocal best, best_rank
        if isinstance(x, dict):
            if ("fields" in x and isinstance(x["fields"], dict)) or ("brief" in x and isinstance(x["brief"], dict)):
                f_len = len(x.get("fields") or {})
                has_rendered = 1 if isinstance(x.get("rendered"), dict) else 0
                has_export = 1 if isinstance(x.get("export_summary"), dict) else 0
                rank = (f_len, has_rendered, has_export)
                if rank >= best_rank:
                    best = x
                    best_rank = rank
            for v in x.values():
                _walk(v)
        elif isinstance(x, list):
            for it in x:
                _walk(it)
        elif isinstance(x, str) and x.startswith("{") and ('"fields"' in x or '"brief"' in x):
            try:
                _walk(json.loads(x))
            except Exception:
                pass

    _walk(obj)
    return best


def _create_ephemeral_api_key(target: str, hdrs: dict[str, str]) -> tuple[str, str]:
    resp = _req(f"{target}/api/v1/api_key/", "POST", hdrs, {"name": f"chain-{int(time.time())}"}, timeout_s=60)
    return str(resp.get("id") or ""), str(resp.get("api_key") or "")


def _delete_ephemeral_api_key(target: str, hdrs: dict[str, str], key_id: str) -> None:
    if not key_id:
        return
    try:
        _req(f"{target}/api/v1/api_key/{key_id}", "DELETE", hdrs, None, timeout_s=30)
    except Exception:
        pass


def _build_remote_flow_index(target: str, hdrs: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    raw = _req(f"{target}/api/v1/flows/?limit=200", "GET", hdrs, timeout_s=180)
    flows = raw if isinstance(raw, list) else raw.get("flows", [])
    by_name: dict[str, str] = {}
    by_prefix: dict[str, str] = {}
    for f in flows:
        if not isinstance(f, dict) or not f.get("id"):
            continue
        name = str(f.get("name") or "")
        fid = str(f["id"])
        if name:
            by_name[name] = fid
            by_prefix[name[:2]] = fid
    return by_name, by_prefix


def run_remote_chain(
    *,
    base_url: str | None = None,
    live: bool = False,
    brief_overrides: dict[str, Any] | None = None,
    output_path: Path = DEFAULT_OUT_PATH,
    timeout_s: int = 360,
) -> dict[str, Any]:
    """Execute Flows 01..10 sequentially against live langflow-v2 and write a JSON report."""
    target = (base_url or os.getenv("LANGFLOW_V2_URL") or DEFAULT_LANGFLOW_URL).strip().rstrip("/")
    hdrs = _headers(target)
    key_id, api_key = "", ""
    run_hdrs = dict(hdrs)
    if "x-api-key" not in {k.lower() for k in run_hdrs}:
        key_id, api_key = _create_ephemeral_api_key(target, hdrs)
        if api_key:
            run_hdrs["x-api-key"] = api_key

    brief_cfg = dict(DEFAULT_BRIEF_TWEAKS)
    if brief_overrides:
        brief_cfg.update(brief_overrides)
    if isinstance(brief_cfg.get("asset_manifest"), dict) and "asset_manifest_json" not in brief_cfg:
        brief_cfg["asset_manifest_json"] = json.dumps(brief_cfg.pop("asset_manifest"), ensure_ascii=False)
    brief_cfg["dry_run"] = not live

    report: dict[str, Any] = {
        "target": target,
        "mode": "live" if live else "dry_run",
        "flows": [],
        "all_passed": False,
    }
    t_total = time.perf_counter()
    state: dict[str, Any] = {}

    try:
        by_name, by_prefix = _build_remote_flow_index(target, hdrs)
        for sp in FLOW_SPECS:
            flow_key = str(sp["flow_id"])
            ep = resolve_flow_endpoints(flow_key)
            remote_id = by_name.get(ep["flow_title"]) or by_prefix.get(flow_key[:2])
            if not remote_id:
                raise RuntimeError(f"Flow {flow_key!r} ({ep['flow_title']!r}) not found on {target}")

            entry_node = ep["entry_node"]
            out_comp = ep["output_component"]
            if flow_key == "01_preparation_intake_and_dna":
                tweaks: dict[str, Any] = {entry_node: brief_cfg}
            else:
                # Base64-encode state so Langflow 1.14.1 MultilineInput tweak unescaping never corrupts \n or quotes.
                state_b64 = "b64:" + base64.b64encode(json.dumps(state, ensure_ascii=False).encode("utf-8")).decode("ascii")
                node_tweak: dict[str, Any] = {"upstream_state_json": state_b64}
                if flow_key == "06_schema_and_commerce":
                    node_tweak["include_faq_schema"] = bool((state.get("brief") or {}).get("include_faq_schema", True))
                tweaks = {entry_node: node_tweak}

            payload = {
                "input_value": f"remote-chain-{flow_key}",
                "output_type": "any",
                "input_type": "any",
                "output_component": out_comp,
                "tweaks": tweaks,
            }
            t_flow = time.perf_counter()
            resp = _req(f"{target}/api/v1/run/{remote_id}?stream=false", "POST", run_hdrs, payload, timeout_s=timeout_s)
            next_state = _extract_state(resp)
            fields = next_state.get("fields") if isinstance(next_state.get("fields"), dict) else {}
            expected_cols = [fid for fid in sp["field_ids"] if fid in fields and fields.get(fid) not in (None, "", [], {})]
            passed = bool(next_state and fields and len(expected_cols) == len(sp["field_ids"]))
            report["flows"].append(
                {
                    "flow_key": flow_key,
                    "flow_id": remote_id,
                    "entry_node": entry_node,
                    "output_component": out_comp,
                    "latency_s": round(time.perf_counter() - t_flow, 2),
                    "http_ok": True,
                    "fields_count": len(fields),
                    "expected_columns_filled": f"{len(expected_cols)}/{len(sp['field_ids'])}",
                    "passed": passed,
                }
            )
            if not next_state:
                raise RuntimeError(f"Flow {flow_key} returned empty state from /api/v1/run/{remote_id}")
            state = next_state
    finally:
        _delete_ephemeral_api_key(target, hdrs, key_id)

    final_fields = state.get("fields") if isinstance(state.get("fields"), dict) else {}
    empty_cols = [fid for fid in ACTIVE_FIELD_ORDER if final_fields.get(fid) in (None, "", [], {})]
    rendered = state.get("rendered") if isinstance(state.get("rendered"), dict) else {}
    html_audit = state.get("html_audit") if isinstance(state.get("html_audit"), dict) else {}

    report["total_latency_s"] = round(time.perf_counter() - t_total, 2)
    report["columns_total"] = len(ACTIVE_FIELD_ORDER)
    report["columns_filled"] = len(ACTIVE_FIELD_ORDER) - len(empty_cols)
    report["empty_columns"] = empty_cols
    report["faq_count"] = len(rendered.get("faqs") or [])
    report["html_audit"] = html_audit
    report["l6_501"] = final_fields.get("L6-501") or {}
    report["l6_502"] = final_fields.get("L6-502") or {}
    report["export_summary"] = state.get("export_summary") or {}
    report["models_used"] = sorted(set((state.get("model_used") or {}).values()))
    report["all_passed"] = bool(
        len(report["flows"]) == len(FLOW_SPECS)
        and all(f["passed"] for f in report["flows"])
        and not empty_cols
        and html_audit.get("passed") is True
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Chain all 10 SEO Langflow flows remotely on langflow-v2.")
    mode_grp = parser.add_mutually_exclusive_group()
    mode_grp.add_argument("--dry-run", action="store_true", help="Set Brief_Intake.dry_run=True for fast 10-flow Cloud Run graph proof (default).")
    mode_grp.add_argument("--live", action="store_true", help="Run real approved LLM execution across all 10 flows inside Cloud Run.")
    parser.add_argument("--base-url", default="", help="Override langflow-v2 base URL.")
    parser.add_argument("--brief-json", default="", help="Optional JSON file with Brief_Intake overrides.")
    parser.add_argument("--output", default=str(DEFAULT_OUT_PATH), help="Output JSON report path.")
    parser.add_argument("--timeout", type=int, default=360, help="HTTP timeout per flow in seconds.")
    args = parser.parse_args()

    brief_ov = json.loads(Path(args.brief_json).read_text(encoding="utf-8")) if args.brief_json else None
    try:
        rep = run_remote_chain(
            base_url=args.base_url or None,
            live=bool(args.live),
            brief_overrides=brief_ov,
            output_path=Path(args.output),
            timeout_s=args.timeout,
        )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:800]
        print(json.dumps({"status": "error", "http_status": exc.code, "body": body}, indent=2))
        return 2
    except Exception as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, indent=2))
        return 1
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0 if rep.get("all_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
