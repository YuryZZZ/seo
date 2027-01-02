#!/usr/bin/env python3
"""Build all 10 domain-grouped Langflow 1.14.1 JSON flows (+ master manifest & optional 236-col extended pack)."""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.shared.column_registry import (
    FLOW_SPECS,
    get_active_fields_by_id,
    get_extended_catalog_by_flow,
)
from langflow_seo_app.shared.routing_policy import get_column_policy

APP_DIR = Path(__file__).resolve().parent
NODES_DIR = APP_DIR / "nodes"
FLOWS_DIR = APP_DIR / "flows"
DETERMINISTIC_IDS = frozenset({"L1-902", "L4-909", "L6-515", "L6-901", "L6-902", "L6-903", "L6-502"})
INPUT_SKIP_ON_FLOW01 = frozenset({"L1-000", "L1-903", "L1-901", "L1-001", "L1-904", "L1-002", "L1-007"})


def _build_template(code: str, overrides: dict[str, Any]) -> tuple[dict[str, Any], list[str], dict[str, str]]:
    """Parse Component.inputs[] & outputs[] via AST to generate a valid Langflow 1.14.1 node template."""
    tree = ast.parse(code)
    cls_name = str(overrides.pop("__class_name__", ""))
    template: dict[str, Any] = {
        "_type": "Component",
        "code": {"type": "code", "required": True, "show": True, "value": code, "name": "code", "advanced": True, "dynamic": False},
    }
    field_order: list[str] = []
    output_methods: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or (cls_name and node.name != cls_name):
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign) or not isinstance(stmt.value, ast.List):
                continue
            targets = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
            if "outputs" in targets:
                for call in stmt.value.elts:
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "Output":
                        okw = {k.arg: ast.literal_eval(k.value) for k in call.keywords if k.arg and isinstance(k.value, ast.Constant)}
                        if okw.get("name") and okw.get("method"):
                            output_methods[str(okw["name"])] = str(okw["method"])
                continue
            if "inputs" not in targets:
                continue
            for call in stmt.value.elts:
                if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
                    continue
                io_cls = call.func.id
                kw = {k.arg: ast.literal_eval(k.value) for k in call.keywords if k.arg and isinstance(k.value, (ast.Constant, ast.List))}
                fname = str(kw.get("name") or "")
                if not fname:
                    continue
                if io_cls == "DataInput":
                    ftype, input_types = "other", ["Data"]
                elif io_cls == "BoolInput":
                    ftype, input_types = "bool", []
                elif io_cls == "IntInput":
                    ftype, input_types = "int", []
                elif io_cls == "MultilineInput":
                    ftype, input_types = "str", ["Message"]
                else:
                    ftype, input_types = "str", ["Message"]
                field_order.append(fname)
                template[fname] = {
                    "_input_type": io_cls,
                    "type": ftype,
                    "required": bool(kw.get("required", False)),
                    "show": True,
                    "multiline": io_cls == "MultilineInput",
                    "name": fname,
                    "display_name": str(kw.get("display_name") or fname),
                    "value": overrides.get(fname, kw.get("value", "" if ftype == "str" else (False if ftype == "bool" else 0))),
                    "input_types": input_types,
                    "advanced": False,
                    "dynamic": False,
                }
    return template, field_order, output_methods


def _make_node(node_id: str, comp_file: str, class_name: str, display_name: str, x: int, y: int, overrides: dict[str, Any], out_name: str) -> dict[str, Any]:
    code = (NODES_DIR / comp_file).read_text(encoding="utf-8")
    ov = dict(overrides)
    ov["__class_name__"] = class_name
    tpl, field_order, out_methods = _build_template(code, ov)
    method_name = out_methods.get(out_name, "")
    return {
        "id": node_id,
        "type": "genericNode",
        "position": {"x": x, "y": y},
        "data": {
            "id": node_id,
            "type": class_name,
            "node": {
                "display_name": display_name,
                "description": f"Modular node {node_id} ({class_name})",
                "template": tpl,
                "field_order": field_order,
                "custom_fields": {},
                "conditional_paths": [],
                "documentation": "",
                "metadata": {},
                "edited": True,
                "beta": False,
                "frozen": False,
                "legacy": False,
                "minimized": False,
                "pinned": False,
                "tool_mode": False,
                "output_types": ["Data"],
                "outputs": [
                    {
                        "display_name": out_name,
                        "name": out_name,
                        "method": method_name,
                        "types": ["Data"],
                        "selected": "Data",
                        "cache": True,
                    }
                ],
                "base_classes": ["Data"],
            },
        },
    }


