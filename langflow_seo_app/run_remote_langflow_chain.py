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
from collections import Counter, deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.deploy_to_langflow_v2 import DEFAULT_LANGFLOW_URL, _headers, _req
from langflow_seo_app.preflight_check import run_preflight
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER, FLOW_SPECS
from langflow_seo_app.shared.excel_exporter import build_63col_row, export_csv_bytes, export_xlsx_bytes, read_xlsx_rows
from langflow_seo_app.shared.schema_2026 import count_null_values

FLOWS_DIR = Path(__file__).resolve().parent / "flows"
DEFAULT_OUT_PATH = Path(__file__).resolve().parent / "output" / "remote_langflow_10flow_chain.json"
DEFAULT_TIMEOUT_S = 900
_TRANSIENT_HTTP_CODES = frozenset({502, 503, 504})
PACK_FILES: tuple[str, ...] = (
    "article.html",
    "article.md",
    "faq_10_deep.json",
    "schema_graph.json",
    "html_audit_report.json",
    "webpage_63col.csv",
    "webpage_63col.xlsx",
)

DEFAULT_BRIEF_TWEAKS: dict[str, Any] = {
    "webpage_kind": "Main Service & Pricing Page",
    "keyword": "UK construction adjudication and contract advisory",
    "location": "United Kingdom",
    "site_base_url": "https://costsandcontracts.co.uk",
    "brand_name": "Costs & Contracts",
    "site_description": "Specialist UK construction adjudication and JCT 2016/2024 contract advisory.",
    "topic": "adjudication support, JCT 2016/2024 contract audits, payment notice packs",
    "desired_outcome": "Request a free confidential initial enquiry and written fee proposal",
    "source_text": "JCT 2016/2024 and HGCRA 1996 advisory only. Quote-driven fixed-scope tiers.",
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


def export_remote_deliverable_pack(state: dict[str, Any], export_dir: Path) -> list[str]:
    """Write the complete deliverable pack (HTML, MD, FAQs, JSON-LD, audit, 63-col CSV & XLSX) from remote state."""
    export_dir.mkdir(parents=True, exist_ok=True)
    rendered = state.get("rendered") if isinstance(state.get("rendered"), dict) else {}
    fields = state.get("fields") if isinstance(state.get("fields"), dict) else {}
    html_audit = state.get("html_audit") if isinstance(state.get("html_audit"), dict) else {}

    faqs = rendered.get("faqs")
    if faqs is None and isinstance(fields.get("L4-907"), dict):
        faqs = fields["L4-907"].get("items") or []
    json_ld = rendered.get("json_ld")
    if json_ld is None and isinstance(fields.get("L4-910"), dict):
        json_ld = fields["L4-910"].get("json_ld") or {}

    (export_dir / "article.html").write_text(str(rendered.get("html") or ""), encoding="utf-8")
    (export_dir / "article.md").write_text(str(rendered.get("markdown") or ""), encoding="utf-8")
    (export_dir / "faq_10_deep.json").write_text(json.dumps(faqs or [], ensure_ascii=False, indent=2), encoding="utf-8")
    (export_dir / "schema_graph.json").write_text(json.dumps(json_ld or {}, ensure_ascii=False, indent=2), encoding="utf-8")
    (export_dir / "html_audit_report.json").write_text(json.dumps(html_audit, ensure_ascii=False, indent=2), encoding="utf-8")

    l6_502 = fields.get("L6-502") if isinstance(fields.get("L6-502"), dict) else {}
    headers, row = build_63col_row(
        fields,
        html_audit_score=html_audit.get("score_0_100", 0),
        publish_status=str(l6_502.get("publish_status") or "UNKNOWN"),
        pipeline_status="PASS" if html_audit.get("passed") else "REVIEW",
    )
    (export_dir / "webpage_63col.csv").write_bytes(export_csv_bytes(headers, [row]))
    (export_dir / "webpage_63col.xlsx").write_bytes(export_xlsx_bytes(headers, [row]))
    return list(PACK_FILES)


def _run_hop_with_retry(
    url: str,
    hdrs: dict[str, str],
    payload: dict[str, Any],
    *,
    timeout_s: int = DEFAULT_TIMEOUT_S,
    max_retries: int = 2,
    backoff_s: float = 1.0,
) -> tuple[Any, int]:
    """Execute one remote /api/v1/run hop with bounded retries on transient 502/503/504, URLError, or TimeoutError."""
    attempts = 0
    while True:
        attempts += 1
        try:
            return _req(url, "POST", hdrs, payload, timeout_s=timeout_s), attempts
        except urllib.error.HTTPError as exc:
            if exc.code not in _TRANSIENT_HTTP_CODES or attempts > max_retries:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempts > max_retries:
                raise
        if backoff_s > 0:
            time.sleep(backoff_s * attempts)


def validate_remote_pack(export_dir: Path | str) -> dict[str, Any]:
    """Verify the 7-file remote deliverable pack exists, is non-empty, and passes XLSX, FAQ, and JSON-LD checks."""
    pack_dir = Path(export_dir)
    missing_files: list[str] = []
    empty_files: list[str] = []
    issues: list[str] = []

    for fname in PACK_FILES:
        fpath = pack_dir / fname
        if not fpath.is_file():
            missing_files.append(fname)
            issues.append(f"Missing required pack file: {fname}")
            continue
        if fpath.stat().st_size == 0 or (
            fname != "webpage_63col.xlsx" and not fpath.read_text(encoding="utf-8", errors="replace").strip()
        ):
            empty_files.append(fname)
            issues.append(f"Empty required pack file: {fname}")

    xlsx_rows_count = 0
    xlsx_cols: list[int] = []
    xlsx_active_filled = 0
    xlsx_empty_active_columns: list[str] = []
    xlsx_path = pack_dir / "webpage_63col.xlsx"
    if xlsx_path.is_file() and xlsx_path.stat().st_size > 0:
        try:
            rows = read_xlsx_rows(xlsx_path.read_bytes())
            xlsx_rows_count = len(rows)
            xlsx_cols = [len(r) for r in rows]
            if xlsx_rows_count != 2:
                issues.append(f"webpage_63col.xlsx expected 2 rows, got {xlsx_rows_count}")
            for row_idx, r in enumerate(rows[:2], start=1):
                if len(r) != 63:
                    issues.append(f"webpage_63col.xlsx row {row_idx} expected 63 cols, got {len(r)}")
            if xlsx_rows_count >= 2:
                expected_active = len(ACTIVE_FIELD_ORDER)
                xlsx_empty_active_columns = [
                    ACTIVE_FIELD_ORDER[i]
                    for i in range(expected_active)
                    if i >= len(rows[1]) or not str(rows[1][i]).strip()
                ]
                xlsx_active_filled = expected_active - len(xlsx_empty_active_columns)
                if xlsx_active_filled != expected_active:
                    issues.append(
                        f"webpage_63col.xlsx active columns filled {xlsx_active_filled}/{expected_active}: "
                        f"{xlsx_empty_active_columns}"
                    )
        except Exception as exc:
            issues.append(f"webpage_63col.xlsx unreadable: {type(exc).__name__}: {exc}")

    faq_count = 0
    faq_path = pack_dir / "faq_10_deep.json"
    if faq_path.is_file() and faq_path.stat().st_size > 0:
        try:
            faq_obj = json.loads(faq_path.read_text(encoding="utf-8"))
            if isinstance(faq_obj, list):
                faq_count = len(faq_obj)
                if faq_count != 10:
                    issues.append(f"faq_10_deep.json expected 10 items, got {faq_count}")
            else:
                issues.append(f"faq_10_deep.json expected list, got {type(faq_obj).__name__}")
        except Exception as exc:
            issues.append(f"faq_10_deep.json invalid JSON: {type(exc).__name__}: {exc}")

    schema_null_values: int | None = None
    schema_path = pack_dir / "schema_graph.json"
    if schema_path.is_file() and schema_path.stat().st_size > 0:
        try:
            schema_obj = json.loads(schema_path.read_text(encoding="utf-8"))
            schema_null_values = count_null_values(schema_obj)
            if schema_null_values > 0:
                issues.append(f"schema_graph.json contains {schema_null_values} null value(s)")
        except Exception as exc:
            issues.append(f"schema_graph.json invalid JSON: {type(exc).__name__}: {exc}")

    return {
        "passed": len(issues) == 0,
        "export_dir": str(pack_dir),
        "expected_files": list(PACK_FILES),
        "missing_files": missing_files,
        "empty_files": empty_files,
        "xlsx_rows": xlsx_rows_count,
        "xlsx_cols": xlsx_cols,
        "xlsx_active_filled": xlsx_active_filled,
        "xlsx_active_total": len(ACTIVE_FIELD_ORDER),
        "xlsx_empty_active_columns": xlsx_empty_active_columns,
        "faq_count": faq_count,
        "schema_null_values": schema_null_values,
        "issues": issues,
    }


class PreflightError(RuntimeError):
    """Raised when preflight guard fails before remote execution."""

    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report
        msg = "; ".join(report.get("errors") or ["Preflight check failed"])
        super().__init__(msg)


def _build_brief_cfg(brief_overrides: dict[str, Any] | None, *, live: bool) -> dict[str, Any]:
    """Merge DEFAULT_BRIEF_TWEAKS with overrides and normalize asset_manifest / dry_run."""
    brief_cfg = dict(DEFAULT_BRIEF_TWEAKS)
    if brief_overrides:
        brief_cfg.update(brief_overrides)
    if isinstance(brief_cfg.get("asset_manifest"), dict) and "asset_manifest_json" not in brief_cfg:
        brief_cfg["asset_manifest_json"] = json.dumps(brief_cfg.pop("asset_manifest"), ensure_ascii=False)
    brief_cfg["dry_run"] = not live
    return brief_cfg


def run_remote_chain(
    *,
    base_url: str | None = None,
    live: bool = False,
    brief_overrides: dict[str, Any] | None = None,
    output_path: Path = DEFAULT_OUT_PATH,
    timeout_s: int = DEFAULT_TIMEOUT_S,
    export_dir: Path | None = None,
    export_pack: bool = True,
    resume_from: int = 1,
    state_in: Path | None = None,
    max_retries: int = 2,
    run_preflight_check: bool = False,
    preflight_check_providers: bool | None = None,
    allow_secret_manager: bool = True,
) -> dict[str, Any]:
    """Execute Flows 01..10 sequentially against live langflow-v2 and write report, state checkpoint, and pack."""
    if resume_from < 1 or resume_from > len(FLOW_SPECS):
        raise ValueError(f"resume_from must be between 1 and {len(FLOW_SPECS)}, got {resume_from}")

    target = (base_url or os.getenv("LANGFLOW_V2_URL") or DEFAULT_LANGFLOW_URL).strip().rstrip("/")
    brief_cfg = _build_brief_cfg(brief_overrides, live=live)

    if run_preflight_check:
        check_prov = live if preflight_check_providers is None else preflight_check_providers
        preflight_rep = run_preflight(
            brief_cfg=brief_cfg,
            check_providers=check_prov,
            allow_secret_manager=allow_secret_manager,
            base_url=target,
        )
        if not preflight_rep.get("passed"):
            raise PreflightError(preflight_rep)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    state_checkpoint_path = output_path.parent / "remote_chain_state.json"

    state: dict[str, Any] = {}
    if state_in is not None:
        loaded = json.loads(Path(state_in).read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Expected JSON object in state_in: {state_in}")
        state = loaded
    elif resume_from > 1:
        if state_checkpoint_path.is_file():
            loaded = json.loads(state_checkpoint_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = loaded
        if not state:
            raise ValueError(f"resume_from={resume_from} requires --state-in or an existing {state_checkpoint_path}")

    if resume_from > 1 and state:
        state["dry_run"] = not live
        if isinstance(state.get("brief"), dict):
            state["brief"]["dry_run"] = not live

    hdrs = _headers(target)
    key_id, api_key = "", ""
    run_hdrs = dict(hdrs)
    if "x-api-key" not in {k.lower() for k in run_hdrs}:
        key_id, api_key = _create_ephemeral_api_key(target, hdrs)
        if api_key:
            run_hdrs["x-api-key"] = api_key

    report: dict[str, Any] = {
        "target": target,
        "mode": "live" if live else "dry_run",
        "resume_from": resume_from,
        "state_path": str(state_checkpoint_path),
        "flows": [],
        "all_passed": False,
    }
    t_total = time.perf_counter()

    try:
        by_name, by_prefix = _build_remote_flow_index(target, hdrs)
        for idx, sp in enumerate(FLOW_SPECS, start=1):
            if idx < resume_from:
                continue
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
            prev_models = dict(state.get("model_used")) if isinstance(state.get("model_used"), dict) else {}
            prev_prompt_sources = dict(state.get("prompt_sources")) if isinstance(state.get("prompt_sources"), dict) else {}
            t_flow = time.perf_counter()
            resp, attempts = _run_hop_with_retry(
                f"{target}/api/v1/run/{remote_id}?stream=false",
                run_hdrs,
                payload,
                timeout_s=timeout_s,
                max_retries=max_retries,
            )
            next_state = _extract_state(resp)
            fields = next_state.get("fields") if isinstance(next_state.get("fields"), dict) else {}
            next_models = next_state.get("model_used") if isinstance(next_state.get("model_used"), dict) else {}
            next_prompt_sources = next_state.get("prompt_sources") if isinstance(next_state.get("prompt_sources"), dict) else {}
            models_added = {k: v for k, v in next_models.items() if prev_models.get(k) != v}
            prompt_sources_added = {k: v for k, v in next_prompt_sources.items() if prev_prompt_sources.get(k) != v}
            expected_cols = [fid for fid in sp["field_ids"] if fid in fields and fields.get(fid) not in (None, "", [], {})]
            passed = bool(next_state and fields and len(expected_cols) == len(sp["field_ids"]))
            report["flows"].append(
                {
                    "flow_num": idx,
                    "flow_key": flow_key,
                    "flow_id": remote_id,
                    "entry_node": entry_node,
                    "output_component": out_comp,
                    "latency_s": round(time.perf_counter() - t_flow, 2),
                    "attempts": attempts,
                    "http_ok": True,
                    "fields_count": len(fields),
                    "expected_columns_filled": f"{len(expected_cols)}/{len(sp['field_ids'])}",
                    "models_added": models_added,
                    "prompt_sources_added": prompt_sources_added,
                    "passed": passed,
                }
            )
            if not next_state:
                raise RuntimeError(f"Flow {flow_key} returned empty state from /api/v1/run/{remote_id}")
            state = next_state
            state_checkpoint_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    finally:
        _delete_ephemeral_api_key(target, hdrs, key_id)

    final_fields = state.get("fields") if isinstance(state.get("fields"), dict) else {}
    empty_cols = [fid for fid in ACTIVE_FIELD_ORDER if final_fields.get(fid) in (None, "", [], {})]
    rendered = state.get("rendered") if isinstance(state.get("rendered"), dict) else {}
    html_audit = state.get("html_audit") if isinstance(state.get("html_audit"), dict) else {}

    if export_dir is not None or export_pack:
        pack_target = Path(export_dir) if export_dir is not None else (output_path.parent / "remote_pack")
        report["exported_files"] = export_remote_deliverable_pack(state, pack_target)
        report["export_dir"] = str(pack_target)
        report["pack_validation"] = validate_remote_pack(pack_target)
    else:
        report["pack_validation"] = None

    prompt_sources_map = state.get("prompt_sources") if isinstance(state.get("prompt_sources"), dict) else {}
    expected_flow_runs = len(FLOW_SPECS) - resume_from + 1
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
    report["prompt_sources"] = dict(prompt_sources_map)
    report["prompt_source_counts"] = dict(Counter(prompt_sources_map.values()))
    pack_ok = report["pack_validation"]["passed"] is True if report["pack_validation"] is not None else True
    report["all_passed"] = bool(
        len(report["flows"]) == expected_flow_runs
        and all(f["passed"] for f in report["flows"])
        and not empty_cols
        and html_audit.get("passed") is True
        and pack_ok
    )

    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chain all 10 SEO Langflow flows remotely on langflow-v2.")
    mode_grp = parser.add_mutually_exclusive_group()
    mode_grp.add_argument("--dry-run", action="store_true", help="Set Brief_Intake.dry_run=True for fast 10-flow Cloud Run graph proof (default).")
    mode_grp.add_argument("--live", action="store_true", help="Run real approved LLM execution across all 10 flows inside Cloud Run.")
    parser.add_argument("--base-url", default="", help="Override langflow-v2 base URL.")
    parser.add_argument("--brief-json", default="", help="Optional JSON file with Brief_Intake overrides.")
    parser.add_argument("--output", default=str(DEFAULT_OUT_PATH), help="Output JSON report path.")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S, help="HTTP timeout per flow in seconds.")
    parser.add_argument("--export-dir", default="", help="Directory for full deliverable pack export (default: <output-dir>/remote_pack).")
    parser.add_argument("--export-pack", dest="export_pack", action="store_true", default=True, help="Export full deliverable pack (default: enabled).")
    parser.add_argument("--no-export-pack", dest="export_pack", action="store_false", help="Skip deliverable pack export unless --export-dir is given.")
    parser.add_argument("--resume-from", type=int, default=1, help="Optional 1-based flow index (1..10) to resume execution from.")
    parser.add_argument("--state-in", default="", help="Optional JSON state file path to seed resumed execution.")
    pf_grp = parser.add_mutually_exclusive_group()
    pf_grp.add_argument(
        "--preflight",
        dest="preflight",
        action="store_true",
        default=None,
        help="Run zero-token preflight check before chain execution.",
    )
    pf_grp.add_argument(
        "--skip-preflight",
        dest="preflight",
        action="store_false",
        help="Bypass automatic preflight check on --live or --brief-json runs.",
    )
    parser.add_argument(
        "--no-secret-manager",
        action="store_true",
        help="Skip GCP Secret Manager fallback during preflight provider checks.",
    )
    args = parser.parse_args(argv)

    is_live = bool(args.live)
    has_brief_json = bool(str(args.brief_json or "").strip())
    brief_ov = json.loads(Path(args.brief_json).read_text(encoding="utf-8")) if has_brief_json else None

    if args.preflight is False:
        should_preflight = False
    elif args.preflight is True or is_live or has_brief_json:
        should_preflight = True
    else:
        should_preflight = False

    if should_preflight:
        target_url = (args.base_url or os.getenv("LANGFLOW_V2_URL") or DEFAULT_LANGFLOW_URL).strip().rstrip("/")
        brief_cfg = _build_brief_cfg(brief_ov, live=is_live)
        preflight_rep = run_preflight(
            brief_cfg=brief_cfg,
            check_providers=is_live,
            allow_secret_manager=not args.no_secret_manager,
            base_url=target_url,
        )
        if not preflight_rep.get("passed"):
            err_msg = "; ".join(preflight_rep.get("errors") or ["Preflight check failed"])
            print(
                json.dumps(
                    {
                        "status": "preflight_failed",
                        "error": err_msg,
                        "preflight": preflight_rep,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            print(f"Preflight failed: {err_msg}", file=sys.stderr)
            return 1

    try:
        rep = run_remote_chain(
            base_url=args.base_url or None,
            live=is_live,
            brief_overrides=brief_ov,
            output_path=Path(args.output),
            timeout_s=args.timeout,
            export_dir=Path(args.export_dir) if args.export_dir else None,
            export_pack=bool(args.export_pack),
            resume_from=int(args.resume_from),
            state_in=Path(args.state_in) if args.state_in else None,
        )
    except PreflightError as exc:
        print(
            json.dumps(
                {
                    "status": "preflight_failed",
                    "error": str(exc),
                    "preflight": exc.report,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        print(f"Preflight failed: {exc}", file=sys.stderr)
        return 1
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
