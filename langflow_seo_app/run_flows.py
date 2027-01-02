#!/usr/bin/env python3
"""Step-by-step DAG runner executing any single flow or all 10 domain-grouped Langflow flows."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import types
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER, FLOW_SPECS
from langflow_seo_app.shared.excel_exporter import build_63col_row, export_csv_bytes, export_xlsx_bytes
from langflow_seo_app.shared.faq_grounder import validate_deep_faqs
from langflow_seo_app.shared.html5_renderer import render_deliverable
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.llm_client import call_approved_llm
from langflow_seo_app.shared.routing_policy import resolve_live_column_policy
from langflow_seo_app.shared.schema_2026 import validate_json_ld_graph
from langflow_seo_app.shared.text_hygiene import check_l4_part_hygiene, compute_rhythm_metrics

FLOWS_DIR = Path(__file__).resolve().parent / "flows"


class _DataShim:
    def __init__(self, data: Any = None, **kw: Any) -> None:
        self.data = data if data is not None else kw


class _CompShim:
    pass


class _IOShim:
    def __init__(self, *a: Any, **kw: Any) -> None:
        self.args, self.kwargs = a, kw


@contextmanager
def _shims() -> Iterator[None]:
    lf, lfc, lfi, lfs = types.ModuleType("langflow"), types.ModuleType("langflow.custom"), types.ModuleType("langflow.io"), types.ModuleType("langflow.schema")
    lfc.Component = _CompShim
    for name in ("BoolInput", "DataInput", "DropdownInput", "FloatInput", "IntInput", "MultilineInput", "Output", "SecretStrInput", "StrInput"):
        setattr(lfi, name, _IOShim)
    lfs.Data = _DataShim
    mods = {"langflow": lf, "langflow.custom": lfc, "langflow.io": lfi, "langflow.schema": lfs}
    saved = {k: sys.modules.get(k) for k in mods}
    sys.modules.update(mods)
    try:
        yield
    finally:
        for k, orig in saved.items():
            sys.modules.pop(k, None) if orig is None else sys.modules.__setitem__(k, orig)


def _topo_order(flow: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = {n["id"]: n for n in flow["data"]["nodes"]}
    indeg = {nid: 0 for nid in nodes}
    adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    for e in flow["data"].get("edges") or []:
        adj[e["source"]].append(e["target"])
        indeg[e["target"]] += 1
    q = deque(nid for nid, d in indeg.items() if d == 0)
    out: list[dict[str, Any]] = []
    while q:
        cur = q.popleft()
        out.append(nodes[cur])
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    if len(out) != len(nodes):
        raise ValueError("Cycle detected in Langflow DAG.")
    return out


def _enrich_prompt_for_column(fid: str, base_prompt: str, brief: dict[str, Any], fields: dict[str, Any]) -> str:
    extra = [
        f"WEBPAGE KIND: {brief.get('webpage_kind', 'main_service_page')} | KEYWORD: {brief.get('main_keyword', '')} | MARKET: {brief.get('target_market', 'United Kingdom')}",
        f"ENGAGEMENT & FEE-STEP RULE (mandatory, zero contradictions): {brief.get('engagement_flow_rule', '')}",
        "ACRONYM CASING RULE: Write natural English and ALWAYS capitalize acronyms (UK, USA, EU, JCT, HGCRA, SEO, GEO, B2B, SaaS, API, AI). Never paste lowercase 'uk ...'.",
        "SCOPE FIDELITY: Reference ONLY the exact contract forms, statutes, services, and facts stated in the brief; never introduce or discuss excluded or unmentioned contract forms, not even to disclaim them.",
        "FORMULA MODE: Complete this column cleanly from the brief and upstream outputs. Never emit INSUFFICIENT_DATA / INSUFFICIENT_EVIDENCE / INSUFFICIENT_INPUT.",
    ]
    if fid == "L4-301":
        extra.append("STRICT TITLE OUTPUT: Return ONLY one plain-text SEO title line (45-65 characters). ZERO markdown, ZERO bullets, ZERO quotes, ZERO commentary, ZERO explanation.")
    elif fid == "L4-302":
        extra.append("STRICT META DESCRIPTION OUTPUT: Return ONLY one plain-text meta description (135-160 characters). ZERO markdown, ZERO bullets, ZERO quotes, ZERO commentary, ZERO explanation.")
    if fid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
        extra.append(
            "L4 STRUCTURE RULES: (1) Parts 02-06 MUST start immediately with a '##' heading (no orphan lead sentence). "
            "(2) Every H2/H3 heading MUST be unique with no prefix collisions (e.g. never 'Deliverables at a glance' and 'Deliverables at a glance: ...'). "
            "(3) NEVER repeat headings or transitional sentences ('The next section...') from earlier parts or inside the same part. "
            "(4) NEVER emit meta-process blocks ('Self-verification checklist', 'Editorial notes', 'Audit checklist')."
        )
        prior_h = [f"{k}: " + "; ".join(ln.lstrip("# ").strip() for ln in str(fields.get(k) or "").splitlines() if ln.startswith(("## ", "### "))) for k in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905") if k < fid and fields.get(k)]
        if prior_h:
            extra.append("PRIOR PART HEADINGS (DO NOT REPEAT): " + " | ".join(prior_h))
    if fid == "L4-904" and not any(ch in str(brief.get("source_text") or "") for ch in ("£", "$", "€")):
        extra.append(
            "STRICT NO-INVENTED-FIGURES OVERRIDE: The brief publishes NO fixed prices or hourly rates. "
            "Do NOT invent ANY currency amounts (£/$/€), hourly rates, interest percentages, or derived break-even pound thresholds — "
            "write qualitative break-even decision criteria and structured comparison tables instead."
        )
    if fid == "L4-910":
        extra.append("ZERO NULL PROPERTIES RULE: Never emit null values in JSON-LD; populate datePublished/dateModified from analysis_date and author from Organization @id.")
    return f"{base_prompt}\n\n" + "\n".join(extra)


def _exec_column_live_with_hygiene(node_tpl: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    fid = str(node_tpl["field_id"]["value"])
    brief = state.get("brief") or {}
    fields = dict(state.get("fields") or {})
    meta = dict(state.get("model_used") or {})
    if node_tpl.get("is_deterministic", {}).get("value"):
        if fid == "L4-909":
            fields[fid] = compute_rhythm_metrics(fields)
        elif fid == "L1-902":
            fields[fid] = {"status": "OK", "suppress_reactive_rewrites": False, "note": "No active Google core update window flagged."}
        elif fid == "L6-515":
            present = [k for k in sorted(fields) if k.startswith("L5-")]
            fields[fid] = {"status": "OK", "queued_media_fields": present, "count": len(present)}
        elif fid == "L6-901":
            fields[fid] = {"status": "OK", "ssr_token_parity_target": 0.99}
        elif fid == "L6-902":
            fields[fid] = {"status": "OK", "telemetry_status": "PRE_PUBLISH_NO_FIELD_RUM"}
        elif fid == "L6-903":
            fields[fid] = {"status": "OK", "telemetry_status": "PRE_PUBLISH_AWAITING_STORE_EVENTS"}
        meta[fid] = "python_stdlib_tool"
        state["fields"], state["model_used"] = fields, meta
        return state

    pol = resolve_live_column_policy(fid, use_langfuse=bool(state.get("use_langfuse_prompts", True)))
    state.setdefault("prompt_sources", {})[fid] = str(pol.get("prompt_source") or "local_json")
    expect_json = str(node_tpl.get("output_type", {}).get("value") or "json").lower() == "json"
    sys_txt = str(node_tpl.get("system_instruction", {}).get("value") or "Follow instructions accurately.")
    base_prompt = str(node_tpl.get("dynamic_prompt", {}).get("value") or "")
    sys_overlay = str(pol.get("system_overlay") or "")
    if sys_overlay and sys_overlay not in sys_txt:
        sys_txt = f"{sys_txt}\n\n{sys_overlay}".strip()
    overlay = str(pol.get("prompt_overlay") or "")
    if overlay and overlay not in base_prompt:
        base_prompt = f"{base_prompt}\n\n{overlay}".strip()
    prompt_full = _enrich_prompt_for_column(fid, base_prompt, brief, fields)
    ctx_obj = {k: (v[:2400] if isinstance(v, str) else v) for k, v in fields.items() if k in ("L1-000", "L1-901", "L1-903", "L1-905", "L2-101", "L3-901", "L3-902", "L3-904", "L3-905", "L4-301", "L4-302", "L4-303", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L5-901")}
    prompt_with_ctx = f"{prompt_full}\n\nUPSTREAM CONTEXT:\n{json.dumps({'brief': brief, 'fields': ctx_obj}, ensure_ascii=False)}"
    brief_blob = json.dumps(brief, ensure_ascii=False)
    t_col = time.perf_counter()
    for attempt in range(3):
        val, used = call_approved_llm(
            system=sys_txt,
            prompt=prompt_with_ctx,
            model_id=str(pol.get("model_id") or "deepseek-chat"),
            fallback_model=str(pol.get("fallback_model") or "deepseek-reasoner"),
            expect_json=expect_json,
            trace_name=f"langflow.{fid}",
        )
        if fid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906") and isinstance(val, str):
            hyg_errs = check_l4_part_hygiene(fid, val, fields, brief_blob)
            if hyg_errs and attempt < 2:
                print(f"[run_flows]   {fid} attempt {attempt + 1} hygiene retry: {len(hyg_errs)} issue(s)", flush=True)
                prompt_with_ctx += "\n\nHYGIENE FIX REQUIRED (fix ALL items):\n- " + "\n- ".join(hyg_errs)
                continue
        if fid in ("L4-301", "L4-302") and isinstance(val, str):
            val = next((ln.strip().strip('"\'*#` ') for ln in val.splitlines() if ln.strip()), val.strip())
            if re.match(r"^(?:title|meta\s+description|seo\s+title)\s*:\s*", val, re.I):
                val = re.sub(r"^(?:title|meta\s+description|seo\s+title)\s*:\s*", "", val, flags=re.I).strip().strip('"\'')
        fields[fid] = val
        meta[fid] = used
        print(f"[run_flows]   {fid} ok ({used}, {time.perf_counter() - t_col:.1f}s)", flush=True)
        break
    state["fields"], state["model_used"] = fields, meta
    return state


def execute_flow(flow_path: Path, state: dict[str, Any], *, live: bool) -> dict[str, Any]:
    flow = json.loads(flow_path.read_text(encoding="utf-8"))
    ordered = _topo_order(flow)
    t0 = time.perf_counter()
    with _shims():
        for node in ordered:
            cls_name = node["data"]["type"]
            tpl = node["data"]["node"]["template"]
            if live and cls_name == "ColumnLLMNode" and node["id"] not in ("L1_000",):
                state = _exec_column_live_with_hygiene(tpl, state)
                continue
            ns: dict[str, Any] = {}
            exec(compile(tpl["code"]["value"], f"<{node['id']}>", "exec"), ns)
            inst = ns[cls_name]()
            for k, spec in tpl.items():
                if k == "code" or not isinstance(spec, dict):
                    continue
                setattr(inst, k, _DataShim(state) if spec.get("type") == "other" else spec.get("value"))
            if cls_name == "BriefIntakeNode":
                for bk, bv in (state.get("intake_overrides") or {}).items():
                    if hasattr(inst, bk):
                        setattr(inst, bk, bv)
                res = inst.build_context()
                use_lf = state.get("use_langfuse_prompts", True)
                prompt_sources = state.get("prompt_sources")
                state = dict(res.data)
                state["use_langfuse_prompts"] = use_lf
                if prompt_sources is not None:
                    state["prompt_sources"] = prompt_sources
            elif cls_name == "ColumnLLMNode":
                state = dict(inst.run_column().data)
            elif cls_name == "ArticleSectionExtractorNode":
                state = dict(inst.extract_sections().data)
            elif cls_name == "SEOQuestionMinerNode":
                state = dict(inst.mine_questions().data)
            elif cls_name == "DeepFAQAuthorNode":
                state = dict(inst.author_faqs().data)
            elif cls_name == "FAQAnchorGrounderNode":
                state = dict(inst.ground_faqs().data)
            elif cls_name == "SchemaGraphNode":
                inst.include_faq_schema = bool((state.get("brief") or {}).get("include_faq_schema", True))
                state = dict(inst.build_schema().data)
            elif cls_name == "CrossSectionAuditNode":
                state = dict(inst.run_audit().data)
            elif cls_name == "HTML5RenderNode":
                state = dict(inst.render_page().data)
                brief = state.get("brief") or {}
                rendered = render_deliverable(
                    state.get("fields") or {},
                    site_base_url=str(brief.get("site_base_url") or ""),
                    analysis_date=str(brief.get("analysis_date") or ""),
                    cta_url=str(brief.get("cta_url") or ""),
                    enquiry_email=str(brief.get("enquiry_email") or ""),
                    form_action_url=str(brief.get("form_action_url") or ""),
                    asset_manifest=brief.get("asset_manifest") if isinstance(brief.get("asset_manifest"), dict) else None,
                    include_faq_schema=bool(brief.get("include_faq_schema", True)),
                    brand_name=str(brief.get("brand_name") or ""),
                )
                state["rendered"] = rendered
                state["html_audit"] = audit_html_deliverable(rendered["html"], rendered["markdown"])
                state["schema_validation"] = validate_json_ld_graph(rendered["json_ld"], allow_faq_schema=bool(brief.get("include_faq_schema", True)))
                state["faq_validation_issues"] = validate_deep_faqs(rendered["faqs"], expected_count=10)
            elif cls_name == "HTMLGateNode":
                state = dict(inst.evaluate_gate().data)
            elif cls_name == "ExcelPackExportNode":
                state = dict(inst.export_pack().data)
    state.setdefault("flow_timings_s", {})[flow_path.stem] = round(time.perf_counter() - t0, 2)
    return state


def run_all_flows(
    intake_overrides: dict[str, Any],
    out_dir: Path,
    *,
    live: bool = False,
    use_langfuse_prompts: bool = True,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    state: dict[str, Any] = {
        "intake_overrides": {**intake_overrides, "dry_run": not live},
        "dry_run": not live,
        "use_langfuse_prompts": bool(use_langfuse_prompts),
        "prompt_sources": {},
    }
    for sp in FLOW_SPECS:
        fpath = FLOWS_DIR / f"{sp['flow_id']}.json"
        print(f"[run_flows] executing {sp['flow_id']} (live={live})...", flush=True)
        state = execute_flow(fpath, state, live=live)
        (out_dir / f"{sp['flow_id']}.out.json").write_text(json.dumps(state.get("fields") or {}, ensure_ascii=False, indent=2), encoding="utf-8")

    rendered = state.get("rendered") or {}
    fields = state.get("fields") or {}
    (out_dir / "article.html").write_text(str(rendered.get("html") or ""), encoding="utf-8")
    (out_dir / "article.md").write_text(str(rendered.get("markdown") or ""), encoding="utf-8")
    (out_dir / "faq_10_deep.json").write_text(json.dumps(rendered.get("faqs") or [], ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "schema_graph.json").write_text(json.dumps(rendered.get("json_ld") or {}, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "html_audit_report.json").write_text(json.dumps(state.get("html_audit") or {}, ensure_ascii=False, indent=2), encoding="utf-8")

    html_audit = state.get("html_audit") or {}
    l6_502 = fields.get("L6-502") if isinstance(fields.get("L6-502"), dict) else {}
    headers, row = build_63col_row(
        fields,
        html_audit_score=html_audit.get("score_0_100", 0),
        publish_status=str(l6_502.get("publish_status") or "UNKNOWN"),
        pipeline_status="PASS" if html_audit.get("passed") else "REVIEW",
    )
    (out_dir / "webpage_63col.csv").write_bytes(export_csv_bytes(headers, [row]))
    (out_dir / "webpage_63col.xlsx").write_bytes(export_xlsx_bytes(headers, [row]))

    empty_cols = [fid for fid in ACTIVE_FIELD_ORDER if fields.get(fid) in (None, "", [], {})]
    summary = {
        "live": live,
        "columns_total": len(ACTIVE_FIELD_ORDER),
        "columns_filled": len(ACTIVE_FIELD_ORDER) - len(empty_cols),
        "empty_columns": empty_cols,
        "faq_count": len(rendered.get("faqs") or []),
        "faq_validation_issues": state.get("faq_validation_issues") or [],
        "html_audit": html_audit,
        "schema_validation": state.get("schema_validation") or {},
        "l6_501": fields.get("L6-501") or {},
        "l6_502": l6_502,
        "flow_timings_s": state.get("flow_timings_s") or {},
        "models_used": sorted(set((state.get("model_used") or {}).values())),
        "prompt_sources": state.get("prompt_sources") or {},
        "out_dir": str(out_dir),
    }
    (out_dir / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute the 10 domain-grouped Langflow SEO flows.")
    parser.add_argument("--live", action="store_true", help="Call live approved LLMs (requires DEEPSEEK_API_KEY etc.).")
    parser.add_argument("--no-langfuse-prompts", action="store_true", help="Disable live Langfuse prompt fetch and use local JSON policy only.")
    parser.add_argument("--brief-json", default="", help="Optional JSON file containing intake_overrides.")
    parser.add_argument("--output-dir", default=str(Path(__file__).resolve().parent / "output" / "run"))
    args = parser.parse_args()
    intake = json.loads(Path(args.brief_json).read_text(encoding="utf-8")) if args.brief_json else {}
    summary = run_all_flows(intake, Path(args.output_dir), live=args.live, use_langfuse_prompts=not args.no_langfuse_prompts)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