def _make_edge(src_node: dict[str, Any], tgt_node: dict[str, Any], target_field: str = "upstream_data") -> dict[str, Any]:
    src_id = src_node["id"]
    tgt_id = tgt_node["id"]
    src_type = src_node["data"]["type"]
    out_name = src_node["data"]["node"]["outputs"][0]["name"]
    sh = {"dataType": src_type, "id": src_id, "name": out_name, "output_types": ["Data"]}
    th = {"fieldName": target_field, "id": tgt_id, "inputTypes": ["Data"], "type": "other"}
    return {
        "id": f"edge-{src_id}-to-{tgt_id}",
        "source": src_id,
        "target": tgt_id,
        "sourceHandle": json.dumps(sh, separators=(",", ":")).replace('"', "œ"),
        "targetHandle": json.dumps(th, separators=(",", ":")).replace('"', "œ"),
        "data": {"sourceHandle": sh, "targetHandle": th},
    }


def _col_node(fid: str, fdef: dict[str, Any], x: int, y: int) -> dict[str, Any]:
    is_det = fid in DETERMINISTIC_IDS
    pol = get_column_policy(fid)
    sys_txt = str(fdef.get("system_instruction") or "")
    dyn_txt = str(fdef.get("dynamic_prompt") or "")
    if not is_det:
        if pol.get("system_overlay") and pol["system_overlay"] not in sys_txt:
            sys_txt = f"{sys_txt}\n\n{pol['system_overlay']}".strip()
        if pol.get("prompt_overlay") and pol["prompt_overlay"] not in dyn_txt:
            dyn_txt = f"{dyn_txt}\n\n{pol['prompt_overlay']}".strip()
    return _make_node(
        node_id=fid.replace("-", "_"),
        comp_file="column_llm_node.py",
        class_name="ColumnLLMNode",
        display_name=f"{fid} — {fdef.get('field_name', fid)}",
        x=x,
        y=y,
        overrides={
            "field_id": fid,
            "field_name": str(fdef.get("field_name") or fid),
            "output_type": str(fdef.get("output_type") or "json"),
            "model_name": str(pol.get("model_id") or "deepseek-chat"),
            "fallback_model": str(pol.get("fallback_model") or "deepseek-reasoner"),
            "system_instruction": sys_txt,
            "dynamic_prompt": dyn_txt,
            "is_deterministic": is_det,
        },
        out_name="state_out",
    )


def _wrap_flow(flow_id: str, title: str, description: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": title,
        "description": description,
        "endpoint_name": flow_id.replace("_", "-"),
        "is_component": False,
        "tags": ["seo-modular", "v1.14.1", flow_id],
        "metadata": meta,
        "data": {"nodes": nodes, "edges": edges, "viewport": {"x": 0, "y": 0, "zoom": 0.7}},
    }


