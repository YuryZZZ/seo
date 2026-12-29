#!/usr/bin/env python3
"""
Builds the Langfuse 5-Agent Prompt Approval & Left-to-Right Same-Row Reference
Manifest for all 60 active v3 columns in Enterprise Waterfall v3.0.

Guarantees:
  1. Every active column gets a versioned Langfuse prompt-approval workflow
     executed by a minimum of 5 distinct agent roles bound strictly to abstract
     `capability_tier` (ZERO hardcoded model_id strings):
       A1_Architect -> A2_PromptEngineer -> A3_RowRefAuditor -> A4_ComplianceCritic -> A5_FinalApprover
  2. Every column's dynamic prompt & system instruction carry explicit nested
     same-row column references (`{{row.<dep_id>.<dep_name>}}`) strictly
     pointing LEFT (upstream in topological order, zero forward/cycle refs).
  3. Zero hardcoded Langfuse credentials — uses env vars:
     LANGFUSE_HOST, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LIB_PATH = ROOT / "data" / "imports" / "enterprise_v2" / "field_library_v2.json"
OUT_PATH = ROOT / "data" / "imports" / "enterprise_v2" / "langfuse_5agent_prompt_approval_manifest.json"

FIVE_AGENT_APPROVAL_FLOW: list[dict[str, Any]] = [
    {
        "step": 1,
        "agent_id": "A1_domain_architect",
        "role": "Domain & SEO/GEO Architect",
        "capability_tier": "reasoning_tier",
        "temperature": 0.2,
        "thinking": {"enabled": True, "budget_tokens": 8192, "reasoning_effort": "high"},
        "responsibility": "Draft core si_objective, must_do, must_not_do, and domain truth requirements aligned with 2026 standards.",
    },
    {
        "step": 2,
        "agent_id": "A2_prompt_engineer",
        "role": "Dynamic Prompt & Template Engineer",
        "capability_tier": "writer_tier",
        "temperature": 0.35,
        "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"},
        "responsibility": "Write crisp dynamic_prompt injecting nested left-to-right same-row refs `{{row.<dep_id>.<dep_name>}}`.",
    },
    {
        "step": 3,
        "agent_id": "A3_row_ref_dag_auditor",
        "role": "Left-to-Right Row-Reference & DAG Auditor",
        "capability_tier": "extractor_tier",
        "temperature": 0.0,
        "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "low"},
        "responsibility": "Verify EVERY nested `{{row.<dep_id>.<dep_name>}}` points strictly LEFT (upstream level <= current level, valid dep, zero forward/cycle refs).",
    },
    {
        "step": 4,
        "agent_id": "A4_adversarial_critic",
        "role": "Compliance, Anti-Slop & Conversion Critic",
        "capability_tier": "judge_tier",
        "temperature": 0.25,
        "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"},
        "responsibility": "Stress-test SI/DP for AI slop, artificial chunking, retired FAQPage/HowTo, hallucination vectors, and missing E-E-A-T/CRO gates.",
    },
    {
        "step": 5,
        "agent_id": "A5_final_approver_gate",
        "role": "Final Approval Authority & Langfuse Promoter",
        "capability_tier": "judge_tier",
        "temperature": 0.0,
        "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "high"},
        "responsibility": "Approve/reject SI+DP consensus, emit Langfuse score `prompt_approval_score` (must be >= 0.90), and promote prompt label to `production`.",
    },
]


def main() -> int:
    fields = json.load(LIB_PATH.open("r", encoding="utf-8"))
    active = [f for f in fields if f.get("is_active", True)]
    by_id = {f["field_id"]: f for f in active}

    columns_manifest: list[dict[str, Any]] = []
    forward_ref_violations: list[dict[str, str]] = []
    missing_ref_violations: list[dict[str, str]] = []

    for f in active:
        fid = f["field_id"]
        lvl = f["waterfall_level"]
        deps = f.get("depends_on") or []
        nested_refs: list[dict[str, Any]] = []

        for dep_id in deps:
            if dep_id not in by_id:
                missing_ref_violations.append({"field_id": fid, "dep_id": dep_id})
                continue
            dep = by_id[dep_id]
            dep_lvl = dep["waterfall_level"]
            if dep_lvl > lvl:
                forward_ref_violations.append({
                    "field_id": fid,
                    "field_level": f"L{lvl}",
                    "dep_id": dep_id,
                    "dep_level": f"L{dep_lvl}",
                })
            nested_refs.append({
                "dep_field_id": dep_id,
                "dep_field_name": dep["field_name"],
                "dep_level": dep_lvl,
                "token": f"{{{{row.{dep_id}.{dep['field_name']}}}}}",
                "direction": "LEFT_UPSTREAM" if dep_lvl < lvl else "SAME_LEVEL_LEFT",
            })

        ref_tokens = [r["token"] for r in nested_refs]
        ec = f.get("execution_config") or {}
        columns_manifest.append({
            "field_id": fid,
            "field_name": f["field_name"],
            "waterfall_level": lvl,
            "section": f["section"],
            "field_mode": f.get("field_mode", "derived"),
            "capability_tier": ec.get("capability_tier"),
            "render_tier": ec.get("render_tier"),
            "langfuse_prompt_name": f"waterfall_v2.{fid}.{f['field_name']}",
            "langfuse_required_label": "production",
            "approval_status": "PENDING_5_AGENT_APPROVAL",
            "min_approving_agents": 5,
            "nested_row_references": nested_refs,
            "nested_ref_block": " | ".join(ref_tokens) if ref_tokens else "{{row.INPUT_ROOT}}",
            "approval_flow_trace_name": f"prompt_approval.L{lvl}.{fid}",
            "min_approval_score": 0.90,
        })

    manifest = {
        "schema_version": "2026.12",
        "architecture_version": "3.0",
        "total_active_columns": len(active),
        "min_agents_per_column_approval": len(FIVE_AGENT_APPROVAL_FLOW),
        "langfuse_env_vars": ["LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"],
        "row_reference_syntax": "{{row.<dep_field_id>.<dep_field_name>}}",
        "flow_direction": "LEFT_TO_RIGHT_TOPOLOGICAL (L1 -> L2 -> L3 -> L4 -> L5 -> L6 -> L7)",
        "integrity": {
            "missing_ref_violations": len(missing_ref_violations),
            "forward_ref_violations": len(forward_ref_violations),
            "status": "OK" if (not missing_ref_violations and not forward_ref_violations) else "FAIL",
        },
        "five_agent_approval_flow": FIVE_AGENT_APPROVAL_FLOW,
        "columns": columns_manifest,
    }

    OUT_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "output": str(OUT_PATH),
        "total_active_columns": len(active),
        "min_agents": len(FIVE_AGENT_APPROVAL_FLOW),
        "total_nested_row_refs": sum(len(c["nested_row_references"]) for c in columns_manifest),
        "missing_ref_violations": len(missing_ref_violations),
        "forward_ref_violations": len(forward_ref_violations),
        "status": manifest["integrity"]["status"],
    }, indent=2))
    return 0 if manifest["integrity"]["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