def build_all_flows(*, include_extended: bool = False) -> dict[str, Any]:
    FLOWS_DIR.mkdir(parents=True, exist_ok=True)
    active_by_id = get_active_fields_by_id()
    ext_by_flow = get_extended_catalog_by_flow()
    manifest_flows: list[dict[str, Any]] = []

    for sp in FLOW_SPECS:
        fid_group = str(sp["flow_id"])
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        x = 0

        if fid_group == "01_preparation_intake_and_dna":
            nodes.append(_make_node("Brief_Intake", "brief_intake_node.py", "BriefIntakeNode", "Brief Intake — Universal Webpage", x, 200, {}, "context_out"))
            x += 520
            for col_id in sp["field_ids"]:
                if col_id in INPUT_SKIP_ON_FLOW01:
                    continue
                n = _col_node(col_id, active_by_id[col_id], x, 200)
                edges.append(_make_edge(nodes[-1], n))
                nodes.append(n)
                x += 520
        elif fid_group == "05_faq_deep_seo":
            specs_5 = (
                ("FAQ_01_Extract_Sections", "ArticleSectionExtractorNode", "FAQ 1/4 — Extract Sections", "sections_out", {}),
                ("FAQ_02_Mine_10_Questions", "SEOQuestionMinerNode", "FAQ 2/4 — Mine 10 Deep Questions", "questions_out", {"question_count": 10}),
                ("FAQ_03_Author_Deep_Answers", "DeepFAQAuthorNode", "FAQ 3/4 — Author 10 Deep Answers", "faqs_out", {}),
                ("FAQ_04_Ground_Anchors", "FAQAnchorGrounderNode", "FAQ 4/4 — Ground Anchors", "grounded_out", {}),
            )
            for nid, cls, label, out_n, ov in specs_5:
                n = _make_node(nid, "faq_deep_node.py", cls, label, x, 200, ov, out_n)
                if nodes:
                    edges.append(_make_edge(nodes[-1], n))
                nodes.append(n)
                x += 520
        elif fid_group == "06_schema_and_commerce":
            n_sch = _make_node("L4_910_Schema_Graph", "schema_graph_node.py", "SchemaGraphNode", "L4-910 — Zero-Null JSON-LD Graph", x, 200, {"include_faq_schema": True}, "schema_out")
            nodes.append(n_sch)
            x += 520
            n_com = _col_node("L4-911", active_by_id["L4-911"], x, 200)
            edges.append(_make_edge(n_sch, n_com))
            nodes.append(n_com)
        elif fid_group == "09_audit_render_and_publish_gate":
            n_aud = _make_node("L6_501_Cross_Section_Audit", "cross_section_audit_node.py", "CrossSectionAuditNode", "L6-501 — Cross-Section Audit", x, 200, {}, "audit_out")
            nodes.append(n_aud)
            x += 520
            for col_id in ("L6-515", "L6-901", "L6-902", "L6-903", "L6-904"):
                nc = _col_node(col_id, active_by_id[col_id], x, 200)
                edges.append(_make_edge(nodes[-1], nc))
                nodes.append(nc)
                x += 520
            for nid, cfile, cls, label, out_n in (
                ("Clean_HTML5_Renderer", "html5_render_node.py", "HTML5RenderNode", "Clean HTML5 & MD Renderer", "render_out"),
                ("L6_502_HTML_Gate", "html_gate_node.py", "HTMLGateNode", "L6-502 — HTML Gate & Human Review", "gate_out"),
                ("Excel_63Col_Export", "excel_pack_export_node.py", "ExcelPackExportNode", "Export 63-Col Excel & Pack", "export_out"),
            ):
                nf = _make_node(nid, cfile, cls, label, x, 200, {}, out_n)
                edges.append(_make_edge(nodes[-1], nf))
                nodes.append(nf)
                x += 520
        else:
            for col_id in sp["field_ids"]:
                n = _col_node(col_id, active_by_id[col_id], x, 200)
                if nodes:
                    edges.append(_make_edge(nodes[-1], n))
                nodes.append(n)
                x += 520

        meta = {
            "flow_id": fid_group,
            "active_field_ids": list(sp["field_ids"]),
            "extended_column_count": len(ext_by_flow[fid_group]),
            "upstream_flows": list(sp["upstream"]),
        }
        flow_obj = _wrap_flow(fid_group, str(sp["title"]), str(sp["description"]), nodes, edges, meta)
        out_path = FLOWS_DIR / f"{fid_group}.json"
        out_path.write_text(json.dumps(flow_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest_flows.append(
            {
                "flow_id": fid_group,
                "title": str(sp["title"]),
                "file": out_path.name,
                "node_count": len(nodes),
                "edge_count": len(edges),
                "active_columns": len(sp["field_ids"]),
                "extended_columns": len(ext_by_flow[fid_group]),
                "upstream": list(sp["upstream"]),
            }
        )

    if include_extended:
        ext_dir = FLOWS_DIR / "extended_236"
        ext_dir.mkdir(parents=True, exist_ok=True)
        for flow_id, col_list in ext_by_flow.items():
            (ext_dir / f"{flow_id}_catalog.json").write_text(json.dumps({"flow_id": flow_id, "columns": col_list}, indent=2), encoding="utf-8")

    manifest = {
        "app": "langflow_seo_app",
        "langflow_target_version": "1.14.1",
        "flow_count": len(manifest_flows),
        "total_active_columns": sum(f["active_columns"] for f in manifest_flows),
        "total_extended_columns": sum(f["extended_columns"] for f in manifest_flows),
        "flows": manifest_flows,
    }
    (FLOWS_DIR / "00_master_flow_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate 10 domain-grouped Langflow 1.14.1 JSON flows.")
    parser.add_argument("--include-extended", action="store_true", help="Also emit 236-column per-domain catalog JSONs.")
    args = parser.parse_args()
    manifest = build_all_flows(include_extended=args.include_extended)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
